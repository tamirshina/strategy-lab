"""Out-of-sample validation — the hard gate before trusting any backtest.

The single biggest way a backtest lies is in-sample bias: a strategy tuned and
measured on the same data always looks better than it is (plan §2a, status doc
§3.1). This module makes the train/validate split a first-class operation:

  * The shared trading calendar is split at `train_frac` (default 70%).
  * TRAIN runs only on data strictly before the split date. These numbers are
    in-sample — they exist only as the baseline to compare against.
  * VALIDATE runs with full history for indicator warm-up but takes no trades
    before the split date (engine `trade_start`) — exactly what a live run
    starting that day would have seen. Only these numbers count.

The verdict is deliberately conservative: a thin PF on a small sample is
"insufficient" or "weak", never "holds". Making it hard to fool yourself is
the point of the project.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.engine import BacktestResult, run
from core.params import BACKTEST, RISK, BacktestParams, RiskParams
from core.strategy import Strategy

# Below this many out-of-sample trades, win rate and PF are noise (§3.5).
MIN_OOS_TRADES = 20
# Fewer calendar bars than this on either side and the split is meaningless.
MIN_SEGMENT_BARS = 60

# What a verdict means, in the UI's words. Order = best to worst.
VERDICT_LABELS = {
    "holds": "Edge holds out-of-sample",
    "weak": "Weak out-of-sample edge — not defensible yet",
    "no_edge": "No edge out-of-sample",
    "insufficient_sample": "Too few out-of-sample trades to judge",
}


@dataclass
class SplitResult:
    train: BacktestResult          # in-sample baseline (does NOT count)
    validate: BacktestResult       # the untouched window (the only one that counts)
    split_date: pd.Timestamp       # first out-of-sample trading day
    train_frac: float
    verdict: str                   # key into VERDICT_LABELS
    reasons: list[str]             # plain-English justification of the verdict


def choose_split_date(
    data: dict[str, pd.DataFrame], train_frac: float
) -> pd.Timestamp:
    """First out-of-sample day on the union calendar, at `train_frac`.

    Raises ValueError if either segment would be too short to mean anything.
    """
    if not 0.0 < train_frac < 1.0:
        raise ValueError(f"train_frac must be in (0, 1), got {train_frac}")
    calendar = sorted(set().union(*(set(df.index) for df in data.values()))) if data else []
    k = int(len(calendar) * train_frac)
    if k < MIN_SEGMENT_BARS or len(calendar) - k < MIN_SEGMENT_BARS:
        raise ValueError(
            f"Not enough history to split at {train_frac:.0%}: "
            f"{len(calendar)} bars total, need >= {MIN_SEGMENT_BARS} on each side. "
            "Fetch a longer period first."
        )
    return calendar[k]


def run_split(
    strategy: Strategy,
    data: dict[str, pd.DataFrame],
    starting_capital: float,
    train_frac: float = 0.7,
    split_date: pd.Timestamp | None = None,
    rparams: RiskParams = RISK,
    bparams: BacktestParams = BACKTEST,
) -> SplitResult:
    """Backtest `strategy` separately on the train and validate windows."""
    if split_date is None:
        split_date = choose_split_date(data, train_frac)

    # Train sees NOTHING at or past the split date — no future data at all.
    train_data = {s: df[df.index < split_date] for s, df in data.items()}
    train_data = {s: df for s, df in train_data.items() if len(df) > 0}
    train = run(strategy, train_data, starting_capital, rparams, bparams)

    # Validate gets full history for warm-up but cannot trade before the split.
    validate = run(strategy, data, starting_capital, rparams, bparams,
                   trade_start=split_date)

    verdict, reasons = _judge(train, validate)
    return SplitResult(train=train, validate=validate, split_date=split_date,
                       train_frac=train_frac, verdict=verdict, reasons=reasons)


def _judge(train: BacktestResult, oos: BacktestResult) -> tuple[str, list[str]]:
    """Conservative read of the out-of-sample window against the in-sample one."""
    reasons: list[str] = []
    pf, exp, n = oos.profit_factor, oos.expectancy, oos.n_trades

    if n < MIN_OOS_TRADES:
        reasons.append(
            f"Only {n} out-of-sample trade(s) — fewer than {MIN_OOS_TRADES}; "
            "any metric on this sample is noise."
        )
        return "insufficient_sample", reasons

    if pf <= 1.0 or exp <= 0:
        reasons.append(
            f"Out-of-sample profit factor {pf:.2f} and expectancy "
            f"${exp:+.2f}/trade — the strategy loses money on data it was not "
            "tuned on."
        )
        return "no_edge", reasons

    # Positive but thin: PF up to 1.25 is inside small-sample error bars.
    if pf < 1.25:
        reasons.append(
            f"Out-of-sample profit factor {pf:.2f} is positive but thin "
            f"(< 1.25) — within noise for {n} trades."
        )
        verdict = "weak"
    else:
        reasons.append(
            f"Out-of-sample profit factor {pf:.2f} with expectancy "
            f"${exp:+.2f}/trade over {n} trades."
        )
        verdict = "holds"

    # Sharp degradation from in-sample is the classic overfit signature,
    # even when the out-of-sample number is still nominally positive.
    train_pf = train.profit_factor
    if train_pf != float("inf") and train_pf > 0 and pf < 0.6 * train_pf:
        reasons.append(
            f"Profit factor degraded sharply from {train_pf:.2f} in-sample to "
            f"{pf:.2f} out-of-sample — an overfitting signature."
        )
        verdict = "weak"

    # The mirror image is just as suspect: losing in-sample but winning
    # out-of-sample means the edge was never there to validate — the OOS gain
    # likely reflects one favorable regime (status doc §3.6), not the rules.
    if train_pf <= 1.0 or train.expectancy <= 0:
        reasons.append(
            f"The strategy LOST in-sample (profit factor {train_pf:.2f}) — the "
            "out-of-sample gain likely reflects a favorable market window, not "
            "a validated edge. Test across more regimes before trusting it."
        )
        verdict = "weak"

    return verdict, reasons
