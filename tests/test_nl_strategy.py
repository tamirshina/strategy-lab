"""Tests for the free-text -> spec layer that don't require a live API key.

The live translation is exercised via the running dashboard; here we lock down
the pure pieces: prompt construction, the empty-input guard, and that the
TranslationResult wrapper round-trips a real StrategySpec (so a valid model
response deserializes into a runnable spec).
"""
import pytest

from core.nl_strategy import (
    NLTranslationError,
    TranslationResult,
    build_prompt,
    translate,
)
from core.spec import Condition, ConstOperand, PriceOperand, RsiOperand, SmaOperand, StrategySpec
from strategies.spec_strategy import SpecStrategy


def test_build_prompt_includes_available_symbols():
    p = build_prompt("buy the dip", available_symbols=["MSFT", "AAPL"])
    assert "buy the dip" in p
    assert "AAPL" in p and "MSFT" in p


def test_build_prompt_without_symbols_is_just_text():
    assert build_prompt("  hello  ") == "hello"


def test_translate_rejects_empty_text():
    with pytest.raises(NLTranslationError):
        translate("   ")


def test_translation_result_round_trips_to_runnable_spec():
    # Simulates a validated model response: JSON -> TranslationResult -> engine-ready spec.
    payload = {
        "spec": {
            "name": "dip_buyer",
            "description": "buy oversold uptrends",
            "universe": ["aapl"],
            "entry_all": [
                {"left": {"kind": "price", "field": "close"}, "op": ">",
                 "right": {"kind": "sma", "period": 200}},
                {"left": {"kind": "rsi", "period": 2}, "op": "<",
                 "right": {"kind": "const", "value": 10}},
            ],
            "exit_condition": {"left": {"kind": "price", "field": "close"}, "op": ">",
                               "right": {"kind": "sma", "period": 5}},
            "stop": {"atr_period": 14, "atr_multiple": 2.0},
            "time_stop_days": 10,
            "max_gap_pct": 0.10,
        },
        "warnings": ["ignored the request for options hedging (unsupported)"],
        "notes": "buy oversold uptrends",
    }
    result = TranslationResult.model_validate(payload)
    assert result.spec.universe == ["AAPL"]        # validator upper-cased it
    assert result.warnings
    # The parsed spec must actually construct a strategy the engine can drive.
    strat = SpecStrategy(result.spec)
    assert strat.name == "dip_buyer"
    assert strat.time_stop_days == 10
