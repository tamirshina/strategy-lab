"""Risk management — the core enforcement logic (plan §3).

Pure functions: position sizing, stop placement, and a validate() gate that
enforces every limit in RiskParams. The live bot and the backtest engine both
size through this single source of truth — no order/fill is ever taken that
fails this check.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.params import RISK, RiskParams


@dataclass(frozen=True)
class ProposedTrade:
    """A candidate long entry, fully specified before sizing/validation."""

    symbol: str
    entry: float          # intended entry price (e.g. prior close)
    stop: float           # stop-loss price (below entry for a long)
    target: float | None  # optional target for R:R math (None = open-ended)


@dataclass(frozen=True)
class ExistingPosition:
    """An open position, used to compute current portfolio risk/exposure."""

    symbol: str
    shares: int
    entry: float
    stop: float

    @property
    def open_risk_dollars(self) -> float:
        return self.shares * max(0.0, self.entry - self.stop)

    @property
    def market_value(self) -> float:
        # Approximate exposure using entry; refined with live price when available.
        return self.shares * self.entry


@dataclass(frozen=True)
class SizingResult:
    ok: bool
    shares: int
    risk_dollars: float
    reasons: tuple[str, ...]  # rejection reasons; empty when ok


def stop_from_atr(entry: float, atr_value: float, params: RiskParams = RISK) -> float:
    """Stop price = entry - (atr_multiple * ATR). Adapts to each stock."""
    if atr_value <= 0:
        raise ValueError("atr_value must be positive")
    return entry - params.atr_stop_multiple * atr_value


def position_size(
    capital: float, entry: float, stop: float, params: RiskParams = RISK
) -> int:
    """shares = risk_$ / (entry - stop), floored to whole shares.

    Risk dollars = capital * risk_per_trade_pct. Returns 0 if the stop is not
    below entry (invalid for a long) or if even one share exceeds budget.
    """
    risk_dollars = capital * params.risk_per_trade_pct
    per_share_risk = entry - stop
    if per_share_risk <= 0:
        return 0
    return int(risk_dollars // per_share_risk)


def validate(
    trade: ProposedTrade,
    capital: float,
    open_positions: list[ExistingPosition],
    params: RiskParams = RISK,
) -> SizingResult:
    """Size the trade and enforce EVERY risk rule. Single source of truth.

    Returns SizingResult(ok=False, ...) with human-readable reasons when the
    trade must be refused. The caller acts only when ok is True.
    """
    reasons: list[str] = []

    # --- Basic sanity ---
    if trade.entry <= 0 or trade.stop <= 0:
        return SizingResult(False, 0, 0.0, ("non-positive entry/stop",))
    if trade.stop >= trade.entry:
        return SizingResult(False, 0, 0.0, ("stop not below entry (long only)",))

    per_share_risk = trade.entry - trade.stop
    shares = position_size(capital, trade.entry, trade.stop, params)
    if shares <= 0:
        reasons.append("computed size is zero shares")

    risk_dollars = shares * per_share_risk

    # --- Max single position size (% of capital) ---
    max_position_value = params.max_position_pct * capital
    position_value = shares * trade.entry
    if position_value > max_position_value:
        # Cap shares to the position-size limit, then re-derive risk.
        capped = int(max_position_value // trade.entry)
        if capped < shares:
            shares = capped
            risk_dollars = shares * per_share_risk
        if shares <= 0:
            reasons.append("position-size cap leaves zero shares")

    # --- Max concurrent positions ---
    if trade.symbol not in {p.symbol for p in open_positions}:
        if len(open_positions) >= params.max_concurrent_positions:
            reasons.append(
                f"max concurrent positions reached ({params.max_concurrent_positions})"
            )

    # --- Portfolio open-risk ceiling ---
    current_open_risk = sum(p.open_risk_dollars for p in open_positions)
    max_portfolio_risk = params.max_portfolio_risk_pct * capital
    if current_open_risk + risk_dollars > max_portfolio_risk:
        reasons.append(
            f"portfolio risk cap exceeded "
            f"({current_open_risk + risk_dollars:.0f} > {max_portfolio_risk:.0f})"
        )

    # --- Minimum reward:risk ---
    if trade.target is not None:
        reward = trade.target - trade.entry
        rr = reward / per_share_risk if per_share_risk > 0 else 0.0
        if rr < params.min_reward_risk:
            reasons.append(
                f"reward:risk {rr:.2f} below minimum {params.min_reward_risk:.2f}"
            )

    ok = not reasons and shares > 0
    return SizingResult(ok, shares if ok else 0, risk_dollars if ok else 0.0, tuple(reasons))
