# IBKR Swing Trading Paper Bot — Project Plan

> A paper-trading bot for Interactive Brokers that swing-trades US stocks using a
> trend-pullback strategy with strict, automated risk management.
> **Goal: learn algorithmic trading safely and build a verifiable, disciplined system.**

---

## 1. Objective & Scope

- **Account:** IBKR **paper** account, starting balance **$10,000** (no real money, ever, in this project).
- **Market:** US stocks (liquid large-caps).
- **Style:** Swing trading (hold days to a few weeks). End-of-day decisions — **no real-time/HFT data needed**.
- **Primary goal:** Learn, validate an edge honestly, and enforce discipline through automation.
- **Explicit non-goal:** "Make $X by date Y." Returns are a percentage of capital and are not guaranteed. We measure success by *process quality* (rules followed, risk controlled, honest backtest), not a dollar target.

### Reality check (keep this in view)
- Great funds target ~15–20%/year. A homemade bot will not reliably beat that.
- Backtests overstate results (overfitting). Live/paper results will be worse than backtest.
- Risk management — not the entry signal — is ~80% of long-term outcome.

---

## 2. Strategy — Trend-Pullback Swing (Connors RSI(2) style)

**Logic:** Only buy strong stocks (long-term uptrend) when they are *temporarily* oversold, then ride the bounce. Trade *with* the trend, buy the dip.

### Universe
- Start: a focused watchlist of ~30–50 liquid large-caps (e.g., S&P 500 components).
- Liquidity requirement so paper fills are realistic (high average daily volume).

### Entry rules (ALL must be true)
1. **Trend filter:** Price > **200-day SMA** (long-term uptrend).
2. **Pullback trigger:** **RSI(2) < 10** (short-term oversold).
3. **Sanity filter:** Not a crash/large gap-down (skip if abnormal gap or news-driven collapse).

### Exit rules (whichever hits first)
- **Target:** Daily close back **above the 5-day SMA** (bounce played out).
- **Stop-loss:** Hard stop at **2× ATR below entry** (set as an attached order at entry).
- **Time stop:** Exit after **N days** (e.g., 10) if neither target nor stop hit (free up dead capital).

### Why this strategy
- Unambiguous rules → easy to verify the bot behaves correctly.
- Pure end-of-day → no need for streaming data or low latency.
- Well-documented, honestly backtestable edge (not a black box).

---

## 3. Risk Management (the core of the project)

The bot must **refuse any trade that violates these rules.** This enforcement is the whole point.

| Rule | Value | Rationale |
|---|---|---|
| Risk per trade | **1% = $100 max loss** | A 10-loss streak ≈ −10%, survivable |
| Position sizing | `shares = risk_$ / (entry − stop)` | Every trade risks the same dollars |
| Stop-loss | **2× ATR below entry** | Adapts to each stock's volatility |
| Max concurrent positions | **5** | Diversified; caps total open risk ~5% |
| Max single position size | **20% of capital ($2,000)** | No one stock can wreck the account |
| Min reward:risk | **enforced before entry** | Skip trades with bad math |
| Daily/total exposure cap | Sum of open risk ≤ ~5% | Hard ceiling on portfolio risk |

- Every stop is placed as an **attached order at entry** — never "I'll watch it manually."
- Position size is computed from the **stop distance**, not from a fixed share count.

---

## 4. Tech Stack

- **Language:** Python 3.10+
- **IBKR connection:** `ib_async` (maintained successor to `ib_insync`)
- **Data/indicators:** `pandas` (+ `numpy`); simple TA computed in-code or via a light TA lib
- **Storage:** **SQLite** trade log (every signal, order, fill, exit recorded)
- **Scheduling:** Run **once per day** after market close (cron / Task Scheduler / manual)
- **Config:** A single `config.py` / `.env` for ports, risk params, watchlist

---

## 5. IBKR API Setup (TWS Socket API via IB Gateway)

We use the **TWS socket API**, exposed by **IB Gateway** (Gateway holds the authenticated session; our code connects to a local socket — it never sees the password).

### Gateway settings to verify
- Path: **Configure (⚙️) → Settings → API → Settings**
- **Socket port = `4002`** (paper Gateway). *(TWS paper = 7497; live Gateway = 4001 — don't mix up.)*
- **Read-Only API = unchecked** (we must place orders).
- **Trusted IPs** include `127.0.0.1` / allow localhost.
- "Enable ActiveX and Socket Clients" may not appear in Gateway — Gateway enables sockets by default. If it's absent, that's fine.

### Connection snippet
```python
from ib_async import IB
ib = IB()
ib.connect('127.0.0.1', 4002, clientId=1)  # 4002 = paper Gateway
```
- `clientId` = any integer; don't reuse the same id in two running scripts.

### Prerequisite
- IB Gateway **running and logged into the paper account** before the bot runs.

---

## 6. Architecture / Modules

```
trading-bot/
├── config.py            # ports, risk params, watchlist, constants
├── connection.py        # connect/disconnect, account summary, data fetch
├── indicators.py        # SMA, RSI(2), ATR — pure functions, unit-testable
├── strategy.py          # entry/exit rule evaluation -> signals
├── risk.py              # position sizing, stop calc, exposure caps, validation
├── backtest.py          # historical simulation w/ fees + slippage
├── bot.py               # daily live-paper loop: scan -> size -> order -> log
├── trade_log.py         # SQLite read/write
├── report.py            # performance metrics from the trade log
└── tests/               # unit tests for indicators + risk math
```

### Key design rules
- **Indicators and risk math are pure functions** → unit-tested independently of IBKR.
- **Backtest and live share the same strategy/risk code** → what we test is what we trade.
- **Nothing places an order without passing `risk.validate()`.**

---

## 7. Build Order (milestones)

1. **Connection test** — connect to paper account, print balance, pull one stock's recent daily bars. *Proves Gateway/port/data end-to-end.*
2. **Indicators + unit tests** — SMA, RSI(2), ATR with known-value tests.
3. **Backtest engine** — run the strategy on historical data **with fees + slippage**; produce honest metrics (win rate, avg R, max drawdown, profit factor). *Validate the edge before trading anything.*
4. **Risk module** — position sizing, stop placement, exposure caps + tests.
5. **Live paper bot** — daily scan → rank → size → place orders with attached stops → log.
6. **Trade log + performance report** — analyze what actually works.

> Gate: **Do not run the live paper bot until the backtest shows a defensible edge** (positive expectancy after fees/slippage across out-of-sample data).

---

## 8. Validation & Honesty Guards (avoid fooling ourselves)

- **Out-of-sample testing:** tune on one period, validate on a different, untouched period.
- **Include costs:** commissions + realistic slippage in every backtest.
- **No look-ahead bias:** signals use only data available at decision time (prior close).
- **Log everything:** every decision recorded so live vs. backtest can be compared.
- **Paper first, indefinitely:** real money is out of scope for this project.

---

## 9. Metrics We Track

- Win rate, average win/loss (in **R** = multiples of risk), expectancy per trade
- Profit factor, max drawdown, equity curve
- Number of trades, average hold time
- Live-paper vs. backtest divergence (reality check on overfitting)

---

## 10. Open Decisions / To Revisit

- Final watchlist composition (which ~30–50 names).
- Exact time-stop length (N days) — tune in backtest.
- Whether to add a simple position-ranking when >5 signals appear on one day.
- Data source for backtest history (IBKR historical bars vs. a free dataset).

---

## 11. First Action in New Project

Start with **Milestone 1 — the connection test** (~20 lines): connect, print paper account balance, fetch one stock's recent daily bars. Success (or the specific error) confirms the whole foundation. Have IB Gateway running and logged into the paper account first.
