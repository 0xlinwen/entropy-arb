"""Offline replay: thresholds, inventory ramp, position cap, CLI output.

Run:  python3 -m pytest tests/test_replay.py
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from entropy_arb.config import load_config  # noqa: E402
from tools.replay import (Row, format_text, load_rows,  # noqa: E402
                          replay_rows, to_json)

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REPLAY = os.path.join(ROOT, "tools", "replay.py")
CONFIG = os.path.join(ROOT, "config.example.yaml")
NO_ENV = os.path.join(tempfile.gettempdir(), "entropy-arb-no-such.env")

HEADER = ["minute_ts", "samples", "premium_close_bps", "premium_mean_bps",
          "sell_edge_max_bps", "buy_edge_max_bps"]


def make_cfg():
    # config.example.yaml: midline 0, upper 4, lower 4, fees 0, cap $1000,
    # max_order_notional $500, inventory scale 10 bps, floor_frac 0
    return load_config(CONFIG, NO_ENV, symbol="SNDK",
                       hedge_venue="lighter-rh")


def rows(*edges):
    """(sell_edge, buy_edge) pairs with one row per pair."""
    return [Row(float(i * 60), float(s), float(b))
            for i, (s, b) in enumerate(edges)]


def test_threshold_inclusive_and_fees_net():
    cfg = make_cfg()
    below = replay_rows(rows((3.9, 3.9)), cfg)
    assert below["directions"]["sell_entropy"]["trades"] == 0
    assert below["directions"]["buy_entropy"]["trades"] == 0
    # 4.0 bps exactly clears the hurdle -> one clip netting 0 bps
    exact = replay_rows(rows((4.0, 0.0)), cfg)
    assert exact["directions"]["sell_entropy"] == {
        "trades": 1, "net_bps_total": 0.0, "net_bps_mean": 0.0}


def test_best_direction_wins_one_clip_per_minute():
    cfg = make_cfg()
    out = replay_rows(rows((10.0, 5.0)), cfg)   # sell nets 6, buy nets 1
    assert out["directions"]["sell_entropy"]["trades"] == 1
    assert out["directions"]["buy_entropy"]["trades"] == 0
    assert out["directions"]["sell_entropy"]["net_bps_total"] == 6.0


def test_inventory_ramp_blocks_the_second_clip():
    cfg = make_cfg()
    # first clip: $500 a side, then u=0.5 -> +5 bps on each adding leg
    out = replay_rows(rows((10.0, 0.0), (8.5, 0.0)), cfg)
    assert out["directions"]["sell_entropy"]["trades"] == 1
    assert out["positions_usd"] == {"entropy": -500.0, "hedge": 500.0}
    # 8.5 - 4 (hurdle) - 5 (ramp) < 0 -> skipped
    assert out["max_position_frac"] == 0.5


def test_position_capped_at_venue_limit():
    cfg = make_cfg()
    out = replay_rows(rows((100.0, 0.0), (100.0, 0.0), (100.0, 0.0)), cfg)
    assert out["directions"]["sell_entropy"]["trades"] == 2  # 2 x $500 = cap
    assert out["positions_usd"] == {"entropy": -1000.0, "hedge": 1000.0}
    assert out["max_position_frac"] == 1.0


def test_cli_json_and_text():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "minutes.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        w.writerow([1_700_000_000, 10, 0.0, 0.0, 10.0, 0.0])
    args = [sys.executable, REPLAY, "--csv", "minutes.csv", "--config",
            CONFIG, "--env-file", NO_ENV, "--symbol", "SNDK",
            "--hedge", "lighter-rh"]
    proc = subprocess.run([*args, "--json"], cwd=tmp, capture_output=True,
                          text=True)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["csv"] == "minutes.csv" and data["minutes"] == 1
    assert data["fees_bps"] == 0.0
    assert data["thresholds"] == {"midline_bps": 0.0, "upper_bps": 4.0,
                                  "lower_bps": 4.0}
    assert data["directions"]["sell_entropy"] == {
        "trades": 1, "net_bps_total": 6.0, "net_bps_mean": 6.0}
    assert data["positions_usd"] == {"entropy": -500.0, "hedge": 500.0}
    assert data["max_position_frac"] == 0.5
    assert data == to_json("minutes.csv", replay_rows(load_rows(path),
                                                     make_cfg()))
    proc = subprocess.run(args, cwd=tmp, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "sell_entropy: 1 trades" in proc.stdout
    assert "max position: 50.0% of cap" in proc.stdout
    assert format_text("minutes.csv", replay_rows(load_rows(path),
                                                  make_cfg())) == proc.stdout


def test_missing_file_exit_1():
    tmp = tempfile.mkdtemp()
    proc = subprocess.run(
        [sys.executable, REPLAY, "--csv", "nope.csv", "--config", CONFIG,
         "--env-file", NO_ENV, "--symbol", "SNDK", "--hedge", "lighter-rh"],
        cwd=tmp, capture_output=True, text=True)
    assert proc.returncode == 1
    assert "nope.csv not found" in proc.stderr


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"{name:40s} OK")
