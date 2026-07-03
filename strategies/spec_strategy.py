"""SpecStrategy — run a declarative StrategySpec through the generic engine.

This is the strategy the dashboard actually trades: a user's free text becomes a
`core.spec.StrategySpec` (via Claude), and this class interprets that data
against the engine. It touches nothing the engine owns — sizing, the hard stop,
the time stop, costs and accounting all stay in core/. It only translates the
spec's declarative conditions into `entry` / `exit` decisions.

Because a spec can only reference a fixed indicator vocabulary (price, SMA, RSI,
ATR) and comparisons, interpreting one can never execute arbitrary user code —
`_resolve` is a closed switch over known operands, and anything else is a
validation error long before we get here.
"""
from __future__ import annotations

import pandas as pd

from core import indicators as ind
from core.spec import (
    AtrOperand,
    Condition,
    ConstOperand,
    Operand,
    PriceOperand,
    RsiOperand,
    SmaOperand,
    StrategySpec,
)
from core.strategy import EntrySignal, Strategy


def _operand_column(o: Operand) -> str:
    """Stable feature-column name for an operand (const/price have no column)."""
    if o.kind == "sma":
        return f"sma_{o.period}"
    if o.kind == "rsi":
        return f"rsi_{o.period}"
    if o.kind == "atr":
        return f"atr_{o.period}"
    return o.field if o.kind == "price" else ""  # const resolves to a scalar


class SpecStrategy(Strategy):
    """Interprets a StrategySpec. `name` comes from the spec so reports label it."""

    def __init__(self, spec: StrategySpec) -> None:
        self.spec = spec
        self.name = spec.name or "custom"
        self.time_stop_days = spec.time_stop_days
        # Which indicator columns must exist for this spec's conditions + stop.
        self._needed = self._collect_operands()

    # --- feature construction --------------------------------------------

    def _collect_operands(self) -> list[Operand]:
        ops: list[Operand] = []
        for cond in self.spec.entry_all:
            ops.extend([cond.left, cond.right])
        if self.spec.exit_condition is not None:
            ops.extend([self.spec.exit_condition.left, self.spec.exit_condition.right])
        # The stop always needs its ATR column, even if no condition references it.
        ops.append(AtrOperand(period=self.spec.stop.atr_period))
        return ops

    def features(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        for o in self._needed:
            col = _operand_column(o)
            if not col or col in out.columns:
                continue
            if isinstance(o, SmaOperand):
                out[col] = ind.sma(out["close"], o.period)
            elif isinstance(o, RsiOperand):
                out[col] = ind.rsi(out["close"], o.period)
            elif isinstance(o, AtrOperand):
                out[col] = ind.atr(out["high"], out["low"], out["close"], o.period)
            # PriceOperand columns (open/high/low/close) are already present.
        return out

    # --- condition evaluation --------------------------------------------

    @staticmethod
    def _value(feats: pd.DataFrame, o: Operand, i: int) -> float:
        if isinstance(o, ConstOperand):
            return o.value
        if isinstance(o, PriceOperand):
            return float(feats.iloc[i][o.field])
        return float(feats.iloc[i][_operand_column(o)])

    def _eval(self, feats: pd.DataFrame, cond: Condition, i: int) -> bool | None:
        """Evaluate one condition at bar i. None = undefined (warm-up / NaN)."""
        left = self._value(feats, cond.left, i)
        right = self._value(feats, cond.right, i)
        if pd.isna(left) or pd.isna(right):
            return None

        op = cond.op
        if op == ">":
            return left > right
        if op == "<":
            return left < right
        if op == ">=":
            return left >= right
        if op == "<=":
            return left <= right

        # Crossovers need the prior bar too.
        if i == 0:
            return False
        pl = self._value(feats, cond.left, i - 1)
        pr = self._value(feats, cond.right, i - 1)
        if pd.isna(pl) or pd.isna(pr):
            return None
        if op == "crosses_above":
            return pl <= pr and left > right
        return pl >= pr and left < right  # crosses_below

    def _is_abnormal_gap(self, feats: pd.DataFrame, i: int) -> bool:
        if self.spec.max_gap_pct is None or i == 0:
            return False
        prev_close = float(feats["close"].iloc[i - 1])
        today_open = float(feats["open"].iloc[i])
        if prev_close <= 0:
            return True
        return (today_open - prev_close) / prev_close <= -self.spec.max_gap_pct

    # --- Strategy hooks ---------------------------------------------------

    def entry(self, feats: pd.DataFrame, i: int, symbol: str) -> EntrySignal | None:
        for cond in self.spec.entry_all:
            ok = self._eval(feats, cond, i)
            if ok is None:
                return None   # still warming up — cannot decide
            if not ok:
                return None
        if self._is_abnormal_gap(feats, i):
            return None

        atr_col = f"atr_{self.spec.stop.atr_period}"
        atr_value = float(feats.iloc[i][atr_col])
        if pd.isna(atr_value) or atr_value <= 0:
            return None
        entry = float(feats.iloc[i]["close"])
        stop = entry - self.spec.stop.atr_multiple * atr_value
        return EntrySignal(
            symbol=symbol,
            date=feats.index[i],
            entry=entry,
            stop=stop,
            meta={"atr": atr_value},
        )

    def exit(self, feats: pd.DataFrame, i: int) -> bool:
        if self.spec.exit_condition is None:
            return False
        return self._eval(feats, self.spec.exit_condition, i) is True
