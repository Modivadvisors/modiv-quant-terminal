"""How often does a stop buy straight back, and what changes if a sold name needs a fresh signal?
Plan and rule: research/lab/notes/stops.md.

Runs only at commit d14a8b3, where the rule was still an option (``fresh_signal``). Since D-064 it is the only behaviour.

    python measure.py --md md.pkl --specs genomes.json --seats seats.json --out DIR

``md.pkl``: a pickled MarketData from build_daily_panel. ``specs``/``seats``: [{strategy_id, status, spec}] from the DB,
with numbers as Python stored them (2.0, not 2), or the rebuilt ids don't match."""

from __future__ import annotations

import argparse
import itertools
import json
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "engine"))

import quant.generator.generator as gen  # noqa: E402
import quant.strategies.base as base  # noqa: E402
import quant.strategies.library as lib  # noqa: E402
from quant.backtest.costs import build_cost_model  # noqa: E402
from quant.backtest.engine import run_backtest  # noqa: E402
from quant.config import load_config  # noqa: E402
from quant.data.panel import estimate_spreads_bps  # noqa: E402
from quant.features.primitives import FeatureStore, atr  # noqa: E402
from quant.strategies.base import hold_from_rules  # noqa: E402
from quant.strategies.registry import from_spec  # noqa: E402
from quant.validation.metrics import cagr, max_drawdown, sharpe  # noqa: E402

FAMS = ["trend_ma", "donchian", "rsi2", "ibs", "boll_z", "sector_rel", "pairs"]
START = "2018-01-01"
CFG = load_config()
MD = CM = ST = None
STOPS = ("time", "atr", "trail")


def count(tally: dict, md, cols, entry, exit_=None, time_stop=None, atr_k=None, trail_pct=None, atr_n=14):
    """A second, plainer copy of today's state machine that counts exits by cause. Must reproduce the real one."""
    E = entry.reindex(index=md.dates, columns=cols).fillna(False).to_numpy(bool)
    X = exit_.reindex(index=md.dates, columns=cols).fillna(False).to_numpy(bool) if exit_ is not None else np.zeros_like(E)
    C = md.close[cols].to_numpy(float)
    A = base.atr(md, atr_n)[cols].to_numpy(float) if atr_k else None
    held = np.zeros_like(E)
    oos = np.asarray(md.dates >= START)
    for j in range(len(cols)):
        e, x, c = E[:, j].tolist(), X[:, j].tolist(), C[:, j].tolist()
        a = A[:, j].tolist() if atr_k else None
        inpos, age, stop, peak = False, 0, -np.inf, np.nan
        for t in range(len(c)):
            ok = c[t] == c[t]
            if inpos:
                age += 1
                if ok:
                    peak = max(peak, c[t])
                    hit = [k for k, on in (("time", time_stop and age >= time_stop), ("atr", atr_k and c[t] < stop),
                                           ("trail", trail_pct and c[t] < peak * (1 - trail_pct))) if on]
                    if x[t] or hit:
                        inpos = False
                        if oos[t]:
                            if x[t]:
                                tally["signal_exits"] += 1
                                tally["signal_rebuys"] += e[t]
                            else:
                                tally["stops"] += 1
                                tally["stop_rebuys"] += e[t]
                                for k in hit:
                                    tally[k] += 1
                                    tally[k + "_rebuys"] += e[t]
            if not inpos and ok and e[t]:
                inpos, age, peak = True, 0, c[t]
                if atr_k:
                    stop = c[t] - atr_k * (a[t] if a[t] == a[t] else 0.0)
            held[t, j] = inpos
    return held


def weights(s, fresh: bool, tally: dict | None = None) -> pd.DataFrame:
    fn = partial(hold_from_rules, fresh_signal=fresh)
    if tally is not None:
        def fn(md, cols, *a, **k):  # noqa: F811
            h = hold_from_rules(md, cols, *a, **k)
            assert (count(tally, md, cols, *a, **k) == h.to_numpy()).all()
            return h
    lib.hold_from_rules = gen.hold_from_rules = fn
    try:
        return s.generate_signals(MD, ST)
    finally:
        lib.hold_from_rules = gen.hold_from_rules = hold_from_rules


def compare(s) -> dict:
    tally = dict.fromkeys(["signal_exits", "signal_rebuys", "stops", "stop_rebuys", *STOPS, *(k + "_rebuys" for k in STOPS)], 0)
    a, b = weights(s, False, tally).loc[START:], weights(s, True).loc[START:]
    d = (a - b).abs().max(axis=1) > 1e-12
    return {**{k: int(v) for k, v in tally.items()}, "days": len(d), "days_changed": int(d.sum()), "today_changed": bool(d.iloc[-1]),
            "exposure_old": float(a.abs().sum(axis=1).mean()), "exposure_new": float(b.abs().sum(axis=1).mean())}


def backtest(s, fresh: bool) -> dict:
    res = run_backtest(MD, weights(s, fresh), CM, execution=s.execution, capital=CFG["capital"]["starting_usd"])
    r = res.returns.loc[START:].dropna()
    tr = res.trades
    return {"is_sharpe": sharpe(res.returns.loc[:CFG["validation"]["search_end"]]), "sharpe": sharpe(r), "cagr": cagr(r),
            "max_dd": max_drawdown(r), "trades": int((pd.to_datetime(tr["entry"]) >= START).sum()) if len(tr) else 0,
            "turnover": float(res.turnover.loc[START:].mean() * 252)}


def grid(name):
    fam = lib.FAMILIES[name]
    default, universe = fam.defaults[0]
    for v in itertools.product(*fam.space.values()):
        p = {**default, **dict(zip(fam.space, v))}
        if p.get("fast", 0) < p.get("slow", 1):
            yield p, universe


def work(job):
    kind, key, arg, fresh = job
    s = from_spec(arg, CFG) if isinstance(arg, dict) else lib.FAMILIES[key].make(dict(arg[0]), list(arg[1]))
    label = s.id if isinstance(arg, dict) else f"{key} " + ", ".join(f"{k}={v}" for k, v in arg[0].items())
    out = {"kind": kind, "key": key, "label": label, "fresh": fresh}
    return {**out, **(compare(s) if fresh is None else backtest(s, fresh))}


def main() -> None:
    global MD, CM, ST
    ap = argparse.ArgumentParser()
    for k in ("md", "specs", "seats", "out"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--only", default="holdings,backtests")
    a, t0 = ap.parse_args(), time.time()
    MD = pickle.load(open(a.md, "rb"))
    CM, ST = build_cost_model(CFG, MD.meta, estimate_spreads_bps(MD)), FeatureStore(MD)
    specs = [r for r in json.load(open(a.specs)) if any(r["spec"]["genome"][k] for k in ("time_stop", "atr_k", "trail"))]
    seats = json.load(open(a.seats))
    holds = [("genome", r["status"], r["spec"], None) for r in specs]
    holds += [("seat", r["strategy_id"], r["spec"], None) for r in seats]
    holds += [("grid", n, pu, None) for n in FAMS for pu in grid(n)]
    bts = [("seat", r["strategy_id"], r["spec"], f) for r in seats for f in (False, True)]
    tm = list(grid("trend_ma"))
    bts += [("trend_ma", "trend_ma", pu, False) for pu in tm if pu[0]["atr_k"] == 3.0]
    bts += [("trend_ma", "trend_ma", pu, True) for pu in tm]
    bts += [("default", n, lib.FAMILIES[n].defaults[0], f) for n in ("donchian", "rsi2", "ibs", "boll_z", "sector_rel") for f in (False, True)]
    print(f"{len(specs)} stored generated rules with a stop, {len(holds)} holdings comparisons, {len(bts)} backtests", flush=True)
    # compute what every strategy shares once, before the fork
    a14, labels = atr(MD, 14), gen.regime_labels(MD)
    base.atr = lambda md, n: a14 if n == 14 else atr(md, n)
    gen.regime_labels = lambda md: labels
    for r in specs:
        for c in r["spec"]["genome"]["conds"]:
            gen._cond_frame(ST, *c)
    for s in (from_spec(r["spec"], CFG) for r in seats if r["spec"].get("family") == "pairs"):
        weights(s, False)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, jobs in (("holdings", holds), ("backtests", bts)):
        if name in a.only.split(","):
            with ProcessPoolExecutor(a.jobs) as ex:
                pd.DataFrame(list(ex.map(work, jobs, chunksize=2))).to_csv(out / f"{name}.csv", index=False)
            print(f"{name} done, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
