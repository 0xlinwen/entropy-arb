"""tools/analyze.py: percentile math, row filtering, analyze() and CLI output.

Run:  python3 -m pytest tests/test_analyze.py
"""
import csv
import json
import math
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools.analyze import CANDIDATES, analyze, load_rows, main, pctl  # noqa: E402

COLUMNS = ["minute_ts", "samples", "premium_close_bps", "premium_mean_bps",
           "sell_edge_max_bps", "buy_edge_max_bps"]


def write_csv(path, records):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for rec in records:
            w.writerow(rec)


def golden_records():
    # fixed input used to pin the pre-refactor text report byte for byte
    return [[1700000000 + i * 60, 20, -3.0 + i * 0.25, -3.0 + i * 0.25,
             2.0 + (i % 7) * 0.5, 1.5 + (i % 5) * 0.4] for i in range(40)]


def run_main(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["analyze.py", *argv])
    code = None
    try:
        main()
    except SystemExit as exc:
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err


# --- pctl -----------------------------------------------------------------

def test_pctl_empty():
    assert math.isnan(pctl([], 50))


def test_pctl_single_element():
    assert pctl([7.0], 5) == 7.0
    assert pctl([7.0], 95) == 7.0


def test_pctl_interpolates():
    assert pctl([0.0, 10.0], 25) == 2.5
    assert pctl([0.0, 10.0, 20.0], 10) == 2.0
    assert pctl([0.0, 10.0, 20.0], 0) == 0.0
    assert pctl([0.0, 10.0, 20.0], 100) == 20.0


# --- load_rows ------------------------------------------------------------

def test_load_rows_filters(tmp_path):
    path = tmp_path / "minutes.csv"
    now = time.time() + 60
    write_csv(path, [
        [now - 7200, 50, 1.0, 1.0, 2.0, 2.0],   # older than --hours 1
        [now, 3, 1.0, 1.0, 2.0, 2.0],           # too few samples
        [now, 50, "oops", 1.0, 2.0, 2.0],       # non-numeric value
        [now, 50, 1.5, 1.6, 2.5, 2.6],          # kept
    ])
    # truncated data row: missing trailing columns -> None -> skipped
    with open(path, "a", newline="") as fh:
        fh.write(f"{now},50,1.5\n")

    rows = load_rows(str(path), 1.0, 10)

    assert rows == [{"ts": now, "prem": 1.5, "prem_mean": 1.6,
                     "sell_max": 2.5, "buy_max": 2.6}]


# --- analyze --------------------------------------------------------------

ANALYZE_ROWS = [
    {"ts": 0.0, "prem": 0.0, "prem_mean": 0.0,
     "sell_max": 5.0, "buy_max": 5.0},
    {"ts": 60.0, "prem": 2.0, "prem_mean": 2.0,
     "sell_max": 5.0, "buy_max": 4.0},
    {"ts": 120.0, "prem": 4.0, "prem_mean": 4.0,
     "sell_max": 5.0, "buy_max": 3.0},
    {"ts": 180.0, "prem": 6.0, "prem_mean": 6.0,
     "sell_max": 5.0, "buy_max": 2.0},
]


def bands_of(result):
    return {b["threshold"]: b for b in result["bands"]}


def test_analyze_distribution_and_bands():
    res = analyze(ANALYZE_ROWS, 0.0)

    assert res["minutes"] == 4
    assert res["span_h"] == pytest.approx(4 / 60)
    assert res["per_day"] == pytest.approx(360.0)
    assert res["mean"] == 3.0
    assert res["std"] == pytest.approx(math.sqrt(5))
    assert res["median"] == 3.0
    assert res["midline"] == 3.0
    assert res["p5"] == pytest.approx(0.3)
    assert res["p95"] == pytest.approx(5.7)

    bands = bands_of(res)
    assert [b["threshold"] for b in res["bands"]] == CANDIDATES
    # sell room = 5 - 3 = 2 every minute; buy room = 8, 7, 6, 5
    assert bands[2.0]["sell_minutes"] == 4
    assert bands[3.0]["sell_minutes"] == 0
    assert bands[5.0]["buy_minutes"] == 4
    assert bands[6.0]["buy_minutes"] == 3
    assert bands[8.0]["buy_minutes"] == 1
    assert bands[10.0]["buy_minutes"] == 0

    assert res["suggested"] == {"midline_bps": 3.0, "upper_bps": 2.0,
                                "lower_bps": 7.5}


def test_analyze_subtracts_fees():
    res = analyze(ANALYZE_ROWS, 1.0)
    bands = bands_of(res)

    assert res["midline"] == 3.0
    assert bands[1.0]["sell_minutes"] == 4
    assert bands[1.5]["sell_minutes"] == 0
    assert bands[6.0]["buy_minutes"] == 2
    assert bands[8.0]["buy_minutes"] == 0
    assert res["suggested"] == {"midline_bps": 3.0, "upper_bps": 1.0,
                                "lower_bps": 6.5}


# --- CLI ------------------------------------------------------------------

GOLDEN_TEXT = "\n=== @CSV@: 40 minutes over 0.7h ===\n\npremium of Entropy over hedge, minute close (bps) / Entropy 相对对冲腿的溢价:\n  mean +1.88   std 2.89   median +1.88\n  p5 -2.51   p25 -0.56   p75 +4.31   p95 +6.26\n\nwith midline_bps = +1.9 (median) and 0.0 bps round-trip taker fees, minutes each band would have fired / 各档净阈值触发的分钟数:\n   band bps |      SELL entropy |       BUY entropy\n            |  minutes  per day |  minutes  per day\n        1.0 |       28   1008.0 |       40   1440.0\n        1.5 |       22    792.0 |       40   1440.0\n        2.0 |       16    576.0 |       40   1440.0\n        3.0 |        5    180.0 |       40   1440.0\n        4.0 |        0      0.0 |       24    864.0\n        5.0 |        0      0.0 |        8    288.0\n        6.0 |        0      0.0 |        0      0.0\n        8.0 |        0      0.0 |        0      0.0\n       10.0 |        0      0.0 |        0      0.0\n       15.0 |        0      0.0 |        0      0.0\n       20.0 |        0      0.0 |        0      0.0\n\nsuggested starting point (fires ~10% of minutes, already net of the\n0.0 bps fees passed via --fees-bps; a full round trip nets\n>= upper+lower bps after fees) /\n建议起点（约 10% 的分钟触发；已扣除 --fees-bps 传入的 0.0 bps 手续费，\n一次完整往返扣费后净赚 >= upper+lower bps）:\n\nthresholds:\n  midline_bps: 1.9\n  upper_bps: 3.0\n  lower_bps: 5.0\n\nRe-run with --hours to focus on recent regimes; premiums drift, so refresh\nthese numbers regularly. / 溢价中枢会漂移，请定期重新分析并更新配置。\n\n"


def test_text_output_unchanged(tmp_path, monkeypatch, capsys):
    path = tmp_path / "minutes.csv"
    write_csv(path, golden_records())

    code, out, err = run_main(monkeypatch, capsys, "--csv", str(path))

    assert code is None
    assert err == ""
    assert out == GOLDEN_TEXT.replace("@CSV@", str(path))


def test_json_output(tmp_path, monkeypatch, capsys):
    path = tmp_path / "minutes.csv"
    write_csv(path, golden_records())

    code, out, err = run_main(monkeypatch, capsys, "--csv", str(path), "--json")

    assert code is None and err == ""
    data = json.loads(out)
    assert data["csv"] == str(path)
    assert data["fees_bps"] == 0.0
    assert data["minutes"] == 40
    assert "thresholds:" not in out
    for key in ("midline", "per_day", "bands", "suggested"):
        assert key in data
    assert data["bands"][0] == {"threshold": 1.0, "sell_minutes": 28,
                                "buy_minutes": 40}
    assert data["suggested"] == {"midline_bps": 1.9, "upper_bps": 3.0,
                                 "lower_bps": 5.0}


def test_json_missing_file_keeps_hint_and_exit_code(tmp_path, monkeypatch,
                                                    capsys):
    path = tmp_path / "missing.csv"

    code, out, err = run_main(monkeypatch, capsys, "--csv", str(path), "--json")

    assert code == 1
    assert out == ""
    assert "not found" in err and "未找到数据文件" in err


def test_json_empty_file_keeps_hint_and_exit_code(tmp_path, monkeypatch,
                                                  capsys):
    path = tmp_path / "empty.csv"
    write_csv(path, [])

    code, out, err = run_main(monkeypatch, capsys, "--csv", str(path), "--json")

    assert code == 1
    assert out == ""
    assert "数据太少" in err
