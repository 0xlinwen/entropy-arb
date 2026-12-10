"""Offline replay: recorded minute data + config.yaml -> what the engine
would have done.

Same hurdle math as the live engine (book.hurdle_bps and
book.inventory_ramp_bps): per minute, each direction's executable premium must
clear both venues' taker fees plus the configured band plus the inventory
surcharge. At most one clip per minute; when both directions qualify, the one
with the larger net premium wins.

    python3 tools/replay.py --symbol SNDK --hedge lighter-rh
    python3 tools/replay.py --csv logs/minutes.csv --config config.yaml \
        --symbol SNDK --hedge lighter-rh --json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from dataclasses import dataclass
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from entropy_arb.book import hurdle_bps, inventory_ramp_bps  # noqa: E402
from entropy_arb.config import (HEDGE_VENUES, Config,  # noqa: E402
                                ConfigError, load_config)


@dataclass(frozen=True)
class Row:
    """One recorded minute: the two directions' best executable premiums."""
    ts: float
    sell_edge_bps: float
    buy_edge_bps: float


def load_rows(path: str) -> List[Row]:
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append(Row(float(r["minute_ts"]),
                                float(r["sell_edge_max_bps"]),
                                float(r["buy_edge_max_bps"])))
            except (KeyError, TypeError, ValueError):
                continue
    return rows


def _mean(total: float, count: int) -> float:
    return total / count if count else 0.0


def replay_rows(rows: List[Row], cfg: Config) -> Dict[str, object]:
    """Walk the minutes, filling clip by clip, and summarize the result.

    Positions are signed USD notional (long positive). A clip is trimmed to
    the remaining headroom instead of being skipped, mirroring the engine's
    cap-aware re-plan; it is skipped only when headroom is gone."""
    fees_bps = cfg.entropy.fee_bps + cfg.hedge.fee_bps
    hurdles = {
        "sell_entropy": hurdle_bps(True, cfg.midline_bps, cfg.upper_bps,
                                   cfg.lower_bps),
        "buy_entropy": hurdle_bps(False, cfg.midline_bps, cfg.upper_bps,
                                  cfg.lower_bps),
    }
    specs = (
        # direction, buy venue, sell venue, recorded premium
        ("sell_entropy", "hedge", "entropy", "sell_edge_bps"),
        ("buy_entropy", "entropy", "hedge", "buy_edge_bps"),
    )
    caps = {"entropy": cfg.entropy.cap_usd, "hedge": cfg.hedge.cap_usd}
    pos = {"entropy": 0.0, "hedge": 0.0}
    trades: Dict[str, List[float]] = {"sell_entropy": [], "buy_entropy": []}
    max_frac = 0.0

    for r in rows:
        candidates = []
        for direction, buy_key, sell_key, attr in specs:
            edge = getattr(r, attr)
            inv = max(
                inventory_ramp_bps(abs(pos[buy_key]), caps[buy_key],
                                   cfg.inventory_scale_bps,
                                   cfg.inventory_floor_frac,
                                   pos[buy_key] >= 0),
                inventory_ramp_bps(abs(pos[sell_key]), caps[sell_key],
                                   cfg.inventory_scale_bps,
                                   cfg.inventory_floor_frac,
                                   pos[sell_key] <= 0),
            )
            net = edge - fees_bps - hurdles[direction] - inv
            if net >= 0:
                candidates.append((net, direction, buy_key, sell_key))
        if candidates:
            net, direction, buy_key, sell_key = max(candidates,
                                                    key=lambda c: c[0])
            headroom = min(caps[buy_key] - pos[buy_key],
                           caps[sell_key] + pos[sell_key])
            if headroom > 0:
                notional = min(cfg.max_order_notional, headroom)
                pos[buy_key] += notional
                pos[sell_key] -= notional
                trades[direction].append(net)
        max_frac = max(max_frac, *(abs(pos[k]) / caps[k] for k in caps))

    out: Dict[str, object] = {
        "minutes": len(rows),
        "fees_bps": fees_bps,
        "thresholds": {
            "midline_bps": cfg.midline_bps,
            "upper_bps": cfg.upper_bps,
            "lower_bps": cfg.lower_bps,
        },
        "directions": {},
        "positions_usd": dict(pos),
        "max_position_frac": max_frac,
    }
    directions: Dict[str, Dict[str, float]] = {}
    for direction in trades:
        total = sum(trades[direction])
        directions[direction] = {
            "trades": len(trades[direction]),
            "net_bps_total": total,
            "net_bps_mean": _mean(total, len(trades[direction])),
        }
    out["directions"] = directions
    return out


def format_text(csv_path: str, result: Dict[str, object]) -> str:
    directions = result["directions"]
    thresholds = result["thresholds"]
    positions = result["positions_usd"]
    max_frac = result["max_position_frac"]
    assert isinstance(directions, dict) and isinstance(thresholds, dict)
    assert isinstance(positions, dict) and isinstance(max_frac, float)
    sell = directions["sell_entropy"]
    buy = directions["buy_entropy"]
    lines = [
        f"\n=== {csv_path}: {result['minutes']} minutes ===\n",
        f"fees {result['fees_bps']:.1f} bps round trip | thresholds "
        f"midline {thresholds['midline_bps']:+.1f} upper "
        f"{thresholds['upper_bps']:.1f} lower {thresholds['lower_bps']:.1f}\n",
        f"  sell_entropy: {sell['trades']} trades, net "
        f"{sell['net_bps_total']:.2f} bps total, mean "
        f"{sell['net_bps_mean']:.2f} bps\n",
        f"  buy_entropy:  {buy['trades']} trades, net "
        f"{buy['net_bps_total']:.2f} bps total, mean "
        f"{buy['net_bps_mean']:.2f} bps\n",
        f"  positions: entropy {positions['entropy']:+.2f} USD, hedge "
        f"{positions['hedge']:+.2f} USD\n",
        f"  max position: {max_frac * 100:.1f}% of cap\n",
    ]
    return "".join(lines)


def to_json(csv_path: str, result: Dict[str, object]) -> Dict[str, object]:
    return {"csv": csv_path, **result}


def main() -> None:
    p = argparse.ArgumentParser(
        description="replay recorded minute data against config.yaml with the "
                    "live engine's signal math")
    p.add_argument("--csv", default="logs/minutes.csv")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--env-file", default=".env")
    p.add_argument("--symbol", required=True)
    p.add_argument("--hedge", required=True, choices=HEDGE_VENUES,
                   metavar="VENUE")
    p.add_argument("--json", action="store_true",
                   help="print the result as JSON instead of the report")
    args = p.parse_args()

    try:
        cfg = load_config(args.config, args.env_file, symbol=args.symbol,
                          hedge_venue=args.hedge)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        sys.exit(2)
    try:
        rows = load_rows(args.csv)
    except FileNotFoundError:
        print(f"{args.csv} not found — collect data first / 未找到数据文件，"
              f"请先采集数据", file=sys.stderr)
        sys.exit(1)

    result = replay_rows(rows, cfg)
    if args.json:
        print(json.dumps(to_json(args.csv, result), ensure_ascii=False,
                         indent=2))
    else:
        sys.stdout.write(format_text(args.csv, result))


if __name__ == "__main__":
    main()
