"""StrategySpec — a declarative, safe description of a strategy.

This is the seam between free text and the engine. A user's natural-language
strategy is translated (by Claude, see core/nl_strategy.py) into one of these
objects; `strategies.spec_strategy.SpecStrategy` then interprets it against the
engine. Crucially, a spec is *data*, not code: it can only reference a fixed
vocabulary of indicators (price, SMA, RSI, ATR) and comparisons, so nothing the
user types can execute arbitrary logic. What the LLM can express is exactly and
only what these models allow.

The models are pydantic so we get, for free:
  * validation (bad specs are rejected with clear errors),
  * a JSON Schema (`StrategySpec.model_json_schema()`) to constrain Claude's
    structured output and to drive the FastAPI request bodies,
  * round-trip (de)serialization for the API and the trade log.

A spec expresses a long-only swing strategy in the same terms the engine
already understands (plan §2): entry conditions (ALL true), a target-exit
condition, an ATR stop, and an optional time stop. The gap/crash filter is a
first-class field because it cannot be written as a plain indicator comparison.
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, model_validator

# --- indicator operands --------------------------------------------------
#
# An operand resolves to a per-bar numeric Series. `kind` is the discriminator
# so Claude (and pydantic) always know which fields are required.


class PriceOperand(BaseModel):
    kind: Literal["price"] = "price"
    field: Literal["open", "high", "low", "close"] = "close"


class SmaOperand(BaseModel):
    kind: Literal["sma"] = "sma"
    period: int = Field(ge=1, le=500, description="SMA lookback in bars")


class RsiOperand(BaseModel):
    kind: Literal["rsi"] = "rsi"
    period: int = Field(default=2, ge=1, le=100, description="RSI lookback in bars")


class AtrOperand(BaseModel):
    kind: Literal["atr"] = "atr"
    period: int = Field(default=14, ge=1, le=100, description="ATR lookback in bars")


class ConstOperand(BaseModel):
    kind: Literal["const"] = "const"
    value: float = Field(description="A fixed threshold, e.g. 10 for RSI(2) < 10")


Operand = Annotated[
    Union[PriceOperand, SmaOperand, RsiOperand, AtrOperand, ConstOperand],
    Field(discriminator="kind"),
]


# --- conditions ----------------------------------------------------------

Comparison = Literal[">", "<", ">=", "<=", "crosses_above", "crosses_below"]


class Condition(BaseModel):
    """A single per-bar comparison, e.g. `close < sma(200)` or `rsi(2) < 10`.

    `crosses_above` / `crosses_below` compare bar i to bar i-1 (left was on the
    other side of right yesterday and has crossed today) — this is what lets a
    spec express moving-average crossovers, not just level thresholds.
    """

    left: Operand
    op: Comparison
    right: Operand


# --- the spec ------------------------------------------------------------


class StopSpec(BaseModel):
    """Protective stop, always an ATR multiple below entry (a long)."""

    atr_period: int = Field(default=14, ge=1, le=100)
    atr_multiple: float = Field(default=2.0, gt=0, le=10)


class StrategySpec(BaseModel):
    """A complete, runnable strategy described as data.

    Semantics (mirrors the engine's no-look-ahead convention): every condition
    is evaluated at a bar's CLOSE; entries/exits fill at the next bar's open.
    """

    name: str = Field(default="custom", description="Short label for reports")
    description: str = Field(
        default="",
        description="One-line plain-English restatement of the rules, for the user to confirm",
    )
    universe: list[str] = Field(
        default_factory=list,
        description="Symbols to trade, e.g. ['AAPL','MSFT']. Empty = use whatever data is loaded.",
    )
    entry_all: list[Condition] = Field(
        min_length=1,
        description="Enter a long when ALL of these are true at the close.",
    )
    exit_condition: Condition | None = Field(
        default=None,
        description="Discretionary target exit (e.g. close > sma(5)). Stop/time-stop are separate.",
    )
    stop: StopSpec = Field(default_factory=StopSpec)
    time_stop_days: int | None = Field(
        default=None, ge=1, le=252,
        description="Exit after this many bars if neither target nor stop hits. None disables it.",
    )
    max_gap_pct: float | None = Field(
        default=None, gt=0, le=1,
        description="Crash filter: skip an entry if the overnight gap-down exceeds this fraction (e.g. 0.10).",
    )

    @model_validator(mode="after")
    def _symbols_upper(self) -> "StrategySpec":
        object.__setattr__(self, "universe", [s.strip().upper() for s in self.universe if s.strip()])
        return self

    def describe(self) -> str:
        """Human-readable restatement — the text shown back to the user to confirm."""
        parts = [f"Enter LONG when {' AND '.join(_fmt_cond(c) for c in self.entry_all)}"]
        if self.exit_condition is not None:
            parts.append(f"Target exit when {_fmt_cond(self.exit_condition)}")
        parts.append(f"Stop {self.stop.atr_multiple:g}×ATR({self.stop.atr_period}) below entry")
        if self.time_stop_days is not None:
            parts.append(f"Time stop after {self.time_stop_days} bars")
        if self.max_gap_pct is not None:
            parts.append(f"Skip if overnight gap-down > {self.max_gap_pct:.0%}")
        uni = f" on {', '.join(self.universe)}" if self.universe else ""
        return f"{'; '.join(parts)}{uni}."


# --- pretty-printing helpers (also used by SpecStrategy for meta/logs) ----

def _fmt_operand(o: Operand) -> str:
    if o.kind == "price":
        return o.field
    if o.kind == "sma":
        return f"SMA({o.period})"
    if o.kind == "rsi":
        return f"RSI({o.period})"
    if o.kind == "atr":
        return f"ATR({o.period})"
    return f"{o.value:g}"


_OP_WORDS = {
    ">": ">", "<": "<", ">=": "≥", "<=": "≤",
    "crosses_above": "crosses above", "crosses_below": "crosses below",
}


def _fmt_cond(c: Condition) -> str:
    return f"{_fmt_operand(c.left)} {_OP_WORDS[c.op]} {_fmt_operand(c.right)}"
