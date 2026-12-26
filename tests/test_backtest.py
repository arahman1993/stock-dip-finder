"""Tests for the zero-lookahead walk-forward historical backtester."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import backtest
from conftest import make_bars_from_closes, make_voo_bars


def _make_cyclical_uptrend_bars(n: int = 420) -> list[dict]:
    """Long-term uptrend with periodic sharp pullbacks that recover cleanly."""
    closes: list[float] = []
    price = 100.0
    for i in range(n):
        if i < 210:
            price += 0.25
        elif 210 <= i < 224:
            # First sharp pullback (14 days)
            price -= 1.4
        elif 224 <= i < 290:
            # Strong recovery
            price += 0.55
        elif 290 <= i < 304:
            # Second sharp pullback
            price -= 1.5
        else:
            # Recovery
            price += 0.45
        closes.append(round(price, 2))
    return make_bars_from_closes(closes, spread_pct=0.008)


def test_backtest_zero_lookahead_next_open_and_cooldown():
    stock_bars = _make_cyclical_uptrend_bars(420)
    voo_bars = make_voo_bars(420)

    # Give every bar a distinct Open slightly different from prior Close to verify next_open entry
    for b in stock_bars:
        b["Open"] = round(b["Close"] * 1.005, 4)

    events_open, summary_open = backtest.run_backtest_on_bars(
        {"AAPL": stock_bars, "VOO": voo_bars},
        mode="pullback",
        cooldown_days=15,
        entry_mode="next_open",
    )
    assert len(events_open) >= 2
    assert all(e.dip_type == "PULLBACK" for e in events_open)

    date_to_idx = {b["Date"]: idx for idx, b in enumerate(stock_bars)}

    # Verify next_open entry happens on bar t+1 at Open[t+1]
    ev0 = events_open[0]
    sig_idx = date_to_idx[ev0.signal_date]
    ent_idx = date_to_idx[ev0.entry_date]
    assert ent_idx == sig_idx + 1
    assert ev0.entry_price == pytest.approx(stock_bars[ent_idx]["Open"], abs=0.01)

    # Verify close entry mode enters on bar t at Close[t]
    events_close, _ = backtest.run_backtest_on_bars(
        {"AAPL": stock_bars, "VOO": voo_bars},
        mode="pullback",
        cooldown_days=15,
        entry_mode="close",
    )
    assert events_close[0].signal_date == ev0.signal_date
    assert events_close[0].entry_date == ev0.signal_date
    assert events_close[0].entry_price == pytest.approx(stock_bars[sig_idx]["Close"], abs=0.01)

    # Verify cooldown: consecutive signal indices are >= 15 trading bars apart
    for prev, curr in zip(events_open, events_open[1:]):
        assert date_to_idx[curr.signal_date] - date_to_idx[prev.signal_date] >= 15

    # Verify per-horizon sample counts (N20, N60) are present in summary
    assert all("N20" in row and "N60" in row for row in summary_open)
    assert all(row["N60"] <= row["N20"] <= row["Trades"] for row in summary_open)

    # Verify ZERO look-ahead bias: drastically mutate prices AFTER signal bar `sig_idx`
    mutated_bars = [dict(b) for b in stock_bars]
    for j in range(sig_idx + 2, len(mutated_bars)):
        mutated_bars[j]["Close"] = round(mutated_bars[j]["Close"] * 0.5, 2)
        mutated_bars[j]["Low"] = round(mutated_bars[j]["Low"] * 0.5, 2)

    events_mut, _ = backtest.run_backtest_on_bars(
        {"AAPL": mutated_bars, "VOO": voo_bars},
        mode="pullback",
        cooldown_days=15,
        entry_mode="next_open",
    )
    assert events_mut[0].signal_date == ev0.signal_date
    assert events_mut[0].entry_date == ev0.entry_date
    assert events_mut[0].dip_score == ev0.dip_score
    assert events_mut[0].signal == ev0.signal
    # Forward returns MUST reflect the mutated future (dropped ~50%), proving causality
    assert events_mut[0].ret_20d < -30.0
    assert events_mut[0].max_dd_20d < -30.0


def test_backtest_short_period_warning_and_cli_export(monkeypatch, tmp_path: Path, capsys):
    bars = {
        "AAPL": _make_cyclical_uptrend_bars(420),
        "SHORT": make_bars_from_closes([100.0] * 100),  # triggers skipped warning
        "VOO": make_voo_bars(420),
    }
    monkeypatch.setattr(backtest, "fetch_stock_bars", lambda *a, **kw: bars)

    out_json = tmp_path / "bt" / "results.json"
    rc = backtest.main([
        "--tickers", "AAPL,SHORT",
        "--period", "400",  # triggers short-period warning
        "--mode", "pullback",
        "--cooldown", "15",
        "--format", "json",
        "--output", str(out_json),
    ])
    assert rc == 0
    captured = capsys.readouterr()
    assert "200-day SMA warmup" in captured.err
    assert "Skipped 1 ticker(s)" in captured.err

    stdout_data = json.loads(captured.out)
    assert stdout_data["entry_mode"] == "next_open"
    assert stdout_data["total_events"] >= 2
    assert len(stdout_data["summary"]) >= 1
    assert out_json.exists()

    saved = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(saved["events"]) == stdout_data["total_events"]
    assert any((row["Avg 20D %"] or 0) > 0 for row in saved["summary"])

    # Also test CSV export + table formatting with survivorship/correlation footer
    out_csv = tmp_path / "bt" / "events.csv"
    rc = backtest.main([
        "--tickers", "AAPL",
        "--mode", "pullback",
        "--output", str(out_csv),
    ])
    assert rc == 0
    table_text = capsys.readouterr().out
    assert "STOCK DIP FINDER BACKTEST" in table_text
    assert "Next Open (t+1)" in table_text
    assert "survivorship bias" in table_text
    assert "N20" in table_text and "N60" in table_text
    assert out_csv.exists()
