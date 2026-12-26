"""Volatility-adjusted, dual-mode dip scoring engine (Pullback vs. Contrarian)."""

from __future__ import annotations

import math
from dataclasses import dataclass

VALID_MODES = ("all", "pullback", "contrarian")


def _clamp(value: float, lo: float, hi: float) -> float:
    """Clamp a finite float to [lo, hi]; returns `lo` safely on NaN or non-finite inputs."""
    if value is None or not math.isfinite(value):
        return lo
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _is_finite(*values: float | None) -> bool:
    return all(v is not None and math.isfinite(v) for v in values)


@dataclass(frozen=True)
class DipScoreResult:
    """Structured output from the dual-mode volatility-adjusted scoring model."""

    trend: str  # "UPTREND" or "DOWNTREND"
    dip_type: str  # "PULLBACK" or "CONTRARIAN"
    pullback_score: float
    contrarian_score: float
    dip_score: float
    signal: str  # "STRONG", "MODERATE", "WEAK", "NONE"
    stabilizing: bool


def classify_signal(score: float) -> str:
    """Classify a 0-100 dip score into STRONG, MODERATE, WEAK, or NONE."""
    if not _is_finite(score):
        return "NONE"
    if score >= 70.0:
        return "STRONG"
    if score >= 40.0:
        return "MODERATE"
    if score >= 20.0:
        return "WEAK"
    return "NONE"


def compute_dip_score(rsi: float, pct_below_sma50: float, pct_below_sma200: float) -> float:
    """Legacy 0-100 dip score preserved for backwards compatibility (NaN-safe).

    Components:
        RSI (0-40 pts):    Linear scale as RSI drops from 30 to 10.
        SMA50 (0-30 pts):  Linear scale from 0% to 10% below 50-day MA.
        SMA200 (0-30 pts): Linear scale from 0% to 15% below 200-day MA.
    """
    if not _is_finite(rsi, pct_below_sma50, pct_below_sma200):
        return 0.0

    rsi_score = _clamp((30.0 - rsi) * (40.0 / 20.0), 0.0, 40.0)
    sma50_score = _clamp(pct_below_sma50 * (30.0 / 10.0), 0.0, 30.0)
    sma200_score = _clamp(pct_below_sma200 * (30.0 / 15.0), 0.0, 30.0)
    return round(rsi_score + sma50_score + sma200_score, 1)


def compute_pullback_score(
    rsi14: float,
    rsi2: float,
    atr_below_sma50: float,
    bollinger_pct_b: float,
    pct_vs_sma200: float,
    sma200_rising: bool = True,
    rsi_3d_delta: float = 0.0,
    macd_hist_delta: float = 0.0,
) -> float:
    """Score a short-term pullback within a healthy long-term uptrend (0-100).

    Eligible when price is above SMA200 (or testing a rising SMA200 within -2%).
    Components:
        - RSI(14) oversold (0-35 pts): linear as RSI(14) drops from 42 -> 22.
        - Volatility-normalized pullback depth (0-35 pts):
            * ATR distance below SMA50: 0 -> 3.0 ATR (0-20 pts)
            * Bollinger Band %B: 0.25 -> -0.15 (0-15 pts)
        - Short-term exhaustion & stabilization (0-30 pts):
            * Connors RSI(2): 25 -> 5 (0-15 pts)
            * Turn / stabilization cue (0-15 pts): awarded only when pulled back
              (base >= 15 pts); +10 if RSI(14) turning up over 3d, +5 if MACD hist rising.
    """
    if not _is_finite(rsi14, rsi2, atr_below_sma50, bollinger_pct_b, pct_vs_sma200):
        return 0.0

    # Uptrend gate: above SMA200, or within 2% support test of a rising SMA200
    in_uptrend = pct_vs_sma200 >= 0.0 or (pct_vs_sma200 >= -2.0 and sma200_rising)
    if not in_uptrend:
        return 0.0

    rsi14_pts = _clamp((42.0 - rsi14) * (35.0 / 20.0), 0.0, 35.0)
    atr50_pts = _clamp(atr_below_sma50 * (20.0 / 3.0), 0.0, 20.0)
    bb_pts = _clamp((0.25 - bollinger_pct_b) * (15.0 / 0.40), 0.0, 15.0)
    rsi2_pts = _clamp((25.0 - rsi2) * (15.0 / 20.0), 0.0, 15.0)

    base = rsi14_pts + atr50_pts + bb_pts + rsi2_pts
    turn_pts = 0.0
    if base >= 15.0 and _is_finite(rsi_3d_delta) and rsi_3d_delta > 0.0:
        turn_pts += 10.0
        if _is_finite(macd_hist_delta) and macd_hist_delta > 0.0:
            turn_pts += 5.0

    return round(_clamp(base + turn_pts, 0.0, 100.0), 1)


def compute_contrarian_score(
    rsi14: float,
    atr_below_sma50: float,
    atr_below_sma200: float,
    pct_vs_sma200: float,
    rsi_3d_delta: float = 0.0,
    macd_hist_delta: float = 0.0,
) -> float:
    """Score a deep oversold contrarian setup below SMA200 (0-100).

    Eligible when price is below SMA200 (`pct_vs_sma200 < 0`). Uses ATR-normalized
    distances so high-beta stocks do not dominate low-volatility blue chips.
    Components:
        - RSI(14) deep oversold (0-35 pts): linear as RSI(14) drops from 35 -> 15.
        - ATR distance below SMA50 (0-25 pts): 0 -> 4.0 ATR.
        - ATR distance below SMA200 (0-25 pts): 0 -> 6.0 ATR.
        - Stabilization cue (0-15 pts): awarded only when base >= 15 pts and RSI
          is turning up (`rsi_3d_delta > 0`); +10 for RSI turn, +5 if MACD hist also rising.
    """
    if not _is_finite(rsi14, atr_below_sma50, atr_below_sma200, pct_vs_sma200):
        return 0.0

    if pct_vs_sma200 >= 0.0:
        return 0.0

    rsi_pts = _clamp((35.0 - rsi14) * (35.0 / 20.0), 0.0, 35.0)
    atr50_pts = _clamp(atr_below_sma50 * (25.0 / 4.0), 0.0, 25.0)
    atr200_pts = _clamp(atr_below_sma200 * (25.0 / 6.0), 0.0, 25.0)

    base = rsi_pts + atr50_pts + atr200_pts
    turn_pts = 0.0
    if base >= 15.0 and _is_finite(rsi_3d_delta) and rsi_3d_delta > 0.0:
        turn_pts += 10.0
        if _is_finite(macd_hist_delta) and macd_hist_delta > 0.0:
            turn_pts += 5.0

    return round(_clamp(base + turn_pts, 0.0, 100.0), 1)


def score_stock(
    current_price: float,
    sma50: float,
    sma200: float,
    atr14: float,
    rsi14: float,
    rsi2: float,
    bollinger_pct_b: float,
    sma200_rising: bool = True,
    rsi_3d_delta: float = 0.0,
    macd_hist_delta: float = 0.0,
    mode: str = "all",
) -> DipScoreResult:
    """Evaluate a stock under the dual-mode volatility-adjusted dip framework."""
    if mode not in VALID_MODES:
        raise ValueError(f"Invalid mode {mode!r}; expected one of {VALID_MODES}.")

    if not _is_finite(current_price, sma50, sma200, atr14, rsi14, rsi2, bollinger_pct_b) or current_price <= 0 or sma200 <= 0 or sma50 <= 0:
        return DipScoreResult(
            trend="DOWNTREND",
            dip_type="CONTRARIAN",
            pullback_score=0.0,
            contrarian_score=0.0,
            dip_score=0.0,
            signal="NONE",
            stabilizing=False,
        )

    pct_vs_sma200 = (current_price - sma200) / sma200 * 100.0
    # Floor ATR at 0.5% of price to prevent division explosion on nearly flat series
    atr_safe = max(atr14, current_price * 0.005)
    atr_below_sma50 = max(0.0, (sma50 - current_price) / atr_safe)
    atr_below_sma200 = max(0.0, (sma200 - current_price) / atr_safe)

    trend = "UPTREND" if pct_vs_sma200 >= 0.0 else "DOWNTREND"

    pb_score = compute_pullback_score(
        rsi14=rsi14,
        rsi2=rsi2,
        atr_below_sma50=atr_below_sma50,
        bollinger_pct_b=bollinger_pct_b,
        pct_vs_sma200=pct_vs_sma200,
        sma200_rising=sma200_rising,
        rsi_3d_delta=rsi_3d_delta,
        macd_hist_delta=macd_hist_delta,
    )
    ct_score = compute_contrarian_score(
        rsi14=rsi14,
        atr_below_sma50=atr_below_sma50,
        atr_below_sma200=atr_below_sma200,
        pct_vs_sma200=pct_vs_sma200,
        rsi_3d_delta=rsi_3d_delta,
        macd_hist_delta=macd_hist_delta,
    )

    if mode == "pullback":
        active_score = pb_score
        dip_type = "PULLBACK"
    elif mode == "contrarian":
        active_score = ct_score
        dip_type = "CONTRARIAN"
    else:
        if trend == "UPTREND":
            active_score = pb_score
            dip_type = "PULLBACK"
        elif pb_score > ct_score:
            active_score = pb_score
            dip_type = "PULLBACK"
        else:
            active_score = ct_score
            dip_type = "CONTRARIAN"

    stabilizing = bool(_is_finite(rsi_3d_delta) and rsi_3d_delta > 0.0)

    return DipScoreResult(
        trend=trend,
        dip_type=dip_type,
        pullback_score=pb_score,
        contrarian_score=ct_score,
        dip_score=active_score,
        signal=classify_signal(active_score),
        stabilizing=stabilizing,
    )
