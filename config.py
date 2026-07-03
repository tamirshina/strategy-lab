"""Central configuration: IBKR connection, risk parameters, watchlist, constants.

Secrets/ports can be overridden via a local .env file (see .env.example).
Nothing here ever holds a password — IB Gateway owns the authenticated session.
"""
from __future__ import annotations

import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional; env vars still work without it
    pass


def _env_int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, default))


# --- IBKR connection (paper Gateway defaults; see plan §5) ---
IB_HOST: str = os.getenv("IB_HOST", "127.0.0.1")
IB_PORT: int = _env_int("IB_PORT", 4002)  # 4002 = paper Gateway. TWS paper = 7497.
IB_CLIENT_ID: int = _env_int("IB_CLIENT_ID", 1)

# --- Account ---
STARTING_CAPITAL: float = _env_float("STARTING_CAPITAL", 10_000.0)

# Position sizing uses STARTING_CAPITAL as a FIXED base by default, so risk
# stays at the plan's intended ~$100/trade even if the paper account holds far
# more. Set USE_LIVE_CAPITAL=1 to size off live NetLiquidation instead.
USE_LIVE_CAPITAL: bool = _env_int("USE_LIVE_CAPITAL", 0) == 1


# Risk limits and the cost model are strategy-agnostic and live in the shared
# core; the trend-pullback parameters live with that strategy. We re-export them
# here so existing `from config import ...` call sites keep working unchanged.
from core.params import BACKTEST, RISK, BacktestParams, RiskParams  # noqa: E402,F401
from strategies.trend_pullback import StrategyParams  # noqa: E402

STRATEGY = StrategyParams()

# --- Universe: focused watchlist of liquid large-caps (plan §2). Tune later. ---
WATCHLIST: list[str] = [
    "AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA", "TSLA", "JPM",
    "V", "JNJ", "WMT", "PG", "UNH", "HD", "MA", "DIS", "BAC", "ADBE",
    "CRM", "NFLX", "KO", "PEP", "COST", "CSCO", "ABBV", "MRK", "XOM",
    "CVX", "INTC", "QCOM",
]

# --- Storage ---
DB_PATH: str = os.getenv("DB_PATH", "trades.db")

# --- Data ---
HISTORY_DURATION: str = os.getenv("HISTORY_DURATION", "2 Y")  # IBKR durationStr
BAR_SIZE: str = os.getenv("BAR_SIZE", "1 day")
