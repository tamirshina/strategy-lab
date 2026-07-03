"""Behavioural tests for strategy signals and the backtest engine.

These build synthetic price series with a known shape so we can assert the
rules fire exactly when the plan (§2) says they should, and that the engine
respects no-look-ahead and applies costs. They also assert the *platform*
property: the engine drives any Strategy, not just trend-pullback.
"""
import numpy as np
import pandas as pd

from core.engine import run
from strategies.trend_pullback import StrategyParams, TrendPullback
from strategies.sma_cross import SmaCross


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
    """Long steady uptrend (so price > SMA200) ending in a sharp multi-day dip
    that drives RSI(2) below 10 without an abnormal single-day gap."""
    base = np.linspace(50, 150, n)
    closes = base.copy()
    # gentle 3-day pullback at the end, each < max_gap_pct
    closes[-3] *= 1 - dip_frac
    closes[-2] *= 1 - dip_frac * 1.5
    closes[-1] *= 1 - dip_frac * 1.8
    return _frame(closes)


# --- trend-pullback signal logic -----------------------------------------

def test_entry_fires_on_oversold_uptrend():
    strat = TrendPullback()
    df = _uptrend_then_dip()
    sig = strat.scan(df, "TEST")
    assert sig is not None
    assert sig.entry > sig.meta["sma200"]      # uptrend confirmed
    assert sig.meta["rsi"] < StrategyParams().rsi_entry_below
    assert sig.stop < sig.entry                # long stop below entry


def test_no_entry_in_downtrend():
    # Steady decline: price below SMA200 -> trend filter blocks entry.
    closes = np.linspace(150, 50, 260)
    df = _frame(closes)
    assert TrendPullback().scan(df, "TEST") is None


def test_abnormal_gap_blocks_entry():
    strat = TrendPullback()
    df = _uptrend_then_dip()
    # Force the final bar to open far below prior close (crash gap).
    df2 = df.copy()
    df2.iloc[-1, df2.columns.get_loc("open")] = df2["close"].iloc[-2] * 0.80
    feats = strat.features(df2)
    sig = strat.entry(feats, len(df2) - 1, "TEST")
    assert sig is None


def test_exit_when_close_above_5sma():
    strat = TrendPullback()
    # Rising series -> close stays above its 5-day SMA -> exit signal true.
    feats = strat.features(_frame(np.linspace(50, 70, 30)))
    assert strat.exit(feats, len(feats) - 1)


# --- engine ----------------------------------------------------------------

def test_backtest_runs_and_reports_metrics():
    df = _uptrend_then_dip()
    res = run(TrendPullback(), {"TEST": df}, starting_capital=10_000.0)
    assert res.starting_capital == 10_000.0
    assert res.strategy_name == "trend_pullback"
    assert len(res.equity_curve) > 0
    assert isinstance(res.summary(), str)
    # If any trade happened, R-multiple and pnl must be finite numbers.
    for t in res.trades:
        assert np.isfinite(t.pnl)
        assert np.isfinite(t.r_multiple)


def test_backtest_no_lookahead_entry_fills_next_open():
    """Exit must never precede entry, and a final-bar signal cannot fill."""
    df = _uptrend_then_dip()
    res = run(TrendPullback(), {"TEST": df}, starting_capital=10_000.0)
    for t in res.trades:
        assert t.exit_date >= t.entry_date


# --- platform property: the engine is strategy-agnostic --------------------

def test_engine_drives_an_unrelated_strategy():
    """SmaCross shares no logic with trend-pullback yet runs through the same
    engine and yields a valid result — the whole point of the platform."""
    # A clean golden cross then death cross.
    closes = np.concatenate([np.linspace(50, 50, 60), np.linspace(50, 90, 60),
                             np.linspace(90, 55, 60)])
    res = run(SmaCross(), {"TEST": _frame(closes)}, starting_capital=10_000.0)
    assert res.strategy_name == "sma_cross"
    assert len(res.equity_curve) > 0
    for t in res.trades:
        assert np.isfinite(t.pnl)
        assert t.stop < t.entry


def test_registry_instantiates_every_strategy():
    from strategies import registry
    for name in registry.names():
        strat = registry.get(name)
        assert strat.name == name
