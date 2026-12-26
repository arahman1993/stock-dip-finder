# Dip-Buying Strategy & Quantitative Reference

## 1. RSI (Relative Strength Index) — Exact Wilder's RMA

RSI is a momentum oscillator developed by J. Welles Wilder Jr. (1978). This implementation uses Wilder's exact **SMA-seeded RMA** (matching TradingView's `ta.rsi(close, period)` across all history lengths):

1. Compute bar-to-bar changes $\Delta_t = C_t - C_{t-1}$ for $t \ge 1$ (without imputing bar 0 as `0.0`).
2. Split into gains $G_t = \max(\Delta_t, 0)$ and losses $L_t = \max(-\Delta_t, 0)$.
3. Seed the initial averages at bar $p$ (`period = 14`) with the simple mean of the first $p$ gains/losses:
   $$\overline{G}_p = \frac{1}{p}\sum_{i=1}^{p} G_i, \qquad \overline{L}_p = \frac{1}{p}\sum_{i=1}^{p} L_i$$
4. Smooth recursively for $t > p$:
   $$\overline{G}_t = \frac{(p - 1)\overline{G}_{t-1} + G_t}{p}, \qquad \overline{L}_t = \frac{(p - 1)\overline{L}_{t-1} + L_t}{p}$$
5. Handle edge cases explicitly:
   - $\overline{G}_t = 0$ and $\overline{L}_t = 0$ (flat/halted stock) $\Rightarrow \text{RSI} = 50.0$
   - $\overline{L}_t = 0$ and $\overline{G}_t > 0$ (monotonic rally) $\Rightarrow \text{RSI} = 100.0$
   - Otherwise $\text{RS}_t = \overline{G}_t / \overline{L}_t$ and $\text{RSI}_t = 100 - \frac{100}{1 + \text{RS}_t}$.

We also compute **Connors RSI(2)** to detect sharp 2-to-3-day short-term flushes inside broader uptrends.

## 2. Moving Average & Trend Context

- **Price above SMA200 (`UPTREND`)**: Long-term trend is constructive; short-term pullbacks below SMA50 or the lower Bollinger Band historically exhibit higher mean-reversion win rates.
- **Price below SMA200 (`DOWNTREND`)**: Long-term trend is bearish. (Note: a **"death cross"** specifically refers to **SMA50 crossing below SMA200**, not merely price trading below SMA200.)
- **52-Week High**: Computed from trailing 252 trading bars of **intraday `High`** (not `Close`) so drawdowns reflect true peak-to-trough declines.

## 3. Why Volatility-Adjusted Dual-Mode Scoring?

Raw percentage thresholds below moving averages suffer from two classic pitfalls:
1. **Falling-knife bias**: Rewarding deep distance below SMA200 more than uptrend pullbacks prioritizes structurally impaired stocks over healthy dips.
2. **High-beta distortion**: A `-10%` move below SMA50 is a rare ~3σ dislocation for a low-volatility defensive blue chip (`KO`, `PG`), but routine noise for high-volatility names (`TSLA`, `NVDA`).

To address both, v2 normalizes MA distances by **ATR(14)** (Wilder's Average True Range, floored at 0.5% of price) and **Bollinger Band `%B`** (20-day, 2σ population std), and separates setups into two distinct scores:

### Pullback-in-Uptrend (`PULLBACK`, eligible when `Price >= SMA200` or within `-2%` of rising `SMA200`)

| Component | Max Points | Scaling |
|-----------|------------|---------|
| RSI(14) | 35 pts | Linear as RSI(14) drops `42 → 22` |
| ATR Below SMA50 | 20 pts | Linear from `0 → 3.0 ATR(14)` below `SMA50` |
| Bollinger `%B` | 15 pts | Linear as `%B` drops `0.25 → -0.15` |
| Connors RSI(2) | 15 pts | Linear as RSI(2) drops `25 → 5` |
| Stabilization Turn | 15 pts | `+10` if 3-day RSI delta `> 0`, `+5` if MACD histogram rising (requires base ≥ 15) |

### Contrarian Reversal (`CONTRARIAN`, eligible when `Price < SMA200`)

| Component | Max Points | Scaling |
|-----------|------------|---------|
| RSI(14) | 35 pts | Linear as RSI(14) drops `35 → 15` |
| ATR Below SMA50 | 25 pts | Linear from `0 → 4.0 ATR(14)` below `SMA50` |
| ATR Below SMA200 | 25 pts | Linear from `0 → 6.0 ATR(14)` below `SMA200` |
| Stabilization Turn | 15 pts | `+10` if 3-day RSI delta `> 0`, `+5` if MACD histogram rising (requires base ≥ 15) |

## 4. Orthogonal Confirmation Metrics

- **Relative Volume (`RVOL`)**: Today's volume divided by the prior 20-day average volume (excluding today so spikes don't dilute the baseline). High RVOL (`> 1.5x–2.0x`) on a selloff can signal capitulation or an earnings shock.
- **Relative Strength vs. `VOO` (`RS 20D` / `RS 60D`)**: Date-aligned excess return over the S&P 500 ETF (`VOO`). Helps separate broad macro selloffs from idiosyncratic company-specific problems.
- **Stabilization (`↑` / `↓`)**: Flags whether momentum is starting to turn upward (`RSI 3D delta > 0` or `MACD histogram delta > 0`) vs. still falling vertically.
- **Fundamentals & Earnings (`--enrich`)**: Checks `Forward P/E`, `Profit Margin`, `Debt/Equity`, and `Next Earnings Date` on top candidates to avoid binary pre-earnings gaps or broken fundamentals.

## 5. Historical Validation (`scripts/backtest.py`)

Run `python scripts/backtest.py` to test signal expectancy causally across historical data (deduplicated with a configurable cooldown window) and inspect forward 5D / 20D / 60D returns, win rate, alpha vs. `VOO`, and average intra-window max drawdown.

## 6. Limitations

- Technical indicators cannot predict sudden fundamental shocks (fraud, regulatory rulings, earnings misses, guidance cuts).
- RSI can remain oversold for weeks in secular downtrends—always check `--mode pullback` vs. `CONTRARIAN` labels and review earnings dates.
- Moving averages and ATR are lagging indicators.
- Backtests on current S&P 500 constituents carry survivorship bias; treat historical metrics as directional diagnostics rather than guaranteed future returns.
- This tool is for educational and screening purposes only, not financial advice.
