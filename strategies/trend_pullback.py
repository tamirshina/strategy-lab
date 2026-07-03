"""Trend-pullback swing strategy (Connors RSI(2) style) — plan §2.

The original strategy, re-expressed as a Strategy subclass so it plugs into the
generic engine. Logic is byte-for-byte equivalent to the pre-platform code:
only buy strong stocks (long-term uptrend) when temporarily oversold, then ride
the bounce. No look-ahead — every signal for bar i uses only data up to bar i.

Entry (ALL must be true):
  1. close > 200-day SMA            (uptrend)
  2. RSI(2) < rsi_entry_below       (oversold)
  3. not an abnormal gap-down       (crash filter)

Target exit: daily close back above the 5-day SMA (bounce played out).
Stop / time stop are owned by the engine.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core import indicators as ind
from core.params import RISK
from core.strategy import EntrySignal, Strategy


@dataclass(frozen=True)
class StrategyParams:
    """Trend-pullback (Connors RSI(2) style) parameters — plan §2."""

    trend_sma: int = 200          # price must be above this SMA (uptrend)
    rsi_period: int = 2           # short-term oversold lookback
    rsi_entry_below: float = 10.0  # RSI(2) < 10 triggers entry
    exit_sma: int = 5             # exit when close back above this SMA
    atr_period: int = 14          # ATR lookback for stop sizing
    time_stop_days: int = 10      # exit after N days if no target/stop hit
    max_gap_pct: float = 0.10     # skip if abnormal overnight gap (crash filter)


class TrendPullback(Strategy):
    name = "trend_pullback"

    def __init__(self, params: StrategyParams | None = None,
                 atr_stop_multiple: float | None = None) -> None:
        self.params = params or StrategyParams()
        # Stop distance follows the central risk policy by default (2*ATR),
        # exactly as the original strategy did.
        self.atr_stop_multiple = (
            atr_stop_multiple if atr_stop_multiple is not None
            else RISK.atr_stop_multiple
        )
        self.time_stop_days = self.params.time_stop_days

    def features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Attach indicator columns. Returns a copy; never mutates the input."""
        p = self.params
        out = df.copy()
        out["sma_trend"] = ind.sma(out["close"], p.trend_sma)
        out["sma_exit"] = ind.sma(out["close"], p.exit_sma)
        out["rsi"] = ind.rsi(out["close"], p.rsi_period)
        out["atr"] = ind.atr(out["high"], out["low"], out["close"], p.atr_period)
        return out

    def _is_abnormal_gap(self, df: pd.DataFrame, i: int) -> bool:
        """Crash/gap-down filter (entry rule 3): skip large overnight gaps."""
        if i == 0:
            return False
        prev_close = df["close"].iloc[i - 1]
        today_open = df["open"].iloc[i]
        if prev_close <= 0:
            return True
        gap = (today_open - prev_close) / prev_close
        return gap <= -self.params.max_gap_pct

    def entry(self, feats: pd.DataFrame, i: int, symbol: str) -> EntrySignal | None:
        row = feats.iloc[i]
        if pd.isna(row["sma_trend"]) or pd.isna(row["rsi"]) or pd.isna(row["atr"]):
            return None  # still in warm-up

        if not (row["close"] > row["sma_trend"]):
            return None
        if not (row["rsi"] < self.params.rsi_entry_below):
            return None
        if self._is_abnormal_gap(feats, i):
            return None

        entry = float(row["close"])
        atr_value = float(row["atr"])
        stop = entry - self.atr_stop_multiple * atr_value
        return EntrySignal(
            symbol=symbol,
            date=feats.index[i],
            entry=entry,
            stop=stop,
            meta={"rsi": float(row["rsi"]), "atr": atr_value,
                  "sma200": float(row["sma_trend"])},
        )

    def exit(self, feats: pd.DataFrame, i: int) -> bool:
        """Target exit: daily close back above the 5-day SMA."""
        row = feats.iloc[i]
        if pd.isna(row["sma_exit"]):
            return False
        return bool(row["close"] > row["sma_exit"])
