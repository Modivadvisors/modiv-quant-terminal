"""Research run (SPEC §9.5): nightly 22:13 UTC Mon–Fri, deep run Saturday 15:13 UTC, and Day 0.

1. Refresh daily data (+ 15-minute SIP bars) and spread estimates.
2. Run the research pipeline (base families, Optuna, walk-forward, genetic search), sized by the
   Actions-minutes budget, with the running trial count carried over from earlier nights.
3. Re-test every currently live/shadow strategy on the fresh data, too.
4. Store strategies, backtests (metrics, OOS equity, trades) and the trial count.
5. Nightly review: promote/demote with reasons; everything else runs in shadow.
6. Daily report (and the verdict after the last test day).
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

from jobs.common import Ctx, finish, make_ctx, research_depth, settings
from quant.allocator.allocator import nightly_review
from quant.backtest.costs import build_cost_model
from quant.data.panel import build_daily_panel, estimate_spreads_bps
from quant.generator.evaluate import Candidate, evaluate
from quant.generator.pipeline import ResearchResult, run_research, run_strategy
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


def store_results(ctx: Ctx, res: ResearchResult, extra: list[Candidate]) -> dict[str, dict]:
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
        out[sid] = c.result
    return out


def existing_candidates(ctx: Ctx, md, cm, bars15, have: set[str]) -> list[Candidate]:
    """Re-test live/shadow strategies from earlier nights that tonight's search didn't regenerate."""
    out = []
    status = {r["strategy_id"]: r["status"] for r in ctx.db.select("strategy_status")}
    specs = {r["strategy_id"]: r for r in ctx.db.select("strategies")}
    cap = ctx.cfg["capital"]["starting_usd"]
    for sid, stt in status.items():
        if stt not in ("live", "shadow") or sid in have or sid not in specs:
            continue
        try:
            s = from_spec(specs[sid]["spec"], ctx.cfg)
            net, stressed, trades, turn, gross = run_strategy(s, md, cm, cap, bars15)
            oos = ctx.cfg["validation"]["intraday_oos_start"] if getattr(s, "timeframe", "1d") == "15m" else None
            out.append(Candidate(s, specs[sid].get("origin") or "existing", net, stressed, trades, turn, gross, None,
                                 s.family, oos_start=oos))
        except Exception as exc:
            ctx.log.warn("research", f"Could not re-test {sid}", error=str(exc))
    return out


def review(ctx: Ctx, evals: dict[str, dict], cands: dict[str, Candidate], baseline_id: str | None) -> list:
    db, cfg, now = ctx.db, ctx.cfg, ctx.now
    status = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    st = settings(ctx)
    start = pd.Timestamp(st.get("test_start_date") or cfg["test_window"]["start_date"])
    day0 = now.tz_convert("America/Toronto").tz_localize(None).normalize() < start or not any(v == "live" for v in status.values())

    def curve(scope: str) -> pd.Series:
        rows = db.select("equity_curve", eq={"scope": scope}, order="ts.asc")
        if not rows:
            return pd.Series(dtype=float)
        df = pd.DataFrame(rows)
        df["d"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York").dt.date
        daily = df.groupby("d").last()
        base = daily.get("alloc_usd", pd.Series(dtype=float)).replace(0, np.nan)
        if base.isna().all():
            base = pd.Series(ctx.cfg["capital"]["starting_usd"] * cfg["allocator"]["max_weight_per_strategy"], index=daily.index)
        return (daily["equity_usd"].diff() / base.shift(1).fillna(base)).dropna()

    live_r = {k: curve(f"strategy:{k}") for k, v in status.items() if v == "live"}
    shadow_r = {k: curve(f"strategy:{k}") for k, v in status.items() if v == "shadow"}
    exp = {}
    oos = {}
    for sid, c in cands.items():
        r = c.returns.loc[pd.Timestamp(c.oos_start or cfg["validation"]["oos_start"]):].dropna()
        exp[sid] = (float(r.mean()), float(r.std())) if len(r) > 1 else (0.0, 0.0)
        oos[sid] = r
    changes = nightly_review(status, live_r, exp, evals, shadow_r, cfg, day0, oos, baseline_id)
    for ch in changes:
        db.upsert("strategy_status", {"strategy_id": ch.strategy_id, "status": ch.new, "since": now, "reason": ch.reason,
                                      "previous": ch.old}, "strategy_id")
        if ch.new in ("live", "demoted") or ch.old == "live":
            ctx.log.info("allocator", f"{ch.strategy_id}: {ch.old} → {ch.new}. {ch.reason}", strategy_id=ch.strategy_id)
    return changes


def sync_reference_data(ctx: Ctx, md) -> None:
    """Keep ``instruments`` in step with universe.yaml and store the last year of macro series."""
    db, now = ctx.db, ctx.now
    db.upsert("instruments", [{"symbol": u["symbol"], "yahoo": u.get("yahoo"), "name": u.get("name"),
                               "exchange": u.get("exchange"), "currency": u.get("currency"), "sector": u.get("sector"),
                               "asset_type": u.get("asset_type"), "market": u.get("market"), "grp": u.get("group"),
                               "interlisted_pair": u.get("interlisted_pair"), "active": True, "updated_at": now}
                              for u in ctx.universe], "symbol")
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
        md=None, bars15=None) -> dict:
    cfg, db, log = ctx.cfg, ctx.db, ctx.log
    md = md if md is not None else build_daily_panel(ctx.universe, cfg, fred_key=ctx.secrets.fred_api_key or None, log=log)
    sync_reference_data(ctx, md)
    spreads = estimate_spreads_bps(md)
    cm = build_cost_model(cfg, md.meta, spreads)
    db.set_setting("spread_estimates_bps", {k: round(float(v), 2) for k, v in spreads.dropna().items()})
    if bars15 is None:
        bars15 = load_bars15(ctx)
    depth = research_depth(ctx)
    g = cfg["generator"]
    mult = g["deep_run_multiplier"] if deep else 1.0
    budget = budget or max(10, int(g["max_variants_per_night"] * depth * mult))
    budget = min(budget, g["max_variants_per_night"])
    optuna_trials = optuna_trials or max(4, int(g["optuna_trials_per_family"] * depth))
    st = settings(ctx)
    prior = int(st.get("n_trials_total") or 0)
    status = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    log.info("research", f"Research run: budget {budget} variants, {optuna_trials} Optuna trials/family, depth {depth:.2f}, "
                         f"{prior} prior trials")
    live_ids = [k for k, v in status.items() if v == "live"]
    res = run_research(md, cfg, cm, bars15, budget=budget, prior_trials=prior, optuna_trials=optuna_trials,
                       progress=lambda m: log.info("research", m))
    have = {c.id for c in res.candidates}
    extra = existing_candidates(ctx, md, cm, bars15, have)
    if extra:
        windows = make_windows(md.dates, cfg["validation"]["train_years"], cfg["validation"]["test_months"],
                               cfg["validation"]["oos_start"])
        all_ret = pd.DataFrame({f"t{t.trial_no}": t.returns for t in res.trials if len(t.returns)})
        trial_sr = [sharpe(t.returns.loc[cfg["validation"]["oos_start"]:]) for t in res.trials if len(t.returns)]
        evaluate(extra, trial_sr, {}, all_ret, res.n_trials, cfg, windows)
    cands = {c.id: c for c in res.candidates + extra}
    # correlation with currently-live strategies is part of promotion; re-score with live OOS returns
    live_oos = {k: cands[k].returns.loc[cfg["validation"]["oos_start"]:] for k in live_ids if k in cands}
    if live_oos:
        for c in cands.values():
            corr = [abs(c.returns.loc[cfg["validation"]["oos_start"]:].corr(r)) for k, r in live_oos.items() if k != c.id]
            mx = max([x for x in corr if np.isfinite(x)] or [0.0])
            c.result["max_corr_live"] = mx
            lim = cfg["validation"]["promotion"]["max_corr_with_live"]
            if mx >= lim and c.result.get("passed"):
                c.result["passed"] = False
                c.result["reasons"] = c.result.get("reasons", []) + [f"correlation {mx:.2f} with a live strategy ≥ {lim}"]
    evals = store_results(ctx, res, extra)
    db.set_setting("n_trials_total", res.n_trials)
    baseline = next((c.id for c in res.candidates if c.strategy.family == "inverse_vol" and c.origin == "base"), None)
    changes = review(ctx, evals, cands, baseline)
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
    return {"candidates": len(cands), "passed": sum(1 for e in evals.values() if e.get("passed")),
            "n_trials_total": res.n_trials, "changes": len(changes), "timings": res.timings,
            "live": [c.strategy_id for c in changes if c.new == "live"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep", action="store_true", help="Saturday deep run")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--budget", type=int)
    ap.add_argument("--optuna-trials", type=int)
    a = ap.parse_args(argv)
    from quant.config import Secrets

    if not a.dry and not Secrets.from_env().has_db:
        print("Research run needs SUPABASE_URL/SUPABASE_SERVICE_KEY (GitHub secrets); use --dry to run without them.")
        return 1
    ctx = make_ctx("research", "R", dry=a.dry)
    try:
        summary = run(ctx, deep=a.deep, budget=a.budget, optuna_trials=a.optuna_trials)
        finish(ctx, "ok", summary=summary)
        ctx.log.info("run", "Research run finished", **{k: v for k, v in summary.items() if k != "timings"})
        return 0
    except Exception as exc:
        ctx.log.error("run", f"Research run failed: {exc}")
        finish(ctx, "error", error=str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
