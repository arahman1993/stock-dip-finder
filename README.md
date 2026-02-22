# Stock Dip Finder 📊

A Python-based stock screener that identifies oversold dip buying opportunities in the top 100 S&P 500 stocks using RSI(14) and moving average analysis.

## Features

- **102 tickers screened**: Top 100 S&P 500 stocks by index weight + VOO ETF
- **Technical indicators**: RSI(14) with Wilder's smoothing, 50-day SMA, 200-day SMA
- **Smart scoring**: 0-100 dip score combining RSI oversold level and distance below moving averages
- **Signal classification**: STRONG (≥70), MODERATE (≥40), WEAK (≥20), NONE (<20)
- **Fast batch fetching**: Parallel data download via yfinance
- **Excel export**: Results saved to `.xlsx` with full analysis

## Installation

```bash
# Clone the repository
git clone https://github.com/arahman1993/stock-dip-finder.git
cd stock-dip-finder

# Create virtual environment and install dependencies
python3 -m venv .venv
.venv/bin/pip install yfinance pandas numpy openpyxl
```

## Usage

Run the screener:

```bash
.venv/bin/python scripts/analyze_dips.py --top 50
```

### Command-line Options

- `--top N` — Show top N dip candidates (default: 20, use 50 to see all STRONG/MODERATE signals)
- `--all` — Show all stocks including those with no dip signal
- `--rsi-threshold VALUE` — Filter stocks with RSI below this value (e.g., `--rsi-threshold 40`)
- `--period DAYS` — Days of historical data to fetch (default: 365)
- `--output PATH` — Custom Excel output path

## Output

### Terminal Display

```
==============================================================================================================
  STOCK DIP FINDER — 2026-02-21 20:44  |  Showing 10 of 102 stocks
==============================================================================================================
  Ticker   Company                          Price    RSI  <SMA50  <SMA200  Score Signal         1D%  52W High
  -------- ---------------------------- --------- ------ ------- -------- ------ ---------- ------- ---------
  INTU     Intuit Inc.                     380.55   20.9   32.3%    42.8%   78.1 STRONG      -0.26%    -52.7%
  ADP      Automatic Data Processing I     214.47   25.3   13.9%    23.5%   69.5 MODERATE    -0.69%    -33.3%
  ...
```

### Excel Export

Results are automatically saved to `output/dips_YYYYMMDD.xlsx` with columns:
- Ticker, Company, Price
- RSI(14), SMA50, SMA200
- % Below SMA50, % Below SMA200
- Dip Score, Signal
- 1D Change %, % From 52W High

## Scoring Methodology

The dip score (0-100) combines three components:

| Component | Max Points | Trigger |
|-----------|-----------|---------|
| RSI(14)   | 40 pts    | Scales linearly as RSI drops from 30 to 10 |
| SMA50     | 30 pts    | Scales with % below 50-day MA (max at 10%) |
| SMA200    | 30 pts    | Scales with % below 200-day MA (max at 15%) |

**Signal Levels:**
- **STRONG** (≥70): RSI deeply oversold + significantly below moving averages
- **MODERATE** (≥40): RSI oversold or notably below moving averages
- **WEAK** (≥20): Minor oversold conditions
- **NONE** (<20): No significant dip signal

## Interpretation Guide

- **RSI < 30**: Oversold territory (potential bounce)
- **RSI < 20**: Deeply oversold (strong signal, but verify fundamentals)
- **RSI > 70**: Overbought (potential pullback)
- **Price below SMA50**: Short-term downtrend
- **Price below SMA200**: Long-term downtrend

## Disclaimer

⚠️ **This tool is for educational and screening purposes only.** It does not constitute financial advice. Past performance does not guarantee future results. Always conduct thorough research and consider consulting with a financial advisor before making investment decisions.

## Technical Details

- **RSI Calculation**: Uses Wilder's exponential moving average (`alpha=1/14`) to match professional platforms like TradingView
- **Data Source**: Yahoo Finance via `yfinance`
- **Batch Fetching**: Single `yf.download()` call with parallel threads for speed
- **Ticker List**: Hardcoded top 100 S&P 500 by index weight (no web scraping dependency)

## Project Structure

```
stock-dip-finder/
├── scripts/
│   ├── sp500_tickers.py       # Ticker list + company names
│   ├── fetch_data.py          # Batch data fetching
│   └── analyze_dips.py        # Main analysis script
├── references/
│   └── rsi-strategy.md        # RSI strategy documentation
├── output/                    # Generated Excel files
├── SKILL.md                   # Claude Code skill definition
└── README.md
```

## License

MIT License - feel free to use and modify for your own purposes.

## Contributing

Issues and pull requests welcome! Ideas for improvements:
- Additional technical indicators (MACD, Bollinger Bands)
- Sector filtering
- Volume analysis
- Historical backtesting

---

Built with Python 🐍 | Powered by yfinance 📈
