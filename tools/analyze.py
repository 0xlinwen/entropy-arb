#!/usr/bin/env python3
"""Analyze recorded minute data and suggest config.yaml thresholds.

Reads the CSV written by the built-in recorder (logs/minutes.csv by default)
and prints:

  * the premium distribution (midline candidates),
  * how often each candidate upper/lower band would have fired,
  * a ready-to-paste `thresholds:` snippet.

分析机器人自动采集的分钟级盘口数据，输出溢价分布、各档阈值的触发频率，
以及可直接粘贴进 config.yaml 的 thresholds 建议值。

Usage:
    python3 tools/analyze.py                    # logs/minutes.csv
    python3 tools/analyze.py --csv path.csv --hours 24 --min-samples 10
    python3 tools/analyze.py --json             # machine-readable result
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from dataclasses import dataclass

CANDIDATES = [1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0, 20.0]


def pctl(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolated percentile of a pre-sorted list, q in [0, 100]."""
    if not sorted_vals:
        return float("nan")
    k = (len(sorted_vals) - 1) * q / 100.0
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return sorted_vals[int(k)]
    return sorted_vals[lo] * (hi - k) + sorted_vals[hi] * (k - lo)


def load_rows(path: str, hours: float, min_samples: int) -> list[dict[str, float]]:
    cutoff = time.time() - hours * 3600 if hours > 0 else 0.0
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                if float(r["minute_ts"]) < cutoff:
                    continue
                if int(r["samples"]) < min_samples:
                    continue
                rows.append({
                    "ts": float(r["minute_ts"]),
                    "prem": float(r["premium_close_bps"]),
                    "prem_mean": float(r["premium_mean_bps"]),
                    "sell_max": float(r["sell_edge_max_bps"]),
                    "buy_max": float(r["buy_edge_max_bps"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
    return rows


@dataclass(frozen=True)
class Band:
    """One CANDIDATE threshold and how often it would have fired."""
    band_bps: float
    sell_minutes: int
    sell_per_day: float
    buy_minutes: int
    buy_per_day: float


@dataclass(frozen=True)
class Analysis:
    """Everything derived from the recorded rows (no I/O)."""
    minutes: int
    span_h: float
    mean: float
    std: float
    median: float
    p5: float
    p25: float
    p75: float
    p95: float
    midline: float
    fees_bps: float
    per_day: float
    bands: list[Band]
    upper_bps: float
    lower_bps: float


def analyze_rows(rows: list[dict[str, float]],
                 fees_bps: float = 0.0) -> Analysis:
    """Compute the premium stats, firing table and suggested thresholds."""
    if not rows:
        raise ValueError("analyze_rows needs at least one row")
    span_h = (rows[-1]["ts"] - rows[0]["ts"]) / 3600.0 + 1 / 60.0
    prem = sorted(r["prem"] for r in rows)
    mean = sum(prem) / len(prem)
    var = sum((x - mean) ** 2 for x in prem) / len(prem)
    median = pctl(prem, 50)

    midline = round(median, 1) or 0.0   # normalize -0.0
    # room beyond the midline that was actually executable each minute, net
    # of taker fees (config thresholds are net-of-fee: the engine adds fees
    # on top, and recorded edges are pre-fee)
    sell_room = [r["sell_max"] - midline - fees_bps for r in rows]
    buy_room = [r["buy_max"] + midline - fees_bps for r in rows]
    per_day = 24.0 / span_h if span_h > 0 else 0.0

    bands = []
    for t in CANDIDATES:
        s_hits = sum(1 for x in sell_room if x >= t)
        b_hits = sum(1 for x in buy_room if x >= t)
        bands.append(Band(t, s_hits, s_hits * per_day,
                          b_hits, b_hits * per_day))

    # default suggestion: the band that fired in ~10% of minutes (p90 of the
    # fee-adjusted executable room), floored at 1 bps — tune from the table
    sug_upper = max(round(pctl(sorted(sell_room), 90) * 2) / 2, 1.0)
    sug_lower = max(round(pctl(sorted(buy_room), 90) * 2) / 2, 1.0)
    return Analysis(
        minutes=len(rows), span_h=span_h, mean=mean, std=math.sqrt(var),
        median=median, p5=pctl(prem, 5), p25=pctl(prem, 25),
        p75=pctl(prem, 75), p95=pctl(prem, 95), midline=midline,
        fees_bps=fees_bps, per_day=per_day, bands=bands,
        upper_bps=sug_upper, lower_bps=sug_lower)


def format_text(csv_path: str, a: Analysis) -> str:
    """The default human-readable report (unchanged byte for byte)."""
    out = [
        f"\n=== {csv_path}: {a.minutes} minutes over {a.span_h:.1f}h ===\n\n",
        "premium of Entropy over hedge, minute close (bps) / "
        "Entropy 相对对冲腿的溢价:\n",
        f"  mean {a.mean:+.2f}   std {a.std:.2f}   median {a.median:+.2f}\n",
        f"  p5 {a.p5:+.2f}   p25 {a.p25:+.2f}   "
        f"p75 {a.p75:+.2f}   p95 {a.p95:+.2f}\n",
        f"\nwith midline_bps = {a.midline:+.1f} (median) and {a.fees_bps:.1f} "
        f"bps round-trip taker fees, minutes each band would have fired / "
        f"各档净阈值触发的分钟数:\n",
        f"  {'band bps':>9} | {'SELL entropy':>17} | {'BUY entropy':>17}\n",
        f"  {'':>9} | {'minutes':>8} {'per day':>8} | "
        f"{'minutes':>8} {'per day':>8}\n",
    ]
    for b in a.bands:
        out.append(f"  {b.band_bps:>9.1f} | {b.sell_minutes:>8} "
                   f"{b.sell_per_day:>8.1f} | {b.buy_minutes:>8} "
                   f"{b.buy_per_day:>8.1f}\n")
    out.append(f"""
suggested starting point (fires ~10% of minutes, already net of the
{a.fees_bps:.1f} bps fees passed via --fees-bps; a full round trip nets
>= upper+lower bps after fees) /
建议起点（约 10% 的分钟触发；已扣除 --fees-bps 传入的 {a.fees_bps:.1f} bps 手续费，
一次完整往返扣费后净赚 >= upper+lower bps）:

thresholds:
  midline_bps: {a.midline}
  upper_bps: {a.upper_bps}
  lower_bps: {a.lower_bps}

Re-run with --hours to focus on recent regimes; premiums drift, so refresh
these numbers regularly. / 溢价中枢会漂移，请定期重新分析并更新配置。
""")
    out.append("\n")
    return "".join(out)


def to_json(csv_path: str, a: Analysis) -> dict[str, object]:
    """Machine-readable result for --json."""
    return {
        "csv": csv_path,
        "minutes": a.minutes,
        "span_hours": a.span_h,
        "fees_bps": a.fees_bps,
        "premium_bps": {
            "mean": a.mean,
            "std": a.std,
            "median": a.median,
            "p5": a.p5,
            "p25": a.p25,
            "p75": a.p75,
            "p95": a.p95,
        },
        "midline_bps": a.midline,
        "per_day": a.per_day,
        "bands": [
            {
                "band_bps": b.band_bps,
                "sell_minutes": b.sell_minutes,
                "sell_per_day": b.sell_per_day,
                "buy_minutes": b.buy_minutes,
                "buy_per_day": b.buy_per_day,
            }
            for b in a.bands
        ],
        "thresholds": {
            "midline_bps": a.midline,
            "upper_bps": a.upper_bps,
            "lower_bps": a.lower_bps,
        },
    }


def main() -> None:
    p = argparse.ArgumentParser(description="suggest thresholds from recorded "
                                            "minute data")
    p.add_argument("--csv", default="logs/minutes.csv")
    p.add_argument("--hours", type=float, default=0.0,
                   help="only use the last N hours (0 = all data)")
    p.add_argument("--min-samples", type=int, default=10,
                   help="skip minutes with fewer fresh samples than this")
    p.add_argument("--fees-bps", type=float, default=0.0,
                   help="SUM of both venues' taker fees in bps (each crossing "
                        "pays both legs); recorded edges are pre-fee, so this "
                        "is subtracted before counting firings (default 0.0 — "
                        "pass ~1.0 with a tradexyz hedge)")
    p.add_argument("--json", action="store_true",
                   help="print the result as JSON instead of the report")
    args = p.parse_args()

    try:
        rows = load_rows(args.csv, args.hours, args.min_samples)
    except FileNotFoundError:
        print(f"{args.csv} not found — run the bot (even --record-only) to "
              f"collect data first / 未找到数据文件，请先运行机器人采集数据",
              file=sys.stderr)
        sys.exit(1)
    if len(rows) < 30:
        print(f"only {len(rows)} usable minute(s) in {args.csv} — collect at "
              f"least a few hours before trusting the numbers / 数据太少，"
              f"建议至少采集数小时", file=sys.stderr)
        if not rows:
            sys.exit(1)

    result = analyze_rows(rows, args.fees_bps)
    if args.json:
        print(json.dumps(to_json(args.csv, result), ensure_ascii=False,
                         indent=2))
    else:
        sys.stdout.write(format_text(args.csv, result))


if __name__ == "__main__":
    main()
