#!/usr/bin/env python3
"""Stock Dip Finder — screens S&P 500 stocks for oversold dip opportunities.

Uses TradingView-matched Wilder RSI(14), Connors RSI(2), ATR(14)-normalized
moving-average distance, Bollinger Band %B, MACD stabilization cues, RVOL,
and Relative Strength vs. VOO under a dual-mode (Pullback vs. Contrarian) model.
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]

# Allow running directly as `python scripts/analyze_dips.py`
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cache import dataframe_to_bars
from exporters import (
    export_excel,
    export_results,
    format_csv_string,
    format_json_string,
    print_table,
)
from fetch_data import fetch_fundamentals, fetch_stock_bars, fetch_stock_data
from indicators import (
    compute_atr_values,
    compute_bollinger_pct_b_values,
    compute_macd_hist_values,
    compute_relative_strength,
    compute_rsi,
    compute_rsi_values,
    compute_rvol,
    compute_sma_values,
)
from scoring import VALID_MODES, classify_signal, compute_dip_score, score_stock
from sp500_tickers import (
    BENCHMARK_TICKER,
    COMPANY_NAMES,
    SECTORS,
    STOCK_TICKERS,
    TICKERS,
    fetch_sp500_universe,
    get_tickers_by_sector,
    list_sectors,
    load_watchlist,
    parse_ticker_list,
)

MIN_BARS_REQUIRED = 200


def _compute_benchmark_snapshot(bars: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Compute summary metrics for the VOO market benchmark."""
    if len(bars) < MIN_BARS_REQUIRED:
        return None

    closes = [b["Close"] for b in bars]
    current_price = closes[-1]
    rsi14_vals = compute_rsi_values(closes, period=14)
    sma50_vals = compute_sma_values(closes, 50)
    sma200_vals = compute_sma_values(closes, 200)

    rsi14 = rsi14_vals[-1]
    sma50 = sma50_vals[-1]
    sma200 = sma200_vals[-1]
    if not all(math.isfinite(v) for v in (current_price, rsi14, sma50, sma200)) or sma200 <= 0:
        return None

    pct_1d = ((closes[-1] / closes[-2]) - 1.0) * 100.0 if len(closes) >= 2 and closes[-2] > 0 else 0.0
    return {
        "Ticker": BENCHMARK_TICKER,
        "Date": bars[-1]["Date"],
        "Price": round(current_price, 2),
        "RSI(14)": round(rsi14, 1),
        "SMA50": round(sma50, 2),
        "SMA200": round(sma200, 2),
        "% vs SMA50": round((current_price - sma50) / sma50 * 100.0, 1),
        "% vs SMA200": round((current_price - sma200) / sma200 * 100.0, 1),
        "1D Change %": round(pct_1d, 2),
    }


def analyze_bars(
    bars_by_ticker: dict[str, list[dict[str, Any]]],
    mode: str = "all",
    company_names: dict[str, str] | None = None,
    sectors: dict[str, str] | None = None,
    benchmark_ticker: str = BENCHMARK_TICKER,
    include_benchmark_row: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Analyze pre-fetched OHLCV bar lists into scored rows and market context.

    Pure-Python core that works identically with or without pandas installed.
    """
    if mode not in VALID_MODES:
        raise ValueError(f"Invalid mode {mode!r}; expected one of {VALID_MODES}.")

    names_map = company_names if company_names is not None else COMPANY_NAMES
    sectors_map = sectors if sectors is not None else SECTORS

    bench_bars = bars_by_ticker.get(benchmark_ticker)
    bench_dates = [b["Date"] for b in bench_bars] if bench_bars else []
    bench_closes = [b["Close"] for b in bench_bars] if bench_bars else []
    benchmark_snapshot = _compute_benchmark_snapshot(bench_bars) if bench_bars else None

    rows: list[dict[str, Any]] = []
    skipped: list[str] = []
    latest_dates: list[str] = []
    above_sma50_count = 0
    above_sma200_count = 0

    for ticker, bars in bars_by_ticker.items():
        if ticker == benchmark_ticker and not include_benchmark_row:
            continue

        if len(bars) < MIN_BARS_REQUIRED:
            skipped.append(ticker)
            continue

        dates = [b["Date"] for b in bars]
        highs = [b["High"] for b in bars]
        lows = [b["Low"] for b in bars]
        closes = [b["Close"] for b in bars]
        volumes = [b["Volume"] for b in bars]

        current_price = closes[-1]
        if not math.isfinite(current_price) or current_price <= 0:
            skipped.append(ticker)
            continue

        rsi14_series = compute_rsi_values(closes, period=14)
        rsi2_series = compute_rsi_values(closes, period=2)
        sma50_series = compute_sma_values(closes, 50)
        sma200_series = compute_sma_values(closes, 200)
        atr14_series = compute_atr_values(highs, lows, closes, period=14)
        bb_pct_b_series = compute_bollinger_pct_b_values(closes, window=20, num_std=2.0)
        macd_hist_series = compute_macd_hist_values(closes)

        rsi14 = rsi14_series[-1]
        rsi2 = rsi2_series[-1]
        sma50 = sma50_series[-1]
        sma200 = sma200_series[-1]
        atr14 = atr14_series[-1]
        bb_pct_b = bb_pct_b_series[-1]

        if not all(math.isfinite(v) for v in (rsi14, rsi2, sma50, sma200, atr14, bb_pct_b)):
            skipped.append(ticker)
            continue

        if sma50 <= 0 or sma200 <= 0:
            skipped.append(ticker)
            continue

        # Slope / stabilization cues
        sma200_prev_idx = max(0, len(sma200_series) - 21)
        sma200_prev = sma200_series[sma200_prev_idx]
        sma200_rising = bool(math.isfinite(sma200_prev) and sma200 >= sma200_prev)

        rsi_3d_prev = rsi14_series[-4] if len(rsi14_series) >= 4 else rsi14
        rsi_3d_delta = (rsi14 - rsi_3d_prev) if math.isfinite(rsi_3d_prev) else 0.0

        macd_curr = macd_hist_series[-1]
        macd_prev = macd_hist_series[-2] if len(macd_hist_series) >= 2 else math.nan
        macd_hist_delta = (
            (macd_curr - macd_prev)
            if (math.isfinite(macd_curr) and math.isfinite(macd_prev))
            else 0.0
        )

        score_res = score_stock(
            current_price=current_price,
            sma50=sma50,
            sma200=sma200,
            atr14=atr14,
            rsi14=rsi14,
            rsi2=rsi2,
            bollinger_pct_b=bb_pct_b,
            sma200_rising=sma200_rising,
            rsi_3d_delta=rsi_3d_delta,
            macd_hist_delta=macd_hist_delta,
            mode=mode,
        )

        pct_vs_sma50 = (current_price - sma50) / sma50 * 100.0
        pct_vs_sma200 = (current_price - sma200) / sma200 * 100.0
        pct_below_sma50 = max(0.0, -pct_vs_sma50)
        pct_below_sma200 = max(0.0, -pct_vs_sma200)

        if current_price > sma50:
            above_sma50_count += 1
        if current_price > sma200:
            above_sma200_count += 1

        pct_1d = ((closes[-1] / closes[-2]) - 1.0) * 100.0 if len(closes) >= 2 and closes[-2] > 0 else 0.0
        # Standard 52-week high uses intraday High over trailing 252 trading bars
        window_highs = highs[-252:]
        high_52w = max(window_highs) if window_highs else current_price
        pct_from_52w_high = ((current_price / high_52w) - 1.0) * 100.0 if high_52w > 0 else 0.0

        rvol = compute_rvol(volumes, window=20)
        rs_20d = (
            compute_relative_strength(dates, closes, bench_dates, bench_closes, window=20)
            if bench_dates
            else None
        )
        rs_60d = (
            compute_relative_strength(dates, closes, bench_dates, bench_closes, window=60)
            if bench_dates
            else None
        )

        latest_dates.append(dates[-1])
        rows.append({
            "Ticker": ticker,
            "Company": names_map.get(ticker, ticker),
            "Sector": sectors_map.get(ticker, "Unknown"),
            "Price": round(current_price, 2),
            "RSI(14)": round(rsi14, 1),
            "RSI(2)": round(rsi2, 1),
            "RSI 3D Delta": round(rsi_3d_delta, 1),
            "Stabilizing": score_res.stabilizing,
            "SMA50": round(sma50, 2),
            "SMA200": round(sma200, 2),
            "ATR(14)": round(atr14, 2),
            "% vs SMA50": round(pct_vs_sma50, 1),
            "% vs SMA200": round(pct_vs_sma200, 1),
            "% Below SMA50": round(pct_below_sma50, 1),
            "% Below SMA200": round(pct_below_sma200, 1),
            "Bollinger %B": round(bb_pct_b, 2),
            "RVOL": round(rvol, 2),
            "RS 20D vs VOO %": round(rs_20d, 1) if rs_20d is not None else None,
            "RS 60D vs VOO %": round(rs_60d, 1) if rs_60d is not None else None,
            "Trend": score_res.trend,
            "Dip Type": score_res.dip_type,
            "Pullback Score": score_res.pullback_score,
            "Contrarian Score": score_res.contrarian_score,
            "Dip Score": score_res.dip_score,
            "Signal": score_res.signal,
            "1D Change %": round(pct_1d, 2),
            "% From 52W High": round(pct_from_52w_high, 1),
        })

    # Sort descending by Dip Score, tie-breaking by lower RSI(14)
    rows.sort(key=lambda r: (-r["Dip Score"], r["RSI(14)"], r["Ticker"]))

    analyzed_count = len(rows)
    as_of_date = (
        benchmark_snapshot["Date"]
        if benchmark_snapshot
        else (max(latest_dates) if latest_dates else datetime.now().strftime("%Y-%m-%d"))
    )

    breadth = {
        "pct_above_sma50": (above_sma50_count / analyzed_count * 100.0) if analyzed_count else 0.0,
        "pct_above_sma200": (above_sma200_count / analyzed_count * 100.0) if analyzed_count else 0.0,
        "above_sma50": above_sma50_count,
        "above_sma200": above_sma200_count,
    }

    market_context = {
        "as_of_date": as_of_date,
        "mode": mode,
        "total_analyzed": analyzed_count,
        "benchmark": benchmark_snapshot,
        "breadth": breadth,
        "skipped_tickers": skipped,
    }
    return rows, market_context


def analyze(
    tickers: list[str],
    period_days: int = 400,
    mode: str = "all",
    use_cache: bool = True,
    cache_ttl_minutes: int = 60,
    force_refresh: bool = False,
    company_names: dict[str, str] | None = None,
    sectors: dict[str, str] | None = None,
) -> Any:
    """Fetch OHLCV data and compute dual-mode dip metrics for all tickers.

    Returns a pandas.DataFrame sorted by Dip Score descending (with market metadata
    attached at `result.attrs["market_context"]`).
    """
    if pd is None:
        raise ImportError("pandas is required for analyze(). Install via: pip install -r requirements.txt")

    requested = list(dict.fromkeys(tickers))
    include_benchmark_row = requested == [BENCHMARK_TICKER]
    fetch_list = list(requested)
    if BENCHMARK_TICKER not in fetch_list:
        fetch_list.append(BENCHMARK_TICKER)

    frames = fetch_stock_data(
        fetch_list,
        period_days=period_days,
        use_cache=use_cache,
        cache_ttl_minutes=cache_ttl_minutes,
        force_refresh=force_refresh,
    )
    bars_by_ticker = {t: dataframe_to_bars(df) for t, df in frames.items()}
    rows, market_context = analyze_bars(
        bars_by_ticker,
        mode=mode,
        company_names=company_names,
        sectors=sectors,
        include_benchmark_row=include_benchmark_row,
    )

    result = pd.DataFrame(rows)
    result.attrs["market_context"] = market_context
    return result


def filter_rows(
    rows: list[dict[str, Any]],
    mode: str = "all",
    sector: str | None = None,
    rsi_threshold: float | None = None,
) -> list[dict[str, Any]]:
    """Apply mode, sector, and strict RSI (< threshold) filters to analyzed rows."""
    filtered = list(rows)

    if mode == "pullback":
        filtered = [r for r in filtered if r.get("Dip Type") == "PULLBACK" and r.get("Pullback Score", 0) > 0]
    elif mode == "contrarian":
        filtered = [r for r in filtered if r.get("Dip Type") == "CONTRARIAN" and r.get("Contrarian Score", 0) > 0]

    if sector:
        q = sector.strip().lower()
        exact = [r for r in filtered if str(r.get("Sector", "")).lower() == q]
        filtered = exact if exact else [r for r in filtered if q in str(r.get("Sector", "")).lower()]

    if rsi_threshold is not None:
        filtered = [r for r in filtered if r.get("RSI(14)", 100.0) < rsi_threshold]

    return [dict(r) for r in filtered]


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Screen S&P 500 stocks for oversold dip opportunities (Pullback vs. Contrarian)."
    )
    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Show top N dip candidates (default: 20)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        dest="show_all",
        help="Show all matching stocks, including NONE signals and ignoring --top",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="all",
        help="Scoring mode: 'all' (default), 'pullback' (uptrend only), or 'contrarian' (below SMA200)",
    )
    parser.add_argument(
        "--sector",
        type=str,
        default=None,
        help="Filter by GICS sector (case-insensitive, e.g. 'Technology', 'Health', 'Fin')",
    )
    parser.add_argument(
        "--list-sectors",
        action="store_true",
        help="List available GICS sectors in the default universe and exit",
    )
    parser.add_argument(
        "--rsi-threshold",
        type=float,
        default=None,
        help="Only show stocks with RSI(14) strictly below this value (e.g., 35)",
    )
    parser.add_argument(
        "--period",
        type=int,
        default=400,
        help="Calendar days of historical data to fetch (default: 400; min ~300 for SMA200)",
    )
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="Comma-separated custom tickers to screen (e.g., 'AAPL,MSFT,NVDA')",
    )
    parser.add_argument(
        "--watchlist",
        type=str,
        default=None,
        help="Path to a text or CSV watchlist file",
    )
    parser.add_argument(
        "--universe",
        choices=("top100", "sp500"),
        default="top100",
        help="Default stock universe when --tickers/--watchlist are not given (default: top100)",
    )
    parser.add_argument(
        "--enrich",
        action="store_true",
        help="Fetch Forward P/E, margins, Debt/Equity, and next earnings date for top displayed candidates",
    )
    parser.add_argument(
        "--format",
        choices=("table", "json", "csv"),
        default="table",
        help="Terminal output format (default: table)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output file path (.xlsx, .csv, or .json; default: output/dips_YYYYMMDD.xlsx)",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Skip writing results to disk",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass cache and force fresh downloads from Yahoo Finance",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable reading and writing the local OHLCV cache",
    )
    parser.add_argument(
        "--cache-ttl",
        type=int,
        default=60,
        help=(
            "Cache TTL in minutes (default: 60). Intraday runs may cache a partial "
            "trading session for up to the TTL; pass --refresh or --no-cache for live updates."
        ),
    )
    return parser


def resolve_universe(
    args: argparse.Namespace,
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Resolve target ticker list, company names, and sector map from CLI arguments."""
    names_map = dict(COMPANY_NAMES)
    sectors_map = dict(SECTORS)

    if args.tickers:
        tickers = parse_ticker_list(args.tickers)
    elif args.watchlist:
        tickers = load_watchlist(args.watchlist)
    elif args.universe == "sp500":
        tickers, names_map, sectors_map = fetch_sp500_universe()
    else:
        tickers = list(STOCK_TICKERS)

    if args.sector and not args.tickers and not args.watchlist:
        # Pre-filter downloads when screening a single sector in the known universe
        sector_tickers = get_tickers_by_sector(args.sector, tickers)
        if sector_tickers:
            tickers = sector_tickers

    return tickers, names_map, sectors_map


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_sectors:
        for sec in list_sectors():
            print(sec)
        return 0

    if args.period < 280:
        print(
            f"Warning: --period {args.period} calendar days may have fewer than 200 trading bars "
            "needed for SMA200 (recommended: >= 400).",
            file=sys.stderr,
        )

    tickers, names_map, sectors_map = resolve_universe(args)
    if not tickers:
        print("No valid tickers specified.", file=sys.stderr)
        return 1

    include_benchmark_row = tickers == [BENCHMARK_TICKER]
    fetch_list = list(tickers)
    if BENCHMARK_TICKER not in fetch_list:
        fetch_list.append(BENCHMARK_TICKER)

    bars_by_ticker = fetch_stock_bars(
        fetch_list,
        period_days=args.period,
        use_cache=not args.no_cache,
        cache_ttl_minutes=args.cache_ttl,
        force_refresh=args.refresh,
    )

    rows, market_context = analyze_bars(
        bars_by_ticker,
        mode=args.mode,
        company_names=names_map,
        sectors=sectors_map,
        include_benchmark_row=include_benchmark_row,
    )

    if not rows:
        print("No data returned. Check your internet connection or --period value.", file=sys.stderr)
        return 1

    filtered = filter_rows(
        rows,
        mode=args.mode,
        sector=args.sector,
        rsi_threshold=args.rsi_threshold,
    )

    # Determine which rows will be displayed (respects --top EVEN when --rsi-threshold is set!)
    has_explicit_filter = args.rsi_threshold is not None or args.sector is not None or args.mode != "all"
    if args.show_all:
        display_rows = filtered
    else:
        candidates = filtered if args.rsi_threshold is not None else [r for r in filtered if r["Signal"] != "NONE"]
        display_rows = candidates[: args.top] if args.top and args.top > 0 else candidates

    # Optional enrichment on displayed top candidates only (fast!), applied explicitly
    # to all row collections without relying on shared dict references.
    if args.enrich and display_rows:
        enrich_tickers = [r["Ticker"] for r in display_rows]
        fundamentals = fetch_fundamentals(enrich_tickers)
        for collection in (rows, filtered, display_rows):
            for row in collection:
                extra = fundamentals.get(row["Ticker"])
                if extra:
                    row.update(extra)

    # Stdout rendering
    if args.format == "json":
        print(format_json_string(display_rows, market_context=market_context), end="")
    elif args.format == "csv":
        print(format_csv_string(display_rows), end="")
    else:
        print_table(
            filtered,
            top_n=args.top,
            show_all=args.show_all,
            apply_signal_filter=(args.rsi_threshold is None),
            market_context=market_context,
            enriched=args.enrich,
        )

    # File export
    if not args.no_export:
        if args.output:
            out_path = Path(args.output)
        else:
            skill_dir = Path(__file__).resolve().parent.parent
            date_str = str(market_context.get("as_of_date") or datetime.now().strftime("%Y-%m-%d")).replace("-", "")
            out_path = skill_dir / "output" / f"dips_{date_str}.xlsx"

        export_results(
            results=rows,
            path=out_path,
            market_context=market_context,
            filtered=filtered if has_explicit_filter else None,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
