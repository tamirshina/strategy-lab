# Strategy Lab — Status, Go-Live Plan, and Honest Risks

_Last updated: 2026-07-06_

This document is the plain-English "where we are and what's left" for the
project. It has four parts:

1. What was built
2. What it takes to go live (paper → real)
3. Backtest pitfalls (why the numbers lie, and by how much)
4. What the app needs to be stable, reliable, and successful

> **North star (from `TRADING_BOT_PLAN.md`):** success is *process quality* —
> rules followed, risk controlled, honest measurement — not a dollar target.
> Paper only until an edge is proven out-of-sample after costs.

---

## 1. What was done

A single-strategy paper bot was generalized into a **strategy-testing platform**
with a **free-text → check → backtest** dashboard on top.

**Core engine (reused by CLI, dashboard, and live bot — one code path):**
- `core/engine.py` — strategy-agnostic backtest: next-open fills (no
  look-ahead), commission + slippage on every fill, ATR hard stop, time stop,
  position sizing via the same risk module the live bot uses.
- `core/risk.py` / `core/params.py` — 1%-risk sizing, 5-position cap, 20%
  single-name cap, portfolio-risk ceiling; `validate()` is the one gate.
- `core/indicators.py` — SMA, RSI(2), ATR (pure, unit-tested).

**The new free-text path (safe by construction):**
- `core/spec.py` — `StrategySpec`: a *declarative* strategy (price/SMA/RSI/ATR,
  comparisons, ATR stop, time stop, gap filter). It is **data, not code**.
- `core/nl_strategy.py` — Claude (`claude-opus-4-8`) maps English → a validated
  `StrategySpec`, plus `warnings` for anything it couldn't express.
- `strategies/spec_strategy.py` — runs a spec through the unchanged engine.

**Data, API, UI:**
- `core/data/fetch.py` + `stratlab fetch` — real daily OHLCV via yfinance.
- `api/` — FastAPI: `/strategy/parse`, `/backtest`, `/symbols`, `/data/fetch`.
- `frontend/` — Vite + React dashboard: text box → interpreted-spec confirm
  (restatement + warnings) → report (metric tiles, equity curve, trade blotter).

**Out-of-sample validation (added 2026-07-06) — first-class everywhere:**
- `core/validation.py` — `run_split()`: train on the first 70% of the calendar,
  validate on the untouched remainder. The validate run gets full history for
  indicator warm-up but takes no trades before the split (engine `trade_start`)
  — exactly what a live run starting that day would see.
- A conservative verdict (`holds` / `weak` / `no_edge` / `insufficient_sample`)
  with plain-English reasons, including two overfit signatures: sharp PF
  degradation from train→validate, and winning OOS after *losing* in-sample
  (a favorable-regime artifact, not an edge).
- Baked in: CLI `run --split 0.7` (on by default), `/api/backtest` returns an
  `oos` block, and the dashboard shows a train-vs-validate panel, the split
  line on the equity curve, and uses the OOS verdict as the headline.

**First honest OOS result (trend_pullback, 8 symbols, 5y, 2026-07-06):**
train 2021-07→2024-12 PF 1.28; validate 2025-01→2026-07 PF **1.02** (103
trades). At a 50/50 split: validate PF 1.20 (187 trades). Verdict: **weak —
not defensible**. The in-sample "edge" does not clearly survive on untouched
data. See §2a: the hard gate stays closed.

**State:** 52 tests pass. Real backtests run end-to-end. Backtest works with no
API key; free-text parsing activates when `ANTHROPIC_API_KEY` is set. The live
bot (`bot.py`) is still dry-run/gated and untouched.

**Not done yet:** walk-forward across regimes, a larger/curated universe,
serving the React build from FastAPI in production, and any live-trading
wiring.

---

## 2. What it takes to go live

"Go live" here means **arming the paper bot on a schedule**, then — only if it
earns it — considering real money. Two separate bars.

### 2a. Prove the edge first (the hard gate — do NOT skip)
- [x] **Out-of-sample test.** Tune parameters on one date range, validate on a
      different, untouched range. In-sample results do not count.
      _Done 2026-07-06: built into engine/CLI/API/UI. trend_pullback verdict:
      **weak** (validate PF 1.02 @ 70/30, 1.20 @ 50/50 on 5y). Gate stays closed._
- [ ] **Walk-forward / multiple regimes.** Test across bull, bear, and choppy
      periods, not just the last 3 years of a bull market.
- [ ] **Costs are realistic.** Confirm commission + slippage assumptions match
      IBKR paper fills (see §3). Re-run with pessimistic slippage.
- [ ] **Edge is defensible after costs.** Positive expectancy AND profit factor
      comfortably > 1 on out-of-sample data — not the current thin ~1.1.

### 2b. Arm the paper bot (only after 2a passes)
- [ ] Stand up **IB Gateway** logged into the paper account; verify
      `python connection.py` prints balance + bars (Milestone 1).
- [ ] Confirm every order is an **attached bracket** (entry + stop) — never a
      naked entry. `risk.validate()` must reject before any order is placed.
- [ ] **Schedule** `bot.py --armed` once daily after the close (cron / launchd).
- [ ] **Reconcile** each run against IBKR: did fills match intended orders?
      Log signal → order → fill → exit in the SQLite trade log.
- [ ] Run **dry-run in parallel** for a week and diff intended vs. placed orders
      before trusting `--armed`.

### 2c. Live-vs-backtest divergence watch (ongoing)
- [ ] Track paper results against backtest expectations. Large divergence =
      overfitting or a cost/fill-model error — stop and investigate.

### 2d. Only-then: real money (out of current scope)
- Separate, deliberate decision. Start with the smallest size that IBKR allows,
  treat the first months as paying tuition, and keep the same interlocks.

### Productionizing the dashboard (independent of trading)
- [ ] Serve the built React app from FastAPI (or a static host) instead of the
      Vite dev server; lock CORS to the real origin.
- [ ] Put the API behind auth if it's exposed beyond localhost (right now it is
      open and anyone who can reach it can spend Anthropic tokens via `/parse`).
- [ ] Rate-limit `/parse` and `/data/fetch`; add request timeouts.
- [ ] Persist parsed specs + backtest runs so results are reproducible/shareable.

---

## 3. Pitfalls of the backtest (read this before trusting a green number)

A backtest is a hypothesis, not a promise. Known ways these numbers overstate
reality, roughly worst-first:

1. **Overfitting / in-sample bias.** The current numbers are in-sample. Any
   strategy tuned and tested on the same data looks better than it is. This is
   the single biggest risk. → Out-of-sample + walk-forward validation.
2. **Survivorship bias in the universe.** The watchlist (AAPL, MSFT, NVDA, …)
   is today's winners. A strategy tested only on stocks that *survived and won*
   looks far better than one tested on the universe as it existed at the time,
   including names that later cratered or delisted.
3. **Optimistic fills / slippage.** The engine fills at the next bar's open ±
   0.05% slippage and a per-share commission. Real fills — especially on gaps,
   thin names, or the open auction — can be worse. The hard stop assumes you get
   `min(stop, open)` on a gap-through, which is itself an assumption.
4. **Look-ahead traps.** The engine is built to avoid look-ahead (signals on
   close, act next open). This holds *for the current rules* — any new indicator
   or exit must preserve it, or results become fantasy.
5. **Small-sample noise.** ~40–170 trades over 3 years is a small sample. Win
   rate and profit factor have wide error bars; a couple of trades can flip the
   verdict. Don't over-read a PF of 1.1 vs 0.9.
6. **Regime dependence.** 2022–2025 is mostly one regime. A mean-reversion dip-
   buyer looks great until a trending bear market turns every dip into a loss.
7. **Corporate actions / data quality.** yfinance is auto-adjusted and free —
   good enough for research, not identical to IBKR bars. Splits, dividends, bad
   ticks, and halts can distort both signals and returns.
8. **No capacity / market-impact model.** Fine at $10k paper size; irrelevant
   assumption to revisit only if real size ever grows.
9. **Free-text mistranslation.** Claude maps English → spec; it can misread
   intent (e.g. period, operator, or which SMA). The "check it" step exists
   precisely so a human confirms the restatement + warnings before backtesting.
   Always read what it understood.

**Rule of thumb:** live/paper results will be *worse* than backtest. Budget for
it. A backtest edge is necessary, not sufficient.

---

## 4. What this app needs to be stable, reliable, and successful

### Correctness & trust (most important)
- ~~**Out-of-sample as a first-class feature.**~~ Done 2026-07-06: every
  backtest (CLI, API, dashboard) runs a train/validate split by default and
  the report leads with the OOS verdict.
- **Reproducibility.** Pin the data snapshot per run (date + source), store the
  spec + result, so a report can be regenerated exactly.
- **Keep one code path.** The value of this design is that backtest and live
  share the engine/risk code. Never let a "live-only" or "backtest-only"
  shortcut creep in — that's how tested behavior and traded behavior diverge.

### Reliability (engineering)
- **Backtest works offline / without a key** (already true) so a Claude or
  network outage never blocks research.
- **Graceful degradation:** Anthropic rate limits, API errors, and refusals are
  handled (already surfaced as clean 4xx). Add retry/backoff on `/parse`.
- **Data pipeline health:** detect stale/missing/short symbol files; warn rather
  than silently backtesting on 3 symbols when the user expected 30.
- **Live-bot safety interlocks** (already designed, must stay enforced):
  attached bracket stops only, `validate()` gate, dry-run default, one daily
  run, idempotent (re-running the same day must not double-order).
- **Observability:** log every decision; alert on divergence, missed runs, or a
  Gateway disconnect. A silent bot is a dangerous bot.

### Security & cost control
- Auth + rate limiting before the API leaves localhost (each `/parse` spends
  tokens). Never commit `.env` / keys (already gitignored).
- Cap backtest size / universe per request so one call can't hog the box.

### Product / "successful"
- **Honesty in the UI.** Show costs, sample size, in- vs out-of-sample, and a
  clear "no defensible edge" verdict (already started). Make it hard to fool
  yourself — that's the whole point of the project.
- **Fast iteration loop.** Parse → confirm → backtest → tweak should be seconds,
  so the user can explore many strategies.
- **A wider, honest universe** (survivorship-aware if possible) and a longer
  history spanning multiple regimes.
- **Comparison & ranking.** Backtest several specs side by side; save and
  revisit past experiments.

### Definition of "done enough to trust with paper money"
An edge that (a) is positive after realistic costs, (b) holds on out-of-sample
data across at least two market regimes, (c) has enough trades to be more than
noise, and (d) is placed only through the validated, bracket-order, dry-run-
defaulted live path — with live results tracked against the backtest.

Until all four hold: **paper only, no real money.**
