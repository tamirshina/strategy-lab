"""The Strategy interface — the contract every testable strategy implements.

This is the seam that turns a single hardwired strategy into a *platform*: the
engine (core/engine.py) drives any object satisfying this interface, so adding
a new strategy never touches the engine. What the backtest validates is exactly
what the live bot trades, because both call the same Strategy object.

A strategy is responsible only for *signal logic*:
  * `features`  — attach whatever indicator columns it needs to the price frame
  * `entry`     — decide if bar i is a fresh long entry (and at what stop)
  * `exit`      — decide if bar i is a discretionary target exit

The engine owns everything mechanical and strategy-agnostic: position sizing
and risk validation, the protective hard stop, the time stop, costs, and
accounting. A strategy proposes; the risk layer disposes.

Convention (unchanged from the original engine): all signals are evaluated at a
bar's CLOSE and acted on at the NEXT bar's open — no look-ahead. Strategies must
therefore use only data up to and including bar i.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Mapping

import pandas as pd


@dataclass(frozen=True)
class EntrySignal:
    """A long entry proposed by a strategy at a given bar's close.

    `entry` is the decision price (the triggering close); `stop` is the
    protective stop the strategy wants (below entry for a long). `meta` carries
    strategy-specific values (e.g. rsi, atr) purely for logging/ranking — the
    engine never depends on it.
    """

    symbol: str
    date: pd.Timestamp
    entry: float
    stop: float
    meta: Mapping[str, float] = field(default_factory=dict)


class Strategy(ABC):
    """Base class for all strategies. Subclass and implement the three hooks.

    Attributes
    ----------
    name : str
        Stable identifier used by the registry / CLI / reports.
    time_stop_days : int | None
        Exit a position after this many bars if neither target nor stop hits.
        None disables the time stop entirely.
    """

    name: str = "strategy"
    time_stop_days: int | None = None

    @abstractmethod
    def features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return a COPY of `df` with indicator columns attached.

        Must never mutate the input. Columns that are undefined during warm-up
        should be NaN so `entry`/`exit` can skip them.
        """

    @abstractmethod
    def entry(self, feats: pd.DataFrame, i: int, symbol: str) -> EntrySignal | None:
        """Evaluate the entry rules for bar `i` of a featurised frame.

        Return an EntrySignal to propose a long, or None for no entry. Use only
        data up to and including bar i (no look-ahead).
        """

    @abstractmethod
    def exit(self, feats: pd.DataFrame, i: int) -> bool:
        """Discretionary target exit for bar `i` (True = exit at next open).

        The hard stop and time stop are handled by the engine, not here.
        """

    def scan(self, df: pd.DataFrame, symbol: str) -> EntrySignal | None:
        """Convenience: evaluate the most recent bar for a fresh entry signal.

        Used by the live bot, which only cares about "is today an entry?".
        """
        feats = self.features(df)
        if len(feats) == 0:
            return None
        return self.entry(feats, len(feats) - 1, symbol)
