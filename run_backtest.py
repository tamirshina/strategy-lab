"""Backtest runner — pull REAL IBKR daily bars and validate the edge (plan §7 gate).

Fetches ~2 years of daily history for every watchlist symbol via the paper
Gateway, runs the trend-pullback strategy through backtest.run() with costs,
and prints honest metrics. This is the gate: do NOT arm bot.py until this shows
a defensible, positive-expectancy edge.

Usage:
    python run_backtest.py                 # full watchlist, default 2Y
    python run_backtest.py AAPL MSFT NVDA  # specific symbols
    python run_backtest.py --duration "3 Y"

Out-of-sample check (plan §8): pass --oos-split to also report metrics on the
first vs. second half of the period separately — if the edge only shows up in
one half, it's likely overfit.
"""
from __future__ import annotations

import argparse

import pandas as pd

from config import HISTORY_DURATION, STARTING_CAPITAL, WATCHLIST
from connection import daily_bars, session
from core.engine import BacktestResult, run
from strategies.trend_pullback import TrendPullback


def fetch_all(ib, symbols: list[str], duration: str) -> dict[str, pd.DataFrame]:
    """Pull daily bars for each symbol; skip any that fail or return nothing."""
    data: dict[str, pd.DataFrame] = {}
    for i, sym in enumerate(symbols, 1):
        try:
            df = daily_bars(ib, sym, duration=duration)
        except Exception as exc:  # noqa: BLE001 — keep going, report at end
            print(f"  [{i}/{len(symbols)}] {sym}: FETCH FAILED ({type(exc).__name__}: {exc})")
            continue
        if df.empty:
            print(f"  [{i}/{len(symbols)}] {sym}: no bars returned (skipped)")
            continue
        print(f"  [{i}/{len(symbols)}] {sym}: {len(df)} bars "
              f"({df.index[0].date()} -> {df.index[-1].date()})")
        data[sym] = df
    return data


def _slice_half(data: dict[str, pd.DataFrame], first: bool) -> dict[str, pd.DataFrame]:
    """Split each symbol's series at its own midpoint for an OOS comparison."""
    out = {}
    for sym, df in data.items():
        mid = len(df) // 2
        out[sym] = df.iloc[:mid] if first else df.iloc[mid:]
    return out


def _report(title: str, data: dict[str, pd.DataFrame]) -> None:
    res = run(TrendPullback(), data, starting_capital=STARTING_CAPITAL)
    print(f"\n=== {title} ===")
    print(res.summary())
    by_reason: dict[str, int] = {}
    for t in res.trades:
        by_reason[t.reason] = by_reason.get(t.reason, 0) + 1
    if by_reason:
        print("Exits by reason: " + ", ".join(f"{k}={v}" for k, v in sorted(by_reason.items())))
    _verdict(res)


def _verdict(res: BacktestResult) -> None:
    """Translate metrics into the plan's gate decision (§7)."""
    if res.n_trades < 30:
        print(f"VERDICT: inconclusive — only {res.n_trades} trades "
              "(too few to trust; widen universe or lengthen period).")
        return
    edge = res.expectancy > 0 and res.profit_factor > 1.0
    if edge:
        print("VERDICT: positive expectancy after costs. Edge looks defensible — "
              "consider an out-of-sample check, then dry-run bot.py.")
    else:
        print("VERDICT: no edge after costs. Do NOT arm the live bot. "
              "Revisit rules / watchlist / params.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the strategy on real IBKR data")
    parser.add_argument("symbols", nargs="*", help="symbols (default: full watchlist)")
    parser.add_argument("--duration", default=HISTORY_DURATION, help='IBKR durationStr, e.g. "2 Y"')
    parser.add_argument("--oos-split", action="store_true",
                        help="also report first-half vs second-half separately")
    args = parser.parse_args()

    symbols = args.symbols or WATCHLIST
    print(f"Fetching {len(symbols)} symbols ({args.duration}) from IBKR...")
    with session() as ib:
        data = fetch_all(ib, symbols, args.duration)

    if not data:
        print("\nNo usable data fetched. Check market-data permissions / symbols.")
        return

    print(f"\nFetched {len(data)}/{len(symbols)} symbols. Running backtest on "
          f"${STARTING_CAPITAL:,.0f} base...")
    _report("Full period", data)

    if args.oos_split:
        _report("In-sample (first half)", _slice_half(data, first=True))
        _report("Out-of-sample (second half)", _slice_half(data, first=False))


if __name__ == "__main__":
    main()
