"""Technical indicators — pure functions over pandas Series.

These are intentionally dependency-free (just pandas/numpy) so they can be
unit-tested against known values, independently of any data source. Every
strategy and the live bot import the *same* functions, so what we test is what
we trade.

Convention: every function takes a Series of daily values (indexed by date,
oldest first) and returns a Series aligned to the same index, with NaN for the
warm-up period where the indicator is undefined.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(series: pd.Series, period: int) -> pd.Series:
    """Simple moving average."""
    if period <= 0:
        raise ValueError("period must be positive")
    return series.rolling(window=period, min_periods=period).mean()


def rsi(close: pd.Series, period: int = 2) -> pd.Series:
    """Wilder's RSI (the classic, used by Connors RSI(2)).

    Uses Wilder smoothing (an EMA with alpha = 1/period) of up/down moves.
    Returns values in [0, 100]; NaN until `period` deltas are available.
    """
    if period <= 0:
        raise ValueError("period must be positive")

    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    # Wilder smoothing: equivalent to EMA with alpha = 1/period.
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss
    out = 100.0 - (100.0 / (1.0 + rs))
    # When there are no losses, RSI is 100 (avoid inf/NaN from div-by-zero).
    out = out.where(avg_loss != 0.0, 100.0)
    # Re-apply NaN warm-up that the .where above may have overwritten.
    out[avg_gain.isna()] = np.nan
    return out


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """True Range = max(high-low, |high-prev_close|, |low-prev_close|)."""
    prev_close = close.shift(1)
    ranges = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def atr(
    high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14
) -> pd.Series:
    """Average True Range (Wilder smoothing). Used to size stops."""
    if period <= 0:
        raise ValueError("period must be positive")
    tr = true_range(high, low, close)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
