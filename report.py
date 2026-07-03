"""Performance report from the SQLite trade log (plan §7 milestone 6, §9).

Pairs BUY/SELL rows per symbol into round-trip trades and computes the same
metrics the backtest reports, so live-paper vs. backtest can be compared
directly (the key overfitting reality check).
"""
from __future__ import annotations

from dataclasses import dataclass

import trade_log as tl


@dataclass
class RoundTrip:
    symbol: str
    shares: int
    entry: float
    exit: float
    stop: float | None

    @property
    def pnl(self) -> float:
        return self.shares * (self.exit - self.entry)

    @property
    def r_multiple(self) -> float:
        if self.stop is None or self.entry <= self.stop:
            return 0.0
        risk = self.shares * (self.entry - self.stop)
        return self.pnl / risk if risk else 0.0


def _pair_trades(rows) -> list[RoundTrip]:
    """FIFO-pair BUYs with subsequent SELLs per symbol."""
    open_lots: dict[str, list[dict]] = {}
    closed: list[RoundTrip] = []
    for r in rows:
        sym = r["symbol"]
        if r["side"] == "BUY":
            open_lots.setdefault(sym, []).append(
                {"shares": r["shares"], "entry": r["price"], "stop": r["stop"]}
            )
        elif r["side"] == "SELL" and open_lots.get(sym):
            lot = open_lots[sym].pop(0)
            closed.append(
                RoundTrip(sym, lot["shares"], lot["entry"], r["price"], lot["stop"])
            )
    return closed


def build_report(db_path: str = tl.DB_PATH) -> str:
    rows = tl.all_trades(db_path)
    trips = _pair_trades(rows)
    if not trips:
        return "No closed round-trip trades logged yet."

    n = len(trips)
    wins = [t for t in trips if t.pnl > 0]
    losses = [t for t in trips if t.pnl < 0]
    gross_win = sum(t.pnl for t in wins)
    gross_loss = -sum(t.pnl for t in losses)
    total_pnl = sum(t.pnl for t in trips)
    avg_r = sum(t.r_multiple for t in trips) / n
    profit_factor = (gross_win / gross_loss) if gross_loss else float("inf")

    lines = [
        "=== Live-paper performance ===",
        f"Round-trip trades: {n}",
        f"Win rate:          {len(wins) / n:.1%}",
        f"Avg R:             {avg_r:+.2f}",
        f"Expectancy/trade:  ${total_pnl / n:+.2f}",
        f"Profit factor:     {profit_factor:.2f}",
        f"Total P&L:         ${total_pnl:+,.2f}",
    ]
    if wins:
        lines.append(f"Avg win:           ${gross_win / len(wins):,.2f}")
    if losses:
        lines.append(f"Avg loss:          ${-gross_loss / len(losses):,.2f}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(build_report())
