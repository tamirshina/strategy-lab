"""SMA crossover — a trend-following strategy unrelated to trend-pullback.

Its only purpose right now is to prove the platform is genuinely pluggable: it
shares NONE of trend-pullback's logic yet runs through the identical engine,
risk layer, and cost model.

Entry: fast SMA crosses ABOVE slow SMA (golden cross) on bar i.
Exit:  fast SMA crosses BACK BELOW slow SMA (death cross).
Stop:  atr_stop_multiple * ATR below the entry close.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core import indicators as ind
from core.params import RISK
from core.strategy import EntrySignal, Strategy


@dataclass(frozen=True)
class SmaCrossParams:
    fast: int = 20
    slow: int = 50
    atr_period: int = 14


class SmaCross(Strategy):
    name = "sma_cross"
    time_stop_days = None  # ride the trend until the death cross

    def __init__(self, params: SmaCrossParams | None = None,
                 atr_stop_multiple: float | None = None) -> None:
        self.params = params or SmaCrossParams()
        self.atr_stop_multiple = (
            atr_stop_multiple if atr_stop_multiple is not None
            else RISK.atr_stop_multiple
        )

    def features(self, df: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        out = df.copy()
        out["sma_fast"] = ind.sma(out["close"], p.fast)
        out["sma_slow"] = ind.sma(out["close"], p.slow)
        out["atr"] = ind.atr(out["high"], out["low"], out["close"], p.atr_period)
        return out

    def entry(self, feats: pd.DataFrame, i: int, symbol: str) -> EntrySignal | None:
        if i == 0:
            return None
        row, prev = feats.iloc[i], feats.iloc[i - 1]
        if pd.isna(row["sma_fast"]) or pd.isna(row["sma_slow"]) or pd.isna(row["atr"]):
            return None
        if pd.isna(prev["sma_fast"]) or pd.isna(prev["sma_slow"]):
            return None
        crossed_up = prev["sma_fast"] <= prev["sma_slow"] and row["sma_fast"] > row["sma_slow"]
        if not crossed_up:
            return None
        entry = float(row["close"])
        atr_value = float(row["atr"])
        stop = entry - self.atr_stop_multiple * atr_value
        return EntrySignal(
            symbol=symbol, date=feats.index[i], entry=entry, stop=stop,
            meta={"atr": atr_value, "sma_fast": float(row["sma_fast"]),
                  "sma_slow": float(row["sma_slow"])},
        )

    def exit(self, feats: pd.DataFrame, i: int) -> bool:
        if i == 0:
            return False
        row, prev = feats.iloc[i], feats.iloc[i - 1]
        if pd.isna(row["sma_fast"]) or pd.isna(row["sma_slow"]):
            return False
        if pd.isna(prev["sma_fast"]) or pd.isna(prev["sma_slow"]):
            return False
        return bool(prev["sma_fast"] >= prev["sma_slow"] and row["sma_fast"] < row["sma_slow"])
