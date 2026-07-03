"""Strategy-agnostic parameters shared by every backtest.

Risk limits and the cost model apply to *all* strategies, so they live in the
core. Strategy-specific knobs (e.g. RSI period, SMA lengths) belong to each
individual strategy, not here.

`config.py` re-exports RISK / BACKTEST from this module so the live bot and
existing imports keep working unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskParams:
    """All risk limits live here. risk.validate() enforces every one of them."""

    risk_per_trade_pct: float = 0.01          # 1% of capital risked per trade
    max_concurrent_positions: int = 5          # diversification cap
    max_position_pct: float = 0.20             # no single name > 20% of capital
    max_portfolio_risk_pct: float = 0.05       # sum of open risk ceiling (~5%)
    atr_stop_multiple: float = 2.0             # stop = entry - 2*ATR
    min_reward_risk: float = 1.0               # skip trades below this R:R


@dataclass(frozen=True)
class BacktestParams:
    """Cost assumptions for honest backtests — plan §8."""

    commission_per_share: float = 0.005   # IBKR-style per-share commission
    min_commission: float = 1.0           # per order
    slippage_pct: float = 0.0005          # 0.05% slippage per fill


RISK = RiskParams()
BACKTEST = BacktestParams()
