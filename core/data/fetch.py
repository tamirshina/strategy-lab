"""Fetch real daily OHLCV from Yahoo Finance into the offline data dir.

This unblocks backtesting without a live IBKR Gateway (plan §10 open decision:
"data source for backtest history"). It writes one <SYMBOL>.csv per symbol in
exactly the shape core.data.loaders expects — a `date` column plus
open/high/low/close/volume — so the CLI and engine consume it unchanged.

Usage (also wired into the stratlab CLI as `fetch`):
    from core.data.fetch import fetch_symbols
    fetch_symbols(["AAPL", "MSFT"], out_dir="./data", period="2y")

Yahoo data is free and adequate for research; it is NOT what the live bot
trades on. Treat divergence from IBKR bars as expected (plan §9).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

_OHLCV = ["open", "high", "low", "close", "volume"]


def fetch_symbol(symbol: str, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """Return a normalized daily OHLCV frame for one symbol (date-indexed)."""
    import yfinance as yf  # imported lazily so the core has no hard yf dependency

    raw = yf.download(
        symbol, period=period, interval=interval,
        auto_adjust=True, progress=False, multi_level_index=False,
    )
    if raw is None or raw.empty:
        raise ValueError(f"{symbol}: no data returned (bad ticker or rate-limited?)")

    df = raw.rename(columns={c: str(c).strip().lower() for c in raw.columns})
    missing = [c for c in _OHLCV if c not in df.columns]
    if missing:
        raise ValueError(f"{symbol}: yfinance missing {missing}; got {list(df.columns)}")
    df = df[_OHLCV]
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.dropna(subset=["open", "high", "low", "close"]).sort_index()


def fetch_symbols(
    symbols: list[str], out_dir: str | Path = "./data",
    period: str = "2y", interval: str = "1d",
) -> dict[str, int]:
    """Fetch each symbol and write <SYMBOL>.csv into out_dir.

    Returns symbol -> rows written. One bad ticker is reported and skipped so it
    never aborts the whole pull.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}
    for sym in symbols:
        sym = sym.strip().upper()
        if not sym:
            continue
        try:
            df = fetch_symbol(sym, period=period, interval=interval)
        except Exception as exc:  # noqa: BLE001 — skip bad ticker, keep going
            print(f"  {sym}: skipped ({type(exc).__name__}: {exc})")
            continue
        path = out / f"{sym}.csv"
        df.to_csv(path)
        written[sym] = len(df)
        print(f"  {sym}: {len(df)} bars -> {path}")
    return written
