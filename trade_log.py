"""SQLite trade log — every signal, order, fill, and exit recorded (plan §4, §8).

Append-only by design: we log everything so live-vs-backtest divergence can be
audited later. Pure stdlib sqlite3, no ORM.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Iterator

from config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    signal_date TEXT NOT NULL,
    entry REAL NOT NULL,
    stop REAL NOT NULL,
    atr REAL NOT NULL,
    rsi REAL NOT NULL,
    accepted INTEGER NOT NULL,      -- 1 if passed risk.validate()
    reject_reasons TEXT             -- comma-joined reasons when rejected
);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,             -- BUY / SELL
    shares INTEGER NOT NULL,
    price REAL NOT NULL,
    stop REAL,
    order_ref TEXT,                 -- IBKR order id / perm id
    note TEXT
);

CREATE TABLE IF NOT EXISTS positions (
    symbol TEXT PRIMARY KEY,
    shares INTEGER NOT NULL,
    entry REAL NOT NULL,
    stop REAL NOT NULL,
    opened TEXT NOT NULL,
    bars_held INTEGER NOT NULL DEFAULT 0
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _conn(db_path: str = DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str = DB_PATH) -> None:
    with _conn(db_path) as conn:
        conn.executescript(_SCHEMA)


def log_signal(
    symbol: str,
    signal_date: str,
    entry: float,
    stop: float,
    atr: float,
    rsi: float,
    accepted: bool,
    reject_reasons: tuple[str, ...] = (),
    db_path: str = DB_PATH,
) -> None:
    with _conn(db_path) as conn:
        conn.execute(
            "INSERT INTO signals (ts, symbol, signal_date, entry, stop, atr, rsi, "
            "accepted, reject_reasons) VALUES (?,?,?,?,?,?,?,?,?)",
            (_now(), symbol, signal_date, entry, stop, atr, rsi,
             int(accepted), ", ".join(reject_reasons)),
        )


def log_trade(
    symbol: str,
    side: str,
    shares: int,
    price: float,
    stop: float | None = None,
    order_ref: str | None = None,
    note: str | None = None,
    db_path: str = DB_PATH,
) -> None:
    with _conn(db_path) as conn:
        conn.execute(
            "INSERT INTO trades (ts, symbol, side, shares, price, stop, order_ref, note) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (_now(), symbol, side, shares, price, stop, order_ref, note),
        )


def upsert_position(
    symbol: str, shares: int, entry: float, stop: float, db_path: str = DB_PATH
) -> None:
    with _conn(db_path) as conn:
        conn.execute(
            "INSERT INTO positions (symbol, shares, entry, stop, opened, bars_held) "
            "VALUES (?,?,?,?,?,0) "
            "ON CONFLICT(symbol) DO UPDATE SET shares=excluded.shares, "
            "entry=excluded.entry, stop=excluded.stop",
            (symbol, shares, entry, stop, _now()),
        )


def close_position(symbol: str, db_path: str = DB_PATH) -> None:
    with _conn(db_path) as conn:
        conn.execute("DELETE FROM positions WHERE symbol = ?", (symbol,))


def open_positions(db_path: str = DB_PATH) -> list[sqlite3.Row]:
    with _conn(db_path) as conn:
        return list(conn.execute("SELECT * FROM positions ORDER BY symbol"))


def all_trades(db_path: str = DB_PATH) -> list[sqlite3.Row]:
    with _conn(db_path) as conn:
        return list(conn.execute("SELECT * FROM trades ORDER BY id"))
