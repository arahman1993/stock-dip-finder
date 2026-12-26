"""Batch stock data fetching via yfinance with caching, retries, and fundamentals enrichment."""

from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]

try:
    import yfinance as yf
except ImportError:  # pragma: no cover
    yf = None  # type: ignore[assignment]

from cache import OHLCVCache, bars_to_dataframe, dataframe_to_bars

OHLCV_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def compute_date_window(period_days: int, now: datetime | None = None) -> tuple[str, str]:
    """Compute inclusive start and exclusive end YYYY-MM-DD strings for yfinance.

    yfinance treats `end` as exclusive, so adding 1 calendar day ensures today's
    session (if completed or in progress) is never silently dropped.
    """
    ref = now or datetime.now()
    start = ref - timedelta(days=period_days)
    end_exclusive = ref + timedelta(days=1)
    return start.strftime("%Y-%m-%d"), end_exclusive.strftime("%Y-%m-%d")


def extract_ticker_frame(raw: Any, ticker: str, num_tickers: int) -> Any:
    """Safely extract a flat single-ticker OHLCV DataFrame from yf.download output.

    Handles all yfinance MultiIndex layouts across versions (0.2.x and 1.x),
    including single-ticker MultiIndex `(Ticker, Price)` or `(Price, Ticker)`
    and flat column DataFrames, BEFORE filtering NaNs.
    """
    if raw is None or getattr(raw, "empty", True):
        return None

    cols = raw.columns
    is_multi = pd is not None and isinstance(cols, pd.MultiIndex)

    if is_multi:
        level0 = set(cols.get_level_values(0))
        level1 = set(cols.get_level_values(1))
        if ticker in level0:
            df = raw[ticker].copy()
        elif ticker in level1:
            df = raw.xs(ticker, axis=1, level=1).copy()
        elif num_tickers == 1:
            # Fallback if yfinance named the ticker level differently
            if "Close" in level0:
                df = raw.copy()
                df.columns = df.columns.droplevel(1)
            elif "Close" in level1:
                df = raw.copy()
                df.columns = df.columns.droplevel(0)
            else:
                return None
        else:
            return None
    else:
        if num_tickers == 1:
            df = raw.copy()
        else:
            return None

    # Flatten any residual MultiIndex defensively
    if pd is not None and isinstance(df.columns, pd.MultiIndex):
        lvl0 = set(df.columns.get_level_values(0))
        lvl1 = set(df.columns.get_level_values(1))
        if "Close" in lvl0:
            df.columns = df.columns.droplevel(1)
        elif "Close" in lvl1:
            df.columns = df.columns.droplevel(0)

    if "Close" not in df.columns:
        return None

    df = df.dropna(subset=["Close"])
    if df.empty:
        return None

    # Ensure standard OHLCV columns exist
    for col in ("Open", "High", "Low"):
        if col not in df.columns:
            df[col] = df["Close"]
    if "Volume" not in df.columns:
        df["Volume"] = 0.0

    return df[OHLCV_COLUMNS].sort_index()


def _download_chunk_with_retry(
    chunk: list[str],
    start_str: str,
    end_str: str,
    max_retries: int = 3,
    backoff_seconds: float = 1.5,
) -> Any:
    """Download a chunk of tickers from yfinance with exponential backoff."""
    if yf is None:
        raise ImportError("yfinance is required to fetch live data. Install dependencies via: pip install -r requirements.txt")

    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            raw = yf.download(
                chunk,
                start=start_str,
                end=end_str,
                group_by="ticker",
                auto_adjust=True,
                actions=False,
                threads=True,
                progress=False,
            )
            if raw is not None and not getattr(raw, "empty", True):
                return raw
            last_err = RuntimeError("Empty response from yfinance")
        except Exception as exc:  # pragma: no cover - network/rate-limit path
            last_err = exc

        if attempt < max_retries:
            sleep_time = backoff_seconds * (2 ** (attempt - 1))
            print(
                f"  Retry {attempt}/{max_retries - 1} for chunk of {len(chunk)} tickers in {sleep_time:.1f}s...",
                file=sys.stderr,
            )
            time.sleep(sleep_time)

    print(f"  Warning: Failed to download chunk ({len(chunk)} tickers): {last_err}", file=sys.stderr)
    return None


def fetch_stock_data(
    tickers: list[str],
    period_days: int = 400,
    use_cache: bool = True,
    cache_ttl_minutes: int = 60,
    force_refresh: bool = False,
    cache_dir: str | Path | None = None,
    chunk_size: int = 50,
    max_retries: int = 3,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fetch adjusted OHLCV DataFrames for all tickers with caching and chunked retries.

    Args:
        tickers: List of ticker symbols.
        period_days: Number of calendar days of history to fetch (default: 400,
            providing >= 252 trading days for SMA200 and 52-week high).
        use_cache: Whether to read/write the local TTL disk cache.
        cache_ttl_minutes: Cache freshness window in minutes.
        force_refresh: Ignore existing cache entries and re-download.
        cache_dir: Optional custom cache directory.
        chunk_size: Max tickers per yf.download batch to avoid Yahoo rate limits.
        max_retries: Retry attempts per failed chunk.
        now: Optional datetime override for deterministic testing.

    Returns:
        Dict mapping ticker -> pandas.DataFrame with columns [Open, High, Low, Close, Volume].
    """
    if pd is None:
        raise ImportError("pandas is required for fetch_stock_data. Install via: pip install -r requirements.txt")

    unique_tickers = list(dict.fromkeys(tickers))
    if not unique_tickers:
        return {}

    cache = OHLCVCache(cache_dir=cache_dir, ttl_minutes=cache_ttl_minutes) if use_cache else None
    result: dict[str, Any] = {}
    to_fetch: list[str] = []

    if cache is not None and not force_refresh:
        for ticker in unique_tickers:
            cached_bars = cache.get(ticker, min_period_days=period_days)
            if cached_bars is not None:
                result[ticker] = bars_to_dataframe(cached_bars)
            else:
                to_fetch.append(ticker)
    else:
        to_fetch = list(unique_tickers)

    if to_fetch:
        start_str, end_str = compute_date_window(period_days, now=now)
        cached_note = f" ({len(result)} from cache)" if result else ""
        print(f"Fetching data for {len(to_fetch)} tickers{cached_note}...", file=sys.stderr)

        for i in range(0, len(to_fetch), max(1, chunk_size)):
            chunk = to_fetch[i : i + max(1, chunk_size)]
            raw = _download_chunk_with_retry(
                chunk,
                start_str=start_str,
                end_str=end_str,
                max_retries=max_retries,
            )
            if raw is None:
                continue

            for ticker in chunk:
                try:
                    df = extract_ticker_frame(raw, ticker, num_tickers=len(chunk))
                    if df is None or df.empty:
                        print(f"  Warning: No data for {ticker}, skipping.", file=sys.stderr)
                        continue
                    result[ticker] = df
                    if cache is not None:
                        cache.set(ticker, period_days=period_days, bars=dataframe_to_bars(df))
                except (KeyError, TypeError, ValueError) as exc:
                    print(f"  Warning: Could not extract data for {ticker} ({exc}), skipping.", file=sys.stderr)
    else:
        print(f"Loaded all {len(result)} tickers from cache.", file=sys.stderr)

    print(f"Successfully loaded data for {len(result)}/{len(unique_tickers)} tickers.", file=sys.stderr)
    return result


def fetch_stock_bars(
    tickers: list[str],
    period_days: int = 400,
    use_cache: bool = True,
    cache_ttl_minutes: int = 60,
    force_refresh: bool = False,
    cache_dir: str | Path | None = None,
    chunk_size: int = 50,
    max_retries: int = 3,
    now: datetime | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch OHLCV data as normalized bar-dict lists (works directly from cache even without pandas)."""
    unique_tickers = list(dict.fromkeys(tickers))
    if not unique_tickers:
        return {}

    if use_cache and not force_refresh:
        cache = OHLCVCache(cache_dir=cache_dir, ttl_minutes=cache_ttl_minutes)
        cached_only: dict[str, list[dict[str, Any]]] = {}
        missing: list[str] = []
        for t in unique_tickers:
            bars = cache.get(t, min_period_days=period_days)
            if bars is not None:
                cached_only[t] = bars
            else:
                missing.append(t)
        if not missing:
            print(f"Loaded all {len(cached_only)} tickers from cache.", file=sys.stderr)
            return cached_only

    frames = fetch_stock_data(
        unique_tickers,
        period_days=period_days,
        use_cache=use_cache,
        cache_ttl_minutes=cache_ttl_minutes,
        force_refresh=force_refresh,
        cache_dir=cache_dir,
        chunk_size=chunk_size,
        max_retries=max_retries,
        now=now,
    )
    return {t: dataframe_to_bars(df) for t, df in frames.items()}


def _parse_next_earnings_date(calendar: Any, info: dict[str, Any], today: date) -> str | None:
    """Extract the next earnings date YYYY-MM-DD from yfinance calendar or info dict."""
    candidates: list[date] = []

    if isinstance(calendar, dict):
        raw_dates = calendar.get("Earnings Date") or calendar.get("earningsDate")
        if isinstance(raw_dates, (list, tuple)):
            for item in raw_dates:
                if isinstance(item, datetime):
                    candidates.append(item.date())
                elif isinstance(item, date):
                    candidates.append(item)
        elif isinstance(raw_dates, datetime):
            candidates.append(raw_dates.date())
        elif isinstance(raw_dates, date):
            candidates.append(raw_dates)

    ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
    if isinstance(ts, (int, float)) and ts > 0:
        try:
            candidates.append(datetime.fromtimestamp(ts).date())
        except (OSError, OverflowError, ValueError):
            pass

    future = sorted(d for d in candidates if d >= today)
    if future:
        return future[0].isoformat()
    if candidates:
        return sorted(candidates)[-1].isoformat()
    return None


def fetch_fundamentals(
    tickers: list[str],
    today: date | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch lightweight fundamentals and next earnings date for selected candidates.

    Intended to run ONLY on top N dip candidates (via `--enrich`), avoiding slow
    `.info` calls across the entire universe.
    """
    if yf is None:
        raise ImportError("yfinance is required for fundamentals enrichment.")

    ref_today = today or date.today()
    enriched: dict[str, dict[str, Any]] = {}

    print(f"Enriching fundamentals & earnings dates for {len(tickers)} candidates...", file=sys.stderr)
    for ticker in tickers:
        entry: dict[str, Any] = {
            "Forward P/E": None,
            "Profit Margin %": None,
            "Debt/Equity": None,
            "Next Earnings": None,
            "Days to Earnings": None,
        }
        try:
            t = yf.Ticker(ticker)
            info = t.info or {}
            try:
                cal = t.calendar
            except Exception:
                cal = None

            fwd_pe = info.get("forwardPE")
            if isinstance(fwd_pe, (int, float)) and fwd_pe == fwd_pe and 0 < fwd_pe < 1000:
                entry["Forward P/E"] = round(float(fwd_pe), 1)

            margin = info.get("profitMargins")
            if isinstance(margin, (int, float)) and margin == margin:
                entry["Profit Margin %"] = round(float(margin) * 100.0, 1)

            dte = info.get("debtToEquity")
            if isinstance(dte, (int, float)) and dte == dte and dte >= 0:
                entry["Debt/Equity"] = round(float(dte), 1)

            next_earn = _parse_next_earnings_date(cal, info, ref_today)
            if next_earn:
                entry["Next Earnings"] = next_earn
                delta_days = (date.fromisoformat(next_earn) - ref_today).days
                entry["Days to Earnings"] = delta_days
        except Exception as exc:
            print(f"  Warning: Could not enrich {ticker} ({exc}).", file=sys.stderr)

        enriched[ticker] = entry

    return enriched
