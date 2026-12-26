"""Output formatting and exporters (terminal table, JSON, CSV, and styled Excel)."""

from __future__ import annotations

import csv
import io
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]


def _rows_from_data(data: Any) -> list[dict[str, Any]]:
    """Normalize either a pandas DataFrame or list[dict] into a list of row dicts."""
    if data is None:
        return []
    if pd is not None and isinstance(data, pd.DataFrame):
        if data.empty:
            return []
        return data.to_dict(orient="records")
    return list(data)


def _fmt_opt(val: Any, fmt: str, suffix: str = "", default: str = "  N/A") -> str:
    if val is None or (isinstance(val, float) and val != val):
        return default
    try:
        return f"{val:{fmt}}{suffix}"
    except (TypeError, ValueError):
        return str(val)


def format_table(
    rows: list[dict[str, Any]],
    total_analyzed: int | None = None,
    top_n: int | None = None,
    show_all: bool = False,
    apply_signal_filter: bool = True,
    market_context: dict[str, Any] | None = None,
    enriched: bool = False,
) -> str:
    """Format screening results as a clean terminal table with market breadth banner."""
    if not rows:
        return "No results to display.\n"

    total_count = total_analyzed if total_analyzed is not None else len(rows)
    display_rows = list(rows)

    if apply_signal_filter and not show_all:
        display_rows = [r for r in display_rows if r.get("Signal") != "NONE"]

    if top_n is not None and top_n > 0 and not show_all:
        display_rows = display_rows[:top_n]

    ctx = market_context or {}
    as_of = ctx.get("as_of_date") or datetime.now().strftime("%Y-%m-%d")
    mode = ctx.get("mode", "all").upper()

    lines: list[str] = []
    width = 160 if enriched else 142
    sep = "=" * width

    lines.append("")
    lines.append(sep)
    lines.append(
        f"  STOCK DIP FINDER  |  Data As-Of: {as_of}  |  Mode: {mode}  |  "
        f"Showing {len(display_rows)} of {total_count} stocks"
    )

    # Market Regime & Breadth Banner
    voo = ctx.get("benchmark")
    breadth = ctx.get("breadth")
    banner_parts: list[str] = []
    if voo:
        banner_parts.append(
            f"VOO ${voo['Price']:.2f} ({voo['1D Change %']:+.2f}%) "
            f"RSI {voo['RSI(14)']:.1f} | vsSMA200 {voo['% vs SMA200']:+.1f}%"
        )
    if breadth:
        banner_parts.append(
            f"Breadth: {breadth['pct_above_sma50']:.0f}% > SMA50, "
            f"{breadth['pct_above_sma200']:.0f}% > SMA200"
        )
    if banner_parts:
        lines.append("  " + "  ||  ".join(banner_parts))
    lines.append(sep)

    if not display_rows:
        lines.append("  No dip opportunities matched your criteria. Use --all or adjust filters.")
        lines.append(sep)
        lines.append("")
        return "\n".join(lines) + "\n"

    header = (
        f"  {'Ticker':<7} {'Company':<21} {'Sector':<13} {'Price':>8} "
        f"{'RSI':>5} {'Trn':>3} {'vs50':>7} {'vs200':>7} {'BB%B':>5} "
        f"{'RVOL':>5} {'RS20':>6} {'Type':<10} {'Score':>5} {'Signal':<8} {'1D%':>7} {'52W Hi':>7}"
    )
    divider = (
        f"  {'-' * 7} {'-' * 21} {'-' * 13} {'-' * 8} "
        f"{'-' * 5} {'-' * 3} {'-' * 7} {'-' * 7} {'-' * 5} "
        f"{'-' * 5} {'-' * 6} {'-' * 10} {'-' * 5} {'-' * 8} {'-' * 7} {'-' * 7}"
    )
    if enriched:
        header += f" {'FwdPE':>6} {'Earnings':>10}"
        divider += f" {'-' * 6} {'-' * 10}"

    lines.append(header)
    lines.append(divider)

    for r in display_rows:
        company = str(r.get("Company", r.get("Ticker", "")))[:20]
        sector = str(r.get("Sector", "Unknown"))[:12]
        turn_icon = "↑" if r.get("Stabilizing") else "↓"
        rs20 = _fmt_opt(r.get("RS 20D vs VOO %"), "+5.1f", "%", default="   N/A")
        line = (
            f"  {str(r['Ticker']):<7} {company:<21} {sector:<13} {r['Price']:>8.2f} "
            f"{r['RSI(14)']:>5.1f} {turn_icon:>3} {r['% vs SMA50']:>+6.1f}% {r['% vs SMA200']:>+6.1f}% "
            f"{r['Bollinger %B']:>5.2f} {r['RVOL']:>4.1f}x {rs20:>6} "
            f"{str(r['Dip Type']):<10} {r['Dip Score']:>5.1f} {str(r['Signal']):<8} "
            f"{r['1D Change %']:>+6.2f}% {r['% From 52W High']:>+6.1f}%"
        )
        if enriched:
            pe_str = _fmt_opt(r.get("Forward P/E"), "6.1f", default="   N/A")
            earn_raw = r.get("Next Earnings")
            earn_str = str(earn_raw)[:10] if earn_raw else "N/A"
            line += f" {pe_str:>6} {earn_str:>10}"
        lines.append(line)

    lines.append(sep)

    # Summary statistics across all rows passed in
    strong = sum(1 for r in rows if r.get("Signal") == "STRONG")
    moderate = sum(1 for r in rows if r.get("Signal") == "MODERATE")
    weak = sum(1 for r in rows if r.get("Signal") == "WEAK")
    pb_active = sum(1 for r in rows if r.get("Signal") != "NONE" and r.get("Dip Type") == "PULLBACK")
    ct_active = sum(1 for r in rows if r.get("Signal") != "NONE" and r.get("Dip Type") == "CONTRARIAN")
    oversold = sum(1 for r in rows if r.get("RSI(14)", 50) < 30)
    overbought = sum(1 for r in rows if r.get("RSI(14)", 50) > 70)

    lines.append(
        f"  Summary: {strong} STRONG | {moderate} MODERATE | {weak} WEAK  "
        f"({pb_active} Pullback-in-Uptrend, {ct_active} Contrarian-Downtrend)"
    )
    lines.append(f"  RSI < 30 (oversold): {oversold} stocks  |  RSI > 70 (overbought): {overbought} stocks")

    active_sectors = Counter(
        r.get("Sector", "Unknown") for r in rows if r.get("Signal") in ("STRONG", "MODERATE")
    )
    if active_sectors:
        top_sectors = ", ".join(f"{sec} ({cnt})" for sec, cnt in active_sectors.most_common(4))
        lines.append(f"  Top Dip Sectors (STRONG/MODERATE): {top_sectors}")

    skipped = ctx.get("skipped_tickers") or []
    if skipped:
        preview = ", ".join(skipped[:8]) + ("..." if len(skipped) > 8 else "")
        lines.append(f"  Skipped ({len(skipped)}): {preview}")

    lines.append("")
    return "\n".join(lines)


def print_table(
    df: Any,
    top_n: int | None = None,
    show_all: bool = False,
    apply_signal_filter: bool = True,
    market_context: dict[str, Any] | None = None,
    enriched: bool = False,
) -> None:
    """Print formatted results table to stdout."""
    rows = _rows_from_data(df)
    output = format_table(
        rows=rows,
        total_analyzed=(market_context or {}).get("total_analyzed", len(rows)),
        top_n=top_n,
        show_all=show_all,
        apply_signal_filter=apply_signal_filter,
        market_context=market_context,
        enriched=enriched,
    )
    print(output, end="")


def format_csv_string(rows: list[dict[str, Any]]) -> str:
    """Serialize rows to a RFC-4180 CSV string."""
    if not rows:
        return ""
    buf = io.StringIO()
    fieldnames = list(rows[0].keys())
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def format_json_string(
    rows: list[dict[str, Any]],
    market_context: dict[str, Any] | None = None,
) -> str:
    """Serialize rows and optional market context to pretty JSON."""
    payload: dict[str, Any] = {
        "as_of_date": (market_context or {}).get("as_of_date"),
        "mode": (market_context or {}).get("mode", "all"),
        "benchmark": (market_context or {}).get("benchmark"),
        "breadth": (market_context or {}).get("breadth"),
        "count": len(rows),
        "results": rows,
    }
    return json.dumps(payload, indent=2, default=str) + "\n"


def export_csv(rows: list[dict[str, Any]], path: str | Path) -> Path:
    """Export results to CSV, auto-creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(format_csv_string(rows), encoding="utf-8")
    print(f"  CSV exported to: {target}", file=sys.stderr)
    return target


def export_json(
    rows: list[dict[str, Any]],
    path: str | Path,
    market_context: dict[str, Any] | None = None,
) -> Path:
    """Export results and market metadata to JSON, auto-creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(format_json_string(rows, market_context=market_context), encoding="utf-8")
    print(f"  JSON exported to: {target}", file=sys.stderr)
    return target


def _write_styled_sheet(ws: Any, rows: list[dict[str, Any]]) -> None:
    """Populate an openpyxl worksheet with styled headers, number formats, and signal colors."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    if not rows:
        ws.append(["No data available"])
        return

    headers = list(rows[0].keys())
    ws.append(headers)

    header_fill = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    signal_fills = {
        "STRONG": PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"),
        "MODERATE": PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid"),
        "WEAK": PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid"),
    }
    signal_fonts = {
        "STRONG": Font(bold=True, color="006100"),
        "MODERATE": Font(bold=True, color="375623"),
        "WEAK": Font(color="9C6500"),
    }
    type_fills = {
        "PULLBACK": PatternFill(start_color="DDEBF7", end_color="DDEBF7", fill_type="solid"),
        "CONTRARIAN": PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid"),
    }

    price_cols = {"Price", "SMA50", "SMA200", "ATR(14)"}
    pct_cols = {
        "% vs SMA50",
        "% vs SMA200",
        "% Below SMA50",
        "% Below SMA200",
        "1D Change %",
        "% From 52W High",
        "RS 20D vs VOO %",
        "RS 60D vs VOO %",
        "Profit Margin %",
    }

    for row_idx, r in enumerate(rows, start=2):
        for col_idx, col_name in enumerate(headers, start=1):
            val = r.get(col_name)
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            if col_name in price_cols and isinstance(val, (int, float)):
                cell.number_format = "$#,##0.00"
            elif col_name in pct_cols and isinstance(val, (int, float)):
                cell.number_format = "+0.0;-0.0;0.0"
            elif col_name == "Signal" and val in signal_fills:
                cell.fill = signal_fills[val]
                cell.font = signal_fonts[val]
                cell.alignment = Alignment(horizontal="center")
            elif col_name == "Dip Type" and val in type_fills:
                cell.fill = type_fills[val]
                cell.alignment = Alignment(horizontal="center")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    # Auto-fit column widths with reasonable bounds
    for col_idx, col_name in enumerate(headers, start=1):
        max_len = len(str(col_name))
        for r in rows[:200]:
            v = r.get(col_name)
            if v is not None:
                max_len = max(max_len, len(str(v)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 10), 32)


def export_excel(
    df: Any,
    path: str | Path,
    market_context: dict[str, Any] | None = None,
    filtered_df: Any = None,
) -> Path:
    """Export results to a formatted multi-sheet Excel workbook via openpyxl."""
    import openpyxl
    from openpyxl.styles import Font

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    all_rows = _rows_from_data(df)
    filt_rows = _rows_from_data(filtered_df) if filtered_df is not None else None

    wb = openpyxl.Workbook()
    if filt_rows is not None and len(filt_rows) != len(all_rows):
        ws_filt = wb.active
        ws_filt.title = "Filtered Dips"
        _write_styled_sheet(ws_filt, filt_rows)

        ws_all = wb.create_sheet("All Stocks")
        _write_styled_sheet(ws_all, all_rows)
    else:
        ws_main = wb.active
        ws_main.title = "Dip Analysis"
        _write_styled_sheet(ws_main, all_rows)

    # Market Summary metadata sheet
    ws_sum = wb.create_sheet("Market Summary")
    ctx = market_context or {}
    ws_sum.append(["Metric", "Value"])
    ws_sum["A1"].font = Font(bold=True)
    ws_sum["B1"].font = Font(bold=True)

    summary_items = [
        ("Data As-Of Date", ctx.get("as_of_date", "Unknown")),
        ("Generated At", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Scoring Mode", ctx.get("mode", "all")),
        ("Total Stocks Analyzed", len(all_rows)),
        ("STRONG Signals", sum(1 for r in all_rows if r.get("Signal") == "STRONG")),
        ("MODERATE Signals", sum(1 for r in all_rows if r.get("Signal") == "MODERATE")),
        ("WEAK Signals", sum(1 for r in all_rows if r.get("Signal") == "WEAK")),
        ("RSI < 30 Count", sum(1 for r in all_rows if r.get("RSI(14)", 50) < 30)),
        ("RSI > 70 Count", sum(1 for r in all_rows if r.get("RSI(14)", 50) > 70)),
    ]

    voo = ctx.get("benchmark")
    if voo:
        summary_items.extend([
            ("Benchmark (VOO) Price", voo.get("Price")),
            ("Benchmark (VOO) 1D %", voo.get("1D Change %")),
            ("Benchmark (VOO) RSI(14)", voo.get("RSI(14)")),
            ("Benchmark (VOO) % vs SMA200", voo.get("% vs SMA200")),
        ])

    breadth = ctx.get("breadth")
    if breadth:
        summary_items.extend([
            ("Breadth: % > SMA50", round(breadth["pct_above_sma50"], 1)),
            ("Breadth: % > SMA200", round(breadth["pct_above_sma200"], 1)),
        ])

    skipped = ctx.get("skipped_tickers") or []
    summary_items.append(("Skipped Tickers", ", ".join(skipped) if skipped else "None"))

    for k, v in summary_items:
        ws_sum.append([k, v])

    ws_sum.column_dimensions["A"].width = 28
    ws_sum.column_dimensions["B"].width = 40

    wb.save(str(target))
    print(f"  Excel exported to: {target}", file=sys.stderr)
    return target


def export_results(
    results: Any,
    path: str | Path,
    market_context: dict[str, Any] | None = None,
    filtered: Any = None,
) -> Path:
    """Dispatch file export automatically based on file extension (.xlsx, .csv, .json)."""
    target = Path(path)
    ext = target.suffix.lower()
    export_rows = _rows_from_data(filtered if filtered is not None else results)

    if ext == ".csv":
        return export_csv(export_rows, target)
    if ext == ".json":
        return export_json(export_rows, target, market_context=market_context)
    if ext in (".xlsx", ".xlsm"):
        return export_excel(results, target, market_context=market_context, filtered_df=filtered)
    raise ValueError(f"Unsupported export format {ext!r}. Use .xlsx, .csv, or .json.")
