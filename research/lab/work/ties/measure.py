"""How often do walk-forward training ties decide the record? Plan and rule: research/lab/notes/ties.md.

    python measure.py --md md.pkl --out DIR              # daily families, one process per family
    python measure.py --md md.pkl --full --out DIR       # the same on every family's whole grid
    python measure.py --cache engine/.cache --intraday --full --out DIR   # intraday, from cached bars (no keys)
"""

from __future__ import annotations

import argparse
import itertools
import json
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "engine"))

from quant.backtest.costs import build_cost_model  # noqa: E402
from quant.config import load_config, load_universe  # noqa: E402
from quant.data.cache import ParquetCache  # noqa: E402
from quant.data.panel import build_daily_panel, estimate_spreads_bps  # noqa: E402
from quant.features.primitives import FeatureStore  # noqa: E402
from quant.generator.generator import Trial, TrialLog, evaluate_in_sample, optuna_family  # noqa: E402
from quant.generator.pipeline import _optuna_intraday  # noqa: E402
from quant.strategies.intraday import INTRADAY_FAMILIES, _regular_session  # noqa: E402
from quant.strategies.library import FAMILIES  # noqa: E402
from quant.validation.metrics import cagr, max_drawdown, sharpe  # noqa: E402
from quant.validation.walkforward import make_windows  # noqa: E402

# distinct parameter sets tried per family by run R202612222200 (table `trials`, origin optuna)
TONIGHT = {"trend_ma": 13, "donchian": 14, "tsmom": 9, "xs_momentum": 4, "rsi2": 15, "ibs": 8, "boll_z": 6,
           "reversal_5d": 9, "pairs": 14, "low_vol": 9, "ca_energy_wti": 6, "ca_banks_curve": 3, "ca_cad_regime": 3,
           "ca_gold_miners": 6, "sector_rel": 15, "dual_momentum": 4, "vol_target": 12, "high52": 12,
           "intraday_orb": 20, "intraday_vwap": 20, "intraday_gap": 20, "intraday_imom": 20}
MD = CFG = CM = BARS = None
FULL = False


class Enough(Exception):
    pass


def rule_key(params: dict, default: dict, space: dict) -> tuple:
    names = sorted(space)
    return sum(params[k] != default.get(k) for k in names), tuple(params[k] for k in names)


def run_family(name: str) -> list:
    """The family's trials in the nightly run's order, or its whole grid with --full."""
    log, k = TrialLog(), TONIGHT[name]
    if FULL and name in INTRADAY_FAMILIES:
        k = 10**6
    elif FULL:
        fam, st = FAMILIES[name], FeatureStore(MD)
        default, universe = fam.defaults[0]
        for v in itertools.product(*fam.space.values()):
            p = {**default, **dict(zip(fam.space, v))}
            if p.get("fast", 0) >= p.get("slow", 1):
                continue
            s = fam.make(p, list(universe))
            sr, n, r = evaluate_in_sample(s, MD, st, CM, CFG["validation"]["search_end"], CFG["capital"]["starting_usd"])
            log.add(Trial(log.total + 1, s, "optuna", sr, n, sr, r))
        return log.trials
    if name in INTRADAY_FAMILIES:
        mk, defaults, space = INTRADAY_FAMILIES[name]
        return _optuna_intraday(name, mk, defaults[0], space, MD, CM, CFG, log, BARS, k)
    fam = FAMILIES[name]
    default, universe = fam.defaults[0]

    def make(p, u):
        if len(log.trials) >= k:
            raise Enough
        return fam.make(p, u)
    try:
        optuna_family(fam, universe, MD, CM, CFG, log, FeatureStore(MD), n_trials=400, make=make, defaults=default)
    except Enough:
        pass
    return log.trials


def stats(r: pd.Series) -> dict:
    return {"sharpe": sharpe(r), "max_dd": max_drawdown(r), "cagr": cagr(r), "total": float((1 + r).prod() - 1)}


def analyse(name: str, trials: list, default: dict, space: dict, windows: list, start: str) -> dict:
    ok = [t for t in trials if len(t.returns)]
    P = [t.strategy.params for t in ok]
    R = [t.returns for t in ok]
    keys = [rule_key(p, default, space) for p in P]
    label = [", ".join(f"{k}={p[k]}" for k in sorted(space)) for p in P]
    parts: dict[str, list] = {"first": [], "reverse": [], "rule": [], "average": []}
    rows, last = [], {}
    for w in windows:
        sr = {}
        for i, r in enumerate(R):
            tr = r.loc[w.train_start:w.train_end].dropna()
            if len(tr) >= 120:
                sr[i] = sharpe(tr)
        if not sr or w.test_start < pd.Timestamp(start):
            continue
        best = max(sr.values())
        tied = [i for i in sr if sr[i] == best]
        near = [i for i in sr if abs(sr[i] - best) <= 1e-9]
        te = {i: R[i].loc[w.test_start:w.test_end] for i in near}
        tot = {i: float((1 + te[i]).prod() - 1) for i in near}
        pick = {"first": tied[0], "reverse": tied[-1], "rule": min(tied, key=lambda i: keys[i])}
        for k, i in pick.items():
            parts[k].append(te[i])
        parts["average"].append(pd.concat([te[i] for i in tied], axis=1).mean(axis=1))
        last = pick
        rows.append({"test_start": str(w.test_start.date()), "train_sharpe": best, "n_tied": len(tied), "n_near": len(near),
                     "same_train_returns": all(R[i].loc[w.train_start:w.train_end].equals(R[tied[0]].loc[w.train_start:w.train_end])
                                               for i in tied),
                     "matters": any(not te[i].equals(te[tied[0]]) for i in tied),
                     "near_matters": any(not te[i].equals(te[near[0]]) for i in near),
                     "test_returns": {label[i]: tot[i] for i in tied}, "spread": max(tot[i] for i in tied) - min(tot[i] for i in tied),
                     "first": label[pick["first"]], "rule": label[pick["rule"]]})
    rec = {k: stats(pd.concat(v)) for k, v in parts.items()} if rows else {}
    fixed = {k: {"set": label[last[k]], **stats(R[last[k]].loc[start:].dropna())} for k in ("first", "rule")} if rows else {}
    is_sr = [t.is_sharpe for t in ok]
    top = [i for i, s in enumerate(is_sr) if s == np.nanmax(is_sr)]
    return {"family": name, "sets": len(ok), "windows": rows, "records": rec, "fixed": fixed, "is_sharpes": is_sr, "labels": label,
            "trials": [{"family": name, "is_sharpe": s if np.isfinite(s) else None, "set": x} for s, x in zip(is_sr, label)],
            "optuna_pick": {"n_tied": len(top), "sets": [label[i] for i in top],
                            "matters": any(not R[i].loc[start:].equals(R[top[0]].loc[start:]) for i in top),
                            "oos": [stats(R[i].loc[start:].dropna()) for i in top]}}


def work(name: str) -> dict:
    t0 = time.time()
    v, intra = CFG["validation"], name in INTRADAY_FAMILIES
    default, space = (INTRADAY_FAMILIES[name][1][0][0], INTRADAY_FAMILIES[name][2]) if intra else \
        (FAMILIES[name].defaults[0][0], FAMILIES[name].space)
    windows = make_windows(MD.dates, v["train_years"], v["test_months"], v["oos_start"])
    trials = run_family(name)
    start = v["intraday_oos_start" if intra else "oos_start"]
    out = analyse(name, trials, default, space, windows, start)
    if FULL and intra:  # the nightly's 20 sets are a seeded draw from this grid: analyse them without running them again
        combos = [dict(zip(space, x)) for x in itertools.product(*space.values())]
        pick = np.random.default_rng(CFG["generator"]["seed"]).choice(len(combos), min(TONIGHT[name], len(combos)), replace=False)
        by = {tuple(t.strategy.params[k] for k in space): t for t in trials}
        out["nightly"] = analyse(name, [by[tuple(combos[i].values())] for i in pick], default, space, windows, start)
    return {**out, "seconds": time.time() - t0}


def main() -> None:
    global MD, CFG, CM, BARS, FULL
    ap = argparse.ArgumentParser()
    ap.add_argument("--md")
    ap.add_argument("--cache")
    ap.add_argument("--intraday", action="store_true")
    ap.add_argument("--full", action="store_true", help="the whole parameter grid instead of the nightly's sample")
    ap.add_argument("--families")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    CFG, FULL = load_config(), a.full
    if a.md:
        MD = pickle.load(open(a.md, "rb"))
    else:
        MD = build_daily_panel(load_universe(), CFG, ParquetCache(a.cache), None, refresh=False)
    if "DGS10" not in MD.macro:  # FRED needs a key: Yahoo's 10-year yield stands in (used by ca_gold_miners only)
        MD.macro["DGS10"] = MD.aux["^TNX"]
    CM = build_cost_model(CFG, MD.meta, estimate_spreads_bps(MD))
    names = a.families.split(",") if a.families else list(INTRADAY_FAMILIES if a.intraday else [x for x in TONIGHT if x in FAMILIES])
    if a.intraday:
        BARS = _regular_session(ParquetCache(a.cache).load_latest("bars15m")[0])
        print("bars", len(BARS), BARS["session"].min(), BARS["session"].max())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.jobs) as ex:  # fork: the globals above are shared
        for f in as_completed({ex.submit(work, n): n for n in names}):
            r = f.result()
            (out / f"{r['family']}.json").write_text(json.dumps(r))
            m = [w for w in r["windows"] if w["matters"]]
            print(f"{r['family']:16s} sets {r['sets']:3d} windows {len(r['windows']):2d} tied "
                  f"{sum(w['n_tied'] > 1 for w in r['windows']):2d} matter {len(m):2d} {r['seconds']:.0f}s", flush=True)


if __name__ == "__main__":
    main()
