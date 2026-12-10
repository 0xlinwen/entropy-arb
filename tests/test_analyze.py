"""Threshold analysis: pure calculations, row filtering, CLI output.

Run:  python3 -m pytest tests/  (or  python3 tests/test_analyze.py)
"""
import csv
import json
import math
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tools.analyze import (  # noqa: E402
    CANDIDATES, analyze_rows, format_text, load_rows, pctl, to_json)

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ANALYZE = os.path.join(ROOT, "tools", "analyze.py")

HEADER = ["minute_ts", "samples", "premium_close_bps", "premium_mean_bps",
          "sell_edge_max_bps", "buy_edge_max_bps"]

# byte-for-byte output of the pre-refactor script on write_fixture() (30 rows,
# default flags); keeps the default report from silently drifting
GOLDEN_DEFAULT = """
=== minutes.csv: 30 minutes over 0.5h ===

premium of Entropy over hedge, minute close (bps) / Entropy 相对对冲腿的溢价:
  mean -3.00   std 5.72   median -3.00
  p5 -10.00   p25 -10.00   p75 +4.00   p95 +4.00

with midline_bps = -3.0 (median) and 0.0 bps round-trip taker fees, minutes each band would have fired / 各档净阈值触发的分钟数:
   band bps |      SELL entropy |       BUY entropy
            |  minutes  per day |  minutes  per day
        1.0 |       30   1440.0 |       20    960.0
        1.5 |       30   1440.0 |       18    864.0
        2.0 |       30   1440.0 |       18    864.0
        3.0 |       30   1440.0 |       15    720.0
        4.0 |       28   1344.0 |       13    624.0
        5.0 |       26   1248.0 |       11    528.0
        6.0 |       24   1152.0 |        9    432.0
        8.0 |       20    960.0 |        4    192.0
       10.0 |       17    816.0 |        0      0.0
       15.0 |        9    432.0 |        0      0.0
       20.0 |        0      0.0 |        0      0.0

suggested starting point (fires ~10% of minutes, already net of the
0.0 bps fees passed via --fees-bps; a full round trip nets
>= upper+lower bps after fees) /
建议起点（约 10% 的分钟触发；已扣除 --fees-bps 传入的 0.0 bps 手续费，
一次完整往返扣费后净赚 >= upper+lower bps）:

thresholds:
  midline_bps: -3.0
  upper_bps: 18.5
  lower_bps: 8.0

Re-run with --hours to focus on recent regimes; premiums drift, so refresh
these numbers regularly. / 溢价中枢会漂移，请定期重新分析并更新配置。

"""


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol


def write_fixture(dirpath, name="minutes.csv", n=30):
    path = os.path.join(dirpath, name)
    base = 1_700_000_000.0
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for i in range(n):
            w.writerow([base + i * 60, 10 + i % 5,
                        float((i * 7) % 21 - 10),
                        float((i * 5) % 19 - 9),
                        (i * 3) % 17 + 0.5,
                        (i * 5) % 13 + 0.25])
    return path


def run_cli(cwd, *args):
    return subprocess.run([sys.executable, ANALYZE, *args], cwd=cwd,
                          capture_output=True, text=True)


def write_csv(dirpath, rows, name="minutes.csv", header=HEADER):
    path = os.path.join(dirpath, name)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


# --- pctl -----------------------------------------------------------------

def test_pctl_edges():
    assert math.isnan(pctl([], 50))
    assert pctl([5.0], 50) == 5.0
    assert pctl([0.0, 10.0], 0) == 0.0
    assert pctl([0.0, 10.0], 100) == 10.0
    assert pctl([0.0, 10.0], 25) == 2.5
    assert pctl([0.0, 10.0, 20.0], 50) == 10.0


# --- load_rows ------------------------------------------------------------

def test_load_rows_filters():
    tmp = tempfile.mkdtemp()
    now = time.time()
    path = write_csv(tmp, [
        [now - 60, 10, 1.0, 1.0, 2.0, 3.0],      # kept
        [now - 30, 3, 2.0, 2.0, 2.0, 3.0],       # too few samples
        [now - 7200, 10, 4.0, 4.0, 5.0, 6.0],    # outside --hours 1
        [now - 20, 10, "oops", 1.0, 2.0, 3.0],   # non-numeric
        [now - 10, 10, 7.0],                     # missing columns
    ])
    one_hour = load_rows(path, 1.0, 10)
    assert len(one_hour) == 1
    assert one_hour[0]["prem"] == 1.0
    assert one_hour[0]["sell_max"] == 2.0 and one_hour[0]["buy_max"] == 3.0
    assert len(load_rows(path, 0.0, 10)) == 2       # 0 hours = all data
    assert load_rows(path, 0.0, 1000) == []


def test_load_rows_missing_file():
    tmp = tempfile.mkdtemp()
    try:
        load_rows(os.path.join(tmp, "nope.csv"), 0.0, 10)
    except FileNotFoundError:
        return
    raise AssertionError("expected FileNotFoundError")


# --- analyze_rows ---------------------------------------------------------

ROWS = [
    {"ts": 0.0, "prem": 0.0, "prem_mean": 0.0,
     "sell_max": 10.0, "buy_max": 20.0},
    {"ts": 60.0, "prem": 10.0, "prem_mean": 0.0,
     "sell_max": 20.0, "buy_max": 30.0},
    {"ts": 120.0, "prem": 20.0, "prem_mean": 0.0,
     "sell_max": 30.0, "buy_max": 20.0},
    {"ts": 180.0, "prem": 30.0, "prem_mean": 0.0,
     "sell_max": 40.0, "buy_max": 10.0},
]


def test_analyze_rows_hand_computed():
    a = analyze_rows(ROWS)
    assert a.minutes == 4
    assert close(a.span_h, 1 / 15)
    assert close(a.per_day, 360.0)
    assert close(a.mean, 15.0)
    assert close(a.std, math.sqrt(125))
    assert close(a.median, 15.0)
    assert close(a.p5, 1.5)
    assert close(a.p25, 7.5)
    assert close(a.p75, 22.5)
    assert close(a.p95, 28.5)
    assert close(a.midline, 15.0)
    assert a.fees_bps == 0.0
    assert [b.band_bps for b in a.bands] == CANDIDATES
    bands = {b.band_bps: b for b in a.bands}
    assert bands[1.0].sell_minutes == 3 and bands[1.0].buy_minutes == 4
    assert close(bands[1.0].sell_per_day, 1080.0)
    assert bands[6.0].sell_minutes == 2
    assert bands[20.0].sell_minutes == 1
    assert all(b.buy_minutes == 4 for b in a.bands)
    assert close(a.upper_bps, 22.0)
    assert close(a.lower_bps, 42.0)


def test_analyze_rows_fees_subtracted():
    a = analyze_rows(ROWS, 1.0)
    assert close(a.midline, 15.0)       # fees do not move the midline
    bands = {b.band_bps: b for b in a.bands}
    assert bands[6.0].sell_minutes == 2 and bands[6.0].buy_minutes == 4
    assert bands[20.0].sell_minutes == 1
    assert close(a.upper_bps, 21.0)
    assert close(a.lower_bps, 41.0)


def test_analyze_rows_rejects_empty():
    try:
        analyze_rows([])
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_to_json_shape():
    a = analyze_rows(ROWS, 0.5)
    data = to_json("x.csv", a)
    assert data["csv"] == "x.csv" and data["fees_bps"] == 0.5
    assert data["minutes"] == 4 and len(data["bands"]) == len(CANDIDATES)
    assert data["thresholds"] == {"midline_bps": a.midline,
                                  "upper_bps": a.upper_bps,
                                  "lower_bps": a.lower_bps}
    assert data["premium_bps"]["mean"] == a.mean


# --- CLI ------------------------------------------------------------------

def test_default_text_matches_pre_refactor():
    tmp = tempfile.mkdtemp()
    write_fixture(tmp)
    proc = run_cli(tmp, "--csv", "minutes.csv")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == GOLDEN_DEFAULT
    assert format_text("minutes.csv",
                       analyze_rows(load_rows(
                           os.path.join(tmp, "minutes.csv"), 0.0, 10))) \
        == GOLDEN_DEFAULT


def test_json_cli():
    tmp = tempfile.mkdtemp()
    path = write_fixture(tmp)
    proc = run_cli(tmp, "--csv", "minutes.csv", "--json", "--fees-bps", "1.0")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    expected = to_json("minutes.csv", analyze_rows(load_rows(path, 0.0, 10),
                                                  1.0))
    assert data == expected
    assert data["fees_bps"] == 1.0
    assert data["csv"] == "minutes.csv"
    assert "===" not in proc.stdout          # no human report mixed in


def test_missing_file_exit_1():
    tmp = tempfile.mkdtemp()
    proc = run_cli(tmp, "--csv", "nope.csv")
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "nope.csv not found" in proc.stderr


def test_no_rows_exit_1():
    tmp = tempfile.mkdtemp()
    write_csv(tmp, [])
    proc = run_cli(tmp, "--csv", "minutes.csv")
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "only 0 usable minute(s)" in proc.stderr


def test_few_rows_warns_but_succeeds():
    tmp = tempfile.mkdtemp()
    write_fixture(tmp, n=3)
    proc = run_cli(tmp, "--csv", "minutes.csv", "--json")
    assert proc.returncode == 0
    assert "only 3 usable minute(s)" in proc.stderr
    assert json.loads(proc.stdout)["minutes"] == 3


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"{name:40s} OK")
