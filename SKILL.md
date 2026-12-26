---
name: stock-dip-finder
description: Screen top S&P 500 stocks for oversold dip buying opportunities using volatility-adjusted Pullback vs. Contrarian analysis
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

Screens the top 100 S&P 500 stocks (by index weight, with GICS sectors) or custom watchlists against the `VOO` market benchmark for oversold dip opportunities using TradingView-matched Wilder RSI(14), Connors RSI(2), ATR(14)-normalized moving-average distances, Bollinger Band %B, MACD stabilization cues, RVOL, and Relative Strength vs. `VOO`.

## Setup (first run only)

From the skill/repository root directory:

```bash
test -d .venv || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
```

## Running the screener

Use `--top 50` to inspect all STRONG and MODERATE signals in the terminal:

```bash
.venv/bin/python scripts/analyze_dips.py --top 50
```

Focus strictly on healthy pullbacks in an uptrend (`Price >= SMA200`) with fundamentals & next earnings dates:

```bash
.venv/bin/python scripts/analyze_dips.py --mode pullback --top 20 --enrich
```

### Useful flags

- `--top N` — Show top N dip candidates (default: 20; also applies when `--rsi-threshold` is set)
- `--all` — Show all matching stocks, including NONE signals
- `--mode all|pullback|contrarian` — Separate uptrend pullbacks (`pullback`) from below-SMA200 deep oversold reversals (`contrarian`)
- `--sector NAME` — Filter by GICS sector (case-insensitive, e.g., `--sector Tech`, `--sector Healthcare`)
- `--list-sectors` — List available GICS sectors and exit
- `--rsi-threshold VALUE` — Only show stocks with RSI(14) strictly below this value (e.g., `--rsi-threshold 35`)
- `--period DAYS` — Calendar days of historical data to fetch (default: 400)
- `--tickers SYMBOLS` — Screen custom tickers (e.g., `--tickers AAPL,MSFT,NVDA`)
- `--watchlist PATH` — Load tickers from a `.txt` or `.csv` file
- `--universe top100|sp500` — Screen default top-100 or full S&P 500
- `--enrich` — Fetch Forward P/E, Profit Margin, Debt/Equity, and Next Earnings Date for top displayed candidates
- `--format table|json|csv` — Terminal stdout format (default: `table`)
- `--output PATH` — Custom output path (auto-detects `.xlsx`, `.csv`, or `.json` by extension; auto-creates parent directories)
- `--no-export` — Skip writing output file
- `--refresh` / `--no-cache` — Bypass or disable the local 60-minute OHLCV disk cache

## Backtesting

Evaluate historical 5D / 20D / 60D forward returns, win rates, excess return vs. `VOO`, and max drawdown across signal tiers:

```bash
.venv/bin/python scripts/backtest.py --period 1095 --cooldown 10
```

## Interpreting results

- **Dip Type**: `PULLBACK` = short-term dip inside an uptrend (`Price >= SMA200`, or testing rising SMA200 support); `CONTRARIAN` = deep oversold stock below `SMA200` (higher falling-knife risk).
- **Dip Score (0–100)**: Volatility-adjusted using ATR(14) and Bollinger `%B` so high-beta names do not crowd out low-volatility blue chips.
- **Signal levels**: `STRONG` (≥ 70), `MODERATE` (≥ 40), `WEAK` (≥ 20), `NONE` (< 20).
- **Turn (`↑` / `↓`)**: Indicates whether RSI(14) over 3 days or the MACD histogram is turning up (`↑`, stabilizing) vs. still falling (`↓`).
- **RS20**: 20-day excess return vs. `VOO` (distinguishes broad market dips from stock-specific blowups).

## Output

By default, results are saved to `output/dips_YYYYMMDD.xlsx` (styled multi-sheet workbook with `Dip Analysis` / `Filtered Dips` and `Market Summary` tabs). Passing `--output path.csv` or `--output path.json` exports CSV or JSON instead.

## Reference

See `references/rsi-strategy.md` for indicator math, volatility-adjusted scoring details, and strategy limitations.

## Disclaimer

This tool is for educational/screening purposes only. It does not constitute financial advice. Always do your own research before making investment decisions.
