"""Lightweight local JSON disk cache for OHLCV stock data with TTL support."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "ohlcv"


def _safe_filename(ticker: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in ticker.upper())


class OHLCVCache:
    """File-backed per-ticker OHLCV cache with TTL expiration.

    Each ticker is stored as a compact JSON file containing metadata (`fetched_at`,
    `period_days`, `ticker`) and an ordered list of OHLCV bar dicts:
    `{"Date": "YYYY-MM-DD", "Open": ..., "High": ..., "Low": ..., "Close": ..., "Volume": ...}`.
    """

    def __init__(self, cache_dir: str | Path | None = None, ttl_minutes: int = 60):
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.ttl_seconds = max(0, int(ttl_minutes)) * 60

    def _path_for(self, ticker: str) -> Path:
        return self.cache_dir / f"{_safe_filename(ticker)}.json"

    def get(
        self,
        ticker: str,
        min_period_days: int,
        now: float | None = None,
    ) -> list[dict[str, Any]] | None:
        """Return cached OHLCV bar list if fresh and covers at least `min_period_days`."""
        path = self._path_for(ticker)
        if not path.exists():
            return None

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

        fetched_at = payload.get("fetched_at")
        cached_period = payload.get("period_days", 0)
        bars = payload.get("bars")

        if not isinstance(fetched_at, (int, float)) or not isinstance(bars, list) or not bars:
            return None

        current_time = time.time() if now is None else now
        if self.ttl_seconds > 0 and (current_time - fetched_at) > self.ttl_seconds:
            return None
        if self.ttl_seconds == 0:
            return None
        if cached_period < min_period_days:
            return None

        return bars

    def set(
        self,
        ticker: str,
        period_days: int,
        bars: list[dict[str, Any]],
        now: float | None = None,
    ) -> None:
        """Persist OHLCV bars for a ticker to disk."""
        if not bars:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "ticker": ticker.upper(),
            "fetched_at": time.time() if now is None else now,
            "period_days": int(period_days),
            "last_bar_date": bars[-1].get("Date") if isinstance(bars[-1], dict) else None,
            "bars": bars,
        }
        tmp_path = self._path_for(ticker).with_suffix(".json.tmp")
        target_path = self._path_for(ticker)
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        tmp_path.replace(target_path)

    def clear(self) -> int:
        """Delete all cached ticker files. Returns count of removed files."""
        if not self.cache_dir.exists():
            return 0
        removed = 0
        for f in self.cache_dir.glob("*.json"):
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
        return removed


def dataframe_to_bars(df: Any) -> list[dict[str, Any]]:
    """Convert a pandas OHLCV DataFrame into normalized JSON-serializable bar dicts."""
    bars: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        date_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        close = row.get("Close")
        if close is None or close != close:  # NaN check
            continue
        open_val = row.get("Open", close)
        high_val = row.get("High", close)
        low_val = row.get("Low", close)
        vol_val = row.get("Volume", 0.0)
        bars.append({
            "Date": date_str,
            "Open": float(close if open_val != open_val else open_val),
            "High": float(close if high_val != high_val else high_val),
            "Low": float(close if low_val != low_val else low_val),
            "Close": float(close),
            "Volume": float(0.0 if vol_val != vol_val else vol_val),
        })
    return bars


def bars_to_dataframe(bars: list[dict[str, Any]]) -> Any:
    """Convert OHLCV bar dicts back into a DatetimeIndex pandas DataFrame."""
    import pandas as pd

    if not bars:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    df = pd.DataFrame(bars)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.set_index("Date").sort_index()
    return df[["Open", "High", "Low", "Close", "Volume"]]
