"""Batch stock data fetching via yfinance."""

import sys
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf


def fetch_stock_data(tickers: list[str], period_days: int = 250) -> dict[str, pd.DataFrame]:
    """Fetch OHLCV data for all tickers in a single batch call.

    Args:
        tickers: List of ticker symbols.
        period_days: Number of calendar days of history to fetch.

    Returns:
        Dict mapping ticker -> DataFrame with columns [Open, High, Low, Close, Volume].
    """
    end = datetime.now()
    start = end - timedelta(days=period_days)

    print(f"Fetching data for {len(tickers)} tickers...", file=sys.stderr)
    raw = yf.download(
        tickers,
        start=start.strftime("%Y-%m-%d"),
        end=end.strftime("%Y-%m-%d"),
        group_by="ticker",
        threads=True,
        progress=False,
    )

    result = {}
    for ticker in tickers:
        try:
            if len(tickers) == 1:
                df = raw.copy()
            else:
                df = raw[ticker].copy()

            # Drop rows where Close is NaN (ticker may have been delisted or missing)
            df = df.dropna(subset=["Close"])
            if df.empty:
                print(f"  Warning: No data for {ticker}, skipping.", file=sys.stderr)
                continue

            # Flatten MultiIndex columns if present
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.droplevel(1)

            result[ticker] = df
        except (KeyError, TypeError):
            print(f"  Warning: Could not extract data for {ticker}, skipping.", file=sys.stderr)
            continue

    print(f"Successfully fetched data for {len(result)}/{len(tickers)} tickers.", file=sys.stderr)
    return result
