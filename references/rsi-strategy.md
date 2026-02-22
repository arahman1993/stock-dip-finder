# RSI Dip-Buying Strategy Reference

## RSI (Relative Strength Index)

RSI is a momentum oscillator developed by J. Welles Wilder Jr. that measures the speed and magnitude of recent price changes to evaluate overbought or oversold conditions.

### Wilder's Smoothing

This implementation uses Wilder's original smoothing method (exponential moving average with `alpha = 1/period`), which matches professional platforms like TradingView:

```
delta = close.diff()
gains = max(delta, 0)
losses = max(-delta, 0)
avg_gain = EWM(gains, alpha=1/14)
avg_loss = EWM(losses, alpha=1/14)
RS = avg_gain / avg_loss
RSI = 100 - 100 / (1 + RS)
```

### Interpretation

| RSI Range | Condition | Meaning |
|-----------|-----------|---------|
| > 70      | Overbought | Stock may be overvalued, potential pullback |
| 30-70     | Neutral | Normal trading range |
| < 30      | Oversold | Stock may be undervalued, potential bounce |
| < 20      | Deeply oversold | Strong dip signal, but verify fundamentals |

## Moving Average Context

RSI works best when combined with moving average analysis:

- **Price below SMA50**: Short-term downtrend — momentum is bearish
- **Price below SMA200**: Long-term downtrend — "death cross" territory
- **Price below both**: Double confirmation of weakness, stronger dip signal

## Dip Score Components

| Component | Max Points | Trigger |
|-----------|-----------|---------|
| RSI(14)   | 40 pts    | Scales linearly as RSI drops from 30 to 10 |
| SMA50     | 30 pts    | Scales with % below 50-day MA (max at 10%) |
| SMA200    | 30 pts    | Scales with % below 200-day MA (max at 15%) |

## Limitations

- RSI can stay oversold for extended periods in strong downtrends
- Low RSI alone does NOT mean "buy" — always check fundamentals
- Moving averages are lagging indicators
- This tool is for screening, not financial advice
- Consider volume, news catalysts, and sector rotation before acting
- Stocks can always go lower — "catching a falling knife" is risky
