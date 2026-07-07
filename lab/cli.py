"""stratlab — the strategy-testing CLI.

Consume a registered strategy, test it on real (offline) data, and print honest
results. The engine, risk layer, and cost model are identical to the live bot's,
so what you measure here is what you would trade.

Usage:
    python -m lab.cli list
    python -m lab.cli fetch AAPL MSFT NVDA --period 3y      # pull real data
    python -m lab.cli run trend_pullback --data ./data
    python -m lab.cli run sma_cross --data ./data --capital 25000
    python -m lab.cli compare trend_pullback sma_cross --data ./data

Data dir: one CSV/Parquet per symbol (e.g. AAPL.csv) with date + OHLCV columns.
"""
from __future__ import annotations

import argparse
import sys

from core.data.loaders import load_dir
from core.engine import run
from strategies import registry


def _load(data_dir: str, symbols: list[str] | None):
    print(f"Loading data from {data_dir} ...")
    data = load_dir(data_dir, symbols or None)
    if not data:
        print("No usable data found. Expect <SYMBOL>.csv files with date+OHLCV columns.")
        sys.exit(1)
    span = ", ".join(f"{s}({len(df)})" for s, df in data.items())
    print(f"Loaded {len(data)} symbol(s): {span}\n")
    return data


def _exits_by_reason(res) -> str:
    by: dict[str, int] = {}
    for t in res.trades:
        by[t.reason] = by.get(t.reason, 0) + 1
    return ", ".join(f"{k}={v}" for k, v in sorted(by.items())) if by else "none"


def cmd_list(_args) -> None:
    print("Available strategies:")
    for name in registry.names():
        print(f"  - {name}")


def cmd_fetch(args) -> None:
    from core.data.fetch import fetch_symbols

    print(f"Fetching {len(args.symbols)} symbol(s) @ {args.period} -> {args.data}")
    written = fetch_symbols(args.symbols, out_dir=args.data, period=args.period)
    if not written:
        print("Nothing fetched.")
        sys.exit(1)
    print(f"Done: {len(written)} file(s) written.")


def cmd_run(args) -> None:
    strat = registry.get(args.strategy)
    data = _load(args.data, args.symbols)
    res = run(strat, data, starting_capital=args.capital)
    print(res.summary())
    print(f"Exits by reason: {_exits_by_reason(res)}")
    if args.split:
        _print_split(strat, data, args)


def _print_split(strat, data, args) -> None:
    from core.validation import VERDICT_LABELS, run_split

    try:
        sr = run_split(strat, data, args.capital, train_frac=args.split)
    except ValueError as exc:
        print(f"\nOut-of-sample check skipped: {exc}")
        return

    def row(label, r):
        pf = "inf" if r.profit_factor == float("inf") else f"{r.profit_factor:.2f}"
        start = r.equity_curve[0][0].date() if r.equity_curve else "—"
        end = r.equity_curve[-1][0].date() if r.equity_curve else "—"
        dates = f"{start} → {end}"
        print(f"{label:<12}{dates:<25}{r.n_trades:>7}{r.win_rate*100:>7.1f}"
              f"{r.avg_r:>+8.2f}{pf:>8}{r.total_return_pct*100:>+9.1f}"
              f"{r.max_drawdown_pct*100:>8.1f}")

    hdr = (f"{'window':<12}{'dates':<25}{'trades':>7}{'win%':>7}{'avgR':>8}"
           f"{'PF':>8}{'return%':>9}{'maxDD%':>8}")
    print(f"\nOut-of-sample check (train {sr.train_frac:.0%}, split {sr.split_date.date()}):")
    print(hdr)
    print("-" * len(hdr))
    row("train (IS)", sr.train)
    row("validate", sr.validate)
    print(f"\nVerdict: {VERDICT_LABELS[sr.verdict]}")
    for reason in sr.reasons:
        print(f"  - {reason}")


def cmd_compare(args) -> None:
    data = _load(args.data, args.symbols)
    results = []
    for name in args.strategies:
        res = run(registry.get(name), data, starting_capital=args.capital)
        results.append(res)

    hdr = f"{'strategy':<18}{'trades':>8}{'win%':>8}{'avgR':>8}{'PF':>8}{'return%':>10}{'maxDD%':>9}"
    print("\n" + hdr)
    print("-" * len(hdr))
    for r in results:
        pf = "inf" if r.profit_factor == float("inf") else f"{r.profit_factor:.2f}"
        print(f"{r.strategy_name:<18}{r.n_trades:>8}{r.win_rate*100:>7.1f}{r.avg_r:>+8.2f}"
              f"{pf:>8}{r.total_return_pct*100:>+9.1f}{r.max_drawdown_pct*100:>9.1f}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="stratlab", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list registered strategies").set_defaults(func=cmd_list)

    p_fetch = sub.add_parser("fetch", help="download real daily OHLCV via yfinance")
    p_fetch.add_argument("symbols", nargs="+", help="tickers, e.g. AAPL MSFT NVDA")
    p_fetch.add_argument("--data", default="./data", help="output directory")
    p_fetch.add_argument("--period", default="2y", help="history window, e.g. 1y, 2y, 5y")
    p_fetch.set_defaults(func=cmd_fetch)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default="./data", help="directory of <SYMBOL>.csv files")
    common.add_argument("--capital", type=float, default=10_000.0, help="starting capital")
    common.add_argument("--symbols", nargs="*", help="restrict to these symbols")

    p_run = sub.add_parser("run", parents=[common], help="backtest one strategy")
    p_run.add_argument("strategy", help="strategy name (see `list`)")
    p_run.add_argument(
        "--split", type=float, default=0.7, metavar="FRAC",
        help="train fraction for the out-of-sample check (default 0.7; 0 disables)",
    )
    p_run.set_defaults(func=cmd_run)

    p_cmp = sub.add_parser("compare", parents=[common], help="backtest several side by side")
    p_cmp.add_argument("strategies", nargs="+", help="strategy names (see `list`)")
    p_cmp.set_defaults(func=cmd_compare)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
