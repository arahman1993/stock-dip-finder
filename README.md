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

### macOS / Linux

```bash
git clone https://github.com/arahman1993/stock-dip-finder.git
cd stock-dip-finder

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
git clone https://github.com/arahman1993/stock-dip-finder.git
cd stock-dip-finder

py -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## Usage

### Run the screener

**macOS / Linux:**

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

**Windows (PowerShell):**

```powershell
# Default top-100 screen (both Pullback & Contrarian setups)
.\.venv\Scripts\python scripts\analyze_dips.py --top 50

# Healthy pullbacks in uptrends only, with Forward P/E & Next Earnings Date
.\.venv\Scripts\python scripts\analyze_dips.py --mode pullback --top 20 --enrich

# Filter by GICS sector or RSI(14)
.\.venv\Scripts\python scripts\analyze_dips.py --sector Technology --rsi-threshold 35 --top 15

# Custom tickers, JSON stdout, skip Excel export
.\.venv\Scripts\python scripts\analyze_dips.py --tickers AAPL,MSFT,NVDA,AMZN --format json --no-export
```

### Run the historical backtester

```bash
# macOS / Linux — evaluate 3-year walk-forward signal performance against VOO
.venv/bin/python scripts/backtest.py --period 1095 --cooldown 10
```

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python scripts\backtest.py --period 1095 --cooldown 10
```

## Sample Output

### Screener Terminal Output

```text
==============================================================================================================================================
  STOCK DIP FINDER  |  Data As-Of: 2026-02-20  |  Mode: ALL  |  Showing 2 of 100 stocks
  VOO $546.12 (+0.34%) RSI 58.2 | vsSMA200 +8.4%  ||  Breadth: 62% > SMA50, 74% > SMA200
==============================================================================================================================================
  Ticker  Company               Sector           Price   RSI Trn    vs50   vs200  BB%B  RVOL   RS20 Type       Score Signal       1D%  52W Hi
  ------- --------------------- ------------- -------- ----- --- ------- ------- ----- ----- ------ ---------- ----- -------- ------- -------
  INTU    Intuit Inc.           Technology      380.55  20.9   ↓  -17.4%  -32.0%  0.09  3.0x -19.2% CONTRARIAN  85.0 STRONG    -1.12%  -40.5%
  AAPL    Apple Inc.            Technology      214.47  24.8   ↑   -7.5%   +7.8%  0.19  1.8x -12.2% PULLBACK    72.3 STRONG    +0.47%  -12.6%
==============================================================================================================================================
  Summary: 2 STRONG | 0 MODERATE | 0 WEAK  (1 Pullback-in-Uptrend, 1 Contrarian-Downtrend)
  RSI < 30 (oversold): 2 stocks  |  RSI > 70 (overbought): 5 stocks
  Top Dip Sectors (STRONG/MODERATE): Technology (2)
```

> **Excel Export:** Results are saved to `output/dips_YYYYMMDD.xlsx` by default with styled headers, frozen panes, auto-filters, color-coded signal badges, and a `Market Summary` tab (plus separate `Filtered Dips` and `All Stocks` sheets whenever filters are active). Pass `--output path.csv` or `--output path.json` for CSV/JSON, or `--no-export` to skip file creation.

### Backtester Terminal Output

```text
==========================================================================================================================================
  STOCK DIP FINDER BACKTEST  |  Entry: Next Open (t+1)  |  Total Deduplicated Signals: 142
==========================================================================================================================================
  Dip Type    Signal    Trades  N20  N60   Avg5D  Avg20D  Med20D  Win20D  Alpha20  BeatVOO  MaxDD20  Avg60D  Win60D  Alpha60
  ----------- --------- ------ ---- ---- ------- ------- ------- ------- -------- -------- -------- ------- ------- --------
  PULLBACK    STRONG        18   18   16  +2.14%  +5.82%  +5.10%   77.8%   +4.12%   72.2%   -2.45% +11.40%   83.3%   +6.25%
  PULLBACK    MODERATE      54   52   48  +1.25%  +3.40%  +3.05%   68.5%   +1.95%   61.1%   -3.80%  +7.85%   74.1%   +3.10%
  CONTRARIAN  STRONG        29   28   25  +0.90%  +2.10%  +1.45%   55.2%   +0.40%   51.7%   -7.90%  +4.20%   58.6%   -0.85%
==========================================================================================================================================
  Note: Backtests on today's top-100 constituents carry survivorship bias, and overlapping forward windows across stocks are correlated.
```

> Pass `--entry close` to compare against signal-bar close entry; default is `--entry next_open` (`Open[t+1]`) for realistic post-close execution.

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
| `--cache-ttl MINUTES` | Cache expiration window in minutes (default: `60`; intraday runs may cache a partial session bar until TTL expires) |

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
# macOS / Linux
.venv/bin/pip install pytest
.venv/bin/pytest
```

```powershell
# Windows (PowerShell)
.\.venv\Scripts\pip install pytest
.\.venv\Scripts\pytest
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
