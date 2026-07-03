"""Daily live-paper trading loop (plan §7 milestone 5).

Flow once per day, after the close:
    connect -> sync positions/equity -> manage exits -> scan -> rank
    -> size via risk.validate() -> place bracket orders (entry + attached stop)
    -> log everything -> disconnect

GATE (plan §7): do NOT run this until backtest.py shows a defensible,
positive-expectancy edge after fees/slippage on out-of-sample data. The
--armed flag is required as a deliberate safety interlock; without it the bot
runs a dry-run (logs intended orders, places nothing).

Every order's stop is attached at entry as a bracket — never "watch it
manually" (plan §3). Nothing is ordered without passing risk.validate().
"""
from __future__ import annotations

import argparse

import pandas as pd

import trade_log as tl
from config import (
    HISTORY_DURATION,
    RISK,
    STARTING_CAPITAL,
    USE_LIVE_CAPITAL,
    WATCHLIST,
)
from connection import account_summary, daily_bars, session
from core.risk import ExistingPosition, ProposedTrade, validate
from core.strategy import EntrySignal
from strategies.trend_pullback import TrendPullback


def _capital(ib) -> float:
    """Capital base for sizing.

    Default: a FIXED STARTING_CAPITAL (plan's intent — ~$100/trade), regardless
    of the real paper balance. Set USE_LIVE_CAPITAL=1 to size off live
    NetLiquidation instead.
    """
    if not USE_LIVE_CAPITAL:
        return STARTING_CAPITAL
    try:
        return account_summary(ib).get("NetLiquidation", STARTING_CAPITAL)
    except Exception:
        return STARTING_CAPITAL


def _rank_signals(signals: list[EntrySignal]) -> list[EntrySignal]:
    """When more signals appear than we can take, prefer the most oversold
    (lowest RSI). Plan §10 leaves the exact ranking open — RSI is the default.
    """
    return sorted(signals, key=lambda s: s.meta.get("rsi", 0.0))


def run_once(ib, armed: bool) -> None:
    tl.init_db()
    strategy = TrendPullback()
    capital = _capital(ib)
    db_positions = tl.open_positions()
    existing = [
        ExistingPosition(p["symbol"], p["shares"], p["entry"], p["stop"])
        for p in db_positions
    ]
    held_symbols = {p.symbol for p in existing}

    print(f"Equity: ${capital:,.2f} | open positions: {len(existing)}")

    # --- 1. Manage exits on currently held names (target / time stop) ---
    for pos in existing:
        df = daily_bars(ib, pos.symbol, duration=HISTORY_DURATION)
        feat = strategy.features(df)
        if len(feat) == 0:
            continue
        if strategy.exit(feat, len(feat) - 1):
            print(f"  EXIT signal (target) {pos.symbol}: close above 5-day SMA")
            if armed:
                _close_position(ib, pos)
            tl.log_trade(pos.symbol, "SELL", pos.shares, float(feat.iloc[-1]["close"]),
                         note="target exit" + ("" if armed else " (dry-run)"))

    # --- 2. Scan watchlist for fresh entries ---
    signals: list[EntrySignal] = []
    for symbol in WATCHLIST:
        if symbol in held_symbols:
            continue
        df = daily_bars(ib, symbol, duration=HISTORY_DURATION)
        sig = strategy.scan(df, symbol)
        if sig is not None:
            signals.append(sig)

    # --- 3. Rank, size, validate, and place bracket orders ---
    slots = max(0, RISK.max_concurrent_positions - len(existing))
    for sig in _rank_signals(signals):
        trade = ProposedTrade(sig.symbol, sig.entry, sig.stop, target=None)
        res = validate(trade, capital, existing, RISK)
        tl.log_signal(sig.symbol, str(sig.date.date()), sig.entry, sig.stop,
                      sig.meta["atr"], sig.meta["rsi"], res.ok, res.reasons)
        if not res.ok:
            print(f"  SKIP {sig.symbol}: {', '.join(res.reasons)}")
            continue
        if slots <= 0:
            print(f"  SKIP {sig.symbol}: no free position slots")
            continue
        print(f"  ENTER {sig.symbol}: {res.shares} sh @ ~{sig.entry:.2f}, "
              f"stop {sig.stop:.2f}, risk ${res.risk_dollars:.0f}")
        if armed:
            _place_bracket(ib, sig, res.shares)
        tl.log_trade(sig.symbol, "BUY", res.shares, sig.entry, stop=sig.stop,
                     note="entry" + ("" if armed else " (dry-run)"))
        tl.upsert_position(sig.symbol, res.shares, sig.entry, sig.stop)
        existing.append(ExistingPosition(sig.symbol, res.shares, sig.entry, sig.stop))
        slots -= 1


def _place_bracket(ib, sig: EntrySignal, shares: int) -> None:
    """Place a market BUY with an ATTACHED stop (bracket). Stop never manual."""
    from ib_async import Stock

    contract = Stock(sig.symbol, "SMART", "USD")
    ib.qualifyContracts(contract)
    bracket = ib.bracketOrder(
        action="BUY",
        quantity=shares,
        limitPrice=sig.entry,
        takeProfitPrice=sig.entry * 100,  # no fixed target; exit is rule-based
        stopLossPrice=round(sig.stop, 2),
    )
    # Drop the take-profit leg: our target exit is a daily-close rule, not a price.
    for order in bracket:
        if order.orderType == "LMT" and order.action == "SELL":
            continue
        ib.placeOrder(contract, order)


def _close_position(ib, pos: ExistingPosition) -> None:
    from ib_async import MarketOrder, Stock

    contract = Stock(pos.symbol, "SMART", "USD")
    ib.qualifyContracts(contract)
    ib.placeOrder(contract, MarketOrder("SELL", pos.shares))
    tl.close_position(pos.symbol)


def main() -> None:
    parser = argparse.ArgumentParser(description="IBKR paper swing bot — daily run")
    parser.add_argument(
        "--armed", action="store_true",
        help="actually place orders. Without it, dry-run (logs intent only).",
    )
    args = parser.parse_args()

    mode = "ARMED (placing orders)" if args.armed else "DRY-RUN (no orders placed)"
    print(f"=== Daily run — {mode} ===")
    if args.armed:
        print("Reminder: only arm after backtest shows a defensible edge (plan §7 gate).")

    with session() as ib:
        run_once(ib, armed=args.armed)


if __name__ == "__main__":
    main()
