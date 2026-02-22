#!/usr/bin/env python3
"""Stock Dip Finder — screens S&P 500 stocks for oversold dip opportunities.

Uses RSI(14) with Wilder's smoothing, 50-day SMA, and 200-day SMA to score
and rank stocks by dip buying opportunity strength.
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Allow running as a script from the skill directory
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sp500_tickers import COMPANY_NAMES, TICKERS
from fetch_data import fetch_stock_data


# ── RSI Calculation ──────────────────────────────────────────────────────────

def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Compute RSI using Wilder's smoothing (matches TradingView)."""
    delta = close.diff()
    gains = delta.where(delta > 0, 0.0)
    losses = (-delta).where(delta < 0, 0.0)

    avg_gain = gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi


# ── Dip Score ────────────────────────────────────────────────────────────────

def compute_dip_score(rsi: float, pct_below_sma50: float, pct_below_sma200: float) -> float:
    """Score a stock's dip opportunity from 0-100.

    Components:
        RSI (0-40 pts):    Linear scale as RSI drops below 30.
        SMA50 (0-30 pts):  Linear scale with % below 50-day MA.
        SMA200 (0-30 pts): Linear scale with % below 200-day MA.
    """
    # RSI component: 0 pts at RSI>=30, 40 pts at RSI<=10
    rsi_score = max(0.0, min(40.0, (30.0 - rsi) * (40.0 / 20.0)))

    # SMA50 component: 0 pts at 0% below, 30 pts at >=10% below
    sma50_score = max(0.0, min(30.0, pct_below_sma50 * (30.0 / 10.0)))

    # SMA200 component: 0 pts at 0% below, 30 pts at >=15% below
    sma200_score = max(0.0, min(30.0, pct_below_sma200 * (30.0 / 15.0)))

    return round(rsi_score + sma50_score + sma200_score, 1)


def classify_signal(score: float) -> str:
    if score >= 70:
        return "STRONG"
    elif score >= 40:
        return "MODERATE"
    elif score >= 20:
        return "WEAK"
    return "NONE"


# ── Analysis ─────────────────────────────────────────────────────────────────

def analyze(tickers: list[str], period_days: int = 250) -> pd.DataFrame:
    """Fetch data and compute dip metrics for all tickers."""
    data = fetch_stock_data(tickers, period_days=period_days)

    rows = []
    for ticker, df in data.items():
        close = df["Close"]
        if len(close) < 200:
            # Not enough data for 200-day SMA
            continue

        current_price = float(close.iloc[-1])
        rsi = compute_rsi(close)
        current_rsi = float(rsi.iloc[-1])

        sma50 = float(close.rolling(50).mean().iloc[-1])
        sma200 = float(close.rolling(200).mean().iloc[-1])

        pct_below_sma50 = max(0.0, (sma50 - current_price) / sma50 * 100)
        pct_below_sma200 = max(0.0, (sma200 - current_price) / sma200 * 100)

        dip_score = compute_dip_score(current_rsi, pct_below_sma50, pct_below_sma200)
        signal = classify_signal(dip_score)

        # Price change metrics
        pct_change_1d = float(close.pct_change().iloc[-1] * 100) if len(close) >= 2 else 0.0
        pct_from_52w_high = float((current_price / close.tail(252).max() - 1) * 100)

        rows.append({
            "Ticker": ticker,
            "Company": COMPANY_NAMES.get(ticker, ticker),
            "Price": round(current_price, 2),
            "RSI(14)": round(current_rsi, 1),
            "SMA50": round(sma50, 2),
            "SMA200": round(sma200, 2),
            "% Below SMA50": round(pct_below_sma50, 1),
            "% Below SMA200": round(pct_below_sma200, 1),
            "Dip Score": dip_score,
            "Signal": signal,
            "1D Change %": round(pct_change_1d, 2),
            "% From 52W High": round(pct_from_52w_high, 1),
        })

    result = pd.DataFrame(rows)
    if not result.empty:
        result = result.sort_values("Dip Score", ascending=False).reset_index(drop=True)
    return result


# ── Output ───────────────────────────────────────────────────────────────────

def print_table(df: pd.DataFrame, top_n: int | None = None, show_all: bool = False):
    """Print a formatted table to the terminal."""
    if df.empty:
        print("No results to display.")
        return

    display_df = df.copy()
    if not show_all:
        display_df = display_df[display_df["Signal"] != "NONE"]

    if top_n and not show_all:
        display_df = display_df.head(top_n)

    if display_df.empty:
        print("No dip opportunities found. Use --all to see all stocks.")
        return

    # Header
    print(f"\n{'=' * 110}")
    print(f"  STOCK DIP FINDER — {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
          f"Showing {len(display_df)} of {len(df)} stocks")
    print(f"{'=' * 110}")
    print(f"  {'Ticker':<8} {'Company':<28} {'Price':>9} {'RSI':>6} "
          f"{'<SMA50':>7} {'<SMA200':>8} {'Score':>6} {'Signal':<10} {'1D%':>7} {'52W High':>9}")
    print(f"  {'-' * 8} {'-' * 28} {'-' * 9} {'-' * 6} "
          f"{'-' * 7} {'-' * 8} {'-' * 6} {'-' * 10} {'-' * 7} {'-' * 9}")

    for _, row in display_df.iterrows():
        company = row["Company"][:27]
        signal_str = row["Signal"]
        print(f"  {row['Ticker']:<8} {company:<28} {row['Price']:>9.2f} {row['RSI(14)']:>6.1f} "
              f"{row['% Below SMA50']:>6.1f}% {row['% Below SMA200']:>7.1f}% "
              f"{row['Dip Score']:>6.1f} {signal_str:<10} {row['1D Change %']:>+6.2f}% "
              f"{row['% From 52W High']:>+8.1f}%")

    print(f"{'=' * 110}")
    print()

    # Summary
    strong = len(df[df["Signal"] == "STRONG"])
    moderate = len(df[df["Signal"] == "MODERATE"])
    weak = len(df[df["Signal"] == "WEAK"])
    print(f"  Summary: {strong} STRONG | {moderate} MODERATE | {weak} WEAK dip signals")
    print(f"  RSI < 30 (oversold): {len(df[df['RSI(14)'] < 30])} stocks")
    print(f"  RSI > 70 (overbought): {len(df[df['RSI(14)'] > 70])} stocks")
    print()


def export_excel(df: pd.DataFrame, path: str):
    """Export results to Excel."""
    df.to_excel(path, index=False, sheet_name="Dip Analysis")
    print(f"  Excel exported to: {path}", file=sys.stderr)


# ── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Screen S&P 500 stocks for oversold dip opportunities."
    )
    parser.add_argument("--top", type=int, default=20,
                        help="Show top N dip candidates (default: 20)")
    parser.add_argument("--output", type=str, default=None,
                        help="Output Excel file path (default: output/dips_YYYYMMDD.xlsx)")
    parser.add_argument("--period", type=int, default=365,
                        help="Days of historical data to fetch (default: 365)")
    parser.add_argument("--rsi-threshold", type=float, default=None,
                        help="Only show stocks with RSI below this value")
    parser.add_argument("--all", action="store_true", dest="show_all",
                        help="Show all stocks, including those with no dip signal")
    args = parser.parse_args()

    # Run analysis
    results = analyze(TICKERS, period_days=args.period)

    if results.empty:
        print("No data returned. Check your internet connection.", file=sys.stderr)
        sys.exit(1)

    # Apply RSI filter if specified
    if args.rsi_threshold is not None:
        filtered = results[results["RSI(14)"] <= args.rsi_threshold]
        print_table(filtered, top_n=args.top, show_all=True)
    else:
        print_table(results, top_n=args.top, show_all=args.show_all)

    # Export
    skill_dir = Path(__file__).resolve().parent.parent
    output_dir = skill_dir / "output"
    output_dir.mkdir(exist_ok=True)

    date_str = datetime.now().strftime("%Y%m%d")
    xlsx_path = args.output or str(output_dir / f"dips_{date_str}.xlsx")
    export_excel(results, xlsx_path)


if __name__ == "__main__":
    main()
