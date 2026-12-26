"""Tests for S&P 500 ticker universe, GICS sectors, and watchlist utilities."""

from __future__ import annotations

from pathlib import Path

from sp500_tickers import (
    BENCHMARK_TICKER,
    COMPANY_NAMES,
    GICS_SECTORS,
    SECTORS,
    SP500_TOP100,
    STOCK_TICKERS,
    TICKERS,
    get_tickers_by_sector,
    list_sectors,
    load_watchlist,
    normalize_ticker,
    parse_ticker_list,
)


def test_top100_universe_integrity():
    assert len(SP500_TOP100) == 100
    assert len(STOCK_TICKERS) == 100
    assert len(set(STOCK_TICKERS)) == 100
    assert BENCHMARK_TICKER == "VOO"
    assert BENCHMARK_TICKER not in STOCK_TICKERS
    assert TICKERS == [*STOCK_TICKERS, BENCHMARK_TICKER]


def test_updated_tickers_and_no_duplicates():
    # Marsh McLennan changed MMC -> MRSH in Jan 2026
    assert "MRSH" in STOCK_TICKERS
    assert "MMC" not in STOCK_TICKERS
    # Single Alphabet share class (no GOOG double-counting)
    assert "GOOGL" in STOCK_TICKERS
    assert "GOOG" not in STOCK_TICKERS
    # Major large-caps included
    for expected in ("ORCL", "PLTR", "UBER", "GEV", "MU", "FISV"):
        assert expected in STOCK_TICKERS


def test_company_names_and_sectors_complete():
    assert set(TICKERS) == set(COMPANY_NAMES.keys())
    assert set(TICKERS) == set(SECTORS.keys())
    for ticker in STOCK_TICKERS:
        assert SECTORS[ticker] in GICS_SECTORS
    assert SECTORS[BENCHMARK_TICKER] == "ETF"
    assert set(list_sectors()).issubset(set(GICS_SECTORS))


def test_normalize_and_parse_tickers():
    assert normalize_ticker("brk.b") == "BRK-B"
    assert normalize_ticker(" BF.B ") == "BF-B"
    assert normalize_ticker("RY.TO") == "RY.TO"

    parsed = parse_ticker_list("aapl, MSFT; brk.b\nAAPL  nvda")
    assert parsed == ["AAPL", "MSFT", "BRK-B", "NVDA"]


def test_sector_filtering():
    tech = get_tickers_by_sector("Technology")
    assert "AAPL" in tech and "NVDA" in tech
    assert "JPM" not in tech

    # Case-insensitive substring match
    health = get_tickers_by_sector("health")
    assert "LLY" in health and "JNJ" in health
    assert len(health) == len(get_tickers_by_sector("Healthcare"))


def test_load_watchlist_text_and_csv(tmp_path: Path):
    txt = tmp_path / "watchlist.txt"
    txt.write_text("# My watch list\naapl, msft\nbrk.b\n# comment\nAAPL\n", encoding="utf-8")
    assert load_watchlist(txt) == ["AAPL", "MSFT", "BRK-B"]

    csv_file = tmp_path / "watchlist.csv"
    csv_file.write_text("Symbol,Notes\nNVDA,AI\nGOOGL,Search\nNVDA,dup\n", encoding="utf-8")
    assert load_watchlist(csv_file) == ["NVDA", "GOOGL"]
