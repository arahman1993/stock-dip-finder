# Stock Dip Finder 📊

A Python stock screener and walk-forward backtester that identifies oversold dip-buying opportunities in S&P 500 stocks (or custom watchlists) using **volatility-adjusted, dual-mode technical analysis** against the `VOO` benchmark.

## Features

- **Refreshed 100-stock S&P 500 universe + GICS sectors**: Single share class per company (`GOOGL` only, updated symbols including `MRSH` and `FISV`), with `VOO` tracked separately as the market benchmark. Also supports `--universe sp500`, `--tickers`, and `--watchlist`.
- **Dual-mode dip scoring (`--mode pullback | contrarian | all`)**:
  - **Pullback-in-Uptrend (`PULLBACK`)**: Rewards short-term oversold dips inside healthy uptrends (`Price >= SMA200` or testing rising SMA200 support).
  - **Deep Contrarian (`CONTRARIAN`)**: Separately scores deeply oversold stocks trading below `SMA200` so structural downtrends aren't confused with healthy pullbacks.
- **Volatility-normalized indicators**: TradingView-matched Wilder RSI(14), Connors RSI(2), ATR(14)-normalized moving-average distances, Bollinger Band `%B`, MACD histogram stabilization cues (`↑`/`↓`), Relative Volume (`RVOL`), and date-aligned 20D/60D Relative Strength vs. `VOO`.
- **Market Regime & Breadth Banner**: Displays actual market data `As-Of` date, `VOO` trend/RSI status, and `% of stocks > SMA50 / > SMA200`.
- **Optional fundamentals & earnings enrichment (`--enrich`)**: Fetches Forward P/E, Profit Margin, Debt/Equity, and Next Earnings Date for the top displayed candidates only.
- **Resilient batch fetching + TTL disk cache**: Fixes Yahoo Finance's exclusive `end`-date trap, forces `auto_adjust=True`, handles single- and multi-ticker `MultiIndex` DataFrames across `yfinance` versions, chunks requests with retries, and caches OHLCV bars locally for 60 minutes.
- **Multi-format export**: Styled multi-sheet Excel workbooks (`.xlsx` with frozen panes, auto-filters, color-coded signal badges, and a `Market Summary` tab), plus `.csv` and `.json`.
- **Walk-forward backtester (`scripts/backtest.py`)**: Zero-lookahead historical validation of 5D, 20D, and 60D forward returns, win rates, alpha vs. `VOO`, and intra-window max drawdowns.

## Installation

```bash
git clone https://github.com/arahman1993/stock-dip-finder.git
cd stock-dip-finder

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

### Run the screener

```bash
# Default top-100 screen (both Pullback & Contrarian setups)
.venv/bin/python scripts/analyze_dips.py --top 50

# Healthy pullbacks in uptrends only, with Forward P/E & Next Earnings Date
.venv/bin/python scripts/analyze_dips.py --mode pullback --top 20 --enrich

# Filter by GICS sector or RSI(14)
.venv/bin/python scripts/analyze_dips.py --sector Technology --rsi-threshold 35 --top 15

# Custom tickers or watchlist, JSON stdout, no Excel export
.venv/bin/python scripts/analyze_dips.py --tickers AAPL,MSFT,NVDA,AMZN --format json --no-export

# Export to CSV or custom nested path
.venv/bin/python scripts/analyze_dips.py --output reports/today_dips.csv
```

### Run the historical backtester

```bash
# Evaluate 3-year walk-forward signal performance against VOO
.venv/bin/python scripts/backtest.py --period 1095 --cooldown 10
```

### Key CLI Options (`scripts/analyze_dips.py`)

| Flag | Description |
|------|-------------|
| `--top N` | Show top `N` dip candidates (default: `20`; honored alongside `--rsi-threshold`) |
| `--all` | Show all matching stocks including `NONE` signals |
| `--mode {all,pullback,contrarian}` | Filter/score by regime: uptrend pullbacks, below-SMA200 contrarian, or both |
| `--sector NAME` | Filter by GICS sector (case-insensitive substring or exact match) |
| `--list-sectors` | Print available GICS sectors and exit |
| `--rsi-threshold VALUE` | Only show stocks with RSI(14) strictly `< VALUE` |
| `--period DAYS` | Calendar days of history to fetch (default: `400`, ensuring ≥ 252 trading bars) |
| `--tickers SYMBOLS` | Comma/whitespace-separated custom ticker list |
| `--watchlist PATH` | Load tickers from a `.txt` or `.csv` watchlist |
| `--universe {top100,sp500}` | Built-in universe when no custom list is given (default: `top100`) |
| `--enrich` | Fetch Forward P/E, Profit Margin, Debt/Equity, and Next Earnings Date for displayed top candidates |
| `--format {table,json,csv}` | Stdout format (default: `table`) |
| `--output PATH` | Custom export path (`.xlsx`, `.csv`, or `.json`; parent directories created automatically) |
| `--no-export` | Skip writing an output file |
| `--refresh` / `--no-cache` | Force fresh Yahoo Finance download / disable cache |
| `--cache-ttl MINUTES` | Cache expiration window in minutes (default: `60`) |

## Scoring Methodology (v2)

Every stock is first classified by long-term trend (`UPTREND` if `Price >= SMA200`, else `DOWNTREND`), and distances from moving averages are normalized by **ATR(14)** so low-volatility defensive blue chips and high-beta growth stocks are evaluated on an equal volatility scale.

### 1. Pullback-in-Uptrend Score (`0–100`, `Price >= SMA200` or within `-2%` of rising `SMA200`)

| Component | Max Points | Trigger |
|-----------|------------|---------|
| RSI(14) Pullback | 35 pts | Scales linearly as RSI(14) drops from `42 → 22` |
| ATR Distance Below SMA50 | 20 pts | Scales from `0 → 3.0 ATR(14)` below `SMA50` |
| Bollinger Band `%B` | 15 pts | Scales as `%B` drops from `0.25 → -0.15` |
| Connors RSI(2) Flush | 15 pts | Scales linearly as RSI(2) drops from `25 → 5` |
| Stabilization Turn Cue | 15 pts | `+10` if 3-day RSI delta `> 0`, `+5` if MACD histogram rising (when base ≥ 15) |

### 2. Contrarian Downtrend Score (`0–100`, `Price < SMA200`)

| Component | Max Points | Trigger |
|-----------|------------|---------|
| RSI(14) Deep Oversold | 35 pts | Scales linearly as RSI(14) drops from `35 → 15` |
| ATR Distance Below SMA50 | 25 pts | Scales from `0 → 4.0 ATR(14)` below `SMA50` |
| ATR Distance Below SMA200 | 25 pts | Scales from `0 → 6.0 ATR(14)` below `SMA200` |
| Stabilization Turn Cue | 15 pts | `+10` if 3-day RSI delta `> 0`, `+5` if MACD histogram rising (when base ≥ 15) |

**Signal Tiers:** `STRONG` (≥ 70) · `MODERATE` (≥ 40) · `WEAK` (≥ 20) · `NONE` (< 20)

See [`references/rsi-strategy.md`](references/rsi-strategy.md) for complete formulas and interpretation guidelines.

## Running Tests

```bash
.venv/bin/pip install pytest
.venv/bin/pytest
```

## Project Structure

```
stock-dip-finder/
├── scripts/
│   ├── sp500_tickers.py       # Refreshed top-100 universe, GICS sectors, watchlist & S&P 500 loaders
│   ├── cache.py               # TTL-based local JSON OHLCV disk cache
│   ├── fetch_data.py          # Resilient yfinance batch fetcher + fundamentals enrichment
│   ├── indicators.py          # Wilder RSI(14)/RSI(2), SMA, EMA, ATR(14), Bollinger %B, MACD, RVOL, RS
│   ├── scoring.py             # NaN-safe dual-mode volatility-adjusted scoring engine
│   ├── exporters.py           # Terminal table, JSON, CSV, and styled multi-sheet Excel exporters
│   ├── analyze_dips.py        # Main CLI screener
│   └── backtest.py            # Zero-lookahead walk-forward historical backtester
├── tests/                     # Comprehensive pytest test suite
├── references/
│   └── rsi-strategy.md        # Quantitative methodology & strategy limitations
├── .github/workflows/ci.yml   # GitHub Actions CI across Python 3.11 & 3.12
├── pyproject.toml
├── requirements.txt
├── LICENSE
├── SKILL.md
└── README.md
```

## Disclaimer

⚠️ **This tool is for educational and screening purposes only.** It does not constitute financial advice. Past performance (including backtest results) does not guarantee future results. Always conduct thorough fundamental research and consider consulting a qualified financial advisor before making investment decisions.

## License

MIT License — see [`LICENSE`](LICENSE).
