"""Technical indicators with exact Wilder RMA initialization and zero-NaN edge-case bugs.

All core functions operate on plain Python sequences (so they run fast and cleanly
with or without pandas) while also offering seamless pandas.Series compatibility.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]


def _to_float_list(values: Sequence[float] | Any) -> list[float]:
    if pd is not None and isinstance(values, pd.Series):
        return [float(x) if x is not None else math.nan for x in values.tolist()]
    return [float(x) if x is not None else math.nan for x in values]


def _wrap_like(original: Any, values: list[float]) -> Any:
    if pd is not None and isinstance(original, pd.Series):
        return pd.Series(values, index=original.index, dtype="float64")
    return values


def compute_rsi_values(closes: Sequence[float], period: int = 14) -> list[float]:
    """Compute RSI using exact Wilder's RMA (SMA-seeded first `period` deltas).

    Matches TradingView's `ta.rsi(close, period)` at every bar length and avoids:
      - Imputing bar-0 NaN delta as 0.0
      - Returning NaN on flat price segments (avg_gain == avg_loss == 0 -> 50.0)
      - Division-by-zero instability on monotonic uptrends (avg_loss == 0 -> 100.0)
    """
    if period <= 0:
        raise ValueError("RSI period must be a positive integer.")

    n = len(closes)
    result = [math.nan] * n
    if n <= period:
        return result

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, n):
        c_curr = closes[i]
        c_prev = closes[i - 1]
        if not (math.isfinite(c_curr) and math.isfinite(c_prev)):
            gains.append(math.nan)
            losses.append(math.nan)
            continue
        delta = c_curr - c_prev
        gains.append(delta if delta > 0.0 else 0.0)
        losses.append(-delta if delta < 0.0 else 0.0)

    def _rsi_from_avgs(ag: float, al: float) -> float:
        if not (math.isfinite(ag) and math.isfinite(al)):
            return math.nan
        if al == 0.0 and ag == 0.0:
            return 50.0
        if al == 0.0:
            return 100.0
        if ag == 0.0:
            return 0.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    # Seed with SMA of the first `period` deltas (Wilder 1978 / TradingView RMA)
    if all(math.isfinite(g) and math.isfinite(l) for g, l in zip(gains[:period], losses[:period])):
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period
    else:
        avg_gain = math.nan
        avg_loss = math.nan

    result[period] = _rsi_from_avgs(avg_gain, avg_loss)

    for idx in range(period, len(gains)):
        g_val = gains[idx]
        l_val = losses[idx]
        if math.isfinite(avg_gain) and math.isfinite(avg_loss) and math.isfinite(g_val) and math.isfinite(l_val):
            avg_gain = (avg_gain * (period - 1) + g_val) / period
            avg_loss = (avg_loss * (period - 1) + l_val) / period
        else:
            avg_gain = math.nan
            avg_loss = math.nan
        result[idx + 1] = _rsi_from_avgs(avg_gain, avg_loss)

    return result


def compute_rsi(close: Sequence[float] | Any, period: int = 14) -> Any:
    """Compute Wilder's RSI(period). Returns a pandas.Series if passed one, else list[float]."""
    vals = compute_rsi_values(_to_float_list(close), period=period)
    return _wrap_like(close, vals)


def compute_sma_values(values: Sequence[float], window: int) -> list[float]:
    """Compute Simple Moving Average over `window` bars."""
    if window <= 0:
        raise ValueError("SMA window must be positive.")

    n = len(values)
    result = [math.nan] * n
    if n < window:
        return result

    for i in range(window - 1, n):
        slice_vals = values[i - window + 1 : i + 1]
        if all(math.isfinite(v) for v in slice_vals):
            result[i] = sum(slice_vals) / window
    return result


def compute_ema_values(values: Sequence[float], span: int) -> list[float]:
    """Compute SMA-seeded Exponential Moving Average with alpha = 2 / (span + 1)."""
    if span <= 0:
        raise ValueError("EMA span must be positive.")

    n = len(values)
    result = [math.nan] * n
    if n < span:
        return result

    # Find first contiguous window of `span` finite values (skips leading warm-up NaNs)
    start_idx: int | None = None
    for i in range(span - 1, n):
        window_slice = values[i - span + 1 : i + 1]
        if all(math.isfinite(v) for v in window_slice):
            result[i] = sum(window_slice) / span
            start_idx = i
            break

    if start_idx is None:
        return result

    alpha = 2.0 / (span + 1.0)
    prev = result[start_idx]
    for i in range(start_idx + 1, n):
        v = values[i]
        if math.isfinite(v) and math.isfinite(prev):
            prev = alpha * v + (1.0 - alpha) * prev
            result[i] = prev
        else:
            prev = math.nan
            result[i] = math.nan
    return result


def compute_atr_values(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> list[float]:
    """Compute Average True Range using Wilder's RMA (matches TradingView `ta.atr`)."""
    if period <= 0:
        raise ValueError("ATR period must be positive.")

    n = len(closes)
    if len(highs) != n or len(lows) != n:
        raise ValueError("highs, lows, and closes must have equal length.")

    result = [math.nan] * n
    if n <= period:
        return result

    tr = [math.nan] * n
    if math.isfinite(highs[0]) and math.isfinite(lows[0]):
        tr[0] = max(0.0, highs[0] - lows[0])
    for i in range(1, n):
        if not (math.isfinite(highs[i]) and math.isfinite(lows[i]) and math.isfinite(closes[i - 1])):
            tr[i] = math.nan
            continue
        hl = highs[i] - lows[i]
        hc = abs(highs[i] - closes[i - 1])
        lc = abs(lows[i] - closes[i - 1])
        tr[i] = max(hl, hc, lc)

    # Wilder seed over first `period` true ranges (bars 1..period)
    if all(math.isfinite(v) for v in tr[1 : period + 1]):
        atr = sum(tr[1 : period + 1]) / period
    else:
        atr = math.nan
    result[period] = atr

    for i in range(period + 1, n):
        if math.isfinite(atr) and math.isfinite(tr[i]):
            atr = (atr * (period - 1) + tr[i]) / period
        else:
            atr = math.nan
        result[i] = atr

    return result


def compute_bollinger_pct_b_values(
    closes: Sequence[float],
    window: int = 20,
    num_std: float = 2.0,
) -> list[float]:
    """Compute Bollinger Band %B = (Close - Lower) / (Upper - Lower).

    Uses population standard deviation (ddof=0) matching TradingView.
    Values < 0 indicate price below the lower band; > 1 indicates above upper band.
    """
    if window <= 1:
        raise ValueError("Bollinger window must be > 1.")

    n = len(closes)
    result = [math.nan] * n
    if n < window:
        return result

    for i in range(window - 1, n):
        slice_vals = closes[i - window + 1 : i + 1]
        if not all(math.isfinite(v) for v in slice_vals):
            continue
        mean = sum(slice_vals) / window
        variance = sum((v - mean) ** 2 for v in slice_vals) / window
        std = math.sqrt(variance)
        width = 2.0 * num_std * std
        if width == 0.0:
            result[i] = 0.5
        else:
            lower = mean - num_std * std
            result[i] = (closes[i] - lower) / width
    return result


def compute_macd_hist_values(
    closes: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> list[float]:
    """Compute MACD histogram (MACD line minus signal EMA)."""
    n = len(closes)
    if n < slow + signal:
        return [math.nan] * n

    ema_fast = compute_ema_values(closes, fast)
    ema_slow = compute_ema_values(closes, slow)
    macd_line = [
        (f - s) if (math.isfinite(f) and math.isfinite(s)) else math.nan
        for f, s in zip(ema_fast, ema_slow)
    ]
    signal_line = compute_ema_values(macd_line, signal)
    return [
        (m - sig) if (math.isfinite(m) and math.isfinite(sig)) else math.nan
        for m, sig in zip(macd_line, signal_line)
    ]


def compute_rvol(volumes: Sequence[float], window: int = 20) -> float:
    """Compute Relative Volume = latest volume / prior `window`-bar average volume."""
    if len(volumes) < 2:
        return 1.0
    latest = volumes[-1]
    prior = [v for v in volumes[max(0, len(volumes) - 1 - window) : -1] if math.isfinite(v) and v >= 0]
    if not prior or not math.isfinite(latest):
        return 1.0
    avg_vol = sum(prior) / len(prior)
    if avg_vol <= 0.0:
        return 1.0
    return latest / avg_vol


def compute_relative_strength(
    stock_dates: Sequence[str],
    stock_closes: Sequence[float],
    bench_dates: Sequence[str],
    bench_closes: Sequence[float],
    window: int = 20,
) -> float | None:
    """Compute date-aligned excess return (%) of a stock vs. benchmark over `window` trading bars."""
    if len(stock_dates) <= window or len(bench_dates) <= window:
        return None

    bench_map = {d: c for d, c in zip(bench_dates, bench_closes) if math.isfinite(c) and c > 0}
    aligned: list[tuple[float, float]] = []
    for d, sc in zip(stock_dates, stock_closes):
        bc = bench_map.get(d)
        if bc is not None and math.isfinite(sc) and sc > 0:
            aligned.append((sc, bc))

    if len(aligned) <= window:
        return None

    s_now, b_now = aligned[-1]
    s_prev, b_prev = aligned[-1 - window]
    stock_ret = (s_now / s_prev - 1.0) * 100.0
    bench_ret = (b_now / b_prev - 1.0) * 100.0
    return stock_ret - bench_ret
