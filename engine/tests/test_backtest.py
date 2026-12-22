"""Backtest engine timing, costs, the leaky-strategy canary, and the event-driven cross-check."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant.backtest.costs import build_cost_model
from quant.backtest.engine import run_backtest
from quant.backtest.event import run_event_driven
from quant.validation.lookahead import check_no_lookahead
from quant.validation.metrics import sharpe


def _one(md, sym="AAA", w=1.0):
    t = pd.DataFrame(0.0, index=md.dates, columns=md.symbols)
    t[sym] = w
    return t


def test_buy_and_hold_compounds_from_next_open(market):
    md = market
    res = run_backtest(md, _one(md))
    expected = md.close["AAA"].iloc[-1] / md.open["AAA"].iloc[1] - 1  # first fill: open of day 1
    assert res.equity.iloc[-1] - 1 == pytest.approx(expected, rel=1e-9)
    assert res.weights.iloc[0].sum() == 0  # nothing held on the decision day itself


def test_signal_on_today_cannot_capture_today(market):
    """'Buy if today closed up' knows today's close, but trades tomorrow's open, so it can't
    harvest today's move. With same-bar execution it would print a huge Sharpe."""
    md = market
    up_today = (md.close > md.open).astype(float)
    res = run_backtest(md, up_today.div(up_today.sum(axis=1).replace(0, np.nan), axis=0).fillna(0))
    assert abs(sharpe(res.returns)) < 1.5
    cheating = ((md.close / md.open - 1) * up_today).mean(axis=1)  # same-bar fill (what we forbid)
    assert sharpe(cheating) > 5


def test_leaky_canary_is_caught(market):
    """A strategy that peeks at tomorrow's return must FAIL the look-ahead check."""
    def leaky(md):
        fwd = md.close.shift(-1) / md.close - 1  # uses t+1 data at t
        return (fwd > 0).astype(float) / len(md.symbols)

    def honest(md):
        ma = md.close.rolling(20).mean()
        return (md.close > ma).astype(float) / len(md.symbols)

    assert not check_no_lookahead(leaky, market)["ok"]
    assert check_no_lookahead(honest, market)["ok"]
    # and the canary really would have looked amazing without the check:
    assert sharpe(run_backtest(market, leaky(market)).returns) > 3


def test_full_sample_normalization_is_leaky(market):
    def zscore_full(md):
        z = (md.close - md.close.mean()) / md.close.std()  # full-sample mean = future info
        return (z < 0).astype(float) / len(md.symbols)
    assert not check_no_lookahead(zscore_full, market)["ok"]


def test_costs_round_trip(market, cfg):
    md = market
    cm = build_cost_model(cfg, md.meta)  # US stocks pay the measured 6.5 bps
    t = pd.DataFrame(0.0, index=md.dates, columns=md.symbols)
    t.loc[md.dates[10]:md.dates[19], "AAA"] = 1.0  # one round trip
    free = run_backtest(md, t)
    paid = run_backtest(md, t, cm)
    assert paid.costs.sum() == pytest.approx(2 * 6.5 / 1e4, rel=1e-9)  # buy + sell at 6.5 bps each
    assert paid.equity.iloc[-1] < free.equity.iloc[-1]
    stressed = run_backtest(md, t, cm.stressed())
    assert stressed.costs.sum() == pytest.approx(2 * paid.costs.sum())
    assert paid.n_trades == 1 and paid.trades.iloc[0]["bars"] == 10


def test_measured_costs_beat_estimates_and_unmeasured_symbols_keep_the_old_rule(cfg):
    us = cfg["costs"]["us"]
    meta = pd.DataFrame({"market": "US", "asset_type": ["etf", "etf", "stock", "stock", "stock"],
                         "group": ["us_etf", "us_etf", "us_stock", "us_stock", "new_group"]}, index=["SPY", "SMH", "NVDA", "YUM", "NEW"])
    noisy = pd.Series({"SPY": 1.0, "SMH": 150.0, "NVDA": 121.0, "YUM": 1.0, "NEW": 40.0})
    slip = build_cost_model(cfg, meta, noisy).slippage_bps()
    assert slip["SPY"] == us["measured_slippage_symbols"]["SPY"] and slip["SMH"] == us["measured_slippage_bps"]["us_etf"]
    assert slip["NVDA"] == us["measured_slippage_bps"]["us_stock"] < slip["YUM"]
    assert slip["NEW"] == 20.0  # not measured: half its estimated spread
    assert (build_cost_model(cfg, meta.drop(columns="group"), noisy * 0).slippage_bps()[["SMH", "NVDA"]] == us["min_slippage_bps"]).all()


def test_ca_cost_floor_and_commission_scenario(market, cfg):
    cm = build_cost_model(cfg, market.meta)
    slip = cm.slippage_bps()
    assert slip["RY.TO"] >= 8.0 and slip["AAA"] >= 5.0
    assert cm.slippage_bps(delayed=pd.Series({"RY.TO": True}))["RY.TO"] == slip["RY.TO"] + 5.0
    cm.ca_commission = 4.95
    assert cm.order_cost("RY.TO", 10000) == pytest.approx(10000 * slip["RY.TO"] / 1e4 + 4.95)
    assert cm.order_cost("AAA", 10000) == pytest.approx(10000 * slip["AAA"] / 1e4)


def test_impact_only_above_threshold(market, cfg):
    cm = build_cost_model(cfg, market.meta)
    adv = 26 * 1_000_000  # $1M per 15-min bar
    assert cm.impact_bps("AAA", 5_000, adv, 0.02) == 0.0       # 0.5% participation
    assert cm.impact_bps("AAA", 50_000, adv, 0.02) > 0.0       # 5% participation


def test_no_leverage_and_long_only(market):
    t = pd.DataFrame(1.0, index=market.dates, columns=market.symbols)  # 700% gross requested
    t["BBB"] = -1.0
    res = run_backtest(market, t)
    assert res.weights.sum(axis=1).max() <= 1.0 + 1e-12
    assert (res.weights >= 0).all().all()


def test_closed_exchange_day_carries_position(market):
    md = market
    d = md.dates[50]
    md.open.loc[d, "RY.TO"] = np.nan
    md.close.loc[d, "RY.TO"] = np.nan  # TSX holiday
    res = run_backtest(md, _one(md, "RY.TO"))
    assert res.weights.loc[d, "RY.TO"] == 1.0
    assert np.isfinite(res.returns.loc[d])


def test_overnight_execution(market):
    md = market
    res = run_backtest(md, _one(md, "AAA"), execution="close")
    # Signal on day 0 → buy at close of day 1 → earn gap into day 2
    d2 = md.dates[2]
    exp = md.open["AAA"].iloc[2] / md.close["AAA"].iloc[1] - 1
    assert res.returns.loc[d2] == pytest.approx(exp, rel=1e-9)


def test_event_driven_matches_vectorized_buy_and_hold(market):
    md = market
    t = _one(md, "AAA", 0.5)
    vec = run_backtest(md, t)
    ev = run_event_driven(md, t, capital=1_000_000)
    v_ret = vec.equity.iloc[-1] - 1
    e_ret = ev["equity"].iloc[-1] / 1_000_000 - 1
    # Vectorized rebalances to 50% daily; event-driven buys once and drifts. Close, not identical.
    assert abs(v_ret - e_ret) < 0.1
    assert (ev["cash"] >= -1e-6).all()
