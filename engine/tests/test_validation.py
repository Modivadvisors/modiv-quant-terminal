"""DSR against the published worked example, PBO behaviour, bootstrap, walk-forward, purging."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant.validation.bootstrap import periods_to_significance, stationary_bootstrap_ci
from quant.validation.dsr import deflated_sharpe, expected_max_sharpe
from quant.validation.metrics import max_drawdown, sharpe, skew_kurt, summary, var_cvar_hist, var_cvar_param
from quant.validation.pbo import pbo_cscv
from quant.validation.walkforward import make_windows, purged_train_mask, walk_forward_select


def test_dsr_matches_bailey_lopez_de_prado_example():
    """Bailey & López de Prado (2014) numerical example: annual SR 2.5, T = 1250 daily obs,
    N = 100 trials, V[SR] = 0.5 (annualized), skew −3, kurtosis 10, 250 periods/yr
    → SR₀ ≈ 0.1132 (daily) and DSR ≈ 0.9004."""
    out = deflated_sharpe(2.5, n_obs=1250, n_trials=100, var_trials_annual=0.5, skew=-3, kurt=10,
                          periods_per_year=250)
    assert out["sr0_annual"] / np.sqrt(250) == pytest.approx(0.1132, abs=5e-4)
    assert out["dsr"] == pytest.approx(0.9004, abs=1e-3)


def test_dsr_falls_as_trials_rise():
    lo = deflated_sharpe(1.5, 1000, 10, 0.5)["dsr"]
    hi = deflated_sharpe(1.5, 1000, 1000, 0.5)["dsr"]
    assert hi < lo
    assert expected_max_sharpe(0.002, 1) == 0.0


def test_pbo_noise_vs_real_edge():
    rng = np.random.default_rng(1)
    noise = pd.DataFrame(rng.normal(0, 0.01, size=(1600, 40)))
    pbo_noise = pbo_cscv(noise, n_blocks=16, max_splits=2000)["pbo"]
    assert 0.3 < pbo_noise < 0.7  # selecting the best of pure noise is a coin flip out-of-sample
    edge = noise.copy()
    edge[0] = rng.normal(0.003, 0.01, 1600)  # one trial with a persistent edge
    pbo_edge = pbo_cscv(edge, n_blocks=16, max_splits=2000)["pbo"]
    assert pbo_edge < 0.05


def test_pbo_all_splits_count():
    rng = np.random.default_rng(2)
    out = pbo_cscv(pd.DataFrame(rng.normal(0, 0.01, (320, 5))), n_blocks=16)
    assert out["n_splits"] == 12870


def test_metrics_basic():
    r = pd.Series([0.01, -0.02, 0.015, 0.0, 0.005])
    assert max_drawdown(r) == pytest.approx(0.02, rel=1e-9)
    sk, ku = skew_kurt(pd.Series(np.random.default_rng(0).normal(0, 1, 100000)))
    assert abs(sk) < 0.05 and abs(ku - 3) < 0.1  # non-excess kurtosis: normal = 3
    v, cv = var_cvar_hist(pd.Series(np.linspace(-0.05, 0.05, 101)))
    assert v == pytest.approx(0.045, abs=1e-3) and cv >= v
    pv, pcv = var_cvar_param(pd.Series(np.random.default_rng(0).normal(0, 0.01, 50000)))
    assert pv == pytest.approx(0.01645, abs=5e-4) and pcv > pv
    s = summary(r)
    assert s["n_days"] == 5 and "sharpe" in s


def test_bootstrap_ci_and_significance():
    r = pd.Series([0.004, -0.002, 0.006, 0.001, -0.003])
    ci = stationary_bootstrap_ci(r, n_samples=2000)
    assert ci["lo"] <= ci["point"] <= ci["hi"]
    # μ=0.1%/wk, σ=2%/wk → (1.96·20)² ≈ 1537 weeks
    assert periods_to_significance(0.001, 0.02) == pytest.approx((1.959964 * 20) ** 2, rel=1e-3)
    assert periods_to_significance(0.0, 0.02) == float("inf")


def test_windows_cover_crash_and_bear():
    dates = pd.bdate_range("2014-01-01", "2026-12-09")
    ws = make_windows(dates, 3, 6, "2018-01-01")
    covered = lambda d: any(w.test_start <= pd.Timestamp(d) <= w.test_end for w in ws)  # noqa: E731
    assert covered("2020-03-16") and covered("2022-06-16")
    assert all(w.train_end < w.test_start for w in ws)
    assert ws[0].train_start == pd.Timestamp("2015-01-01")


def test_walk_forward_picks_best_train_candidate():
    idx = pd.bdate_range("2014-01-01", "2020-12-31")
    rng = np.random.default_rng(3)
    good = pd.Series(rng.normal(0.002, 0.01, len(idx)), index=idx)
    bad = pd.Series(rng.normal(-0.002, 0.01, len(idx)), index=idx)
    ws = make_windows(idx, 3, 6, "2018-01-01")
    oos, choices = walk_forward_select({"good": good, "bad": bad}, ws)
    assert (choices["chosen"] == "good").all()
    assert oos.index.min() >= pd.Timestamp("2018-01-01")
    assert sharpe(oos) > 1


def test_purge_and_embargo():
    d = pd.bdate_range("2020-01-01", periods=40)
    label_end = d + pd.Timedelta(days=7)
    mask = purged_train_mask(d, label_end, d[20], d[25], embargo_days=5)
    assert mask[:10].all()                  # far before: kept
    assert not mask[15:20].any()           # labels run into the test window: purged
    assert not mask[20:26].any()           # test window itself
    assert not mask[26:29].any()           # embargo after the test window
    assert mask[-1]


def test_rebalance_decisions_count_for_always_invested_strategies():
    """D-039: a strategy that never exits but resizes weekly is not scored as 0 trades, and entry/exit
    days of real round trips are not counted twice."""
    from quant.generator.evaluate import count_rebalances
    idx = pd.bdate_range("2017-12-01", periods=200)
    turn = pd.Series(0.0, index=idx)
    turn.iloc[::5] = 0.05          # weekly resize of 5% of the book
    turn.iloc[1] = 0.01            # below the 2% threshold: not a decision
    start = "2018-01-01"
    n_oos_resizes = int((turn.loc[start:] >= 0.02).sum())
    assert count_rebalances(turn, None, start, 0.02) == n_oos_resizes > 30
    entry_day = turn.loc[start:].index[turn.loc[start:] >= 0.02][0]
    trades = pd.DataFrame({"entry": [entry_day], "exit": [pd.NaT]})
    assert count_rebalances(turn, trades, start, 0.02) == n_oos_resizes - 1
    assert count_rebalances(None, None, start, 0.02) == 0
