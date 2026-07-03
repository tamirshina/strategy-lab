"""IBKR connection layer (plan §5) — connect/disconnect, account, daily bars.

Uses ib_async (successor to ib_insync). The Gateway holds the authenticated
session; this code only talks to a local socket and never sees a password.

Run this file directly for Milestone 1 (the connection test):
    python connection.py
It connects, prints the paper account balance, and pulls one stock's recent
daily bars — proving Gateway/port/data work end to end.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import pandas as pd

from config import BAR_SIZE, HISTORY_DURATION, IB_CLIENT_ID, IB_HOST, IB_PORT


def connect(host: str = IB_HOST, port: int = IB_PORT, client_id: int = IB_CLIENT_ID):
    """Connect to a running IB Gateway and return the IB handle.

    ib_async is imported lazily so the rest of the codebase (indicators, risk,
    backtest, tests) works without the IBKR dependency installed.
    """
    from ib_async import IB

    ib = IB()
    ib.connect(host, port, clientId=client_id)
    return ib


@contextmanager
def session(host: str = IB_HOST, port: int = IB_PORT, client_id: int = IB_CLIENT_ID) -> Iterator:
    """Context manager that guarantees disconnect."""
    ib = connect(host, port, client_id)
    try:
        yield ib
    finally:
        ib.disconnect()


def account_summary(ib) -> dict[str, float]:
    """Return key account figures (NetLiquidation, AvailableFunds, etc.)."""
    rows = ib.accountSummary()
    wanted = {"NetLiquidation", "AvailableFunds", "BuyingPower", "TotalCashValue"}
    return {r.tag: float(r.value) for r in rows if r.tag in wanted}


def daily_bars(
    ib,
    symbol: str,
    duration: str = HISTORY_DURATION,
    bar_size: str = BAR_SIZE,
    exchange: str = "SMART",
    currency: str = "USD",
) -> pd.DataFrame:
    """Fetch historical daily bars for a US stock as an OHLCV DataFrame.

    Returns columns [open, high, low, close, volume] indexed by date, oldest
    first — the exact shape strategy/backtest expect.
    """
    from ib_async import Stock, util

    contract = Stock(symbol, exchange, currency)
    ib.qualifyContracts(contract)
    bars = ib.reqHistoricalData(
        contract,
        endDateTime="",
        durationStr=duration,
        barSizeSetting=bar_size,
        whatToShow="TRADES",
        useRTH=True,
        formatDate=1,
    )
    df = util.df(bars)
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = df.set_index("date")[["open", "high", "low", "close", "volume"]]
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def _connection_test() -> None:
    """Milestone 1: connect, print balance, fetch one stock's daily bars."""
    print(f"Connecting to IB Gateway at {IB_HOST}:{IB_PORT} (clientId={IB_CLIENT_ID})...")
    try:
        with session() as ib:
            summary = account_summary(ib)
            print("\n=== Paper account summary ===")
            for tag, value in summary.items():
                print(f"  {tag:18s} {value:>14,.2f}")

            symbol = "AAPL"
            print(f"\n=== Fetching daily bars for {symbol} ===")
            df = daily_bars(ib, symbol, duration="1 M")
            if df.empty:
                print("  No bars returned (check market-data permissions).")
            else:
                print(df.tail(5).to_string())
            print("\nConnection test OK — foundation verified.")
    except Exception as exc:  # noqa: BLE001 — surface the exact failure for setup
        print(f"\nConnection test FAILED: {type(exc).__name__}: {exc}")
        print("Checklist: Gateway running & logged into PAPER account? "
              f"Port {IB_PORT} (paper Gateway = 4002)? Read-Only API unchecked? "
              "127.0.0.1 in Trusted IPs?")
        raise


if __name__ == "__main__":
    _connection_test()
