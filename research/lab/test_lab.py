"""Self-tests of the lab on synthetic data: no edge in noise, a leak is caught, costs and timing are right."""
import exam
import lab
import numpy as np
import pandas as pd
import pytest


def synth(n=1200, k=40, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2016-01-04", periods=n)
    cols = ["SPY", *[f"S{i}" for i in range(k - 1)]]
    gap, intra = rng.normal(0, 0.006, (n, k)), rng.normal(0, 0.012, (n, k))
    c = 50 * np.cumprod((1 + gap) * (1 + intra), axis=0)
    o = c / (1 + intra)
    d = lab.Data("dev")
    df = lambda x: pd.DataFrame(x, idx, cols)  # noqa: E731
    d.__dict__.update(open=df(o), close=df(c), high=df(np.maximum(o, c)), low=df(np.minimum(o, c)),
                      volume=df(rng.lognormal(14, 0.3, (n, k))), vwap=df((o + c) / 2), trades=df(np.full((n, k), 1e4)),
                      adv=df(np.full((n, k), 1e8)), rank=df(np.tile(np.arange(1, k + 1), (n, 1)).astype(float)),
                      member=df(np.ones((n, k), bool)), meta=pd.DataFrame({"etf": [True] + [False] * (k - 1)}, index=cols))
    return d


def test_noise_has_no_edge_and_costs_bite():
    d = synth()
    w = lab.neutral(-d.ret, d.stocks, q=0.2)
    r = lab.summarize(lab.simulate(w, d), d)
    assert abs(r["sharpe_gross"]) < 1.2 and r["sharpe"] < r["sharpe_gross"] and r["alpha_t"] < 2  # after costs, noise loses


def test_timing_uses_the_next_open():
    d = synth()
    w = pd.DataFrame(0.0, d.close.index, d.close.columns)
    w.iloc[100, 3] = 1.0  # decided at close 100, held from open 101 to open 102
    g = lab.simulate(w, d)["gross"]
    assert g.iloc[101] == pytest.approx(d.close.iloc[101, 3] / d.open.iloc[101, 3] - 1)
    assert g.iloc[102] == pytest.approx(d.open.iloc[102, 3] / d.close.iloc[101, 3] - 1)
    assert g.drop(g.index[[101, 102]]).abs().sum() == 0
    assert lab.simulate(w, d)["cost"].sum() == pytest.approx(2 * 6.5e-4)  # a stock in the top 300
    assert lab.simulate(w, d, "overnight")["gross"].iloc[102] == pytest.approx(g.iloc[102])
    assert lab.simulate(w, d, "intraday")["gross"].iloc[101] == pytest.approx(g.iloc[101])


def test_a_collapsed_stock_that_stops_trading_costs_its_holder():
    d = synth()
    for f in ("open", "close", "high", "low"):
        d.__dict__[f].iloc[700:, 5] = np.nan
        d.__dict__[f].iloc[600:700, 5] *= np.linspace(1, 0.2, 100)
        d.__dict__[f].iloc[700:, 6] = np.nan  # a takeover: no collapse before the end
    w = pd.DataFrame(0.0, d.close.index, d.close.columns)
    w.iloc[650:, [5, 6]] = 0.1
    s = lab.simulate(w, d)
    assert d.delisting.iloc[700, 5] == lab.DELIST_LOSS and d.delisting.iloc[700, 6] == 0
    assert s["gross"].iloc[700] == pytest.approx(0.1 * lab.DELIST_LOSS)


def test_rebalancing_after_drift_is_charged_but_a_single_full_position_is_not():
    d = synth()
    w = pd.DataFrame(0.0, d.close.index, d.close.columns)
    w["S1"] = 1.0
    assert lab.simulate(w, d)["turnover"].iloc[5:].max() < 1e-9
    w["S1"], w["S2"] = 0.5, 0.5
    assert lab.simulate(w, d)["turnover"].iloc[5:].mean() > 1e-3


class Honest:
    @staticmethod
    def weights(d):
        return lab.neutral(d.close / d.close.shift(5), d.stocks, q=0.2)


class Leaky:
    @staticmethod
    def weights(d):
        return lab.neutral(d.close.shift(-1) / d.close, d.stocks, q=0.2)


class SubtleLeak:
    @staticmethod
    def weights(d):  # full-sample z-score: a classic hidden leak
        s = d.close / d.close.shift(5) - 1
        return lab.neutral((s - s.mean()) / s.std(), d.stocks)


def test_the_look_ahead_audit_catches_leaks():
    d = synth()
    assert exam.check(Honest, d) < 1e-9
    assert exam.check(Leaky, d) > 1e-3 and exam.check(SubtleLeak, d) > 1e-6


class SparseLeak:
    @staticmethod
    def weights(d):  # trades one day in 40, using the next day's return
        w = lab.neutral(d.close.shift(-1) / d.close, d.stocks, q=0.2)
        w[np.arange(len(w)) % 40 != 0] = 0.0
        return w


def test_the_audit_also_catches_a_leak_on_rare_trading_days():
    assert exam.check(SparseLeak, synth()) > 1e-3


def test_exam_data_cannot_be_used_in_a_trial():
    with pytest.raises(PermissionError):
        lab.test("x", pd.DataFrame(), lab.Data("exam"), "me", "h")
