"""Exact ties in walk-forward training, and the fixed record beside the stitched one (D-062)."""

from __future__ import annotations

import copy
import itertools
import random

import numpy as np
import pandas as pd
import pytest

from quant.allocator import lifecycle
from quant.config import load_config
from quant.generator import pipeline
from quant.generator.evaluate import Candidate, evaluate
from quant.generator.generator import Trial
from quant.strategies.intraday import INTRADAY_FAMILIES
from quant.strategies.library import FAMILIES
from quant.validation.metrics import max_drawdown, sharpe
from quant.validation.walkforward import make_windows, tie_key, walk_forward_select

DATES = pd.bdate_range("2015-01-01", "2020-12-31")
CFG = load_config()
WINDOWS = make_windows(DATES, 3, 6, "2018-01-01")
FAM = FAMILIES["high52"]  # first default: n=10, min_ratio=0.9
DEFAULT = FAM.defaults[0][0]


def _cfg(rule: str) -> dict:
    cfg = copy.deepcopy(CFG)
    cfg["validation"]["walk_forward_tie_rule"] = rule
    return cfg


def _returns(seed: int, mean: float = 0.001) -> pd.Series:
    return pd.Series(np.random.default_rng(seed).normal(mean, 0.01, len(DATES)), index=DATES)


def _trials() -> list[Trial]:
    """Three sets share every return up to 2019 (so they tie in training until the mid-2020 window) and differ from
    2020 on; a fourth is worse throughout."""
    same = _returns(1, 0.002)
    out = []
    for i, (n, mr, seed) in enumerate([(5, 0.95, 2), (5, 0.85, 3), (5, 0.9, 4), (10, 0.9, None)]):
        r = _returns(9, -0.001) if seed is None else same.where(DATES < "2020-01-01", _returns(seed, 0.002))
        s = FAM.make({"n": n, "min_ratio": mr}, ["us_stock"])
        is_sr = sharpe(r.loc[:"2017-12-31"])
        out.append(Trial(i + 1, s, "optuna", is_sr, 50, is_sr, r))
    return out


def _candidates(trials: list[Trial], rule: str, monkeypatch) -> tuple[dict, pd.DataFrame]:
    by_id = {t.strategy.id: t.returns for t in trials}

    def fake_run(s, *a):
        r = by_id[s.id]
        return r, r - 1e-5, pd.DataFrame(), pd.Series(0.0, index=r.index), pd.Series(1.0, index=r.index)
    monkeypatch.setattr(pipeline, "run_strategy", fake_run)
    cands, fam_returns = [], {}
    pipeline._family_candidates("high52", trials, None, None, 1e5, cands, fam_returns, WINDOWS, None, None,
                                _cfg(rule)["validation"], DEFAULT, FAM.space)
    return {c.origin: c for c in cands}, fam_returns["high52"]


def _params(c) -> tuple:
    return c.strategy.params["n"], c.strategy.params["min_ratio"]


# ---- counting ties ---------------------------------------------------------------------------------
def test_walk_forward_counts_exact_ties_and_says_when_they_matter():
    a = _returns(1)
    b = a.where(DATES < "2020-01-01", _returns(2))
    _, ch = walk_forward_select({"a": a, "b": b, "worse": _returns(3, -0.002)}, WINDOWS)
    ch = ch.set_index("test_start")
    assert ch.loc["2018-01-01", ["n_tied", "ties_differ"]].tolist() == [2, False]  # tied, same test returns: harmless
    assert ch.loc["2020-01-01", ["n_tied", "ties_differ"]].tolist() == [2, True]  # tied, and the pick sets the record
    assert ch.loc["2020-07-01", ["n_tied", "ties_differ"]].tolist() == [1, False]  # training now tells them apart


# ---- the rule ----------------------------------------------------------------------------------------
def test_the_order_independent_rule_is_on():
    assert CFG["validation"]["walk_forward_tie_rule"] == "nearest_default"  # Kai's decision (D-062)


def test_trial_order_was_the_bug(monkeypatch):
    t = _trials()
    one, _ = _candidates(t, "trial_order", monkeypatch)
    two, _ = _candidates([t[1], t[0], t[2], t[3]], "trial_order", monkeypatch)
    assert _params(one["optuna"]) == (5, 0.95) and _params(two["optuna"]) == (5, 0.85)
    assert not one["walkforward"].returns.equals(two["walkforward"].returns)


def test_nearest_default_gives_the_same_record_and_id_in_every_trial_order(monkeypatch):
    base, base_fam = _candidates(_trials(), "nearest_default", monkeypatch)
    for order in itertools.permutations(_trials()):
        got, fam = _candidates(list(order), "nearest_default", monkeypatch)
        for origin in ("optuna", "walkforward"):
            assert got[origin].id == base[origin].id
            pd.testing.assert_series_equal(got[origin].returns, base[origin].returns)
            pd.testing.assert_series_equal(got[origin].stressed, base[origin].stressed)
        assert list(fam.columns) == list(base_fam.columns)  # PBO also keeps the first of equal columns


def test_nearest_default_keeps_the_textbook_value_where_training_is_silent(monkeypatch):
    got, _ = _candidates(_trials(), "nearest_default", monkeypatch)
    assert _params(got["optuna"]) == (5, 0.9)  # one change from (10, 0.9); 0.85 and 0.95 are two
    t2020 = got["walkforward"].returns.loc["2020-01-01":"2020-06-30"]
    pd.testing.assert_series_equal(t2020, _trials()[2].returns.loc["2020-01-01":"2020-06-30"])


def test_equally_near_sets_fall_back_to_the_lowest_values():
    k = {mr: tie_key({"n": 5, "min_ratio": mr}, DEFAULT, FAM.space) for mr in FAM.space["min_ratio"]}
    assert k[0.9] < k[0.85] < k[0.95]


def test_a_better_training_sharpe_always_beats_the_rule(monkeypatch):
    t = _trials()
    t[0].returns = t[0].returns + 1e-6  # 0.95 is now better by a hair, and furthest from the textbook
    t[0].is_sharpe = sharpe(t[0].returns.loc[:"2017-12-31"])
    random.Random(0).shuffle(t)
    got, _ = _candidates(t, "nearest_default", monkeypatch)
    assert _params(got["optuna"]) == (5, 0.95)
    assert (got["walkforward"].wf_choices["n_tied"] == 1).all()


def test_the_rule_orders_every_searched_family_completely():
    grids = [(f.defaults[0][0], f.space) for f in FAMILIES.values() if f.space]
    grids += [(d[0][0], sp) for _, d, sp in INTRADAY_FAMILIES.values()]
    assert len(grids) == 22
    for default, space in grids:
        keys = [tie_key({**default, **dict(zip(space, v))}, default, space) for v in itertools.product(*space.values())]
        assert len(set(keys)) == len(keys) and sorted(keys)


def test_unknown_rule_is_refused(monkeypatch):
    with pytest.raises(ValueError, match="walk_forward_tie_rule"):
        _candidates(_trials(), "whichever_looks_best", monkeypatch)


# ---- the record of the parameters that trade -------------------------------------------------------------
def _evaluated(c: Candidate) -> dict:
    evaluate([c], [0.1, 0.5, 0.9], {}, pd.DataFrame({f"t{i}": _returns(i) for i in range(6)}), 100, CFG, WINDOWS)
    return c.result


def test_walk_forward_candidate_shows_the_traded_parameters_own_record(monkeypatch):
    wf = _candidates(_trials(), "trial_order", monkeypatch)[0]["walkforward"]
    res = _evaluated(wf)
    traded = next(t.returns for t in _trials() if (t.strategy.params["n"], t.strategy.params["min_ratio"]) == _params(wf))
    alone = traded.loc["2018-01-01":]
    assert res["record"] == "stitched"
    assert res["fixed_sharpe"] == pytest.approx(sharpe(alone))
    assert res["fixed_max_dd"] == pytest.approx(max_drawdown(alone))
    assert res["wf_windows"] == 6 and res["wf_tied"] == 5 and res["wf_tied_differ"] == 1


def test_the_fixed_record_never_changes_the_verdict(monkeypatch):
    wf = _candidates(_trials(), "trial_order", monkeypatch)[0]["walkforward"]
    plain = copy.copy(wf)
    plain.fixed_returns = None
    a, b = dict(_evaluated(wf)), dict(_evaluated(plain))
    extra = {k for k in a if k.startswith("fixed_")}
    assert extra and not extra & set(b)
    assert repr({k: v for k, v in a.items() if k not in extra}) == repr(b)


def test_a_live_strategy_keeps_its_seat_when_its_record_turns_from_stitched_to_fixed():
    """D-062: the nightly candidate gets a new id, so high52-66a79029 is re-tested on its own (28.6% worst drop, over the
    25% shadow screen). That screen is for shadow seats; a live seat is judged on forward results, with the same limits."""
    now, days = pd.Timestamp("2027-01-08", tz="UTC"), pd.bdate_range("2026-12-23", "2027-01-07")
    out = {}
    for name, sr, dd in (("stitched", 0.83, 0.213), ("fixed", 0.877, 0.286)):
        ev = {"passed": False, "oos_sharpe": sr, "oos_max_dd": dd, "pbo": 0.2, "oos_trades": 500, "fragile": False}
        assert lifecycle.screen_pass(ev, CFG)[0] == (name == "stitched")
        for path in (0.0, -0.001, -0.02):  # quiet, slightly losing, and past the 10% loss cap
            s = lifecycle.StrategyState("live", pd.Timestamp("2026-12-22", tz="UTC"), pd.Series(path, index=days),
                                        (sr * 0.0102 / 252**0.5, 0.0102), dd, "high52", ev)
            out[name, path] = [c.new for c in lifecycle.review({"high52-66a79029": s}, CFG, now)]
    for path, want in ((0.0, []), (-0.001, []), (-0.02, ["cut"])):
        assert out["stitched", path] == out["fixed", path] == want


def test_a_fixed_rule_is_labelled_fixed(monkeypatch):
    res = _evaluated(_candidates(_trials(), "trial_order", monkeypatch)[0]["optuna"])
    assert res["record"] == "fixed" and "fixed_sharpe" not in res and "wf_tied" not in res
