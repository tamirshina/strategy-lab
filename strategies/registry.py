"""Strategy registry — maps a name to a strategy factory for the CLI/reports.

Register a strategy here once and it becomes available everywhere (CLI `list`,
`run`, `compare`) without touching the engine. Each value is a zero-arg factory
returning a fresh Strategy instance with its default parameters.
"""
from __future__ import annotations

from typing import Callable

from core.strategy import Strategy
from strategies.sma_cross import SmaCross
from strategies.trend_pullback import TrendPullback

STRATEGIES: dict[str, Callable[[], Strategy]] = {
    TrendPullback.name: TrendPullback,
    SmaCross.name: SmaCross,
}


def get(name: str) -> Strategy:
    """Instantiate a registered strategy by name, or raise a clear error."""
    try:
        return STRATEGIES[name]()
    except KeyError:
        available = ", ".join(sorted(STRATEGIES))
        raise KeyError(f"unknown strategy {name!r}. Available: {available}") from None


def names() -> list[str]:
    return sorted(STRATEGIES)
