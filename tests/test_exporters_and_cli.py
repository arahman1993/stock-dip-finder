"""Tests for analysis orchestration, CLI flags, multi-format exports, and Excel styling."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import analyze_dips
from conftest import (
    make_bars_from_closes,
    make_contrarian_downtrend_bars,
    make_healthy_uptrend_bars,
    make_uptrend_pullback_bars,
    make_voo_bars,
)


def _sample_market_bars() -> dict[str, list[dict]]:
    return {
        "AAPL": make_uptrend_pullback_bars(260),
        "INTU": make_contrarian_downtrend_bars(260),
        "JPM": make_healthy_uptrend_bars(260),
        "SHORT": make_bars_from_closes([100.0] * 50),  # < 200 bars -> skipped
        "VOO": make_voo_bars(260),
    }


def test_analyze_bars_separates_benchmark_computes_breadth_and_intraday_52w_high():
    bars = _sample_market_bars()
    # Inject a huge intraday High spike on AAPL to confirm 52W High uses High, not Close
    bars["AAPL"][100]["High"] = 250.0

    rows, ctx = analyze_dips.analyze_bars(bars, mode="all")

    tickers = [r["Ticker"] for r in rows]
    assert "VOO" not in tickers  # Benchmark excluded from stock counts
    assert "SHORT" not in tickers
    assert ctx["skipped_tickers"] == ["SHORT"]
    assert ctx["total_analyzed"] == 3
    assert ctx["benchmark"] is not None
    assert ctx["benchmark"]["Ticker"] == "VOO"
    assert ctx["as_of_date"] == bars["VOO"][-1]["Date"]

    # Breadth checks
    assert 0.0 <= ctx["breadth"]["pct_above_sma50"] <= 100.0
    assert 0.0 <= ctx["breadth"]["pct_above_sma200"] <= 100.0

    by_ticker = {r["Ticker"]: r for r in rows}
    # AAPL: Uptrend Pullback
    assert by_ticker["AAPL"]["Trend"] == "UPTREND"
    assert by_ticker["AAPL"]["Dip Type"] == "PULLBACK"
    assert by_ticker["AAPL"]["Pullback Score"] > 40.0
    assert by_ticker["AAPL"]["Contrarian Score"] == 0.0
    assert by_ticker["AAPL"]["RVOL"] == pytest.approx(1.8, abs=0.05)
    # 52W High must reflect the 250.0 intraday high spike
    expected_dd = round((by_ticker["AAPL"]["Price"] / 250.0 - 1.0) * 100.0, 1)
    assert by_ticker["AAPL"]["% From 52W High"] == pytest.approx(expected_dd, abs=0.1)

    # INTU: Contrarian Downtrend (still falling straight down -> Stabilizing is False!)
    assert by_ticker["INTU"]["Trend"] == "DOWNTREND"
    assert by_ticker["INTU"]["Dip Type"] == "CONTRARIAN"
    assert by_ticker["INTU"]["Contrarian Score"] > 40.0
    assert by_ticker["INTU"]["% vs SMA200"] < 0.0
    assert by_ticker["INTU"]["Stabilizing"] is False
    assert by_ticker["AAPL"]["Stabilizing"] is True

    # JPM: Healthy rally -> signed % vs SMA50/SMA200 positive, NONE signal
    assert by_ticker["JPM"]["% vs SMA50"] > 0.0
    assert by_ticker["JPM"]["% vs SMA200"] > 0.0
    assert by_ticker["JPM"]["Signal"] == "NONE"


def test_cli_rsi_threshold_honors_top_and_strict_inequality(monkeypatch, capsys):
    bars = _sample_market_bars()
    monkeypatch.setattr(analyze_dips, "fetch_stock_bars", lambda *a, **kw: bars)

    # First check all rows via JSON
    rc = analyze_dips.main(["--tickers", "AAPL,INTU,JPM", "--all", "--format", "json", "--no-export"])
    assert rc == 0
    all_payload = json.loads(capsys.readouterr().out)
    assert all_payload["count"] == 3

    # Now pass --rsi-threshold 60 --top 1: must honor --top 1!
    rc = analyze_dips.main([
        "--tickers", "AAPL,INTU,JPM",
        "--rsi-threshold", "60",
        "--top", "1",
        "--format", "json",
        "--no-export",
    ])
    assert rc == 0
    limited = json.loads(capsys.readouterr().out)
    assert limited["count"] == 1
    assert limited["results"][0]["RSI(14)"] < 60.0

    # Strict inequality check: setting threshold equal to an exact RSI excludes that stock
    exact_rsi = all_payload["results"][0]["RSI(14)"]
    rc = analyze_dips.main([
        "--tickers", "AAPL,INTU,JPM",
        "--rsi-threshold", str(exact_rsi),
        "--format", "json",
        "--no-export",
    ])
    assert rc == 0
    strict_payload = json.loads(capsys.readouterr().out)
    assert all(r["RSI(14)"] < exact_rsi for r in strict_payload["results"])


def test_cli_modes_sectors_enrich_and_nested_exports(monkeypatch, tmp_path: Path, capsys):
    bars = _sample_market_bars()
    monkeypatch.setattr(analyze_dips, "fetch_stock_bars", lambda *a, **kw: bars)

    enriched_calls: list[list[str]] = []

    def fake_enrich(tickers):
        enriched_calls.append(list(tickers))
        return {
            t: {
                "Forward P/E": 22.5,
                "Profit Margin %": 25.0,
                "Debt/Equity": 40.0,
                "Next Earnings": "2026-08-01",
                "Days to Earnings": 14,
            }
            for t in tickers
        }

    monkeypatch.setattr(analyze_dips, "fetch_fundamentals", fake_enrich)

    # Pullback mode + --enrich + nested CSV export (auto-creates parent dirs!)
    csv_out = tmp_path / "nested" / "dir" / "pullbacks.csv"
    rc = analyze_dips.main([
        "--tickers", "AAPL,INTU,JPM",
        "--mode", "pullback",
        "--enrich",
        "--output", str(csv_out),
    ])
    assert rc == 0
    table_out = capsys.readouterr().out
    assert "VOO $" in table_out
    assert "Breadth:" in table_out
    assert "FwdPE" in table_out
    assert "22.5" in table_out
    assert "2026-08-01" in table_out
    assert "AAPL" in table_out
    assert "INTU" not in table_out  # Contrarian downtrend filtered out in pullback mode
    assert enriched_calls == [["AAPL"]]
    assert csv_out.exists()

    with csv_out.open(encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == 1
    assert csv_rows[0]["Ticker"] == "AAPL"
    assert csv_rows[0]["Forward P/E"] == "22.5"

    # Nested JSON export
    json_out = tmp_path / "deep" / "dips.json"
    rc = analyze_dips.main([
        "--tickers", "AAPL,INTU,JPM",
        "--sector", "Technology",
        "--format", "csv",
        "--output", str(json_out),
    ])
    assert rc == 0
    stdout_csv = capsys.readouterr().out
    assert "Ticker,Company,Sector" in stdout_csv
    assert json_out.exists()
    parsed = json.loads(json_out.read_text(encoding="utf-8"))
    assert all(r["Sector"] == "Technology" for r in parsed["results"])


def test_cli_list_sectors_and_watchlist(monkeypatch, tmp_path: Path, capsys):
    rc = analyze_dips.main(["--list-sectors"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Technology" in out and "Healthcare" in out

    wl = tmp_path / "my_list.txt"
    wl.write_text("AAPL\nINTU\n", encoding="utf-8")
    bars = _sample_market_bars()
    monkeypatch.setattr(analyze_dips, "fetch_stock_bars", lambda *a, **kw: bars)

    rc = analyze_dips.main(["--watchlist", str(wl), "--no-export", "--format", "json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] >= 1


def test_excel_export_styled_multisheet(monkeypatch, tmp_path: Path):
    openpyxl = pytest.importorskip("openpyxl")
    bars = _sample_market_bars()
    monkeypatch.setattr(analyze_dips, "fetch_stock_bars", lambda *a, **kw: bars)

    xlsx_path = tmp_path / "reports" / "dips.xlsx"
    rc = analyze_dips.main([
        "--tickers", "AAPL,INTU,JPM",
        "--mode", "pullback",
        "--output", str(xlsx_path),
    ])
    assert rc == 0
    assert xlsx_path.exists()

    wb = openpyxl.load_workbook(xlsx_path)
    assert wb.sheetnames == ["Filtered Dips", "All Stocks", "Market Summary"]
    ws_filt = wb["Filtered Dips"]
    assert ws_filt.freeze_panes == "A2"
    assert ws_filt.auto_filter.ref is not None
    # Header + 1 filtered pullback row (AAPL)
    assert ws_filt.max_row == 2
    assert ws_filt["A2"].value == "AAPL"

    ws_sum = wb["Market Summary"]
    metrics = {ws_sum.cell(r, 1).value: ws_sum.cell(r, 2).value for r in range(2, ws_sum.max_row + 1)}
    assert metrics["Total Stocks Analyzed"] == 3
    assert metrics["Benchmark (VOO) Price"] is not None


def test_analyze_returns_pandas_dataframe_with_market_context(monkeypatch):
    pd = pytest.importorskip("pandas")
    from cache import bars_to_dataframe

    bars = _sample_market_bars()
    frames = {t: bars_to_dataframe(b) for t, b in bars.items()}
    monkeypatch.setattr(analyze_dips, "fetch_stock_data", lambda *a, **kw: frames)

    df = analyze_dips.analyze(["AAPL", "INTU", "JPM"], period_days=400, mode="all")
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 3
    assert "VOO" not in set(df["Ticker"])
    assert "market_context" in df.attrs
    assert df.attrs["market_context"]["benchmark"]["Ticker"] == "VOO"


def test_unsupported_export_extension_raises(tmp_path: Path):
    from exporters import export_results

    with pytest.raises(ValueError, match="Unsupported export format"):
        export_results([{"Ticker": "AAPL"}], tmp_path / "out.parquet")

