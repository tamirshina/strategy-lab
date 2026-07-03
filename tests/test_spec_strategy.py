"""Tests for the declarative spec layer.

The key property: a StrategySpec that transcribes trend-pullback's rules must
produce byte-for-byte the same signals as the hand-written TrendPullback class.
If that holds, the free-text → spec → engine path trades exactly what the
validated, hand-coded strategy would — no divergence hidden in the translation.
"""
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from core.engine import run
from core.spec import (
    Condition,
    ConstOperand,
    PriceOperand,
    RsiOperand,
    SmaOperand,
    StopSpec,
    StrategySpec,
)
from strategies.spec_strategy import SpecStrategy
from strategies.trend_pullback import StrategyParams, TrendPullback


def _frame(closes, highs=None, lows=None, opens=None):
    n = len(closes)
    idx = pd.date_range("2022-01-01", periods=n, freq="B")
    closes = np.asarray(closes, dtype=float)
    opens = np.asarray(opens, dtype=float) if opens is not None else closes
    highs = np.asarray(highs, dtype=float) if highs is not None else closes + 0.5
    lows = np.asarray(lows, dtype=float) if lows is not None else closes - 0.5
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes,
         "volume": np.full(n, 1_000_000)},
        index=idx,
    )


def _uptrend_then_dip(n=260, dip_frac=0.04):
    base = np.linspace(50, 150, n)
    closes = base.copy()
    closes[-3] *= 1 - dip_frac
    closes[-2] *= 1 - dip_frac * 1.5
    closes[-1] *= 1 - dip_frac * 1.8
    return _frame(closes)


def _trend_pullback_spec() -> StrategySpec:
    """The Connors RSI(2) rules, transcribed as a spec (plan §2)."""
    p = StrategyParams()
    return StrategySpec(
        name="tp_spec",
        universe=["test"],  # exercises the upper-casing validator too
        entry_all=[
            Condition(left=PriceOperand(field="close"), op=">",
                      right=SmaOperand(period=p.trend_sma)),
            Condition(left=RsiOperand(period=p.rsi_period), op="<",
                      right=ConstOperand(value=p.rsi_entry_below)),
        ],
        exit_condition=Condition(left=PriceOperand(field="close"), op=">",
                                 right=SmaOperand(period=p.exit_sma)),
        stop=StopSpec(atr_period=p.atr_period, atr_multiple=2.0),
        time_stop_days=p.time_stop_days,
        max_gap_pct=p.max_gap_pct,
    )


# --- equivalence with the hand-written strategy ---------------------------

def test_spec_entry_matches_trend_pullback():
    df = _uptrend_then_dip()
    hand = TrendPullback().scan(df, "TEST")
    spec = SpecStrategy(_trend_pullback_spec()).scan(df, "TEST")
    assert (hand is None) == (spec is None)
    assert hand is not None
    assert spec.entry == pytest.approx(hand.entry)
    assert spec.stop == pytest.approx(hand.stop)


def test_spec_backtest_matches_trend_pullback_trades():
    df = _uptrend_then_dip()
    hand_res = run(TrendPullback(), {"TEST": df}, starting_capital=10_000.0)
    spec_res = run(SpecStrategy(_trend_pullback_spec()), {"TEST": df}, starting_capital=10_000.0)
    assert spec_res.n_trades == hand_res.n_trades
    assert spec_res.final_equity == pytest.approx(hand_res.final_equity)
    for a, b in zip(spec_res.trades, hand_res.trades):
        assert a.entry == pytest.approx(b.entry)
        assert a.exit == pytest.approx(b.exit)
        assert a.reason == b.reason


def test_spec_gap_filter_blocks_entry():
    spec = SpecStrategy(_trend_pullback_spec())
    df = _uptrend_then_dip().copy()
    df.iloc[-1, df.columns.get_loc("open")] = df["close"].iloc[-2] * 0.80
    feats = spec.features(df)
    assert spec.entry(feats, len(df) - 1, "TEST") is None


def test_spec_universe_is_uppercased():
    spec = _trend_pullback_spec()
    assert spec.universe == ["TEST"]


# --- crossover vocabulary (proves specs express more than trend-pullback) --

def test_spec_supports_sma_crossover():
    spec = StrategySpec(
        name="golden_cross",
        entry_all=[Condition(left=SmaOperand(period=5), op="crosses_above",
                             right=SmaOperand(period=20))],
        exit_condition=Condition(left=SmaOperand(period=5), op="crosses_below",
                                 right=SmaOperand(period=20)),
    )
    closes = np.concatenate([np.full(60, 50.0), np.linspace(50, 90, 60)])
    res = run(SpecStrategy(spec), {"TEST": _frame(closes)}, starting_capital=10_000.0)
    assert res.strategy_name == "golden_cross"
    for t in res.trades:
        assert t.stop < t.entry


# --- validation: bad specs are rejected -----------------------------------

def test_spec_rejects_empty_entry():
    with pytest.raises(ValidationError):
        StrategySpec(entry_all=[])


def test_spec_rejects_out_of_range_atr_multiple():
    with pytest.raises(ValidationError):
        StopSpec(atr_multiple=0)


def test_spec_describe_is_human_readable():
    text = _trend_pullback_spec().describe()
    assert "RSI(2)" in text and "SMA(200)" in text and "ATR" in text
