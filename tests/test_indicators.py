"""Known-value tests for indicators (plan §7 milestone 2)."""
import numpy as np
import pandas as pd
import pytest

from core import indicators as ind


def test_sma_basic():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    out = ind.sma(s, 3)
    assert np.isnan(out.iloc[0]) and np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)   # (1+2+3)/3
    assert out.iloc[3] == pytest.approx(3.0)
    assert out.iloc[4] == pytest.approx(4.0)


def test_sma_rejects_bad_period():
    with pytest.raises(ValueError):
        ind.sma(pd.Series([1.0]), 0)


def test_rsi_all_gains_is_100():
    # Monotonically increasing -> no losses -> RSI saturates at 100.
    s = pd.Series(np.arange(1, 20, dtype=float))
    out = ind.rsi(s, 2)
    assert out.dropna().iloc[-1] == pytest.approx(100.0)


def test_rsi_all_losses_is_zero():
    s = pd.Series(np.arange(20, 1, -1, dtype=float))
    out = ind.rsi(s, 2)
    assert out.dropna().iloc[-1] == pytest.approx(0.0)


def test_rsi_warmup_is_nan():
    s = pd.Series([10.0, 11.0, 10.5, 11.5, 12.0])
    out = ind.rsi(s, 2)
    assert np.isnan(out.iloc[0])  # first delta undefined


def test_rsi_bounds():
    rng = np.sin(np.linspace(0, 10, 50)) * 5 + 100
    s = pd.Series(rng)
    out = ind.rsi(s, 2).dropna()
    assert (out >= 0).all() and (out <= 100).all()


def test_true_range_uses_prev_close():
    high = pd.Series([10.0, 12.0])
    low = pd.Series([9.0, 8.0])
    close = pd.Series([9.5, 11.0])
    tr = ind.true_range(high, low, close)
    # bar 2: max(12-8=4, |12-9.5|=2.5, |8-9.5|=1.5) = 4
    assert tr.iloc[1] == pytest.approx(4.0)


def test_atr_positive_and_warmup():
    n = 30
    high = pd.Series(np.linspace(10, 20, n))
    low = high - 1.0
    close = high - 0.5
    out = ind.atr(high, low, close, 14)
    assert np.isnan(out.iloc[5])           # within warm-up
    assert (out.dropna() > 0).all()
