"""FastAPI backend for the strategy-testing dashboard.

Endpoints (all under /api):
  GET  /health              — liveness + whether the free-text feature is wired
  GET  /symbols             — which symbols have data loaded
  POST /data/fetch          — pull daily OHLCV via yfinance into the data dir
  POST /strategy/parse      — free text -> validated StrategySpec (+ warnings)   ["check it"]
  POST /backtest            — StrategySpec -> report (metrics, equity curve, trades)

Everything funnels into the SAME core the CLI and live bot use: a StrategySpec
becomes a SpecStrategy and runs through core.engine.run — so what the dashboard
reports is exactly what the bot would trade. Parse (LLM) and backtest (engine)
are deliberately separate calls, so the UI can show the interpreted spec and let
the user confirm before spending a backtest.
"""
from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.serialize import result_to_dict, split_to_dict
from core.data.loaders import load_dir
from core.engine import run
from core.spec import StrategySpec
from core.validation import run_split
from strategies.spec_strategy import SpecStrategy

DATA_DIR = os.environ.get("DATA_DIR", "./data")

app = FastAPI(title="Strategy Lab API", version="1.0")

# Vite dev server runs on a different origin; allow local dev to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- request/response models ---------------------------------------------

class ParseRequest(BaseModel):
    text: str = Field(min_length=1, description="Free-text strategy description")


class BacktestRequest(BaseModel):
    spec: StrategySpec
    capital: float = Field(default=10_000.0, gt=0)
    symbols: list[str] | None = Field(
        default=None, description="Override the spec's universe for this run"
    )
    oos_split: float = Field(
        default=0.7, ge=0, lt=1,
        description="Train fraction for the out-of-sample check; 0 disables it",
    )


class FetchRequest(BaseModel):
    symbols: list[str] = Field(min_length=1)
    period: str = Field(default="2y")


# --- helpers -------------------------------------------------------------

def _load(symbols: list[str] | None):
    data = load_dir(DATA_DIR, symbols or None)
    if not data:
        raise HTTPException(
            status_code=400,
            detail=f"No data loaded from {DATA_DIR}. Fetch symbols first via /api/data/fetch.",
        )
    return data


# --- endpoints -----------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "data_dir": DATA_DIR,
        "free_text_enabled": bool(os.environ.get("ANTHROPIC_API_KEY")),
    }


@app.get("/api/symbols")
def symbols() -> dict:
    data = load_dir(DATA_DIR)
    return {
        "symbols": sorted(data.keys()),
        "detail": {s: len(df) for s, df in sorted(data.items())},
    }


@app.post("/api/data/fetch")
def fetch(req: FetchRequest) -> dict:
    from core.data.fetch import fetch_symbols

    written = fetch_symbols(req.symbols, out_dir=DATA_DIR, period=req.period)
    if not written:
        raise HTTPException(status_code=502, detail="No symbols fetched (bad tickers or rate limited).")
    return {"written": written}


@app.post("/api/strategy/parse")
def parse_strategy(req: ParseRequest) -> dict:
    # Imported lazily so the API boots even without the anthropic package/key.
    from core.nl_strategy import NLTranslationError, translate

    available = sorted(load_dir(DATA_DIR).keys())
    try:
        result = translate(req.text, available_symbols=available)
    except NLTranslationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "spec": result.spec.model_dump(),
        "description": result.spec.describe(),
        "notes": result.notes,
        "warnings": result.warnings,
    }


@app.post("/api/backtest")
def backtest(req: BacktestRequest) -> dict:
    wanted = req.symbols or (req.spec.universe or None)
    data = _load(wanted)
    strat = SpecStrategy(req.spec)
    res = run(strat, data, starting_capital=req.capital)
    payload = result_to_dict(res)
    payload["symbols_tested"] = sorted(data.keys())
    payload["description"] = req.spec.describe()

    # Out-of-sample check rides along with every backtest (roadmap §4: baked
    # in, not something the user has to remember). Headline metrics above stay
    # full-period; the oos block is the honest read.
    payload["oos"] = None
    if req.oos_split:
        try:
            sr = run_split(strat, data, req.capital, train_frac=req.oos_split)
            payload["oos"] = split_to_dict(sr)
        except ValueError as exc:
            payload["oos_note"] = str(exc)

    return payload
