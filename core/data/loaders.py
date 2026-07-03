"""Offline data loading — backtest on real historical data without a live feed.

The engine only needs `dict[symbol -> OHLCV DataFrame]` shaped exactly like the
IBKR feed: columns [open, high, low, close, volume], a DatetimeIndex, oldest
first. These loaders produce that shape from local CSV/Parquet files so a
backtest is reproducible and runs with no Gateway connected.

CSV/Parquet convention: one file per symbol, named <SYMBOL>.csv / <SYMBOL>.parquet,
with a date column (named 'date', case-insensitive, or the first column) and
open/high/low/close/volume columns (case-insensitive).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

_OHLCV = ["open", "high", "low", "close", "volume"]


def _normalize(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Coerce an arbitrary OHLCV frame into the engine's canonical shape."""
    df = df.rename(columns={c: str(c).strip().lower() for c in df.columns})

    if not isinstance(df.index, pd.DatetimeIndex):
        date_col = next((c for c in df.columns if c == "date"), None) or df.columns[0]
        df = df.set_index(date_col)
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"

    missing = [c for c in _OHLCV if c not in df.columns]
    if missing:
        raise ValueError(f"{symbol}: missing column(s) {missing}; have {list(df.columns)}")

    df = df[_OHLCV].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).sort_index()
    return df


def load_csv(path: str | Path, symbol: str | None = None) -> pd.DataFrame:
    """Load a single symbol's daily bars from a CSV file."""
    path = Path(path)
    return _normalize(pd.read_csv(path), symbol or path.stem)


def load_parquet(path: str | Path, symbol: str | None = None) -> pd.DataFrame:
    path = Path(path)
    return _normalize(pd.read_parquet(path), symbol or path.stem)


def load_dir(directory: str | Path, symbols: list[str] | None = None) -> dict[str, pd.DataFrame]:
    """Load every CSV/Parquet in a directory into a symbol -> DataFrame map.

    The symbol is the filename stem (e.g. AAPL.csv -> "AAPL"). Pass `symbols` to
    restrict the load to a subset. Empty/unparseable files are skipped with a
    note so one bad file never aborts the whole run.
    """
    directory = Path(directory)
    if not directory.is_dir():
        raise NotADirectoryError(f"not a directory: {directory}")

    loaders = {".csv": load_csv, ".parquet": load_parquet}
    wanted = set(symbols) if symbols else None
    data: dict[str, pd.DataFrame] = {}
    for file in sorted(directory.iterdir()):
        loader = loaders.get(file.suffix.lower())
        if loader is None:
            continue
        symbol = file.stem.upper()
        if wanted is not None and symbol not in wanted:
            continue
        try:
            df = loader(file, symbol)
        except Exception as exc:  # noqa: BLE001 — skip bad file, keep going
            print(f"  {symbol}: skipped ({type(exc).__name__}: {exc})")
            continue
        if df.empty:
            print(f"  {symbol}: no usable rows (skipped)")
            continue
        data[symbol] = df
    return data
