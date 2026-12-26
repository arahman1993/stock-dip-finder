"""Tests for exact Wilder RSI, SMA, EMA, ATR, Bollinger %B, MACD, RVOL, and Relative Strength."""

from __future__ import annotations

import math

import pytest

from indicators import (
    compute_atr_values,
    compute_bollinger_pct_b_values,
    compute_ema_values,
    compute_macd_hist_values,
    compute_relative_strength,
    compute_rsi,
    compute_rsi_values,
    compute_rvol,
    compute_sma_values,
)


def test_wilder_rsi_exact_seed_and_smoothing():
    # Classic Wilder (1978) / TradingView exact RMA verification
    closes = [
        44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
        45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00,
        46.03, 46.41, 46.22, 45.64,
    ]
    rsi = compute_rsi_values(closes, period=14)
    # First 14 entries (indices 0..13) are NaN; bar 14 is first seeded value
    assert all(math.isnan(v) for v in rsi[:14])
    assert rsi[14] == pytest.approx(70.4641, abs=1e-3)
    assert rsi[15] == pytest.approx(66.2496, abs=1e-3)
    assert rsi[18] == pytest.approx(66.2947, abs=1e-3)
    assert rsi[19] == pytest.approx(57.9150, abs=1e-3)


def test_rsi_edge_cases_no_nan():
    # Monotonic rise -> 100.0
    up = [float(10 + i) for i in range(30)]
    rsi_up = compute_rsi_values(up, period=14)
    assert rsi_up[-1] == 100.0

    # Monotonic fall -> 0.0
    down = [float(100 - i) for i in range(30)]
    rsi_down = compute_rsi_values(down, period=14)
    assert rsi_down[-1] == 0.0

    # Flat/halted prices -> 50.0 (never NaN!)
    flat = [100.0] * 30
    rsi_flat = compute_rsi_values(flat, period=14)
    assert rsi_flat[-1] == 50.0
    assert math.isfinite(rsi_flat[-1])

    # Too short -> all NaN
    short = [100.0, 101.0, 102.0]
    assert all(math.isnan(v) for v in compute_rsi_values(short, period=14))

    with pytest.raises(ValueError):
        compute_rsi_values(up, period=0)


def test_rsi_pandas_series_compatibility():
    pd = pytest.importorskip("pandas")
    s = pd.Series([float(100 + i) for i in range(30)], index=pd.date_range("2025-01-01", periods=30))
    out = compute_rsi(s, period=14)
    assert isinstance(out, pd.Series)
    assert list(out.index) == list(s.index)
    assert out.iloc[-1] == 100.0


def test_sma_and_ema():
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    sma = compute_sma_values(vals, 3)
    assert math.isnan(sma[0]) and math.isnan(sma[1])
    assert sma[2:] == [20.0, 30.0, 40.0]

    ema = compute_ema_values(vals, 3)
    assert math.isnan(ema[0]) and math.isnan(ema[1])
    assert ema[2] == pytest.approx(20.0)
    # alpha = 2/(3+1) = 0.5 -> 0.5*40 + 0.5*20 = 30; 0.5*50 + 0.5*30 = 40
    assert ema[3] == pytest.approx(30.0)
    assert ema[4] == pytest.approx(40.0)


def test_atr_captures_gaps():
    # Flat intraday bars, then a big overnight gap on bar 15
    n = 20
    closes = [100.0] * 15 + [110.0] * 5
    highs = [c + 1.0 for c in closes]
    lows = [c - 1.0 for c in closes]
    atr = compute_atr_values(highs, lows, closes, period=14)
    # Before gap (bar 14): every TR is 2.0
    assert atr[14] == pytest.approx(2.0)
    # On bar 15: High=111, prev Close=100 -> TR = 11.0 -> ATR = (2*13 + 11)/14
    assert atr[15] == pytest.approx((2.0 * 13 + 11.0) / 14.0)


def test_bollinger_pct_b():
    flat = [50.0] * 25
    assert compute_bollinger_pct_b_values(flat, window=20)[-1] == pytest.approx(0.5)

    # Normal oscillation then sharp drop below lower 2-sigma band
    series = [100.0 + (1.0 if i % 2 == 0 else -1.0) for i in range(24)] + [90.0]
    pct_b = compute_bollinger_pct_b_values(series, window=20)[-1]
    assert pct_b < 0.0


def test_macd_histogram_turns_positive_on_recovery():
    # Decline followed by fresh 4-bar recovery should produce rising MACD histogram slope
    closes = [100.0 - i * 0.5 for i in range(40)] + [81.5, 83.0, 84.5, 86.0]
    hist = compute_macd_hist_values(closes)
    assert math.isfinite(hist[-1]) and math.isfinite(hist[-2])
    assert hist[-1] > hist[-2]
    assert hist[-1] > 0.0


def test_rvol_excludes_current_bar_from_baseline():
    # 20 baseline days at 1000 vol, today at 3000 -> RVOL must be exact 3.0, not diluted
    vols = [1000.0] * 20 + [3000.0]
    assert compute_rvol(vols, window=20) == pytest.approx(3.0)
    assert compute_rvol([0.0] * 10, window=5) == 1.0


def test_relative_strength_date_alignment():
    # Stock drops 5% while VOO rises 5% over 5 bars (with an extra holiday bar in VOO)
    s_dates = [f"2025-01-0{i}" for i in range(1, 7)]
    s_closes = [100.0, 99.0, 98.0, 97.0, 96.0, 95.0]
    b_dates = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05", "2025-01-06", "2025-01-07"]
    b_closes = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0]
    rs = compute_relative_strength(s_dates, s_closes, b_dates, b_closes, window=5)
    assert rs == pytest.approx(-10.0)


def test_non_finite_data_propagates_nan_in_rsi_ema_and_atr():
    # A NaN gap in the middle of prices must propagate NaN rather than masquerade as a 0-move bar
    closes = [100.0 + i for i in range(20)] + [math.nan] + [125.0 + i for i in range(5)]
    rsi = compute_rsi_values(closes, period=14)
    assert math.isfinite(rsi[19])
    assert math.isnan(rsi[20])
    assert math.isnan(rsi[-1])

    ema = compute_ema_values(closes, span=5)
    assert math.isfinite(ema[19])
    assert math.isnan(ema[20])
    assert math.isnan(ema[-1])

    highs = [c + 1.0 if math.isfinite(c) else math.nan for c in closes]
    lows = [c - 1.0 if math.isfinite(c) else math.nan for c in closes]
    atr = compute_atr_values(highs, lows, closes, period=14)
    assert math.isfinite(atr[19])
    assert math.isnan(atr[20])
    assert math.isnan(atr[-1])

