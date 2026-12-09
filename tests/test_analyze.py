"""tools/analyze.py: dirty-row filtering, ordering/dedupe, threshold output.

Run:  python3 -m pytest tests/test_analyze.py
"""
import csv
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import analyze  # noqa: E402

FIELDS = ["minute_ts", "samples", "premium_close_bps", "premium_mean_bps",
          "sell_edge_max_bps", "buy_edge_max_bps"]


def write_csv(tmp_path, rows):
    path = tmp_path / "minutes.csv"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return str(path)


def row(ts, prem=0.0, sell=10.0, buy=10.0, samples=20, mean=None):
    return {
        "minute_ts": ts,
        "samples": samples,
        "premium_close_bps": prem,
        "premium_mean_bps": prem if mean is None else mean,
        "sell_edge_max_bps": sell,
        "buy_edge_max_bps": buy,
    }


def test_load_rows_filters_non_finite(tmp_path):
    path = write_csv(tmp_path, [
        row(1000, prem=1.0),
        row(1060, prem=float("nan")),
        row(1120, sell=float("inf")),
        row(1180, buy=float("-inf")),
        row(float("nan"), prem=2.0),
        row(1240, prem=3.0),
    ])
    rows = analyze.load_rows(path, 0.0, 1)
    assert [r["ts"] for r in rows] == [1000.0, 1240.0]
    assert [r["prem"] for r in rows] == [1.0, 3.0]
    for r in rows:
        for key in ("ts", "prem", "prem_mean", "sell_max", "buy_max"):
            assert analyze.math.isfinite(r[key])


def test_load_rows_sorts_and_dedupes_last_wins(tmp_path):
    path = write_csv(tmp_path, [
        row(300, prem=3.0),
        row(100, prem=1.0),
        row(200, prem=2.0),
        row(300, prem=33.0),      # duplicate minute: last recorded wins
        row(100, prem=11.0),
    ])
    rows = analyze.load_rows(path, 0.0, 1)
    assert [r["ts"] for r in rows] == [100.0, 200.0, 300.0]
    assert [r["prem"] for r in rows] == [11.0, 2.0, 33.0]


def test_load_rows_filters_samples_hours_and_bad_columns(tmp_path):
    path = write_csv(tmp_path, [
        row(1000, samples=5),
        row(1060),
        {"minute_ts": 1120},      # missing columns -> skipped, not a crash
    ])
    assert [r["ts"] for r in analyze.load_rows(path, 0.0, 10)] == [1060.0]
    assert analyze.load_rows(path, 0.001, 1) == []   # cutoff drops old rows


def test_load_rows_empty_file(tmp_path):
    path = write_csv(tmp_path, [])
    assert analyze.load_rows(path, 0.0, 10) == []


def test_main_suggests_thresholds(tmp_path, monkeypatch, capsys):
    base = 1_700_000_000.0
    rows = [row(base + 60 * i, prem=5.0, sell=30.0, buy=30.0)
            for i in range(60)]
    path = write_csv(tmp_path, rows)
    monkeypatch.setattr(sys, "argv", ["analyze.py", "--csv", path])
    analyze.main()
    out = capsys.readouterr().out
    assert "60 valid minutes over 1.0h" in out
    assert "midline_bps: 5.0" in out
    assert "thresholds:" in out
    # midline 5, sell room 25 bps -> every candidate band fires all 60
    # minutes; 60 hits over 1h of valid minutes = 1440/day
    assert re.search(r"^\s+1\.0 \|\s+60\s+1440\.0 \|", out, re.M)
    upper = float(re.search(r"upper_bps: ([\d.]+)", out).group(1))
    lower = float(re.search(r"lower_bps: ([\d.]+)", out).group(1))
    assert upper >= 1.0 and lower >= 1.0


def test_main_per_day_uses_valid_minutes_not_wall_span(tmp_path, monkeypatch,
                                                      capsys):
    # 60 recorded minutes, but a ~240h recording gap between the first two:
    # per-day rate must come from the 60 valid minutes (60 hits * 1440/60 =
    # 1440/day), not from the wall-clock span (which would give ~6/day)
    base = 1_700_000_000.0
    rows = [row(base, prem=0.0, sell=100.0, buy=100.0)]
    rows += [row(base + 240 * 3600 + 60 * i, prem=0.0, sell=100.0,
                 buy=100.0) for i in range(59)]
    path = write_csv(tmp_path, rows)
    monkeypatch.setattr(sys, "argv", ["analyze.py", "--csv", path])
    analyze.main()
    out = capsys.readouterr().out
    assert "60 valid minutes over 241.0h" in out
    assert re.search(r"^\s+1\.0 \|\s+60\s+1440\.0 \|", out, re.M)


def test_main_empty_input_exits(tmp_path, monkeypatch, capsys):
    path = write_csv(tmp_path, [])
    monkeypatch.setattr(sys, "argv", ["analyze.py", "--csv", path])
    with pytest.raises(SystemExit) as exc:
        analyze.main()
    assert exc.value.code == 1
    assert "only 0 usable minute(s)" in capsys.readouterr().err
