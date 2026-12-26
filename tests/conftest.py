"""Shared fixtures and deterministic synthetic OHLCV generators for tests."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# Ensure scripts/ is importable even if pytest is invoked without pyproject pythonpath
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def make_trading_dates(n: int, start: date = date(2025, 1, 2)) -> list[str]:
    """Generate `n` weekday YYYY-MM-DD date strings."""
    dates: list[str] = []
    curr = start
    while len(dates) < n:
        if curr.weekday() < 5:
            dates.append(curr.isoformat())
        curr += timedelta(days=1)
    return dates


def make_bars_from_closes(
    closes: list[float],
    start: date = date(2025, 1, 2),
    spread_pct: float = 0.01,
    base_volume: float = 1_000_000.0,
    last_volume: float | None = None,
    intraday_high_spike: tuple[int, float] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic OHLCV bar dicts from a list of closing prices."""
    dates = make_trading_dates(len(closes), start=start)
    bars: list[dict[str, Any]] = []
    for i, (d, c) in enumerate(zip(dates, closes)):
        high = c * (1.0 + spread_pct)
        low = c * (1.0 - spread_pct)
        if intraday_high_spike is not None and i == intraday_high_spike[0]:
            high = intraday_high_spike[1]
        vol = last_volume if (last_volume is not None and i == len(closes) - 1) else base_volume
        bars.append({
            "Date": d,
            "Open": round(c, 4),
            "High": round(high, 4),
            "Low": round(low, 4),
            "Close": round(c, 4),
            "Volume": float(vol),
        })
    return bars


def make_uptrend_pullback_bars(n: int = 260) -> list[dict[str, Any]]:
    """Stock in strong uptrend above SMA200 that pulls back sharply below SMA50 then turns up."""
    closes: list[float] = []
    price = 100.0
    for i in range(n):
        if i < n - 18:
            # Steady uptrend from 100 -> ~175
            price += 0.32 + (0.4 if i % 2 == 0 else -0.15)
        elif i < n - 2:
            # Sharp 16-day pullback below SMA50 while staying above SMA200
            price -= 1.65
        else:
            # 2-day stabilization bounce
            price += 0.85
        closes.append(round(price, 2))
    return make_bars_from_closes(closes, spread_pct=0.008, base_volume=2_000_000.0, last_volume=3_600_000.0)


def make_contrarian_downtrend_bars(n: int = 260) -> list[dict[str, Any]]:
    """Stock in steep structural downtrend far below SMA50 and SMA200."""
    closes: list[float] = []
    price = 200.0
    for i in range(n):
        if i < 120:
            price += 0.05
        elif i < n - 20:
            price -= 0.45
        else:
            price -= 1.40
        closes.append(round(max(20.0, price), 2))
    return make_bars_from_closes(closes, spread_pct=0.012, base_volume=1_500_000.0, last_volume=4_500_000.0)


def make_healthy_uptrend_bars(n: int = 260) -> list[dict[str, Any]]:
    """Steady rallying stock with no dip signal (high RSI, above SMA50 and SMA200)."""
    closes = [round(100.0 + i * 0.25 + (0.5 if i % 3 == 0 else -0.1), 2) for i in range(n)]
    return make_bars_from_closes(closes, spread_pct=0.006, base_volume=1_000_000.0)


def make_voo_bars(n: int = 260) -> list[dict[str, Any]]:
    """Calm upward-drifting VOO benchmark series."""
    closes = [round(450.0 + i * 0.18 + (0.3 if i % 2 == 0 else -0.15), 2) for i in range(n)]
    return make_bars_from_closes(closes, spread_pct=0.005, base_volume=5_000_000.0)
