#!/usr/bin/env python3
"""Historical walk-forward backtester for Stock Dip Finder signals.

Evaluates forward 5D, 20D, and 60D returns, win rates, excess return vs. VOO,
and max intra-window drawdowns by Dip Type (PULLBACK vs. CONTRARIAN) and Signal
tier (STRONG, MODERATE, WEAK) with zero look-ahead bias and cooldown deduplication.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_data import fetch_stock_bars
from indicators import (
    compute_atr_values,
    compute_bollinger_pct_b_values,
    compute_macd_hist_values,
    compute_rsi_values,
    compute_sma_values,
)
from scoring import VALID_MODES, score_stock
from sp500_tickers import BENCHMARK_TICKER, STOCK_TICKERS, load_watchlist, parse_ticker_list

DEFAULT_HORIZONS = (5, 20, 60)


@dataclass
class TradeEvent:
    """Single historical dip signal event and its realized forward performance."""

    ticker: str
    entry_date: str
    entry_price: float
    dip_type: str
    signal: str
    dip_score: float
    rsi14: float
    ret_5d: float | None = None
    ret_20d: float | None = None
    ret_60d: float | None = None
    excess_5d: float | None = None
    excess_20d: float | None = None
    excess_60d: float | None = None
    max_dd_20d: float | None = None


def run_backtest_on_bars(
    bars_by_ticker: dict[str, list[dict[str, Any]]],
    mode: str = "all",
    cooldown_days: int = 10,
    benchmark_ticker: str = BENCHMARK_TICKER,
) -> tuple[list[TradeEvent], list[dict[str, Any]]]:
    """Run causal walk-forward backtest across all tickers in `bars_by_ticker`.

    At every bar `t >= 200`, uses strictly causal indicators computed from `0..t`
    to score the stock. Enforces a per-ticker `cooldown_days` gap between triggered
    signals so consecutive oversold days do not double-count the same dip.
    """
    if mode not in VALID_MODES:
        raise ValueError(f"Invalid mode {mode!r}; expected one of {VALID_MODES}.")

    bench_bars = bars_by_ticker.get(benchmark_ticker) or []
    bench_date_to_idx = {b["Date"]: idx for idx, b in enumerate(bench_bars)}
    bench_closes = [b["Close"] for b in bench_bars]

    events: list[TradeEvent] = []

    for ticker, bars in bars_by_ticker.items():
        if ticker == benchmark_ticker:
            continue
        n = len(bars)
        if n < 225:
            continue

        dates = [b["Date"] for b in bars]
        highs = [b["High"] for b in bars]
        lows = [b["Low"] for b in bars]
        closes = [b["Close"] for b in bars]

        # Strictly causal series: index `t` depends ONLY on bars `0..t`
        rsi14_s = compute_rsi_values(closes, period=14)
        rsi2_s = compute_rsi_values(closes, period=2)
        sma50_s = compute_sma_values(closes, 50)
        sma200_s = compute_sma_values(closes, 200)
        atr14_s = compute_atr_values(highs, lows, closes, period=14)
        bb_s = compute_bollinger_pct_b_values(closes, window=20, num_std=2.0)
        macd_s = compute_macd_hist_values(closes)

        last_trigger_idx = -cooldown_days - 1

        # Leave at least 5 forward bars to evaluate shortest horizon
        for t in range(200, n - 5):
            if (t - last_trigger_idx) < cooldown_days:
                continue

            price = closes[t]
            rsi14 = rsi14_s[t]
            rsi2 = rsi2_s[t]
            sma50 = sma50_s[t]
            sma200 = sma200_s[t]
            atr14 = atr14_s[t]
            bb = bb_s[t]

            if not all(math.isfinite(v) for v in (price, rsi14, rsi2, sma50, sma200, atr14, bb)):
                continue
            if price <= 0 or sma50 <= 0 or sma200 <= 0:
                continue

            sma200_prev = sma200_s[t - 20] if t >= 220 else sma200_s[t]
            sma200_rising = bool(math.isfinite(sma200_prev) and sma200 >= sma200_prev)

            rsi_3d_prev = rsi14_s[t - 3] if t >= 3 else rsi14
            rsi_3d_delta = (rsi14 - rsi_3d_prev) if math.isfinite(rsi_3d_prev) else 0.0

            macd_curr = macd_s[t]
            macd_prev = macd_s[t - 1] if t >= 1 else math.nan
            macd_delta = (
                (macd_curr - macd_prev)
                if (math.isfinite(macd_curr) and math.isfinite(macd_prev))
                else 0.0
            )

            res = score_stock(
                current_price=price,
                sma50=sma50,
                sma200=sma200,
                atr14=atr14,
                rsi14=rsi14,
                rsi2=rsi2,
                bollinger_pct_b=bb,
                sma200_rising=sma200_rising,
                rsi_3d_delta=rsi_3d_delta,
                macd_hist_delta=macd_delta,
                mode=mode,
            )

            if res.signal == "NONE":
                continue

            last_trigger_idx = t

            def _fwd_ret(h: int) -> float | None:
                if t + h >= n:
                    return None
                return (closes[t + h] / price - 1.0) * 100.0

            def _bench_fwd_ret(h: int) -> float | None:
                if not bench_bars or t + h >= n:
                    return None
                b_entry = bench_date_to_idx.get(dates[t])
                b_exit = bench_date_to_idx.get(dates[t + h])
                if b_entry is None or b_exit is None or bench_closes[b_entry] <= 0:
                    return None
                return (bench_closes[b_exit] / bench_closes[b_entry] - 1.0) * 100.0

            r5, r20, r60 = _fwd_ret(5), _fwd_ret(20), _fwd_ret(60)
            b5, b20, b60 = _bench_fwd_ret(5), _bench_fwd_ret(20), _bench_fwd_ret(60)

            max_dd_20d: float | None = None
            if t + 20 < n:
                min_low = min(lows[t + 1 : t + 21])
                max_dd_20d = min(0.0, (min_low / price - 1.0) * 100.0)

            events.append(
                TradeEvent(
                    ticker=ticker,
                    entry_date=dates[t],
                    entry_price=round(price, 2),
                    dip_type=res.dip_type,
                    signal=res.signal,
                    dip_score=res.dip_score,
                    rsi14=round(rsi14, 1),
                    ret_5d=round(r5, 2) if r5 is not None else None,
                    ret_20d=round(r20, 2) if r20 is not None else None,
                    ret_60d=round(r60, 2) if r60 is not None else None,
                    excess_5d=round(r5 - b5, 2) if (r5 is not None and b5 is not None) else None,
                    excess_20d=round(r20 - b20, 2) if (r20 is not None and b20 is not None) else None,
                    excess_60d=round(r60 - b60, 2) if (r60 is not None and b60 is not None) else None,
                    max_dd_20d=round(max_dd_20d, 2) if max_dd_20d is not None else None,
                )
            )

    summary = summarize_backtest(events)
    return events, summary


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _med(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def _rate_positive(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(1 for v in values if v > 0.0) / len(values) * 100.0, 1)


def summarize_backtest(events: list[TradeEvent]) -> list[dict[str, Any]]:
    """Aggregate TradeEvents into performance metrics per (Dip Type, Signal) bucket."""
    buckets: dict[tuple[str, str], list[TradeEvent]] = {}
    for ev in events:
        buckets.setdefault((ev.dip_type, ev.signal), []).append(ev)

    type_order = {"PULLBACK": 0, "CONTRARIAN": 1}
    sig_order = {"STRONG": 0, "MODERATE": 1, "WEAK": 2}

    rows: list[dict[str, Any]] = []
    for (dip_type, signal), group in sorted(
        buckets.items(),
        key=lambda item: (type_order.get(item[0][0], 9), sig_order.get(item[0][1], 9)),
    ):
        r5 = [e.ret_5d for e in group if e.ret_5d is not None]
        r20 = [e.ret_20d for e in group if e.ret_20d is not None]
        r60 = [e.ret_60d for e in group if e.ret_60d is not None]
        ex20 = [e.excess_20d for e in group if e.excess_20d is not None]
        ex60 = [e.excess_60d for e in group if e.excess_60d is not None]
        dd20 = [e.max_dd_20d for e in group if e.max_dd_20d is not None]

        rows.append({
            "Dip Type": dip_type,
            "Signal": signal,
            "Trades": len(group),
            "Avg 5D %": _avg(r5),
            "Avg 20D %": _avg(r20),
            "Med 20D %": _med(r20),
            "Win 20D %": _rate_positive(r20),
            "Alpha 20D %": _avg(ex20),
            "Beat VOO 20D %": _rate_positive(ex20),
            "Avg MaxDD 20D %": _avg(dd20),
            "Avg 60D %": _avg(r60),
            "Win 60D %": _rate_positive(r60),
            "Alpha 60D %": _avg(ex60),
        })

    return rows


def format_backtest_table(summary: list[dict[str, Any]], total_events: int) -> str:
    """Format aggregated backtest results as a readable terminal table."""
    if not summary:
        return "No historical dip signals triggered in the selected window.\n"

    width = 128
    sep = "=" * width
    lines = [
        "",
        sep,
        f"  STOCK DIP FINDER BACKTEST  |  Total Deduplicated Signals: {total_events}",
        sep,
        f"  {'Dip Type':<11} {'Signal':<9} {'Trades':>6} {'Avg5D':>7} {'Avg20D':>7} "
        f"{'Med20D':>7} {'Win20D':>7} {'Alpha20':>8} {'BeatVOO':>8} {'MaxDD20':>8} "
        f"{'Avg60D':>7} {'Win60D':>7} {'Alpha60':>8}",
        f"  {'-' * 11} {'-' * 9} {'-' * 6} {'-' * 7} {'-' * 7} "
        f"{'-' * 7} {'-' * 7} {'-' * 8} {'-' * 8} {'-' * 8} "
        f"{'-' * 7} {'-' * 7} {'-' * 8}",
    ]

    def _f(v: Any, signed: bool = True) -> str:
        if v is None:
            return "   N/A"
        return f"{v:+6.2f}%" if signed else f"{v:5.1f}%"

    for r in summary:
        lines.append(
            f"  {r['Dip Type']:<11} {r['Signal']:<9} {r['Trades']:>6} "
            f"{_f(r['Avg 5D %']):>7} {_f(r['Avg 20D %']):>7} {_f(r['Med 20D %']):>7} "
            f"{_f(r['Win 20D %'], signed=False):>7} {_f(r['Alpha 20D %']):>8} "
            f"{_f(r['Beat VOO 20D %'], signed=False):>8} {_f(r['Avg MaxDD 20D %']):>8} "
            f"{_f(r['Avg 60D %']):>7} {_f(r['Win 60D %'], signed=False):>7} {_f(r['Alpha 60D %']):>8}"
        )

    lines.append(sep)
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Walk-forward historical backtest of Stock Dip Finder signals."
    )
    parser.add_argument(
        "--period",
        type=int,
        default=1095,
        help="Calendar days of historical data to test (default: 1095 / ~3 years)",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="all",
        help="Scoring mode to backtest (default: all)",
    )
    parser.add_argument(
        "--cooldown",
        type=int,
        default=10,
        help="Minimum trading days between repeated signals on the same stock (default: 10)",
    )
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="Comma-separated custom tickers to backtest",
    )
    parser.add_argument(
        "--watchlist",
        type=str,
        default=None,
        help="Path to a text or CSV watchlist file",
    )
    parser.add_argument(
        "--format",
        choices=("table", "json"),
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional path (.json or .csv) to export detailed trade events",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass cache and re-download fresh data",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable local OHLCV cache",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.tickers:
        tickers = parse_ticker_list(args.tickers)
    elif args.watchlist:
        tickers = load_watchlist(args.watchlist)
    else:
        tickers = list(STOCK_TICKERS)

    if not tickers:
        print("No valid tickers specified.", file=sys.stderr)
        return 1

    fetch_list = list(tickers)
    if BENCHMARK_TICKER not in fetch_list:
        fetch_list.append(BENCHMARK_TICKER)

    bars_by_ticker = fetch_stock_bars(
        fetch_list,
        period_days=args.period,
        use_cache=not args.no_cache,
        force_refresh=args.refresh,
    )

    events, summary = run_backtest_on_bars(
        bars_by_ticker,
        mode=args.mode,
        cooldown_days=max(1, args.cooldown),
    )

    if args.format == "json":
        print(json.dumps({"total_events": len(events), "summary": summary}, indent=2))
    else:
        print(format_backtest_table(summary, len(events)), end="")

    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        event_dicts = [asdict(e) for e in events]
        if target.suffix.lower() == ".json":
            target.write_text(
                json.dumps({"summary": summary, "events": event_dicts}, indent=2) + "\n",
                encoding="utf-8",
            )
        elif target.suffix.lower() == ".csv":
            if event_dicts:
                with target.open("w", encoding="utf-8", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(event_dicts[0].keys()))
                    writer.writeheader()
                    writer.writerows(event_dicts)
            else:
                target.write_text("", encoding="utf-8")
        else:
            raise ValueError("Backtest --output supports .json or .csv")
        print(f"  Backtest exported to: {target}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
