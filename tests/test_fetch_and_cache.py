"""Tests for date-window fix, TTL disk cache, yfinance MultiIndex extraction, and enrichment."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import fetch_data
from cache import OHLCVCache
from conftest import make_bars_from_closes


def test_compute_date_window_includes_today():
    # yfinance end is exclusive, so end must be now + 1 day!
    now = datetime(2026, 6, 15, 17, 30)
    start_str, end_str = fetch_data.compute_date_window(400, now=now)
    assert end_str == "2026-06-16"
    assert start_str == "2025-05-11"


def test_ohlcv_cache_hit_ttl_period_and_clear(tmp_path: Path):
    cache = OHLCVCache(cache_dir=tmp_path, ttl_minutes=60)
    bars = make_bars_from_closes([100.0, 101.0, 102.0])

    # Miss before write
    assert cache.get("AAPL", min_period_days=400, now=1000.0) is None

    cache.set("AAPL", period_days=400, bars=bars, now=1000.0)

    # Cache metadata includes last_bar_date for transparency
    import json
    raw_payload = json.loads((tmp_path / "AAPL.json").read_text(encoding="utf-8"))
    assert raw_payload["last_bar_date"] == bars[-1]["Date"]

    # Fresh hit within TTL and sufficient period_days
    hit = cache.get("AAPL", min_period_days=400, now=2000.0)
    assert hit == bars

    # Period miss if caller asks for longer history than cached
    assert cache.get("AAPL", min_period_days=500, now=2000.0) is None

    # Expired after 60 minutes (3600s)
    assert cache.get("AAPL", min_period_days=400, now=5000.0) is None

    # Corrupted JSON degrades safely to miss
    (tmp_path / "AAPL.json").write_text("{not valid json", encoding="utf-8")
    assert cache.get("AAPL", min_period_days=400, now=2000.0) is None

    # Clear removes files
    cache.set("MSFT", period_days=400, bars=bars, now=1000.0)
    assert cache.clear() >= 1
    assert cache.get("MSFT", min_period_days=400, now=1000.0) is None


def test_fetch_stock_bars_uses_cache_without_yfinance(tmp_path: Path):
    cache = OHLCVCache(cache_dir=tmp_path, ttl_minutes=120)
    bars = make_bars_from_closes([100.0 + i for i in range(10)])
    cache.set("AAPL", period_days=400, bars=bars)

    loaded = fetch_data.fetch_stock_bars(
        ["AAPL"],
        period_days=400,
        use_cache=True,
        cache_ttl_minutes=120,
        cache_dir=tmp_path,
    )
    assert "AAPL" in loaded
    assert len(loaded["AAPL"]) == 10


def test_extract_ticker_frame_handles_all_yfinance_layouts():
    pd = pytest.importorskip("pandas")
    idx = pd.date_range("2025-01-02", periods=3)

    # 1. Single-ticker MultiIndex (Ticker, Price) — the yfinance >= 0.2.51 regression case!
    cols_tp = pd.MultiIndex.from_tuples([
        ("AAPL", "Open"),
        ("AAPL", "High"),
        ("AAPL", "Low"),
        ("AAPL", "Close"),
        ("AAPL", "Volume"),
    ])
    raw_single_tp = pd.DataFrame(
        [[100, 102, 99, 101, 1000], [101, 103, 100, 102, 1200], [102, 104, 101, 103, 1500]],
        index=idx,
        columns=cols_tp,
    )
    df1 = fetch_data.extract_ticker_frame(raw_single_tp, "AAPL", num_tickers=1)
    assert df1 is not None
    assert list(df1.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert float(df1["Close"].iloc[-1]) == 103.0

    # 2. Single-ticker MultiIndex (Price, Ticker)
    cols_pt = pd.MultiIndex.from_tuples([
        ("Open", "AAPL"),
        ("High", "AAPL"),
        ("Low", "AAPL"),
        ("Close", "AAPL"),
        ("Volume", "AAPL"),
    ])
    raw_single_pt = pd.DataFrame(raw_single_tp.values, index=idx, columns=cols_pt)
    df2 = fetch_data.extract_ticker_frame(raw_single_pt, "AAPL", num_tickers=1)
    assert df2 is not None
    assert float(df2["Close"].iloc[-1]) == 103.0

    # 3. Single-ticker flat columns
    raw_flat = pd.DataFrame(
        {"Open": [10, 11], "High": [12, 13], "Low": [9, 10], "Close": [11, 12], "Volume": [50, 60]},
        index=idx[:2],
    )
    df3 = fetch_data.extract_ticker_frame(raw_flat, "AAPL", num_tickers=1)
    assert df3 is not None
    assert float(df3["Close"].iloc[-1]) == 12.0

    # 4. Multi-ticker MultiIndex (Ticker, Price) with NaN row for one ticker
    cols_multi = pd.MultiIndex.from_tuples([
        ("AAPL", "Open"), ("AAPL", "High"), ("AAPL", "Low"), ("AAPL", "Close"), ("AAPL", "Volume"),
        ("MSFT", "Open"), ("MSFT", "High"), ("MSFT", "Low"), ("MSFT", "Close"), ("MSFT", "Volume"),
    ])
    raw_multi = pd.DataFrame(
        [
            [100, 102, 99, 101, 1000, 200, 205, 198, 202, 500],
            [float("nan")] * 5 + [202, 208, 200, 207, 600],
        ],
        index=idx[:2],
        columns=cols_multi,
    )
    df_aapl = fetch_data.extract_ticker_frame(raw_multi, "AAPL", num_tickers=2)
    df_msft = fetch_data.extract_ticker_frame(raw_multi, "MSFT", num_tickers=2)
    assert len(df_aapl) == 1
    assert len(df_msft) == 2


def test_fetch_stock_data_params_chunking_and_cache(monkeypatch, tmp_path: Path):
    pd = pytest.importorskip("pandas")
    idx = pd.date_range("2025-01-02", periods=4)
    calls: list[dict] = []

    def fake_download(tickers, **kwargs):
        calls.append({"tickers": list(tickers), **kwargs})
        tuples = []
        data = {}
        for t in tickers:
            for col, val in [("Open", 100.0), ("High", 102.0), ("Low", 99.0), ("Close", 101.0), ("Volume", 1000.0)]:
                tuples.append((t, col))
                data[(t, col)] = [val] * len(idx)
        df = pd.DataFrame(data, index=idx)
        df.columns = pd.MultiIndex.from_tuples(tuples)
        return df

    monkeypatch.setattr(fetch_data, "yf", SimpleNamespace(download=fake_download))

    now = datetime(2026, 6, 15, 16, 30)
    res1 = fetch_data.fetch_stock_data(
        ["AAPL", "MSFT", "NVDA"],
        period_days=400,
        chunk_size=2,
        use_cache=True,
        cache_dir=tmp_path,
        now=now,
    )
    assert set(res1.keys()) == {"AAPL", "MSFT", "NVDA"}
    # Chunked into [AAPL, MSFT] and [NVDA]
    assert len(calls) == 2
    assert calls[0]["auto_adjust"] is True
    assert calls[0]["actions"] is False
    assert calls[0]["end"] == "2026-06-16"

    # Second call hits disk cache: zero additional yf.download calls!
    res2 = fetch_data.fetch_stock_data(
        ["AAPL", "MSFT", "NVDA"],
        period_days=400,
        chunk_size=2,
        use_cache=True,
        cache_dir=tmp_path,
        now=now,
    )
    assert len(calls) == 2
    assert set(res2.keys()) == {"AAPL", "MSFT", "NVDA"}


def test_fetch_fundamentals_and_error_resilience(monkeypatch):
    class FakeTicker:
        def __init__(self, sym: str):
            self.sym = sym

        @property
        def info(self):
            if self.sym == "BAD":
                raise RuntimeError("API error")
            return {
                "forwardPE": 24.56,
                "profitMargins": 0.283,
                "debtToEquity": 45.2,
            }

        @property
        def calendar(self):
            return {"Earnings Date": [date(2026, 7, 25)]}

    monkeypatch.setattr(fetch_data, "yf", SimpleNamespace(Ticker=FakeTicker))

    out = fetch_data.fetch_fundamentals(["AAPL", "BAD"], today=date(2026, 7, 10))
    assert out["AAPL"]["Forward P/E"] == 24.6
    assert out["AAPL"]["Profit Margin %"] == 28.3
    assert out["AAPL"]["Debt/Equity"] == 45.2
    assert out["AAPL"]["Next Earnings"] == "2026-07-25"
    assert out["AAPL"]["Days to Earnings"] == 15

    # Failed ticker still returns safe None fields without crashing
    assert out["BAD"]["Forward P/E"] is None
    assert out["BAD"]["Next Earnings"] is None
