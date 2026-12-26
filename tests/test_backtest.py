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


def test_backtest_zero_lookahead_and_cooldown():
    stock_bars = _make_cyclical_uptrend_bars(420)
    voo_bars = make_voo_bars(420)

    events_1, summary_1 = backtest.run_backtest_on_bars(
        {"AAPL": stock_bars, "VOO": voo_bars},
        mode="pullback",
        cooldown_days=15,
    )
    assert len(events_1) >= 2
    assert all(e.dip_type == "PULLBACK" for e in events_1)

    # Verify cooldown: consecutive trigger indices are >= 15 trading bars apart
    date_to_idx = {b["Date"]: idx for idx, b in enumerate(stock_bars)}
    for prev, curr in zip(events_1, events_1[1:]):
        assert date_to_idx[curr.entry_date] - date_to_idx[prev.entry_date] >= 15

    # Verify ZERO look-ahead bias: drastically mutate prices AFTER the first trigger date
    first_event = events_1[0]
    first_idx = date_to_idx[first_event.entry_date]
    mutated_bars = [dict(b) for b in stock_bars]
    for j in range(first_idx + 1, len(mutated_bars)):
        mutated_bars[j]["Close"] = round(mutated_bars[j]["Close"] * 0.5, 2)
        mutated_bars[j]["Low"] = round(mutated_bars[j]["Low"] * 0.5, 2)

    events_mut, _ = backtest.run_backtest_on_bars(
        {"AAPL": mutated_bars, "VOO": voo_bars},
        mode="pullback",
        cooldown_days=15,
    )
    assert events_mut[0].entry_date == first_event.entry_date
    assert events_mut[0].dip_score == first_event.dip_score
    assert events_mut[0].signal == first_event.signal
    # Forward returns MUST reflect the mutated future (dropped ~50%), proving causality
    assert events_mut[0].ret_20d < -30.0
    assert events_mut[0].max_dd_20d < -30.0


def test_backtest_summary_and_cli_export(monkeypatch, tmp_path: Path, capsys):
    bars = {
        "AAPL": _make_cyclical_uptrend_bars(420),
        "VOO": make_voo_bars(420),
    }
    monkeypatch.setattr(backtest, "fetch_stock_bars", lambda *a, **kw: bars)

    out_json = tmp_path / "bt" / "results.json"
    rc = backtest.main([
        "--tickers", "AAPL",
        "--mode", "pullback",
        "--cooldown", "15",
        "--format", "json",
        "--output", str(out_json),
    ])
    assert rc == 0
    stdout_data = json.loads(capsys.readouterr().out)
    assert stdout_data["total_events"] >= 2
    assert len(stdout_data["summary"]) >= 1
    assert out_json.exists()

    saved = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(saved["events"]) == stdout_data["total_events"]
    # Recovering pullbacks should show positive average 20D return
    assert any((row["Avg 20D %"] or 0) > 0 for row in saved["summary"])

    # Also test CSV export + table formatting
    out_csv = tmp_path / "bt" / "events.csv"
    rc = backtest.main([
        "--tickers", "AAPL",
        "--mode", "pullback",
        "--output", str(out_csv),
    ])
    assert rc == 0
    table_text = capsys.readouterr().out
    assert "STOCK DIP FINDER BACKTEST" in table_text
    assert out_csv.exists()
