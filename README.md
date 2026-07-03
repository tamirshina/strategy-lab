# IBKR Swing Trading Paper Bot

Implementation of [`TRADING_BOT_PLAN.md`](TRADING_BOT_PLAN.md) — a paper-only,
end-of-day trend-pullback (Connors RSI(2)) swing bot for IBKR with strict,
automated risk management.

> **Paper only. No real money, ever.** Do not arm the live bot until the
> backtest shows a defensible, positive-expectancy edge after costs (plan §7).

> **Status:** the single-strategy backtester has been generalized into a
> reusable **strategy-testing platform** — a strategy-agnostic engine driven by
> a pluggable `Strategy` interface, fed by offline (CSV/Parquet) real data, with
> a `stratlab` CLI to `run`/`compare` strategies. The live bot trades through the
> exact same core. See [plan §12](TRADING_BOT_PLAN.md) for the design.

## Modules (plan §6)

The strategy-testing core is a reusable package (`core/`) that the live bot and
the testing platform both import — what the backtest validates is exactly what
the bot trades.

| File | Role |
|---|---|
| `core/strategy.py` | The `Strategy` interface + `EntrySignal` — the contract every strategy implements |
| `core/engine.py` | Strategy-agnostic backtest engine: costs, no look-ahead, hard/time stops, metrics |
| `core/indicators.py` | SMA, RSI(2), ATR — pure functions, unit-tested |
| `core/risk.py` | Position sizing, stop calc, exposure caps, `validate()` gate |
| `core/params.py` | `RiskParams` + `BacktestParams` (strategy-agnostic) |
| `core/data/loaders.py` | Load real OHLCV from CSV/Parquet — backtest offline, no Gateway |
| `strategies/trend_pullback.py` | The Connors RSI(2) strategy as a `Strategy` |
| `strategies/sma_cross.py` | SMA-crossover strategy (proves the engine is pluggable) |
| `strategies/registry.py` | Name → strategy, for the CLI |
| `lab/cli.py` | `stratlab` CLI: `list` / `run` / `compare` |
| `config.py` | Connection ports, watchlist; re-exports risk/strategy params |
| `connection.py` | IBKR connect/disconnect, account summary, daily bars |
| `bot.py` | Daily live-paper loop: scan → size → bracket order → log |
| `trade_log.py` | SQLite log of every signal/order/fill/exit |
| `report.py` | Performance metrics from the trade log |
| `tests/` | Unit tests for indicators, risk math, strategies, engine |

## Strategy-testing platform

Backtest any registered strategy on real historical data (one `<SYMBOL>.csv`
per symbol, with a date column + OHLCV), no live Gateway required:

```bash
python -m lab.cli list                                   # registered strategies
python -m lab.cli run trend_pullback --data ./data       # backtest one
python -m lab.cli compare trend_pullback sma_cross --data ./data   # side by side
```

Add a strategy by subclassing `core.strategy.Strategy` (implement `features` /
`entry` / `exit`) and registering it in `strategies/registry.py` — the engine,
risk layer, and cost model are inherited unchanged.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # includes ib_async for live/connection
cp .env.example .env                      # optional; defaults target paper Gateway
```

## Build order (plan §7)

1. **Connection test (Milestone 1)** — start IB Gateway logged into the *paper*
   account, then:
   ```bash
   python connection.py
   ```
   Prints account balance + recent AAPL bars, or the exact setup error.

2. **Indicators + risk (Milestones 2, 4)** — verified by tests:
   ```bash
   pytest -q
   ```

3. **Backtest (Milestone 3)** — test a strategy on real data via the platform
   CLI (offline, no Gateway):
   ```bash
   python -m lab.cli run trend_pullback --data ./data
   ```
   or against live IBKR history with `python run_backtest.py`. Both call the
   same `core.engine.run(...)`. **Gate:** only proceed past here if the edge is
   positive after fees/slippage on out-of-sample data.

4. **Live paper bot (Milestone 5)** — dry-run logs intended orders without
   placing them:
   ```bash
   python bot.py            # dry-run (safe default)
   python bot.py --armed    # places bracket orders (entry + attached stop)
   ```
   Schedule once per day after the close (cron / Task Scheduler).

5. **Report (Milestone 6)**:
   ```bash
   python report.py
   ```

## Safety interlocks

- `risk.validate()` is the single gate; `bot.py` places no order it rejects.
- Every stop is an **attached bracket order at entry** — never manual.
- `bot.py` defaults to **dry-run**; `--armed` is required to place orders.
- Backtest applies commission + slippage and acts on the *next* bar's open
  (no look-ahead). Backtest and live share the same strategy/risk code.
