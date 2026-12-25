"""Research pipeline (Day 0 and nightly): build trials, form candidates, evaluate, pick live set.

Candidate sources (``origin``):
* ``base``: the textbook defaults of every family (§8.1), including intraday and the ML ranker.
* ``optuna``: per family, the best in-sample (≤ ``search_end``) parameter set from a TPE search.
* ``walkforward``: per family, the walk-forward re-optimised path over all of that family's trials
  (best *train-window* Sharpe each 6 months, stitched test windows only).
* ``genetic``: the diverse elite of the grammar search.

Every backtest run counts toward N (the DSR trial count), including rejected and duplicate-free
Optuna points. ``prior_trials`` carries the count from earlier nights so N never resets.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.backtest.costs import CostModel
from quant.backtest.engine import run_backtest
from quant.data.panel import MarketData
from quant.features.primitives import FeatureStore
from quant.generator.evaluate import Candidate, evaluate, select_live
from quant.generator.generator import Trial, TrialLog, genetic_search, optuna_family
from quant.strategies.base import Strategy
from quant.strategies.intraday import INTRADAY_FAMILIES, IntradayStrategy, base_intraday
from quant.strategies.library import FAMILIES, base_strategies
from quant.strategies.ml_ranker import ML_DEFAULTS, make_ml_ranker
from quant.validation.metrics import sharpe
from quant.validation.walkforward import make_windows, tie_key, walk_forward_select


@dataclass
class ResearchResult:
    candidates: list[Candidate]
    trials: list[Trial]
    n_trials: int
    live: list[Candidate]
    notes: list[str]
    timings: dict = field(default_factory=dict)
    family_returns: dict[str, pd.DataFrame] = field(default_factory=dict)  # tonight's trials per family (PBO, D-011)


def run_strategy(s, md: MarketData, cm: CostModel, capital: float, bars: pd.DataFrame | None = None,
                 store: FeatureStore | None = None) -> tuple[pd.Series, pd.Series, pd.DataFrame, pd.Series, pd.Series]:
    """(net, stressed net, trades, turnover, gross) for a daily or intraday strategy."""
    if isinstance(s, IntradayStrategy):
        if bars is None or bars.empty:
            raise ValueError("intraday strategy needs 15-minute bars")
        a = s.backtest(bars, md, cm, capital)
        b = s.backtest(bars, md, cm.stressed(), capital)
        return a.returns, b.returns, a.trades, a.turnover, a.gross
    w = s.generate_signals(md, store)
    a = run_backtest(md, w, cm, execution=s.execution, capital=capital)
    b = run_backtest(md, w, cm.stressed(), execution=s.execution, capital=capital)
    return a.returns, b.returns, a.trades, a.turnover, a.gross


def run_research(md: MarketData, cfg: dict, cm: CostModel, bars15: pd.DataFrame | None = None,
                 budget: int | None = None, prior_trials: int = 0, live_returns: dict[str, pd.Series] | None = None,
                 optuna_trials: int | None = None, progress: Callable[[str], None] | None = None,
                 include_ml: bool = True, mode: str = "full", seed: int | None = None,
                 seen_keys: set[str] | None = None, group_weights: dict[str, float] | None = None,
                 optuna_alloc: dict[str, int] | None = None) -> ResearchResult:
    """``mode="lab"`` (D-033): genetic search only (no base strategies, no Optuna), for the strategy lab's
    runs between the nightly research. ``optuna_alloc``: Optuna trials per family from the scoreboard."""
    say = progress or (lambda m: None)
    T0 = time.time()
    timings: dict[str, float] = {}
    vcfg = cfg["validation"]
    capital = cfg["capital"]["starting_usd"]
    store = FeatureStore(md)
    log = TrialLog(prior_trials)
    cands: list[Candidate] = []
    windows = make_windows(md.dates, vcfg["train_years"], vcfg["test_months"], vcfg["oos_start"])
    baseline: Candidate | None = None

    def add_fixed(s, origin: str, family_key: str) -> Candidate | None:
        try:
            net, stressed, trades, turn, gross = run_strategy(s, md, cm, capital, bars15, store)
        except Exception as exc:
            log.add(Trial(log.total + 1, s, origin, float("nan"), 0, -np.inf, pd.Series(dtype=float),
                          reject_reason=f"error: {exc}"))
            say(f"  ! {s.name}: {exc}")
            return None
        is_r = net.loc[:_search_end(s, vcfg)]
        t = log.add(Trial(log.total + 1, s, origin, sharpe(is_r), 0, sharpe(is_r), net, accepted=True))
        c = Candidate(s, origin, net, stressed, trades, turn, gross, t.trial_no, family_key, oos_start=_oos_start(s, vcfg))
        cands.append(c)
        return c

    # 1) base families ------------------------------------------------------------------------
    t = time.time()
    lab = mode == "lab"
    for s in ([] if lab else base_strategies(cfg)):
        c = add_fixed(s, "base", s.family)
        if s.family == "inverse_vol":
            baseline = c
    for s in ([] if lab else base_intraday()):
        add_fixed(s, "base", s.family)
    if include_ml and not lab:
        for p, u in ML_DEFAULTS:
            add_fixed(make_ml_ranker(p, u, vcfg), "base", "ml_ranker")
    timings["base"] = time.time() - t
    say(f"base strategies: {len(cands)} candidates in {timings['base']:.0f}s")

    # 2) Optuna per family + walk-forward re-optimisation ------------------------------------
    t = time.time()
    family_returns: dict[str, pd.DataFrame] = {}
    for name, fam in ({} if lab else FAMILIES).items():
        if not fam.space or fam.shadow_only:
            continue
        params0, universe = fam.defaults[0]
        n_opt = (optuna_alloc or {}).get(name, optuna_trials)
        trials = optuna_family(fam, universe, md, cm, cfg, log, store, n_trials=n_opt, defaults=params0)
        _family_candidates(name, trials, md, cm, capital, cands, family_returns, windows, bars15, store, vcfg,
                           params0, fam.space)
    for name, (mk, defaults, space) in ({} if lab else INTRADAY_FAMILIES).items():
        if bars15 is None or bars15.empty:
            break
        trials = _optuna_intraday(name, mk, defaults[0], space, md, cm, cfg, log, bars15,
                                  (optuna_alloc or {}).get(name, optuna_trials))
        _family_candidates(name, trials, md, cm, capital, cands, family_returns, windows, bars15, store, vcfg,
                           defaults[0][0], space)
    timings["optuna"] = time.time() - t
    say(f"optuna + walk-forward: {log.total - prior_trials} trials so far ({timings['optuna']:.0f}s)")

    # 3) genetic grammar search ---------------------------------------------------------------
    t = time.time()
    n_before = len(log.trials)
    elite = genetic_search(md, cm, cfg, log, budget=budget, store=store, progress=say, seed=seed,
                           seen_keys=seen_keys, group_weights=group_weights)
    gen_trials = log.trials[n_before:]
    if gen_trials:
        family_returns["generated"] = pd.DataFrame({f"t{x.trial_no}": x.returns for x in gen_trials if len(x.returns)})
    for tr in elite:
        stressed = run_backtest(md, tr.strategy.generate_signals(md, store), cm.stressed(),
                                execution=tr.strategy.execution, capital=capital).returns
        res = run_backtest(md, tr.strategy.generate_signals(md, store), cm, execution=tr.strategy.execution, capital=capital)
        cands.append(Candidate(tr.strategy, "genetic", res.returns, stressed, res.trades, res.turnover, res.gross,
                               tr.trial_no, "generated"))
    timings["genetic"] = time.time() - t
    say(f"genetic: {len(gen_trials)} trials, {len(elite)} elite ({timings['genetic']:.0f}s)")

    # 4) evaluate -----------------------------------------------------------------------------
    t = time.time()
    trial_sr = [sharpe(x.returns.loc[pd.Timestamp(_oos_start(x.strategy, vcfg)):]) for x in log.trials if len(x.returns)]
    all_ret = pd.DataFrame({f"t{x.trial_no}": x.returns for x in log.trials if len(x.returns)})
    # base families: the family's trials are its Optuna trials plus its defaults
    for c in cands:
        if c.origin == "base" and c.family_key not in family_returns:
            same = [x for x in cands if x.family_key == c.family_key and x.origin == "base"]
            family_returns[c.family_key] = pd.DataFrame({x.id: x.returns for x in same})
    evaluate(cands, trial_sr, family_returns, all_ret, log.total, cfg, windows, live_returns)
    live, notes = select_live(cands, cfg, baseline)
    timings["evaluate"] = time.time() - t
    timings["total"] = time.time() - T0
    say(f"evaluated {len(cands)} candidates; {sum(c.result['passed'] for c in cands)} passed; "
        f"{len(live)} live; N={log.total} trials; {timings['total']:.0f}s total")
    return ResearchResult(cands, log.trials, log.total, live, notes, timings, family_returns)


def _search_end(s, v: dict) -> str:
    return v["intraday_search_end"] if getattr(s, "timeframe", "1d") == "15m" else v["search_end"]


def _oos_start(s, v: dict) -> str:
    return v["intraday_oos_start"] if getattr(s, "timeframe", "1d") == "15m" else v["oos_start"]


def _family_candidates(name: str, trials: list[Trial], md, cm, capital, cands, family_returns, windows, bars15, store,
                       v: dict, default: dict, space: dict):
    ok = [x for x in trials if len(x.returns)]
    if not ok:
        return
    # every pick below keeps the first of equals, so this order is the tie rule (D-062)
    rule = v["walk_forward_tie_rule"]
    if rule == "nearest_default":
        ok.sort(key=lambda x: tie_key(x.strategy.params, default, space))
    elif rule != "trial_order":
        raise ValueError(f"validation.walk_forward_tie_rule: unknown rule {rule!r}")
    family_returns[name] = pd.DataFrame({f"t{x.trial_no}": x.returns for x in ok})
    best = max(ok, key=lambda x: x.is_sharpe if np.isfinite(x.is_sharpe) else -np.inf)
    net, stressed, trades, turn, gross = run_strategy(best.strategy, md, cm, capital, bars15, store)
    best.strategy.origin = "optuna"
    cands.append(Candidate(best.strategy, "optuna", net, stressed, trades, turn, gross, best.trial_no, name,
                           oos_start=_oos_start(best.strategy, v)))
    # walk-forward re-optimised path over the family's trials
    oos_r, choices = walk_forward_select({f"t{x.trial_no}": x.returns for x in ok}, windows)
    if oos_r.empty:
        return
    by_key = {f"t{x.trial_no}": x for x in ok}
    stressed_parts, trade_parts = [], []
    stressed_cache: dict[str, tuple] = {}
    for _, row in choices.iterrows():
        k = row["chosen"]
        if k not in stressed_cache:
            stressed_cache[k] = run_strategy(by_key[k].strategy, md, cm, capital, bars15, store)
        _, st_r, tr, _, _ = stressed_cache[k]
        stressed_parts.append(st_r.loc[row["test_start"]:row["test_end"]])
        if len(tr):
            e = pd.to_datetime(tr["entry"]).dt.tz_localize(None)
            trade_parts.append(tr[(e >= row["test_start"]) & (e <= row["test_end"])])
    stressed_oos = pd.concat(stressed_parts).sort_index()
    stressed_oos = stressed_oos[~stressed_oos.index.duplicated()]
    wf_trades = pd.concat(trade_parts) if trade_parts else pd.DataFrame()
    base_s = best.strategy
    wf = _clone_as_walkforward(base_s, name, choices, by_key)
    cands.append(Candidate(wf, "walkforward", oos_r, stressed_oos, wf_trades, None, None, None, name, choices,
                           oos_start=_oos_start(wf, v), fixed_returns=by_key[choices.iloc[-1]["chosen"]].returns))


def _clone_as_walkforward(s, family: str, choices: pd.DataFrame, by_key: dict):
    """A walk-forward candidate trades the parameters chosen for the *current* window."""
    import copy
    last = by_key[choices.iloc[-1]["chosen"]].strategy
    wf = copy.copy(last)
    wf.origin = "walkforward"
    wf.parent_id = last.id
    path = [{"from": str(r["test_start"].date()), "params": by_key[r["chosen"]].strategy.params}
            for _, r in choices.iterrows()]
    wf.params = {**last.params, "_wf": True}
    wf.exit_rules = {**getattr(last, "exit_rules", {}), "walk_forward_path": path[-4:]}
    wf.name = f"{last.name} [walk-forward]"
    wf.hypothesis = (last.hypothesis + " Parameters are re-chosen every 6 months by the best Sharpe over the prior "
                     "3 years; the current window's choice is the one that trades.")
    return wf


def _optuna_intraday(name, mk, default, space, md, cm, cfg, log: TrialLog, bars15, n_trials):
    """Grid-sampled search for intraday families (their space is small)."""
    import itertools
    import json
    params0, universe = default
    keys = list(space)
    combos = [dict(zip(keys, v)) for v in itertools.product(*[space[k] for k in keys])]
    rng = np.random.default_rng(cfg["generator"]["seed"])
    n = min(n_trials or cfg["generator"]["optuna_trials_per_family"], len(combos))
    pick = [combos[i] for i in rng.choice(len(combos), n, replace=False)]
    out = []
    seen = set()
    for c in pick:
        p = {**params0, **c}
        k = json.dumps(p, sort_keys=True)
        if k in seen:
            continue
        seen.add(k)
        s = mk(p, list(universe))
        s.origin = "optuna"
        r = s.backtest(bars15, md, cm)
        is_r = r.returns.loc[:cfg["validation"]["intraday_search_end"]]
        out.append(log.add(Trial(log.total + 1, s, "optuna", sharpe(is_r), 0, sharpe(is_r), r.returns)))
    return out


__all__ = ["run_research", "ResearchResult", "run_strategy", "Strategy"]
