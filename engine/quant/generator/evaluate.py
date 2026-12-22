"""Promotion evaluation (SPEC §8.3): every candidate gets the same strict, config-driven test.

A candidate passes only if, on **out-of-sample** data (``validation.oos_start`` onward):

* OOS Sharpe > ``min_oos_sharpe``
* Deflated Sharpe Ratio > ``min_dsr`` (N = every trial ever run, V = variance of the trials' OOS Sharpes)
* PBO (CSCV, S = ``pbo_blocks``) < ``max_pbo`` for the candidate's family (all trials if the family has < 5)
* max drawdown < ``max_drawdown``
* at least ``min_oos_trades`` OOS trading decisions: round trips plus resize days (no entry/exit that
  day) that move at least ``validation.rebalance_min_turnover`` of the book (D-039)
* still profitable with costs × ``stress_multiplier`` (otherwise it is flagged FRAGILE)
* |correlation| with every live strategy < ``max_corr_with_live``

Each failed test becomes a plain-English rejection reason stored with the backtest.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.validation.bootstrap import stationary_bootstrap_ci
from quant.validation.dsr import deflated_sharpe
from quant.validation.metrics import max_drawdown, sharpe, skew_kurt, summary
from quant.validation.pbo import pbo_cscv
from quant.validation.walkforward import Window, oos_segments


@dataclass
class Candidate:
    strategy: object  # Strategy | IntradayStrategy
    origin: str
    returns: pd.Series  # full-history net returns (for fixed-param candidates) or stitched OOS (walk-forward)
    stressed: pd.Series  # same, at stressed costs
    trades: pd.DataFrame
    turnover: pd.Series | None = None
    gross: pd.Series | None = None
    trial_no: int | None = None
    family_key: str = ""
    wf_choices: pd.DataFrame | None = None
    oos_start: str | None = None  # overrides validation.oos_start (intraday: its own later OOS start)
    fixed_returns: pd.Series | None = None  # walk-forward only: the current window's parameters run alone, full history
    result: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.strategy.id


def oos(r: pd.Series, start: str) -> pd.Series:
    return r.loc[pd.Timestamp(start):].dropna() if r is not None and len(r) else pd.Series(dtype=float)


def count_rebalances(turnover: pd.Series | None, trades: pd.DataFrame | None, start: str, min_turnover: float) -> int:
    """OOS resize decisions: days whose total weight change is at least ``min_turnover`` of the book and
    on which no round trip opens or closes (those are already counted as trades). A strategy that is
    always invested and only resizes (vol targeting, risk parity) decides this way, and a round-trip
    count alone would score it 0 (D-039)."""
    t = oos(turnover, start) if turnover is not None else pd.Series(dtype=float)
    if not len(t):
        return 0
    days = t.index[t >= min_turnover]
    if trades is not None and len(trades):
        ev = pd.DatetimeIndex(pd.to_datetime(pd.concat([trades["entry"], trades["exit"]]).dropna()))
        if ev.tz is not None:
            ev = ev.tz_localize(None)
        days = days[~pd.DatetimeIndex(days).normalize().isin(ev.normalize())]
    return int(len(days))


def evaluate(cands: list[Candidate], trial_oos_sharpes: list[float], family_returns: dict[str, pd.DataFrame],
             all_trial_returns: pd.DataFrame, n_trials: int, cfg: dict, windows: list[Window],
             live_returns: dict[str, pd.Series] | None = None) -> list[Candidate]:
    v, pr = cfg["validation"], cfg["validation"]["promotion"]
    var_sr = float(np.nanvar([s for s in trial_oos_sharpes if np.isfinite(s)])) if trial_oos_sharpes else 0.0
    pbo_cache: dict[str, dict] = {}

    def family_pbo(key: str) -> dict:
        if key not in pbo_cache:
            M = family_returns.get(key)
            if M is None or M.shape[1] < 5:
                M, scope = all_trial_returns, "all trials"
            else:
                scope = f"family {key} ({M.shape[1]} trials)"
            M = M.loc[pd.Timestamp(v["oos_start"]):]
            res = pbo_cscv(M.fillna(0.0), n_blocks=v["pbo_blocks"]) if M.shape[1] >= 2 else {"pbo": float("nan"), "n_splits": 0}
            pbo_cache[key] = {"pbo": res["pbo"], "pbo_splits": res["n_splits"], "pbo_scope": scope}
        return pbo_cache[key]

    live_returns = live_returns or {}
    for c in cands:
        start = c.oos_start or v["oos_start"]
        r = oos(c.returns, start)
        rs = oos(c.stressed, start)
        tr = c.trades
        n_rt = int((pd.to_datetime(tr["entry"]).dt.tz_localize(None) >= pd.Timestamp(start)).sum()) \
            if tr is not None and len(tr) else 0
        n_rb = count_rebalances(c.turnover, tr, start, v.get("rebalance_min_turnover", 0.02))
        n_tr = n_rt + n_rb
        m = summary(r, None, oos(c.turnover, start) if c.turnover is not None else None)
        sk, ku = skew_kurt(r)
        dsr = deflated_sharpe(m["sharpe"], len(r), max(n_trials, 1), var_sr, sk, ku)
        pb = family_pbo(c.family_key or c.strategy.family)
        stress_total = float((1 + rs).prod() - 1) if len(rs) else float("nan")
        fragile = not (stress_total > 0)
        corr_live = {}
        for lid, lr in live_returns.items():
            if lid == c.id:
                continue
            j = pd.concat([r, lr], axis=1, join="inner").dropna()
            if len(j) > 60:
                corr_live[lid] = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
        max_corr = max((abs(x) for x in corr_live.values()), default=0.0)
        years = {str(y): float((1 + g).prod() - 1) for y, g in r.groupby(r.index.year)}
        ci = stationary_bootstrap_ci(r, "mean", n_samples=500, mean_block=v["bootstrap_block"]) if len(r) > 20 else {}

        reasons = []
        if not m["sharpe"] > pr["min_oos_sharpe"]:
            reasons.append(f"OOS Sharpe {m['sharpe']:.2f} ≤ {pr['min_oos_sharpe']}")
        if not dsr["dsr"] > pr["min_dsr"]:
            reasons.append(f"DSR {dsr['dsr']:.2f} ≤ {pr['min_dsr']} after {n_trials} trials")
        if not (np.isfinite(pb["pbo"]) and pb["pbo"] < pr["max_pbo"]):
            reasons.append(f"PBO {pb['pbo']:.2f} ≥ {pr['max_pbo']}" if np.isfinite(pb["pbo"]) else "PBO not computable")
        if not max_drawdown(r) < pr["max_drawdown"]:
            reasons.append(f"max drawdown {max_drawdown(r):.1%} ≥ {pr['max_drawdown']:.0%}")
        if n_tr < pr["min_oos_trades"]:
            reasons.append(f"only {n_tr} OOS trades (< {pr['min_oos_trades']})")
        if pr["must_profit_at_stress_costs"] and fragile:
            reasons.append(f"FRAGILE: loses money at {cfg['costs']['stress_multiplier']}× costs ({stress_total:.1%})")
        if max_corr >= pr["max_corr_with_live"]:
            reasons.append(f"correlation {max_corr:.2f} with a live strategy ≥ {pr['max_corr_with_live']}")
        if getattr(c.strategy, "shadow_only", False):
            reasons.append("shadow-only design (long/short): never traded with capital")

        segs = oos_segments(r, windows)
        c.result = {
            **{f"oos_{k}": val for k, val in m.items()},
            "oos_trades": n_tr, "oos_round_trips": n_rt, "oos_rebalances": n_rb, "dsr": dsr["dsr"], "sr0_annual": dsr["sr0_annual"], "n_trials": n_trials,
            **pb, "stress_total_return": stress_total, "stress_sharpe": sharpe(rs), "fragile": fragile,
            "max_corr_live": max_corr, "corr_live": corr_live, "years": years,
            "covers_2020": "2020" in years, "covers_2022": "2022" in years,
            "mean_ci_lo": ci.get("lo"), "mean_ci_hi": ci.get("hi"),
            "segments": segs.to_dict("records") if len(segs) else [],
            "oos_start": start, "passed": not reasons, "reasons": reasons, **_record_info(c, start),
        }
    return cands


def _record_info(c: Candidate, start: str) -> dict:
    """What kind of record the numbers describe (D-062). A walk-forward record is stitched from the parameters chosen
    each 6 months, but the book trades only the current ones, so their own record goes beside it. For display only: no
    test reads it, because those parameters were chosen with hindsight over most of that history."""
    if c.wf_choices is None:
        return {"record": "fixed"}
    ch = c.wf_choices[c.wf_choices["test_start"] >= pd.Timestamp(start)]
    out = {"record": "stitched", "wf_windows": len(ch), "wf_tied": int((ch["n_tied"] > 1).sum()),
           "wf_tied_differ": int(ch["ties_differ"].sum())}
    f = oos(c.fixed_returns, start)
    if len(f):
        m = summary(f)
        out |= {"fixed_sharpe": m["sharpe"], "fixed_max_dd": m["max_dd"], "fixed_cagr": m["cagr"]}
    return out


def select_live(cands: list[Candidate], cfg: dict, baseline: Candidate | None = None) -> tuple[list[Candidate], list[str]]:
    """Greedy pick of up to ``allocator.max_live`` passing candidates by DSR, then OOS Sharpe, skipping
    any too correlated (OOS) with one already picked. Falls back to the inverse-vol baseline if none
    pass and ``baseline_if_none_pass`` is on. Returns (picked, log lines)."""
    a = cfg["allocator"]
    lim = cfg["validation"]["promotion"]["max_corr_with_live"]
    start = pd.Timestamp(cfg["validation"]["oos_start"])
    passing = sorted([c for c in cands if c.result.get("passed")],
                     key=lambda c: (c.result["dsr"], c.result["oos_sharpe"]), reverse=True)
    picked: list[Candidate] = []
    notes: list[str] = []
    for c in passing:
        if len(picked) >= a["max_live"]:
            notes.append(f"{c.id}: passed but the live slots (K={a['max_live']}) are full")
            continue
        rc = c.returns.loc[start:]
        too_close = [p for p in picked if abs(rc.corr(p.returns.loc[start:])) >= lim]
        if too_close:
            notes.append(f"{c.id}: passed but correlated ≥ {lim} with {too_close[0].id}")
            continue
        picked.append(c)
        notes.append(f"{c.id}: PROMOTED (OOS Sharpe {c.result['oos_sharpe']:.2f}, DSR {c.result['dsr']:.2f}, "
                     f"PBO {c.result['pbo']:.2f}, max DD {c.result['oos_max_dd']:.1%})")
    if not picked and baseline is not None and a.get("baseline_if_none_pass"):
        picked.append(baseline)
        notes.append(f"No candidate passed every test. Running the inverse-vol baseline {baseline.id} so capital is not "
                     "idle (allocator.baseline_if_none_pass = true).")
    return picked, notes
