"""Backtest engine — strategy-agnostic historical simulation with costs.

This is the original, carefully-built engine generalised to drive ANY object
satisfying the Strategy interface (core/strategy.py). The mechanics are
unchanged; only the strategy-specific calls became polymorphic.

Honesty guards (plan §8):
  * Costs: commission + slippage applied to every fill.
  * No look-ahead: a signal at bar i's close is acted on at bar i+1's OPEN
    (you cannot trade the close you are using to decide). Exits likewise fill
    at the next open, except the hard stop, which can trigger intraday.
  * Shares sized by the SAME risk module the live bot uses.

Accounting model:
    equity = cash + sum(open position market value)
Cash is decremented on every buy (incl. commission) and credited on every
sell. Position sizing uses current equity as the capital base, so the 1% risk
and 20% position caps track the account as it grows or shrinks.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.params import BACKTEST, RISK, BacktestParams, RiskParams
from core.risk import ExistingPosition, ProposedTrade, position_size, validate
from core.strategy import EntrySignal, Strategy


@dataclass
class ClosedTrade:
    symbol: str
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    shares: int
    entry: float
    exit: float
    stop: float
    bars_held: int
    reason: str          # "target" | "stop" | "time"
    pnl: float           # net of costs
    r_multiple: float    # pnl / initial risk dollars


@dataclass
class _OpenPos:
    symbol: str
    entry_date: pd.Timestamp
    entry_i: int
    shares: int
    entry: float          # actual fill price (incl. slippage)
    stop: float
    risk_dollars: float   # initial dollar risk, for R-multiple


@dataclass
class BacktestResult:
    trades: list[ClosedTrade] = field(default_factory=list)
    equity_curve: list[tuple[pd.Timestamp, float]] = field(default_factory=list)
    starting_capital: float = 0.0
    strategy_name: str = ""

    # --- metrics (plan §9) ---
    @property
    def n_trades(self) -> int:
        return len(self.trades)

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        return sum(1 for t in self.trades if t.pnl > 0) / len(self.trades)

    @property
    def avg_r(self) -> float:
        if not self.trades:
            return 0.0
        return sum(t.r_multiple for t in self.trades) / len(self.trades)

    @property
    def expectancy(self) -> float:
        """Average net P&L per trade (dollars)."""
        if not self.trades:
            return 0.0
        return sum(t.pnl for t in self.trades) / len(self.trades)

    @property
    def profit_factor(self) -> float:
        gross_win = sum(t.pnl for t in self.trades if t.pnl > 0)
        gross_loss = -sum(t.pnl for t in self.trades if t.pnl < 0)
        if gross_loss == 0:
            return float("inf") if gross_win > 0 else 0.0
        return gross_win / gross_loss

    @property
    def final_equity(self) -> float:
        return self.equity_curve[-1][1] if self.equity_curve else self.starting_capital

    @property
    def total_return_pct(self) -> float:
        if self.starting_capital == 0:
            return 0.0
        return (self.final_equity - self.starting_capital) / self.starting_capital

    @property
    def max_drawdown_pct(self) -> float:
        peak = self.starting_capital
        max_dd = 0.0
        for _, eq in self.equity_curve:
            peak = max(peak, eq)
            if peak > 0:
                max_dd = max(max_dd, (peak - eq) / peak)
        return max_dd

    def summary(self) -> str:
        head = f"Strategy: {self.strategy_name}\n" if self.strategy_name else ""
        return (
            head
            + f"Trades: {self.n_trades}\n"
            f"Win rate: {self.win_rate:.1%}\n"
            f"Avg R: {self.avg_r:+.2f}\n"
            f"Expectancy/trade: ${self.expectancy:+.2f}\n"
            f"Profit factor: {self.profit_factor:.2f}\n"
            f"Total return: {self.total_return_pct:+.1%}\n"
            f"Max drawdown: {self.max_drawdown_pct:.1%}\n"
            f"Final equity: ${self.final_equity:,.2f}"
        )


# --- cost model ----------------------------------------------------------

def _commission(shares: int, bp: BacktestParams) -> float:
    return max(bp.min_commission, shares * bp.commission_per_share)


def _buy_fill(price: float, bp: BacktestParams) -> float:
    return price * (1 + bp.slippage_pct)   # pay up on entry


def _sell_fill(price: float, bp: BacktestParams) -> float:
    return price * (1 - bp.slippage_pct)   # give up on exit


# --- engine --------------------------------------------------------------

def run(
    strategy: Strategy,
    data: dict[str, pd.DataFrame],
    starting_capital: float,
    rparams: RiskParams = RISK,
    bparams: BacktestParams = BACKTEST,
    trade_start: pd.Timestamp | None = None,
) -> BacktestResult:
    """Run a portfolio backtest of `strategy` across multiple symbols.

    `data` maps symbol -> daily OHLCV DataFrame (date index, oldest first).
    The engine is strategy-agnostic: all signal logic comes from `strategy`,
    while sizing, the hard stop, the time stop, costs and accounting are owned
    here so every strategy is tested on identical, honest terms.

    `trade_start`: bars before this date are used only for indicator warm-up —
    no entries are taken and no equity is recorded. Indicators are causal
    (backward-looking), so this reproduces exactly what a live run beginning on
    `trade_start` would see, and it is how out-of-sample validation isolates an
    untouched window (core/validation.py).
    """
    feats = {sym: strategy.features(df) for sym, df in data.items()}
    calendar = (
        sorted(set().union(*(set(f.index) for f in feats.values()))) if feats else []
    )

    cash = starting_capital
    open_pos: dict[str, _OpenPos] = {}
    result = BacktestResult(starting_capital=starting_capital, strategy_name=strategy.name)

    # Orders decided on the prior close, filled at today's open (no look-ahead).
    pending_entries: list[EntrySignal] = []
    pending_exits: list[tuple[str, str]] = []  # (symbol, reason)

    def equity_now(date) -> float:
        open_value = 0.0
        for sym, pos in open_pos.items():
            f = feats[sym]
            price = float(f.loc[date]["close"]) if date in f.index else pos.entry
            open_value += pos.shares * price
        return cash + open_value

    for date in calendar:
        # Warm-up window: indicators accumulate history, but nothing trades
        # and no equity is recorded. No positions can exist here because the
        # whole loop body is skipped, so there is nothing to fill or exit.
        if trade_start is not None and date < trade_start:
            continue

        # --- 1. Fill exits pending from yesterday, at today's open ---
        for sym, reason in pending_exits:
            if sym not in open_pos or date not in feats[sym].index:
                continue
            f = feats[sym]
            cash += _close(open_pos[sym], date, float(f.loc[date]["open"]),
                           reason, result, bparams, exit_i=f.index.get_loc(date))
            del open_pos[sym]
        pending_exits = []

        # --- 2. Fill entries pending from yesterday, at today's open ---
        for sig in pending_entries:
            f = feats[sig.symbol]
            if sig.symbol in open_pos or date not in f.index:
                continue
            fill = _buy_fill(float(f.loc[date]["open"]), bparams)
            base = equity_now(date)
            shares = position_size(base, fill, sig.stop, rparams)
            if shares <= 0:
                continue
            cost = shares * fill + _commission(shares, bparams)
            if cost > cash:
                # Scale down to affordable size rather than skip entirely.
                shares = int((cash - bparams.min_commission) // fill)
                if shares <= 0:
                    continue
                cost = shares * fill + _commission(shares, bparams)
                if cost > cash:
                    continue
            cash -= cost
            open_pos[sig.symbol] = _OpenPos(
                symbol=sig.symbol, entry_date=date, entry_i=f.index.get_loc(date),
                shares=shares, entry=fill, stop=sig.stop,
                risk_dollars=shares * (fill - sig.stop),
            )
        pending_entries = []

        # --- 3. Intraday hard-stop check (stop can gap below open) ---
        for sym, pos in list(open_pos.items()):
            f = feats[sym]
            if date not in f.index:
                continue
            row = f.loc[date]
            if float(row["low"]) <= pos.stop:
                fill_price = min(pos.stop, float(row["open"]))  # gap-through honesty
                cash += _close(pos, date, fill_price, "stop", result, bparams,
                               exit_i=f.index.get_loc(date))
                del open_pos[sym]

        # --- 4. Decide exits on today's close -> act next open ---
        for sym, pos in list(open_pos.items()):
            f = feats[sym]
            if date not in f.index:
                continue
            i = f.index.get_loc(date)
            if strategy.exit(f, i):
                pending_exits.append((sym, "target"))
            elif (strategy.time_stop_days is not None
                  and (i - pos.entry_i) >= strategy.time_stop_days):
                pending_exits.append((sym, "time"))

        # --- 5. Scan for new entries on today's close -> act next open ---
        held = set(open_pos.keys()) | {s for s, _ in pending_exits}
        base_capital = equity_now(date)
        existing = [
            ExistingPosition(p.symbol, p.shares, p.entry, p.stop)
            for p in open_pos.values()
        ]
        for sym, f in feats.items():
            if sym in held or date not in f.index:
                continue
            i = f.index.get_loc(date)
            sig = strategy.entry(f, i, sym)
            if sig is None:
                continue
            res = validate(
                ProposedTrade(sym, sig.entry, sig.stop, target=None),
                base_capital, existing, rparams,
            )
            if res.ok:
                pending_entries.append(sig)
                # Reserve a slot so we don't over-commit within the same day.
                existing.append(ExistingPosition(sym, res.shares, sig.entry, sig.stop))

        # --- 6. Record equity for the curve ---
        result.equity_curve.append((date, equity_now(date)))

    # Liquidate anything still open at the final close (honest accounting).
    if result.equity_curve:
        last = calendar[-1]
        for sym, pos in list(open_pos.items()):
            f = feats[sym]
            if last in f.index:
                cash += _close(pos, last, float(f.loc[last]["close"]),
                               "time", result, bparams, exit_i=f.index.get_loc(last))
                del open_pos[sym]
        result.equity_curve[-1] = (last, cash)

    return result


def _close(pos: _OpenPos, date, raw_price: float, reason: str,
           result: BacktestResult, bp: BacktestParams, exit_i: int | None = None) -> float:
    """Close a position; append the ClosedTrade and return cash proceeds."""
    fill = _sell_fill(raw_price, bp)
    proceeds = pos.shares * fill - _commission(pos.shares, bp)
    cost_basis = pos.shares * pos.entry + _commission(pos.shares, bp)
    pnl = proceeds - cost_basis
    r = pnl / pos.risk_dollars if pos.risk_dollars > 0 else 0.0
    bars = (exit_i - pos.entry_i) if exit_i is not None else 0
    result.trades.append(
        ClosedTrade(
            symbol=pos.symbol, entry_date=pos.entry_date, exit_date=date,
            shares=pos.shares, entry=pos.entry, exit=fill, stop=pos.stop,
            bars_held=bars, reason=reason, pnl=pnl, r_multiple=r,
        )
    )
    return proceeds
