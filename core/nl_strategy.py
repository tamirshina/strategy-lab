"""Free text -> StrategySpec, via Claude (the dashboard's headline feature).

A user types a strategy in plain English ("buy strong stocks when they dip:
above the 200-day average and RSI(2) under 10, exit above the 5-day average,
2xATR stop"). This module asks Claude to map that onto the constrained,
schema-validated `core.spec.StrategySpec` — never onto executable code — so the
"check it" step is safe by construction: the worst a bad translation can do is
produce a spec the engine backtests, never arbitrary logic.

Design choices (see the claude-api skill):
  * Model: claude-opus-4-8 (default; correctness of the translation matters).
  * Structured output via `client.messages.parse(output_format=...)`: Claude is
    forced to emit JSON matching our pydantic schema, and the SDK validates it
    (silently dropping the numeric bounds the structured-outputs API can't
    express, then re-checking them client-side against StrategySpec).
  * The model also returns `warnings` — anything the user asked for that the
    fixed vocabulary can't express — so the UI can be honest about what was and
    wasn't captured before the user commits to a backtest.

The anthropic SDK is imported lazily so `core`/tests don't depend on it, and the
API key is read from the environment (ANTHROPIC_API_KEY) — never hard-coded.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from core.spec import StrategySpec

MODEL = "claude-opus-4-8"


class TranslationResult(BaseModel):
    """What the NL layer returns: a runnable spec plus honesty metadata."""

    spec: StrategySpec
    warnings: list[str] = Field(
        default_factory=list,
        description="Parts of the request that could NOT be expressed in the supported vocabulary.",
    )
    notes: str = Field(
        default="",
        description="Short plain-English restatement of what was understood.",
    )


class NLTranslationError(RuntimeError):
    """Raised when Claude can't/won't produce a usable spec."""


_SYSTEM_PROMPT = """\
You translate a user's plain-English stock-trading strategy into a strict JSON \
StrategySpec for a backtesting engine. You do NOT write code — you only fill in \
the fixed schema. If the user asks for something the schema can't express, \
capture the strategy as closely as you can and record what you dropped in \
`warnings`.

The engine is LONG-ONLY and end-of-day. Every condition is evaluated at a bar's \
close and acted on at the next bar's open (no look-ahead).

Supported operands (the ONLY building blocks):
  - price: one of open/high/low/close
  - sma(period): simple moving average of close
  - rsi(period): Wilder RSI of close
  - atr(period): average true range
  - const(value): a fixed number (e.g. the 10 in "RSI(2) < 10")

Supported comparisons: >, <, >=, <=, crosses_above, crosses_below.

Spec shape:
  - entry_all: list of conditions ALL of which must hold to enter a long.
  - exit_condition: a single condition for the discretionary target exit (or null).
  - stop: {atr_period, atr_multiple} — the protective stop is ALWAYS an ATR
    multiple below the entry (this is a long-only engine). Default 14 / 2.0.
  - time_stop_days: exit after N bars if neither target nor stop hit (or null).
  - max_gap_pct: skip an entry after an overnight gap-down larger than this
    fraction (crash filter), e.g. 0.10 — or null.
  - universe: ticker symbols the user named (uppercase), else empty.

Rules:
  - Short-selling, options, limit/target prices other than the ATR stop, \
intraday signals, fundamentals, or any indicator not listed above CANNOT be \
expressed — record them in `warnings`, don't invent fields.
  - Put a one-line restatement of the final strategy in both the spec's \
`description` and in `notes`.
  - Prefer sensible defaults (RSI period 2, ATR period 14, 2x ATR stop) when the \
user is vague, and mention the assumption in `warnings`.
"""


def _client():
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover - env-dependent
        raise NLTranslationError(
            "The 'anthropic' package is required for free-text strategies. "
            "Install it with `pip install anthropic`."
        ) from exc
    return anthropic.Anthropic()  # reads ANTHROPIC_API_KEY / profile from env


def build_prompt(text: str, available_symbols: list[str] | None = None) -> str:
    """The user turn. Kept separate so it can be unit-tested without the API."""
    prompt = text.strip()
    if available_symbols:
        prompt += (
            "\n\nData is loaded for these symbols; prefer them for the universe "
            f"unless the user named others: {', '.join(sorted(available_symbols))}."
        )
    return prompt


def translate(text: str, available_symbols: list[str] | None = None) -> TranslationResult:
    """Turn free text into a validated TranslationResult. Raises on failure."""
    if not text or not text.strip():
        raise NLTranslationError("Strategy text is empty.")

    import anthropic

    client = _client()
    try:
        response = client.messages.parse(
            model=MODEL,
            max_tokens=4096,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_prompt(text, available_symbols)}],
            output_format=TranslationResult,
        )
    except anthropic.AuthenticationError as exc:
        raise NLTranslationError(
            "Claude authentication failed — check ANTHROPIC_API_KEY."
        ) from exc
    except anthropic.APIError as exc:
        raise NLTranslationError(f"Claude API error: {exc}") from exc
    except TypeError as exc:
        # SDK raises a bare TypeError when no credentials can be resolved at all.
        raise NLTranslationError(
            "No Claude credentials found. Set ANTHROPIC_API_KEY in the environment "
            "to enable free-text strategies."
        ) from exc

    if response.stop_reason == "refusal":
        raise NLTranslationError("The request was declined by the safety system.")

    result = response.parsed_output
    if result is None:
        raise NLTranslationError("Could not parse a strategy from that text.")
    # Keep the two human-readable restatements in sync: prefer our deterministic
    # describe() for the spec, keep the model's prose as `notes`.
    if not result.notes:
        result.notes = result.spec.describe()
    return result
