"""Top 100 S&P 500 stocks by index weight (with GICS sectors) + VOO benchmark.

Hardcoded as a fast, zero-scraping default universe, with optional helpers for
sector filtering, custom watchlists, and live full-S&P 500 fetching.
"""

from __future__ import annotations

import csv
import io
import re
import urllib.request
from pathlib import Path

BENCHMARK_TICKER = "VOO"
BENCHMARK_NAME = "Vanguard S&P 500 ETF"

# 100 unique S&P 500 large-cap constituents: (ticker, company_name, gics_sector)
# Single share class per company (GOOGL only, not GOOG) to avoid double-counting.
# Updated tickers: Marsh McLennan -> MRSH (Jan 2026), Fiserv -> FISV (Nov 2025).
SP500_TOP100: list[tuple[str, str, str]] = [
    ("AAPL", "Apple Inc.", "Technology"),
    ("MSFT", "Microsoft Corp.", "Technology"),
    ("NVDA", "NVIDIA Corp.", "Technology"),
    ("AMZN", "Amazon.com Inc.", "Consumer Discretionary"),
    ("META", "Meta Platforms Inc.", "Communication Services"),
    ("GOOGL", "Alphabet Inc.", "Communication Services"),
    ("AVGO", "Broadcom Inc.", "Technology"),
    ("TSLA", "Tesla Inc.", "Consumer Discretionary"),
    ("BRK-B", "Berkshire Hathaway Inc.", "Financials"),
    ("LLY", "Eli Lilly & Co.", "Healthcare"),
    ("JPM", "JPMorgan Chase & Co.", "Financials"),
    ("WMT", "Walmart Inc.", "Consumer Staples"),
    ("V", "Visa Inc.", "Financials"),
    ("XOM", "Exxon Mobil Corp.", "Energy"),
    ("MA", "Mastercard Inc.", "Financials"),
    ("ORCL", "Oracle Corp.", "Technology"),
    ("COST", "Costco Wholesale Corp.", "Consumer Staples"),
    ("NFLX", "Netflix Inc.", "Communication Services"),
    ("JNJ", "Johnson & Johnson", "Healthcare"),
    ("HD", "Home Depot Inc.", "Consumer Discretionary"),
    ("PG", "Procter & Gamble Co.", "Consumer Staples"),
    ("ABBV", "AbbVie Inc.", "Healthcare"),
    ("BAC", "Bank of America Corp.", "Financials"),
    ("UNH", "UnitedHealth Group Inc.", "Healthcare"),
    ("PLTR", "Palantir Technologies Inc.", "Technology"),
    ("KO", "Coca-Cola Co.", "Consumer Staples"),
    ("PM", "Philip Morris International Inc.", "Consumer Staples"),
    ("CVX", "Chevron Corp.", "Energy"),
    ("CSCO", "Cisco Systems Inc.", "Technology"),
    ("GE", "GE Aerospace", "Industrials"),
    ("WFC", "Wells Fargo & Co.", "Financials"),
    ("IBM", "IBM Corp.", "Technology"),
    ("CRM", "Salesforce Inc.", "Technology"),
    ("ABT", "Abbott Laboratories", "Healthcare"),
    ("MCD", "McDonald's Corp.", "Consumer Discretionary"),
    ("LIN", "Linde plc", "Materials"),
    ("AMD", "Advanced Micro Devices Inc.", "Technology"),
    ("MRK", "Merck & Co. Inc.", "Healthcare"),
    ("GS", "Goldman Sachs Group Inc.", "Financials"),
    ("TMUS", "T-Mobile US Inc.", "Communication Services"),
    ("MS", "Morgan Stanley", "Financials"),
    ("DIS", "Walt Disney Co.", "Communication Services"),
    ("RTX", "RTX Corp.", "Industrials"),
    ("ISRG", "Intuitive Surgical Inc.", "Healthcare"),
    ("PEP", "PepsiCo Inc.", "Consumer Staples"),
    ("T", "AT&T Inc.", "Communication Services"),
    ("AXP", "American Express Co.", "Financials"),
    ("CAT", "Caterpillar Inc.", "Industrials"),
    ("NOW", "ServiceNow Inc.", "Technology"),
    ("UBER", "Uber Technologies Inc.", "Industrials"),
    ("INTU", "Intuit Inc.", "Technology"),
    ("QCOM", "Qualcomm Inc.", "Technology"),
    ("TXN", "Texas Instruments Inc.", "Technology"),
    ("VZ", "Verizon Communications Inc.", "Communication Services"),
    ("BKNG", "Booking Holdings Inc.", "Consumer Discretionary"),
    ("TMO", "Thermo Fisher Scientific Inc.", "Healthcare"),
    ("ACN", "Accenture plc", "Technology"),
    ("BLK", "BlackRock Inc.", "Financials"),
    ("ADBE", "Adobe Inc.", "Technology"),
    ("SPGI", "S&P Global Inc.", "Financials"),
    ("AMGN", "Amgen Inc.", "Healthcare"),
    ("C", "Citigroup Inc.", "Financials"),
    ("BSX", "Boston Scientific Corp.", "Healthcare"),
    ("SCHW", "Charles Schwab Corp.", "Financials"),
    ("BA", "Boeing Co.", "Industrials"),
    ("SYK", "Stryker Corp.", "Healthcare"),
    ("PFE", "Pfizer Inc.", "Healthcare"),
    ("NEE", "NextEra Energy Inc.", "Utilities"),
    ("UNP", "Union Pacific Corp.", "Industrials"),
    ("DHR", "Danaher Corp.", "Healthcare"),
    ("HON", "Honeywell International Inc.", "Industrials"),
    ("AMAT", "Applied Materials Inc.", "Technology"),
    ("PANW", "Palo Alto Networks Inc.", "Technology"),
    ("LOW", "Lowe's Companies Inc.", "Consumer Discretionary"),
    ("DE", "Deere & Co.", "Industrials"),
    ("ETN", "Eaton Corp. plc", "Industrials"),
    ("GILD", "Gilead Sciences Inc.", "Healthcare"),
    ("GEV", "GE Vernova Inc.", "Industrials"),
    ("ANET", "Arista Networks Inc.", "Technology"),
    ("ADP", "Automatic Data Processing Inc.", "Industrials"),
    ("MU", "Micron Technology Inc.", "Technology"),
    ("COP", "ConocoPhillips", "Energy"),
    ("CRWD", "CrowdStrike Holdings Inc.", "Technology"),
    ("LRCX", "Lam Research Corp.", "Technology"),
    ("CMCSA", "Comcast Corp.", "Communication Services"),
    ("CB", "Chubb Ltd.", "Financials"),
    ("VRTX", "Vertex Pharmaceuticals Inc.", "Healthcare"),
    ("ADI", "Analog Devices Inc.", "Technology"),
    ("KLAC", "KLA Corp.", "Technology"),
    ("MRSH", "Marsh & McLennan Companies Inc.", "Financials"),
    ("WELL", "Welltower Inc.", "Real Estate"),
    ("SO", "Southern Co.", "Utilities"),
    ("PLD", "Prologis Inc.", "Real Estate"),
    ("BMY", "Bristol-Myers Squibb Co.", "Healthcare"),
    ("DUK", "Duke Energy Corp.", "Utilities"),
    ("CME", "CME Group Inc.", "Financials"),
    ("ICE", "Intercontinental Exchange Inc.", "Financials"),
    ("SHW", "Sherwin-Williams Co.", "Materials"),
    ("APH", "Amphenol Corp.", "Technology"),
    ("FISV", "Fiserv Inc.", "Financials"),
]

STOCK_TICKERS: list[str] = [row[0] for row in SP500_TOP100]

# Backwards-compatible TICKERS list (100 stocks + VOO benchmark)
TICKERS: list[str] = [*STOCK_TICKERS, BENCHMARK_TICKER]

COMPANY_NAMES: dict[str, str] = {row[0]: row[1] for row in SP500_TOP100}
COMPANY_NAMES[BENCHMARK_TICKER] = BENCHMARK_NAME

SECTORS: dict[str, str] = {row[0]: row[2] for row in SP500_TOP100}
SECTORS[BENCHMARK_TICKER] = "ETF"

GICS_SECTORS: tuple[str, ...] = (
    "Communication Services",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Healthcare",
    "Industrials",
    "Materials",
    "Real Estate",
    "Technology",
    "Utilities",
)

_TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-^=]{0,11}$")


def normalize_ticker(symbol: str) -> str:
    """Normalize a ticker symbol for Yahoo Finance (e.g., BRK.B -> BRK-B)."""
    cleaned = symbol.strip().upper()
    # Yahoo Finance uses hyphens for share classes (BRK-B, BF-B)
    if "." in cleaned and not cleaned.endswith((".TO", ".L", ".HK", ".AX")):
        parts = cleaned.split(".")
        if len(parts) == 2 and len(parts[1]) == 1:
            cleaned = f"{parts[0]}-{parts[1]}"
    return cleaned


def parse_ticker_list(raw: str) -> list[str]:
    """Parse a comma/whitespace-separated string of tickers into unique normalized symbols."""
    seen: set[str] = set()
    tickers: list[str] = []
    for token in re.split(r"[\s,;]+", raw.strip()):
        if not token:
            continue
        sym = normalize_ticker(token)
        if _TICKER_RE.match(sym) and sym not in seen:
            seen.add(sym)
            tickers.append(sym)
    return tickers


def load_watchlist(path: str | Path) -> list[str]:
    """Load ticker symbols from a text or CSV watchlist file.

    Supports one ticker per line, comma-separated lists, `#` comments,
    and CSV files with a `Ticker` or `Symbol` column.
    """
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines:
        return []

    # Detect CSV header with Ticker/Symbol column
    first_cells = [c.strip().lower() for c in next(csv.reader([lines[0]]))]
    for col_name in ("ticker", "symbol"):
        if col_name in first_cells:
            idx = first_cells.index(col_name)
            reader = csv.reader(io.StringIO("\n".join(lines[1:])))
            raw_tokens = [row[idx] for row in reader if len(row) > idx]
            return parse_ticker_list(" ".join(raw_tokens))

    return parse_ticker_list("\n".join(lines))


def get_tickers_by_sector(sector_query: str, tickers: list[str] | None = None) -> list[str]:
    """Filter tickers by GICS sector (case-insensitive exact or prefix/substring match)."""
    query = sector_query.strip().lower()
    if not query:
        return list(tickers) if tickers is not None else list(STOCK_TICKERS)

    pool = list(tickers) if tickers is not None else list(STOCK_TICKERS)
    exact = [t for t in pool if SECTORS.get(t, "").lower() == query]
    if exact:
        return exact
    return [t for t in pool if query in SECTORS.get(t, "").lower()]


def list_sectors() -> list[str]:
    """Return sorted list of sectors represented in the default universe."""
    return sorted({SECTORS[t] for t in STOCK_TICKERS if t in SECTORS})


def fetch_sp500_universe(
    timeout: int = 10,
) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Fetch the full S&P 500 constituent list from Wikipedia with static fallback.

    Returns:
        Tuple of (tickers, company_names, sectors). Falls back to SP500_TOP100 if
        offline or if Wikipedia HTML parsing fails.
    """
    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "stock-dip-finder/2.0 (+https://github.com/arahman1993/stock-dip-finder)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")

        table_match = re.search(
            r'<table[^>]*id="constituents"[^>]*>(.*?)</table>',
            html,
            flags=re.DOTALL | re.IGNORECASE,
        )
        if not table_match:
            raise ValueError("Constituents table not found")

        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_match.group(1), flags=re.DOTALL)
        tickers: list[str] = []
        names = dict(COMPANY_NAMES)
        sectors = dict(SECTORS)
        seen: set[str] = set()

        for row_html in rows[1:]:
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row_html, flags=re.DOTALL)
            if len(cells) < 3:
                continue
            strip_tags = lambda s: re.sub(r"<[^>]+>", "", s).strip()
            sym = normalize_ticker(strip_tags(cells[0]))
            name = strip_tags(cells[1])
            sector = strip_tags(cells[2])
            # Normalize Wikipedia GICS labels to match our canonical names
            if sector == "Information Technology":
                sector = "Technology"
            elif sector == "Health Care":
                sector = "Healthcare"
            if sym and _TICKER_RE.match(sym) and sym not in seen:
                seen.add(sym)
                tickers.append(sym)
                names[sym] = name
                sectors[sym] = sector

        if len(tickers) >= 400:
            return tickers, names, sectors
    except Exception:
        pass

    return list(STOCK_TICKERS), dict(COMPANY_NAMES), dict(SECTORS)
