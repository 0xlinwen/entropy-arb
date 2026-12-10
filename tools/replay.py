#!/usr/bin/env python3
"""Replay recorded minute data against the live entry rules (offline).

Reads the CSV the recorder writes and applies the engine's own gate to every
minute: the executable edge (sell_edge_max_bps / buy_edge_max_bps) net of both
venues' taker fees must clear the effective threshold (midline/band plus the
inventory surcharge computed from the replay position). At most one trade per
minute; each is sized by sizing.max_order_notional_usd and bounded by both
venues' max_position_usd. No network, no exchange, no orders.

用录制的分钟数据离线回放引擎入场规则：每分钟最多一笔，名义受
max_order_notional_usd 与两边 max_position_usd 限制，输出笔数、净收益 bps、
期末仓位与最大仓位占上限比例。

Usage:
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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from entropy_arb.book import (  # noqa: E402
    effective_threshold_bps, inventory_surcharge_bps)
from entropy_arb.config import (  # noqa: E402
    HEDGE_VENUES, Config, ConfigError, load_config)

SELL = "sell_entropy"
BUY = "buy_entropy"


@dataclass(frozen=True)
class ReplayRow:
    ts: float
    entropy_bid: float
    entropy_ask: float
    hedge_bid: float
    hedge_ask: float
    sell_edge_bps: float
    buy_edge_bps: float


@dataclass(frozen=True)
class ReplayResult:
    minutes: int
    sell_trades: int
    buy_trades: int
    net_bps_total: float
    net_bps_mean: float
    entropy_position: float
    hedge_position: float
    entropy_position_usd: float
    hedge_position_usd: float
    max_position_frac: float


def load_rows(path: str) -> list[ReplayRow]:
    """Parse recorder rows, skipping bad or non-positive prices."""
    rows: list[ReplayRow] = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                row = ReplayRow(
                    ts=float(r["minute_ts"]),
                    entropy_bid=float(r["entropy_bid"]),
                    entropy_ask=float(r["entropy_ask"]),
                    hedge_bid=float(r["hedge_bid"]),
                    hedge_ask=float(r["hedge_ask"]),
                    sell_edge_bps=float(r["sell_edge_max_bps"]),
                    buy_edge_bps=float(r["buy_edge_max_bps"]),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if min(row.entropy_bid, row.entropy_ask,
                   row.hedge_bid, row.hedge_ask) <= 0:
                continue
            rows.append(row)
    return rows


def _inv_add_bps(usd: dict[str, float], cap: dict[str, float],
                 buy_key: str, sell_key: str, cfg: Config) -> float:
    """Max inventory surcharge of the two legs, same formula as the engine."""
    return max(
        inventory_surcharge_bps(
            usd[buy_key], cap[buy_key], scale_bps=cfg.inventory_scale_bps,
            floor_frac=cfg.inventory_floor_frac, adding=usd[buy_key] >= 0),
        inventory_surcharge_bps(
            usd[sell_key], cap[sell_key], scale_bps=cfg.inventory_scale_bps,
            floor_frac=cfg.inventory_floor_frac, adding=usd[sell_key] <= 0),
    )


def replay_rows(rows: list[ReplayRow], cfg: Config) -> ReplayResult:
    """Walk the minutes in order, applying the engine's gate and caps."""
    fees_bps = cfg.entropy.fee_bps + cfg.hedge.fee_bps
    cap = {"entropy": cfg.entropy.cap_usd, "hedge": cfg.hedge.cap_usd}
    pos = {"entropy": 0.0, "hedge": 0.0}
    counts = {SELL: 0, BUY: 0}
    net_total = 0.0
    max_frac = 0.0
    last_mid = {"entropy": 0.0, "hedge": 0.0}

    for r in rows:
        mid = {"entropy": (r.entropy_bid + r.entropy_ask) / 2.0,
               "hedge": (r.hedge_bid + r.hedge_ask) / 2.0}
        if min(mid.values()) <= 0:
            continue
        last_mid = mid
        usd = {k: pos[k] * mid[k] for k in pos}
        max_frac = max(max_frac, *[abs(usd[k]) / cap[k] for k in usd])

        candidates = []
        for direction, edge, buy_key, sell_key in (
                (SELL, r.sell_edge_bps, "hedge", "entropy"),
                (BUY, r.buy_edge_bps, "entropy", "hedge")):
            hurdle = effective_threshold_bps(
                midline_bps=cfg.midline_bps, upper_bps=cfg.upper_bps,
                lower_bps=cfg.lower_bps, sell_side=direction == SELL,
                inv_add_bps=_inv_add_bps(usd, cap, buy_key, sell_key, cfg))
            net = edge - fees_bps
            if net >= hurdle:
                candidates.append((net, direction, buy_key, sell_key))
        if not candidates:
            continue
        # both directions can clear; take the better net edge (SELL wins ties)
        net, direction, buy_key, sell_key = max(candidates, key=lambda c: c[0])
        # cap headroom in base qty, valued at each venue's own mid, so neither
        # side can end the trade above max_position_usd
        headroom = min(cap[buy_key] / mid[buy_key] - pos[buy_key],
                       cap[sell_key] / mid[sell_key] + pos[sell_key])
        qty = min(cfg.max_order_notional / mid[buy_key], headroom)
        if qty <= 0:
            continue
        pos[buy_key] += qty
        pos[sell_key] -= qty
        counts[direction] += 1
        net_total += net
        usd = {k: pos[k] * mid[k] for k in pos}
        max_frac = max(max_frac, *[abs(usd[k]) / cap[k] for k in usd])

    total = counts[SELL] + counts[BUY]
    return ReplayResult(
        minutes=len(rows),
        sell_trades=counts[SELL],
        buy_trades=counts[BUY],
        net_bps_total=net_total,
        net_bps_mean=net_total / total if total else 0.0,
        entropy_position=pos["entropy"],
        hedge_position=pos["hedge"],
        entropy_position_usd=pos["entropy"] * last_mid["entropy"],
        hedge_position_usd=pos["hedge"] * last_mid["hedge"],
        max_position_frac=max_frac,
    )


def format_text(path: str, cfg: Config, r: ReplayResult) -> str:
    fees = cfg.entropy.fee_bps + cfg.hedge.fee_bps
    total = r.sell_trades + r.buy_trades
    lines = [
        f"=== {path}: {r.minutes} minutes ===\n\n",
        f"fees {fees:.2f} bps round trip | midline {cfg.midline_bps:+.2f} "
        f"| upper {cfg.upper_bps:.2f} | lower {cfg.lower_bps:.2f}\n",
        f"trades: sell_entropy {r.sell_trades} | buy_entropy "
        f"{r.buy_trades} | total {total}\n",
        f"net bps: total {r.net_bps_total:+.2f} | mean "
        f"{r.net_bps_mean:+.2f}\n",
        f"ending position: entropy {r.entropy_position:+.6g} "
        f"({r.entropy_position_usd:+.2f} usd) | hedge {r.hedge_position:+.6g} "
        f"({r.hedge_position_usd:+.2f} usd)\n",
        f"max position: {r.max_position_frac * 100:.1f}% of cap\n",
    ]
    return "".join(lines)


def to_json(path: str, cfg: Config, r: ReplayResult) -> dict[str, object]:
    return {
        "csv": path,
        "minutes": r.minutes,
        "fees_bps": cfg.entropy.fee_bps + cfg.hedge.fee_bps,
        "thresholds": {
            "midline_bps": cfg.midline_bps,
            "upper_bps": cfg.upper_bps,
            "lower_bps": cfg.lower_bps,
        },
        "trades": {
            SELL: r.sell_trades,
            BUY: r.buy_trades,
            "total": r.sell_trades + r.buy_trades,
        },
        "net_bps": {
            "total": r.net_bps_total,
            "mean": r.net_bps_mean,
        },
        "ending_position": {
            "entropy": {"base": r.entropy_position,
                        "usd": r.entropy_position_usd},
            "hedge": {"base": r.hedge_position,
                      "usd": r.hedge_position_usd},
        },
        "max_position_frac": r.max_position_frac,
    }


def main() -> None:
    p = argparse.ArgumentParser(
        description="replay recorded minute data against the entry rules "
                    "(offline, no orders)")
    p.add_argument("--csv", default="logs/minutes.csv",
                   help="recorded minute CSV (default: logs/minutes.csv)")
    p.add_argument("--config", default="config.yaml",
                   help="strategy config (default: config.yaml)")
    p.add_argument("--env-file", default=".env",
                   help="credentials file (default: .env; unused offline)")
    p.add_argument("--symbol", required=True,
                   help="symbol traded on both venues, e.g. SNDK")
    p.add_argument("--hedge", required=True, choices=HEDGE_VENUES,
                   metavar="VENUE",
                   help=f"hedge venue, one of: {', '.join(HEDGE_VENUES)}")
    p.add_argument("--json", action="store_true",
                   help="print the result as JSON instead of the report")
    args = p.parse_args()

    try:
        cfg = load_config(args.config, args.env_file,
                          symbol=args.symbol, hedge_venue=args.hedge)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        sys.exit(2)
    try:
        rows = load_rows(args.csv)
    except FileNotFoundError:
        print(f"{args.csv} not found — run the bot (even --record-only) to "
              f"collect data first / 未找到数据文件，请先运行机器人采集数据",
              file=sys.stderr)
        sys.exit(1)
    if not rows:
        print(f"no usable minute rows in {args.csv}", file=sys.stderr)
        sys.exit(1)

    result = replay_rows(rows, cfg)
    if args.json:
        print(json.dumps(to_json(args.csv, cfg, result), ensure_ascii=False,
                         indent=2))
    else:
        sys.stdout.write(format_text(args.csv, cfg, result))


if __name__ == "__main__":
    main()
