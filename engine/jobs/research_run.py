"""Research run (SPEC §9.5, D-033): the nightly run (22:13 UTC Mon–Fri, deep run Saturday 15:13 UTC,
Day 0) and the strategy lab's runs in between (``--lab``).

Nightly:
1. Refresh daily data (+ 15-minute SIP bars) and spread estimates.
2. Run the research pipeline (base families, Optuna with trials split by the feedback scoreboard,
   walk-forward, genetic search steered by the scoreboard), with the running trial count carried over.
3. Re-test every strategy holding a seat (shadow, probation, live) on the fresh data.
4. Store strategies, backtests and every trial (rejected ones too).
5. Lifecycle review (quant/allocator/lifecycle.py): risk cuts, promotions, retirements, admissions.
6. Feed every outcome back into the scoreboard; daily report; checkpoint verdict when one is due.

Lab (``--lab``): genetic search only, skipping genomes already tested, then admissions to free
shadow seats and the scoreboard update. Promotions and cuts stay with the nightly run and the trade run.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

from jobs.common import (
    Ctx,
    capital_returns,
    finish,
    forward_returns,
    make_ctx,
    repo_is_public,
    research_depth,
    settings,
)
from quant.allocator import lifecycle
from quant.backtest.costs import build_cost_model
from quant.data.panel import build_daily_panel, estimate_spreads_bps
from quant.generator import scoreboard
from quant.generator.evaluate import Candidate, evaluate
from quant.generator.generator import GEN_GROUPS, RejectedGenome, Trial, genome_hash, strategy_group
from quant.generator.pipeline import ResearchResult, run_research, run_strategy
from quant.strategies.library import FAMILIES
from quant.strategies.registry import from_spec, to_spec
from quant.validation.metrics import sharpe
from quant.validation.walkforward import make_windows


def load_bars15(ctx: Ctx, refresh: bool = True) -> pd.DataFrame | None:
    from quant.data.alpaca_data import AlpacaData
    from quant.strategies.intraday import INTRADAY_SYMBOLS, load_15m

    if not ctx.secrets.has_alpaca:
        return None
    try:
        a = AlpacaData(ctx.secrets.alpaca_key, ctx.secrets.alpaca_secret)
        return load_15m(a, INTRADAY_SYMBOLS, "2018-01-01", feed=ctx.cfg["alpaca"]["history_feed"], refresh=refresh)
    except Exception as exc:
        ctx.log.warn("data", "15-minute bars unavailable; intraday families skipped tonight", error=str(exc))
        return None


def store_results(ctx: Ctx, res: ResearchResult, extra: list[Candidate], detail_ids: set[str] | None = None) -> dict[str, dict]:
    """Store every candidate's strategy row and backtest summary. OOS equity and trades are stored only for
    ``detail_ids`` (candidates that cleared the screen or hold a seat) so the free database doesn't fill up
    with curves nobody will look at; the summary row keeps every number and the rejection reason."""
    db, now = ctx.db, ctx.now
    date = now.tz_convert("America/Toronto").strftime("%Y-%m-%d")
    out = {}
    v = ctx.cfg["validation"]
    for c in res.candidates + extra:
        s = c.strategy
        sid = s.id
        r_oos = c.returns.loc[pd.Timestamp(c.oos_start or v["oos_start"]):].dropna()
        metrics = {**{k: val for k, val in c.result.items() if k not in ("segments", "years", "corr_live")},
                   "oos_vol_daily": float(r_oos.std()) if len(r_oos) > 1 else None,
                   "oos_mean_daily": float(r_oos.mean()) if len(r_oos) else None}
        db.upsert("strategies", {"strategy_id": sid, "family": s.family, "name": s.name, "params": s.params,
                                 "hypothesis": s.hypothesis, "origin": c.origin, "parent_id": s.parent_id,
                                 "spec": to_spec(s), "universe": s.universe, "timeframe": s.timeframe,
                                 "execution": s.execution, "rules": getattr(s, "rules_text", ""),
                                 "shadow_only": bool(getattr(s, "shadow_only", False)), "metrics": metrics,
                                 "updated_at": now}, "strategy_id")
        bid = f"{sid}-{date}"
        reasons = c.result.get("reasons", [])
        db.upsert("backtests", {"backtest_id": bid, "strategy_id": sid, "run_id": ctx.run_id, "trial_no": c.trial_no,
                                "period": f"{c.oos_start or v['oos_start']}..{str(c.returns.index.max().date()) if len(c.returns) else ''}",
                                "metrics": {**metrics, "segments": c.result.get("segments"), "years": c.result.get("years"),
                                            "corr_live": c.result.get("corr_live")},
                                "oos_sharpe": c.result.get("oos_sharpe"), "dsr": c.result.get("dsr"),
                                "pbo": c.result.get("pbo"), "max_dd": c.result.get("oos_max_dd"),
                                "trades": c.result.get("oos_trades"), "fragile": c.result.get("fragile"),
                                "passed": c.result.get("passed"), "rejection_reason": "; ".join(reasons) or None,
                                "origin": c.origin, "created_at": now}, "backtest_id")
        out[sid] = c.result
        if detail_ids is not None and sid not in detail_ids:
            continue
        # equity: daily for anything that passed, weekly samples otherwise (keeps the free DB small)
        eq = (1 + r_oos).cumprod()
        st_eq = (1 + c.stressed.loc[r_oos.index.min():].dropna()).cumprod() if len(r_oos) else pd.Series(dtype=float)
        if not c.result.get("passed"):
            eq = eq.resample("W-FRI").last().dropna()
        db.delete("backtest_equity", {"strategy_id": sid})
        if len(eq):
            st_s = st_eq.reindex(eq.index, method="ffill") if len(st_eq) else pd.Series(np.nan, index=eq.index)
            db.insert("backtest_equity", [{"backtest_id": bid, "strategy_id": sid, "ts": d, "equity": float(x),
                                           "equity_stress": float(st_s.get(d)) if pd.notna(st_s.get(d)) else None}
                                          for d, x in eq.items()])
        db.delete("backtest_trades", {"strategy_id": sid})
        tr = c.trades
        if tr is not None and len(tr):
            t = tr.copy()
            t["entry"] = pd.to_datetime(t["entry"]).dt.tz_localize(None) if getattr(pd.to_datetime(t["entry"]).dt, "tz", None) \
                else pd.to_datetime(t["entry"])
            t = t[t["entry"] >= pd.Timestamp(c.oos_start or v["oos_start"])].tail(200)
            db.insert("backtest_trades", [{"backtest_id": bid, "strategy_id": sid, "symbol": r["symbol"], "entry": r["entry"],
                                           "exit": r["exit"] if pd.notna(r["exit"]) else None, "entry_px": r["entry_px"],
                                           "exit_px": r["exit_px"], "ret": r["ret"], "bars": int(r["bars"])}
                                          for _, r in t.iterrows()])
    return out


def store_trials(ctx: Ctx, res: ResearchResult) -> None:
    """Every trial of this run, rejected ones included: the multiple-testing audit trail, and the genome
    hashes the lab uses to avoid testing the same variant twice."""
    rows = []
    for t in res.trials:
        s = t.strategy
        g = (s.params or {}).get("genome") if s.family == "generated" else None
        rows.append({"trial_no": t.trial_no, "run_id": ctx.run_id, "created_at": ctx.now, "origin": t.origin,
                     "family": s.family, "grp": strategy_group(s.family, s.params), "genome_hash": genome_hash(g) if g else None,
                     "is_sharpe": float(t.is_sharpe) if np.isfinite(t.is_sharpe) else None,
                     "accepted": bool(t.accepted), "reject_reason": (t.reject_reason or None)})
    if rows:
        ctx.db.upsert("trials", rows, "trial_no")


def seen_genomes(ctx: Ctx) -> set[str]:
    n = int(ctx.cfg["lab"]["seen_lookback"])
    rows = ctx.db.select("trials", eq={"origin": "genetic"}, order="trial_no.desc", limit=n, columns="genome_hash")
    return {r["genome_hash"] for r in rows if r.get("genome_hash")}


def existing_candidates(ctx: Ctx, md, cm, bars15, have: set[str], res: ResearchResult) -> list[Candidate]:
    """Re-test every strategy holding a seat (shadow, probation, live) that tonight's search didn't regenerate.

    A generated shadow whose rules changed in code since it was stored (its rebuilt id differs, D-060, D-064) loses the
    seat it earned under the old rules. The new rules are tested as a new, counted trial and need their own seat."""
    out = []
    status = {r["strategy_id"]: r["status"] for r in ctx.db.select("strategy_status")}
    need = [k for k, v in status.items() if v in lifecycle.SEATED and k not in have]
    specs = {r["strategy_id"]: r for r in ctx.db.select("strategies", eq={"strategy_id": need})} if need else {}
    cap = ctx.cfg["capital"]["starting_usd"]
    for sid in need:
        if sid not in specs:
            continue
        try:
            shadow_gen = status[sid] == "shadow" and specs[sid]["family"] == "generated"
            try:
                s = from_spec(specs[sid]["spec"], ctx.cfg)
            except RejectedGenome as exc:
                if shadow_gen:
                    retire_changed(ctx, sid, str(exc))
                    continue
                raise
            changed = shadow_gen and s.id != sid
            if changed and s.id in have:  # tonight's search tested the new rules already
                retire_changed(ctx, sid, f"tested again as {s.id}")
                continue
            net, stressed, trades, turn, gross = run_strategy(s, md, cm, cap, bars15)
            trial_no = None
            if changed:
                end = ctx.cfg["validation"]["search_end"]
                trial_no = res.n_trials = res.n_trials + 1
                res.trials.append(Trial(trial_no, s, "genetic", sharpe(net.loc[:end]),
                                        int((trades["entry"] <= pd.Timestamp(end)).sum()) if len(trades) else 0,
                                        sharpe(net.loc[:end]), net, accepted=True))
                retire_changed(ctx, sid, f"tested again as {s.id}")
            oos = ctx.cfg["validation"]["intraday_oos_start"] if getattr(s, "timeframe", "1d") == "15m" else None
            out.append(Candidate(s, specs[sid].get("origin") or "existing", net, stressed, trades, turn, gross, trial_no,
                                 s.family, oos_start=oos))
        except Exception as exc:
            ctx.log.warn("research", f"Could not re-test {sid}", error=str(exc))
    return out


def retest_families(res: ResearchResult, extra: list[Candidate]) -> dict[str, pd.DataFrame]:
    """The PBO pools for re-tested seats: tonight's trials of each one's own family, as for any other candidate
    (D-011, D-068). A changed strategy that was counted as a new trial joins its family's pool."""
    out = dict(res.family_returns)
    for c in extra:
        if c.trial_no is not None and len(c.returns):
            pool = out.get(c.family_key, pd.DataFrame())
            out[c.family_key] = pd.concat([pool, c.returns.rename(f"t{c.trial_no}")], axis=1)
    return out


def retire_changed(ctx: Ctx, sid: str, why: str) -> None:
    reason = f"its rules changed in code (D-060, D-064), so its results no longer describe it; {why}"
    ctx.db.upsert("strategy_status", {"strategy_id": sid, "status": "retired", "since": ctx.now, "reason": reason,
                                      "previous": "shadow"}, "strategy_id")
    ctx.log.info("allocator", f"{sid}: shadow → retired. {reason}", strategy_id=sid)


def build_states(ctx: Ctx, evals: dict[str, dict], cands: dict[str, Candidate]) -> dict[str, lifecycle.StrategyState]:
    """Everything the lifecycle review needs, per strategy: tonight's evaluations plus every strategy with
    a status row (seated, cut, retired)."""
    db, cfg = ctx.db, ctx.cfg
    rows = {r["strategy_id"]: r for r in db.select("strategy_status")}
    ids = sorted(set(rows) | set(evals))
    stored = [k for k in ids if k not in cands]
    specs = {r["strategy_id"]: r for r in db.select("strategies", eq={"strategy_id": stored},
                                                    columns="strategy_id,family,params,metrics")} if stored else {}
    out = {}
    for sid in ids:
        row = rows.get(sid, {})
        status = row.get("status") or "candidate"
        status = "cut" if status == "demoted" else status  # pre-D-033 name
        c = cands.get(sid)
        if c is not None:
            oos = c.returns.loc[pd.Timestamp(c.oos_start or cfg["validation"]["oos_start"]):].dropna()
            exp = (float(oos.mean()), float(oos.std())) if len(oos) > 1 else (0.0, 0.0)
            bt_dd = c.result.get("oos_max_dd")
            fam, params = c.strategy.family, c.strategy.params
        else:
            m = (specs.get(sid) or {}).get("metrics") or {}
            oos, exp, bt_dd = None, (float(m.get("oos_mean_daily") or 0.0), float(m.get("oos_vol_daily") or 0.0)), m.get("oos_max_dd")
            fam, params = (specs.get(sid) or {}).get("family", ""), (specs.get(sid) or {}).get("params")
        fwd = forward_returns(db, cfg, sid) if status in (*lifecycle.SEATED, "cut") else pd.Series(dtype=float)
        since = pd.Timestamp(row["since"]) if row.get("since") else None
        out[sid] = lifecycle.StrategyState(status, since, fwd, exp, float(bt_dd) if bt_dd is not None else float("nan"),
                                           strategy_group(fam, params), evals.get(sid), oos, capital_returns(db, cfg, sid, row))
    return out


def review(ctx: Ctx, evals: dict[str, dict], cands: dict[str, Candidate], baseline_id: str | None,
           admit_only: bool = False) -> tuple[list, dict[str, lifecycle.StrategyState]]:
    db, cfg, now = ctx.db, ctx.cfg, ctx.now
    st = settings(ctx)
    states = build_states(ctx, evals, cands)
    start = pd.Timestamp(st.get("test_start_date") or cfg["test_window"]["start_date"])
    day0 = now.tz_convert("America/Toronto").tz_localize(None).normalize() < start \
        or not any(s.status in lifecycle.CAPITAL for s in states.values())
    changes = lifecycle.review(states, cfg, now, day0, baseline_id, admit_only)
    for ch in changes:
        db.upsert("strategy_status", {"strategy_id": ch.strategy_id, "status": ch.new, "since": now, "reason": ch.reason,
                                      "previous": ch.old}, "strategy_id")
        if ch.new in ("live", "probation", "cut") or ch.old in ("live", "probation"):
            ctx.log.info("allocator", f"{ch.strategy_id}: {ch.old} → {ch.new}. {ch.reason}", strategy_id=ch.strategy_id)
    return changes, states


def feedback(ctx: Ctx, evals: dict[str, dict], changes: list, states: dict[str, lifecycle.StrategyState],
             fresh: set[str] | None = None) -> dict:
    """Decay the scoreboard, then add tonight's evidence: screen results of strategies tested for the first
    time (``fresh``; None = all) and lifecycle transitions."""
    cfg = ctx.cfg
    groups = {k: s.group for k, s in states.items()}
    scores = scoreboard.update(scoreboard.decay(scoreboard.load(ctx.db), cfg),
                               lifecycle.scoreboard_events(changes, evals, groups, cfg, fresh), cfg)
    scoreboard.save(ctx.db, scores)
    return scores


def sync_reference_data(ctx: Ctx, md) -> None:
    """Keep ``instruments`` in step with universe.yaml and store the last year of macro series."""
    db, now = ctx.db, ctx.now
    db.upsert("instruments", [{"symbol": u["symbol"], "yahoo": u.get("yahoo"), "name": u.get("name"),
                               "exchange": u.get("exchange"), "currency": u.get("currency"), "sector": u.get("sector"),
                               "asset_type": u.get("asset_type"), "market": u.get("market"), "grp": u.get("group"),
                               "interlisted_pair": u.get("interlisted_pair"), "active": True, "updated_at": now}
                              for u in ctx.universe], "symbol")
    keep = {u["symbol"] for u in ctx.universe}
    for r in db.select("instruments"):  # dropped from universe.yaml (e.g. the TSX lines, D-045): inactive
        if r["symbol"] not in keep and r.get("active"):
            db.update("instruments", {"active": False, "updated_at": now}, {"symbol": r["symbol"]})
    from quant.config import load_events

    db.set_setting("config_snapshot", {"config": ctx.cfg, "universe": ctx.universe, "events": load_events(),
                                       "as_of": str(now)})  # read-only CFG panel
    mac = getattr(md, "macro", None)
    if mac is None or mac.empty:
        return
    recent = mac.loc[mac.index >= mac.index.max() - pd.Timedelta(days=365)]
    rows = [{"series_id": c, "date": d.date(), "value": float(v), "source": "boc" if c.startswith("BOC_") else "fred"}
            for c in recent.columns for d, v in recent[c].dropna().items()]
    db.upsert("macro_series", rows, "series_id,date")


def run(ctx: Ctx, deep: bool = False, budget: int | None = None, optuna_trials: int | None = None,
        md=None, bars15=None, lab: bool = False) -> dict:
    cfg, db, log = ctx.cfg, ctx.db, ctx.log
    md = md if md is not None else build_daily_panel(ctx.universe, cfg, fred_key=ctx.secrets.fred_api_key or None, log=log)
    if not lab:
        sync_reference_data(ctx, md)
    spreads = estimate_spreads_bps(md)
    cm = build_cost_model(cfg, md.meta, spreads)
    if not lab:
        db.set_setting("spread_estimates_bps", {k: round(float(v), 2) for k, v in spreads.dropna().items()})
    if bars15 is None and not lab:
        bars15 = load_bars15(ctx)
    depth = research_depth(ctx)
    g = cfg["generator"]
    mult = g["deep_run_multiplier"] if deep else 1.0
    if lab:
        budget = budget or max(10, int(cfg["lab"]["budget_per_run"] * depth))
    else:
        budget = budget or max(10, int(g["max_variants_per_night"] * depth * mult))
    budget = min(budget, g["max_variants_per_night"])
    optuna_trials = optuna_trials or max(4, int(g["optuna_trials_per_family"] * depth))
    st = settings(ctx)
    prior = int(st.get("n_trials_total") or 0)

    # feedback scoreboard → where to search (Thompson sampling); a fresh seed per run explores new genomes
    scores = scoreboard.load(db)
    digits = "".join(ch for ch in ctx.run_id.split("-")[0] if ch.isdigit())
    seed = (int(g["seed"]) + int(digits or 0)) % 2**32
    rng = np.random.default_rng(seed)
    group_w = {k: v / 1000 for k, v in scoreboard.allocate(GEN_GROUPS, scores, 1000, cfg, rng).items()}
    fams = [k for k, f in FAMILIES.items() if f.space and not f.shadow_only]
    optuna_alloc = None if lab else {k: max(4, v) for k, v in
                                     scoreboard.allocate(fams, scores, optuna_trials * len(fams), cfg, rng).items()}
    seen = seen_genomes(ctx)
    log.info("research", f"{'Lab' if lab else 'Research'} run: budget {budget} variants, "
                         f"{'' if lab else f'{optuna_trials} Optuna trials/family (scoreboard-weighted), '}"
                         f"depth {depth:.2f}, {prior} prior trials, {len(seen)} genomes already tested")
    res = run_research(md, cfg, cm, bars15, budget=budget, prior_trials=prior, optuna_trials=optuna_trials,
                       progress=lambda m: log.info("research", m), mode="lab" if lab else "full", seed=seed,
                       seen_keys=seen, group_weights=group_w, optuna_alloc=optuna_alloc)
    status = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    have = {c.id for c in res.candidates}
    extra = [] if lab else existing_candidates(ctx, md, cm, bars15, have, res)
    if extra:
        windows = make_windows(md.dates, cfg["validation"]["train_years"], cfg["validation"]["test_months"],
                               cfg["validation"]["oos_start"])
        all_ret = pd.DataFrame({f"t{t.trial_no}": t.returns for t in res.trials if len(t.returns)})
        trial_sr = [sharpe(t.returns.loc[cfg["validation"]["oos_start"]:]) for t in res.trials if len(t.returns)]
        evaluate(extra, trial_sr, retest_families(res, extra), all_ret, res.n_trials, cfg, windows)
    cands = {c.id: c for c in res.candidates + extra}
    # correlation with strategies holding capital is part of strict promotion; re-score with their OOS returns
    capital_ids = [k for k, v in status.items() if v in lifecycle.CAPITAL]
    live_oos = {k: cands[k].returns.loc[cfg["validation"]["oos_start"]:] for k in capital_ids if k in cands}
    if live_oos:
        for c in cands.values():
            corr = [abs(c.returns.loc[cfg["validation"]["oos_start"]:].corr(r)) for k, r in live_oos.items() if k != c.id]
            mx = max([x for x in corr if np.isfinite(x)] or [0.0])
            c.result["max_corr_live"] = mx
            lim = cfg["validation"]["promotion"]["max_corr_with_live"]
            if mx >= lim and c.result.get("passed"):
                c.result["passed"] = False
                c.result["reasons"] = c.result.get("reasons", []) + [f"correlation {mx:.2f} with a live strategy ≥ {lim}"]
    baseline = next((c.id for c in res.candidates if c.strategy.family == "inverse_vol" and c.origin == "base"), None)
    if baseline is None:  # lab runs don't rebuild the base strategies
        baseline = (db.get_setting("baseline") or {}).get("id")
    else:
        db.set_setting("baseline", {"id": baseline})
    # detail (equity, trades) for anything that can hold a seat after tonight's review: screen passes,
    # strategies already seated, and the baseline (it holds capital whenever nothing else does)
    detail = {k for k, c in cands.items()
              if lifecycle.screen_pass(c.result, cfg)[0] or status.get(k) in lifecycle.SEATED or k == baseline}
    # a strategy's screen result is evidence once: re-tests of known strategies (base set, seated) don't recount it
    ids = sorted(cands)
    known = {r["strategy_id"] for i in range(0, len(ids), 100)
             for r in db.select("strategies", eq={"strategy_id": ids[i:i + 100]}, columns="strategy_id")}
    evals = store_results(ctx, res, extra, detail)
    store_trials(ctx, res)
    db.set_setting("n_trials_total", res.n_trials)
    changes, states = review(ctx, evals, cands, baseline, admit_only=lab and cfg["lab"]["admit_to_shadow"])
    scores = feedback(ctx, evals, changes, states, fresh=set(cands) - known)
    if not lab:
        try:
            from quant.reports.daily import write_daily_report

            write_daily_report(ctx, res, changes)
        except Exception as exc:
            log.warn("report", "Daily report failed", error=str(exc))
        try:
            from quant.reports.verdict import maybe_write_verdict

            maybe_write_verdict(ctx, md)
        except Exception as exc:
            log.warn("report", "Verdict check failed", error=str(exc))
        try:  # picture + walkthrough of any new strategy, for tonight's email (D-054)
            from quant.reports.cards import make_cards

            make_cards(ctx, md, cands, bars15)
        except Exception as exc:
            log.warn("report", "Strategy cards failed", error=str(exc))
    top = scoreboard.table(scores)[:3]
    return {"mode": "lab" if lab else "research", "candidates": len(cands),
            "passed": sum(1 for e in evals.values() if e.get("passed")),
            "screened": sum(1 for e in evals.values() if lifecycle.screen_pass(e, cfg)[0]),
            "n_trials_total": res.n_trials, "changes": len(changes), "timings": res.timings,
            "live": [c.strategy_id for c in changes if c.new == "live"],
            "top_groups": [f"{r['group']} {r['score']:.2f}" for r in top]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep", action="store_true", help="Saturday deep run")
    ap.add_argument("--lab", action="store_true", help="strategy lab run: genetic search + shadow admissions only")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--budget", type=int)
    ap.add_argument("--optuna-trials", type=int)
    a = ap.parse_args(argv)
    from quant.config import Secrets

    if not a.dry and not Secrets.from_env().has_db:
        print("Research run needs SUPABASE_URL/SUPABASE_SERVICE_KEY (GitHub secrets); use --dry to run without them.")
        return 1
    ctx = make_ctx("lab" if a.lab else "research", "L" if a.lab else "R", dry=a.dry)
    if a.lab and not repo_is_public() and research_depth(ctx) < 1.0:
        # On a private repo the free minutes are finite: the nightly research run keeps priority.
        why = "Actions minutes on pace to exceed the monthly target; lab run skipped (private repo)"
        ctx.log.info("research", why)
        finish(ctx, "ok", summary={"mode": "lab", "skipped": why})
        return 0
    try:
        summary = run(ctx, deep=a.deep, budget=a.budget, optuna_trials=a.optuna_trials, lab=a.lab)
        finish(ctx, "ok", summary=summary)
        ctx.log.info("run", f"{'Lab' if a.lab else 'Research'} run finished",
                     **{k: v for k, v in summary.items() if k != "timings"})
        return 0
    except Exception as exc:
        ctx.log.error("run", f"{'Lab' if a.lab else 'Research'} run failed: {exc}")
        finish(ctx, "error", error=str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
