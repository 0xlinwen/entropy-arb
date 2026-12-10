"""Offline replay: threshold gate, caps, inventory surcharge, CLI output.

Run:  python3 -m pytest tests/  (or  python3 tests/test_replay.py)
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from entropy_arb.config import load_config  # noqa: E402
from tools.replay import ReplayRow, replay_rows  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
REPLAY = os.path.join(ROOT, "tools", "replay.py")
NO_ENV = os.path.join(tempfile.gettempdir(), "entropy-arb-no-such.env")


def write_config(dirpath, *, midline=0.0, upper=10.0, lower=10.0, fee=1.0,
                 cap=1000.0, max_notional=100.0, scale=0.0, floor_frac=0.5):
    path = os.path.join(dirpath, "config.yaml")
    with open(path, "w") as fh:
        fh.write(f"""
thresholds:
  midline_bps: {midline}
  upper_bps: {upper}
  lower_bps: {lower}
entropy:
  taker_fee_bps: {fee}
  max_position_usd: {cap}
hedge:
  taker_fee_bps: {fee}
  max_position_usd: {cap}
sizing:
  max_order_notional_usd: {max_notional}
inventory:
  scale_bps: {scale}
  floor_frac: {floor_frac}
""")
    return path


def make_cfg(**over):
    d = tempfile.mkdtemp()
    return load_config(write_config(d, **over), NO_ENV,
                       symbol="SNDK", hedge_venue="lighter-rh")


def row(ts, e_bid, e_ask, h_bid, h_ask):
    return ReplayRow(ts=ts, entropy_bid=e_bid, entropy_ask=e_ask,
                     hedge_bid=h_bid, hedge_ask=h_ask,
                     sell_edge_bps=(e_bid / h_ask - 1.0) * 1e4,
                     buy_edge_bps=(h_bid / e_ask - 1.0) * 1e4)


def test_gate_uses_fees_and_threshold():
    cfg = make_cfg()  # 2 bps round-trip fees, hurdle 10 bps each way
    rows = [
        row(60, 100.20, 100.22, 99.98, 100.00),   # +20 gross -> +18 net
        row(120, 100.11, 100.13, 99.98, 100.00),  # +11 gross -> +9 net, blocked
        row(180, 99.70, 99.72, 100.30, 100.32),   # BUY entropy, net > +10
    ]
    res = replay_rows(rows, cfg)
    assert (res.sell_trades, res.buy_trades) == (1, 1)
    fees = cfg.entropy.fee_bps + cfg.hedge.fee_bps
    expected = (rows[0].sell_edge_bps - fees) + (rows[2].buy_edge_bps - fees)
    assert abs(res.net_bps_total - expected) < 1e-9
    assert abs(res.net_bps_mean - expected / 2) < 1e-9


def test_position_cap_stops_entries():
    cfg = make_cfg(cap=200.0, max_notional=100.0)
    rows = [row(60 * i, 100.20, 100.22, 99.98, 100.00) for i in range(1, 5)]
    res = replay_rows(rows, cfg)
    assert res.sell_trades == 2       # $100, then the remaining headroom
    assert res.max_position_frac <= 1.0 + 1e-9
    assert abs(res.entropy_position_usd) <= 200.0 + 1e-6
    assert abs(res.hedge_position_usd) <= 200.0 + 1e-6


def test_inventory_surcharge_blocks_adding_entries():
    rows = [row(60, 100.14, 100.16, 99.98, 100.00),   # +14 gross -> +12 net
            row(120, 100.14, 100.16, 99.98, 100.00)]
    # with the ladder off both minutes pass
    assert replay_rows(rows, make_cfg(cap=200.0, max_notional=100.0,
                                      scale=0.0)).sell_trades == 2
    # after $100 on a $200 cap the ladder adds ~25 bps -> hurdle 35 > 12
    assert replay_rows(rows, make_cfg(cap=200.0, max_notional=100.0,
                                      scale=50.0, floor_frac=0.0)).sell_trades == 1


def test_cli_json_output():
    with tempfile.TemporaryDirectory() as d:
        cfg_path = write_config(d)
        csv_path = os.path.join(d, "minutes.csv")
        with open(csv_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["minute_ts", "entropy_bid", "entropy_ask",
                        "hedge_bid", "hedge_ask", "sell_edge_max_bps",
                        "buy_edge_max_bps"])
            w.writerow([60, 100.20, 100.22, 99.98, 100.00, 20.0, -23.9])
            w.writerow([120, 100.11, 100.13, 99.98, 100.00, 11.0, -15.0])
            w.writerow(["bad", "", "", "", "", "", ""])
        proc = subprocess.run(
            [sys.executable, REPLAY, "--csv", csv_path, "--config", cfg_path,
             "--symbol", "SNDK", "--hedge", "lighter-rh", "--json"],
            cwd=ROOT, capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout)
    assert data["minutes"] == 2
    assert data["trades"] == {"sell_entropy": 1, "buy_entropy": 0,
                              "total": 1}
    assert abs(data["net_bps"]["total"] - 18.0) < 1e-6
    assert data["ending_position"]["entropy"]["base"] < 0
    assert data["ending_position"]["hedge"]["base"] > 0
    assert 0 < data["max_position_frac"] <= 1.0


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"{name:40s} OK")
