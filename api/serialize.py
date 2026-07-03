"""Turn a BacktestResult into JSON the dashboard can render.

The engine's BacktestResult holds pandas Timestamps and derives its metrics as
properties; the frontend wants a flat, JSON-safe object with an equity curve and
a trade blotter. This is the single place that mapping lives so the API and any
other consumer stay consistent.
"""
from __future__ import annotations

import math

from core.engine import BacktestResult


def _finite(x: float) -> float | None:
    """JSON has no inf/NaN; profit_factor can be inf. Emit null instead."""
    return x if math.isfinite(x) else None


def result_to_dict(res: BacktestResult) -> dict:
    return {
        "strategy_name": res.strategy_name,
        "starting_capital": res.starting_capital,
        "metrics": {
            "n_trades": res.n_trades,
            "win_rate": res.win_rate,
            "avg_r": res.avg_r,
            "expectancy": res.expectancy,
            "profit_factor": _finite(res.profit_factor),
            "total_return_pct": res.total_return_pct,
            "max_drawdown_pct": res.max_drawdown_pct,
            "final_equity": res.final_equity,
        },
        "equity_curve": [
            {"date": ts.isoformat()[:10], "equity": eq} for ts, eq in res.equity_curve
        ],
        "trades": [
            {
                "symbol": t.symbol,
                "entry_date": t.entry_date.isoformat()[:10],
                "exit_date": t.exit_date.isoformat()[:10],
                "shares": t.shares,
                "entry": round(t.entry, 4),
                "exit": round(t.exit, 4),
                "stop": round(t.stop, 4),
                "bars_held": t.bars_held,
                "reason": t.reason,
                "pnl": round(t.pnl, 2),
                "r_multiple": round(t.r_multiple, 3),
            }
            for t in res.trades
        ],
    }
