"""Tests for dual-mode volatility-adjusted dip scoring and NaN safety."""

from __future__ import annotations

import math

import pytest

from scoring import (
    classify_signal,
    compute_contrarian_score,
    compute_dip_score,
    compute_pullback_score,
    score_stock,
)


def test_nan_and_inf_never_score_points():
    # Regression test for original max(0, min(40, nan)) == 40.0 bug!
    assert compute_dip_score(math.nan, 10.0, 15.0) == 0.0
    assert compute_dip_score(15.0, math.nan, 15.0) == 0.0
    assert compute_dip_score(15.0, 10.0, math.inf) == 0.0
    assert classify_signal(math.nan) == "NONE"

    res = score_stock(
        current_price=100.0,
        sma50=110.0,
        sma200=120.0,
        atr14=2.0,
        rsi14=math.nan,
        rsi2=5.0,
        bollinger_pct_b=-0.2,
    )
    assert res.dip_score == 0.0
    assert res.signal == "NONE"


def test_classify_signal_boundaries():
    assert classify_signal(70.0) == "STRONG"
    assert classify_signal(69.9) == "MODERATE"
    assert classify_signal(40.0) == "MODERATE"
    assert classify_signal(39.9) == "WEAK"
    assert classify_signal(20.0) == "WEAK"
    assert classify_signal(19.9) == "NONE"
    assert classify_signal(0.0) == "NONE"


def test_pullback_vs_contrarian_separation():
    # Healthy uptrend pullback: Price > SMA200, below SMA50, oversold RSI, stabilizing
    pb = score_stock(
        current_price=110.0,
        sma50=118.0,
        sma200=100.0,
        atr14=2.5,
        rsi14=26.0,
        rsi2=8.0,
        bollinger_pct_b=-0.10,
        sma200_rising=True,
        rsi_3d_delta=2.0,
        macd_hist_delta=0.2,
        mode="all",
    )
    assert pb.trend == "UPTREND"
    assert pb.dip_type == "PULLBACK"
    assert pb.contrarian_score == 0.0
    assert pb.pullback_score >= 70.0
    assert pb.signal == "STRONG"
    assert pb.stabilizing is True

    # Deep contrarian downtrend: far below SMA50 & SMA200
    ct = score_stock(
        current_price=70.0,
        sma50=85.0,
        sma200=100.0,
        atr14=3.0,
        rsi14=18.0,
        rsi2=4.0,
        bollinger_pct_b=-0.30,
        sma200_rising=False,
        rsi_3d_delta=1.5,
        macd_hist_delta=0.1,
        mode="all",
    )
    assert ct.trend == "DOWNTREND"
    assert ct.dip_type == "CONTRARIAN"
    assert ct.pullback_score == 0.0
    assert ct.contrarian_score >= 70.0
    assert ct.signal == "STRONG"


def test_near_sma200_support_requires_rising_sma200_for_pullback():
    # -1.5% below RISING SMA200 qualifies for pullback support test
    rising_score = compute_pullback_score(
        rsi14=28.0,
        rsi2=10.0,
        atr_below_sma50=2.0,
        bollinger_pct_b=0.0,
        pct_vs_sma200=-1.5,
        sma200_rising=True,
    )
    assert rising_score > 40.0

    # -1.5% below FALLING SMA200 does NOT qualify for pullback
    falling_score = compute_pullback_score(
        rsi14=28.0,
        rsi2=10.0,
        atr_below_sma50=2.0,
        bollinger_pct_b=0.0,
        pct_vs_sma200=-1.5,
        sma200_rising=False,
    )
    assert falling_score == 0.0


def test_volatility_normalization_prevents_high_beta_bias():
    # Both stocks are 5% below SMA50 with identical RSI, but KO has low ATR (1%) vs TSLA high ATR (5%)
    low_vol = score_stock(
        current_price=95.0,
        sma50=100.0,
        sma200=90.0,
        atr14=1.0,  # 5 ATR below SMA50!
        rsi14=32.0,
        rsi2=15.0,
        bollinger_pct_b=0.10,
        mode="pullback",
    )
    high_vol = score_stock(
        current_price=95.0,
        sma50=100.0,
        sma200=90.0,
        atr14=5.0,  # Only 1 ATR below SMA50
        rsi14=32.0,
        rsi2=15.0,
        bollinger_pct_b=0.10,
        mode="pullback",
    )
    assert low_vol.pullback_score > high_vol.pullback_score + 10.0


def test_stabilization_bonus_not_awarded_when_not_oversold():
    # Healthy non-oversold stock turning up should NOT get free 15 points
    score = compute_pullback_score(
        rsi14=55.0,
        rsi2=60.0,
        atr_below_sma50=0.0,
        bollinger_pct_b=0.75,
        pct_vs_sma200=10.0,
        rsi_3d_delta=5.0,
        macd_hist_delta=1.0,
    )
    assert score == 0.0


def test_invalid_mode_raises():
    with pytest.raises(ValueError):
        score_stock(100, 100, 100, 2, 30, 10, 0.2, mode="invalid")
