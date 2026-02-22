---
name: stock-dip-finder
description: Screen top S&P 500 stocks for oversold dip buying opportunities using RSI and moving average analysis
triggers:
  - find stock dips
  - stock screener
  - oversold stocks
  - RSI screener
  - dip buying opportunities
  - which stocks are oversold
  - stock dip finder
---

# Stock Dip Finder

Screens the top ~100 S&P 500 stocks (by index weight) plus VOO ETF for oversold dip opportunities using RSI(14) and moving average analysis.

## Setup (first run only)

Check if the virtual environment exists, and create it if needed:

```bash
test -d /home/anik/Projects/claude-skills/skills/stock-dip-finder/.venv || python3 -m venv /home/anik/Projects/claude-skills/skills/stock-dip-finder/.venv
/home/anik/Projects/claude-skills/skills/stock-dip-finder/.venv/bin/pip install -q yfinance pandas numpy openpyxl
```

## Running the screener

Always use `--top 50` to ensure all STRONG and MODERATE signals are shown in the terminal (there are rarely more than 50):

```bash
/home/anik/Projects/claude-skills/skills/stock-dip-finder/.venv/bin/python /home/anik/Projects/claude-skills/skills/stock-dip-finder/scripts/analyze_dips.py --top 50
```

### Useful flags

- `--top N` — Show top N dip candidates (default: 20)
- `--all` — Show all stocks including those with no dip signal
- `--rsi-threshold VALUE` — Only show stocks with RSI below this value (e.g., `--rsi-threshold 40`)
- `--period DAYS` — Days of historical data to fetch (default: 365)
- `--output PATH` — Custom CSV output path

## Interpreting results

- **Dip Score** (0-100): Higher = stronger dip signal. Combines RSI oversold level, distance below 50-day MA, and distance below 200-day MA.
- **Signal levels**: STRONG (>=70), MODERATE (>=40), WEAK (>=20), NONE (<20)
- **RSI < 30**: Oversold territory. RSI < 20 is deeply oversold.
- **% Below SMA50/SMA200**: How far the price has fallen below its moving averages.

## Follow-up analysis

After identifying candidates, drill into individual stocks for more detail:

```python
import yfinance as yf
ticker = yf.Ticker("SYMBOL")
print(ticker.info)  # Fundamentals
print(ticker.recommendations)  # Analyst ratings
```

## Output

Results are saved to `output/dips_YYYYMMDD.xlsx`.

## Reference

See `references/rsi-strategy.md` for details on the RSI calculation, scoring formula, and strategy limitations.

## Disclaimer

This tool is for educational/screening purposes only. It does not constitute financial advice. Always do your own research before making investment decisions.
