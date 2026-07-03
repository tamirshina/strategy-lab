"""Tests for the risk module — the core enforcement logic (plan §3)."""
import pytest

from core.params import RiskParams
from core.risk import (
    ExistingPosition,
    ProposedTrade,
    position_size,
    stop_from_atr,
    validate,
)

CAP = 10_000.0
P = RiskParams()  # defaults: 1% risk, 5 positions, 20% max, 5% portfolio risk


def test_position_size_basic():
    # risk $ = 1% * 10000 = 100; per-share risk = 100-95 = 5 -> 20 shares
    assert position_size(CAP, entry=100.0, stop=95.0, params=P) == 20


def test_position_size_floors_to_whole_shares():
    # risk $100, per-share risk 3 -> 33.33 -> 33
    assert position_size(CAP, entry=100.0, stop=97.0, params=P) == 33


def test_position_size_zero_when_stop_not_below_entry():
    assert position_size(CAP, entry=100.0, stop=100.0, params=P) == 0
    assert position_size(CAP, entry=100.0, stop=105.0, params=P) == 0


def test_stop_from_atr():
    # entry 100, ATR 2.5, multiple 2 -> 100 - 5 = 95
    assert stop_from_atr(100.0, 2.5, P) == pytest.approx(95.0)


def test_validate_accepts_clean_trade():
    trade = ProposedTrade("AAPL", entry=100.0, stop=95.0, target=None)
    res = validate(trade, CAP, [], P)
    assert res.ok
    assert res.shares == 20
    assert res.risk_dollars == pytest.approx(100.0)
    assert res.reasons == ()


def test_validate_rejects_stop_above_entry():
    trade = ProposedTrade("AAPL", entry=100.0, stop=101.0, target=None)
    res = validate(trade, CAP, [], P)
    assert not res.ok
    assert any("stop not below entry" in r for r in res.reasons)


def test_validate_enforces_max_concurrent_positions():
    full = [
        ExistingPosition(f"S{i}", shares=10, entry=50.0, stop=48.0)
        for i in range(P.max_concurrent_positions)
    ]
    trade = ProposedTrade("NEW", entry=100.0, stop=95.0, target=None)
    res = validate(trade, CAP, full, P)
    assert not res.ok
    assert any("max concurrent" in r for r in res.reasons)


def test_validate_enforces_portfolio_risk_cap():
    # Four positions each risking ~$120 = $480 open risk. Cap = 5% * 10000 = 500.
    # A new trade risking $100 would push to $580 > $500 -> reject.
    positions = [
        ExistingPosition(f"S{i}", shares=60, entry=50.0, stop=48.0)  # risk 120 each
        for i in range(4)
    ]
    trade = ProposedTrade("NEW", entry=100.0, stop=95.0, target=None)  # risk 100
    res = validate(trade, CAP, positions, P)
    assert not res.ok
    assert any("portfolio risk" in r for r in res.reasons)


def test_validate_caps_oversized_position():
    # Tight stop -> huge share count that would exceed 20% position cap.
    # entry 100, stop 99.9 -> per-share risk 0.1 -> 1000 shares = $100k >> $2k cap.
    trade = ProposedTrade("AAPL", entry=100.0, stop=99.9, target=None)
    res = validate(trade, CAP, [], P)
    # Capped to 20% of capital = $2000 / $100 = 20 shares.
    assert res.shares <= 20
    if res.ok:
        assert res.shares * trade.entry <= P.max_position_pct * CAP + 1e-6


def test_validate_enforces_min_reward_risk():
    strict = RiskParams(min_reward_risk=2.0)
    # entry 100, stop 95 (risk 5), target 108 (reward 8) -> R:R 1.6 < 2.0
    trade = ProposedTrade("AAPL", entry=100.0, stop=95.0, target=108.0)
    res = validate(trade, CAP, [], strict)
    assert not res.ok
    assert any("reward:risk" in r for r in res.reasons)


def test_validate_accepts_good_reward_risk():
    strict = RiskParams(min_reward_risk=2.0)
    trade = ProposedTrade("AAPL", entry=100.0, stop=95.0, target=115.0)  # R:R 3.0
    res = validate(trade, CAP, [], strict)
    assert res.ok
