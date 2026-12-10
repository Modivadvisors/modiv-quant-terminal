"""Daily report (RPT panel): a fixed template filled from DB rows and research results. No LLM.

Sections: book (total/US/CA, day and since-start P&L, FX), regime, live strategies and their day,
pipeline stage counts, risk-officer cuts and generator priorities, orders and fills, risk usage,
research summary (trials, candidates, passes), stage changes,
data-quality events, and Actions minutes. Every number comes from a table the dashboard can show.
"""

from __future__ import annotations

import pandas as pd


def _fmt_usd(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"${x:,.2f}"


def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:+.2%}"


def _curve(db, scope: str) -> pd.DataFrame:
    rows = db.select("equity_curve", eq={"scope": scope}, order="ts.asc")
    df = pd.DataFrame(rows)
    if len(df):
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        df["d"] = df["ts"].dt.tz_convert("America/New_York").dt.date
    return df


def build_daily_report(ctx, res=None, changes=None) -> tuple[str, dict]:
    db, cfg = ctx.db, ctx.cfg
    today = ctx.now.tz_convert("America/New_York").date()
    start_cap = cfg["capital"]["starting_usd"]
    lines = [f"# MODIV QUANT TERMINAL: DAILY REPORT {today.isoformat()}", ""]
    m: dict = {"date": today.isoformat()}

    # book
    lines.append("## Book")
    for scope, label in (("total", "Total (USD)"), ("us", "US sleeve"), ("ca", "CA sleeve")):
        df = _curve(db, scope)
        if df.empty:
            lines.append(f"- {label}: no equity recorded yet")
            continue
        last = float(df["equity_usd"].iloc[-1])
        prev = df[df["d"] < today]
        prev_eq = float(prev["equity_usd"].iloc[-1]) if len(prev) else float(df["equity_usd"].iloc[0])
        first = float(df["equity_usd"].iloc[0]) if scope != "total" else start_cap
        day = last / prev_eq - 1 if prev_eq else None
        since = last / first - 1 if first else None
        m[f"{scope}_equity"], m[f"{scope}_day"], m[f"{scope}_since_start"] = last, day, since
        lines.append(f"- {label}: {_fmt_usd(last)} | today {_pct(day)} | since start {_pct(since)}")
    tr = db.select("sleeve_transfers", order="ts.asc")
    if tr:
        fx_cost = sum(float(t["fx_cost"]) for t in tr)
        nb = sum(float(t.get("norbert_cost_usd") or 0) for t in tr)
        m["fx_costs_usd"] = fx_cost
        lines.append(f"- FX transfers: {len(tr)}, cost {_fmt_usd(fx_cost)} (Norbert's Gambit would have cost {_fmt_usd(nb)})")
    lines.append("")

    # regime
    reg = db.select("regime", order="ts.desc", limit=1)
    if reg:
        r = reg[0]
        votes = (r.get("components") or {}).get("votes")
        m["regime"] = r["label"]
        lines += ["## Regime", f"- {r['label']} ({votes:.0f} of 6 stress votes)" if votes is not None else f"- {r['label']}", ""]

    # strategies: everything holding capital (live at full weight, probation at a fraction)
    status = db.select("strategy_status")
    holders = [s for s in status if s["status"] in ("live", "probation")]
    strat = {s["strategy_id"]: s for s in db.select("strategies")}
    pcap = cfg.get("pipeline", {}).get("probation_capital", 0.25)
    lines.append(f"## Strategies holding capital ({len(holders)})")
    for s in holders:
        sid = s["strategy_id"]
        info = strat.get(sid, {})
        df = _curve(db, f"strategy:{sid}")
        pnl = float(df["equity_usd"].iloc[-1]) if len(df) else 0.0
        prev = df[df["d"] < today] if len(df) else df
        day = pnl - (float(prev["equity_usd"].iloc[-1]) if len(prev) else 0.0)
        stage = "live" if s["status"] == "live" else f"probation at {pcap:.0%} weight"
        lines.append(f"- **{info.get('name', sid)}** ({sid}, {stage}): P&L {_fmt_usd(pnl)}, today {_fmt_usd(day)}. "
                     f"Since {str(s.get('since', ''))[:10]}: {s.get('reason', '')}")
    if not holders:
        lines.append("- none")
    lines.append("")

    # pipeline: generator → shadow → probation → live, with the risk officer cutting
    counts = {k: sum(1 for s in status if s["status"] == k) for k in ("shadow", "probation", "live", "cut", "retired")}
    m["pipeline"] = counts
    lines += ["## Pipeline",
              f"- Shadow (zero capital) {counts['shadow']} · probation {counts['probation']} · live {counts['live']} "
              f"· cut {counts['cut']} · retired {counts['retired']}"]
    cut_today = [s for s in status if s["status"] == "cut" and str(s.get("since", ""))[:10] == today.isoformat()]
    for s in cut_today:
        lines.append(f"- Risk officer cut {s['strategy_id']}: {s.get('reason', '')}")
    try:
        from quant.generator import scoreboard
        top = scoreboard.table(scoreboard.load(db))[:5]
    except Exception:  # noqa: BLE001  (a missing scoreboard must not break the report)
        top = []
    if top:
        m["scoreboard_top"] = [r["group"] for r in top]
        lines.append("- Generator priorities (feedback score, higher gets more search budget): "
                     + ", ".join(f"{r['group']} {r['score']:.2f}" for r in top))
    lines.append("")

    # orders today
    orders = [o for o in db.select("orders") if str(o.get("submitted_at", ""))[:10] == today.isoformat()]
    fills = [f for f in db.select("fills") if str(f.get("ts", ""))[:10] == today.isoformat()]
    m["orders"], m["fills"] = len(orders), len(fills)
    lines += ["## Trading", f"- Orders today: {len(orders)} ({sum(1 for o in orders if o['broker'] == 'alpaca')} Alpaca, "
              f"{sum(1 for o in orders if o['broker'] == 'tsx_sim')} TSX sim); fills: {len(fills)}"]
    rej = [o for o in orders if o.get("status") == "rejected"]
    if rej:
        lines.append(f"- Rejected: {len(rej)} ({', '.join(o['symbol'] for o in rej[:8])})")
    slips = [float(f["slippage_bps"]) for f in fills if f.get("slippage_bps") is not None]
    if slips:
        lines.append(f"- Average slippage vs decision price: {sum(slips) / len(slips):.1f} bps")
    lines.append("")

    # risk
    rk = db.select("risk_metrics", order="ts.desc", limit=1)
    if rk:
        r = rk[0]
        lu = r.get("limit_utilization") or {}
        lines += ["## Risk", f"- Gross exposure {r.get('gross_exposure', 0):.1%}; VaR95 {_pct(r.get('var_95'))}; "
                  f"max drawdown {_pct(-(r.get('max_dd') or 0))}",
                  f"- Limit use: single name {lu.get('single_name', 0):.0%}, sector {lu.get('sector', 0):.0%}, "
                  f"US gross {lu.get('gross_us', 0):.0%}", ""]

    # research
    if res is not None:
        passed = [c for c in res.candidates if c.result.get("passed")]
        fragile = [c for c in res.candidates if c.result.get("fragile")]
        m.update({"n_trials_total": res.n_trials, "candidates": len(res.candidates), "passed": len(passed)})
        lines += ["## Research", f"- Trials counted to date (for DSR): {res.n_trials}",
                  f"- Candidates evaluated tonight: {len(res.candidates)}; passed every test: {len(passed)}; "
                  f"FRAGILE at 2× costs: {len(fragile)}"]
        best = sorted(res.candidates, key=lambda c: c.result.get("oos_sharpe", -9), reverse=True)[:5]
        for c in best:
            lines.append(f"- {c.strategy.name} ({c.origin}): OOS Sharpe {c.result['oos_sharpe']:.2f}, DSR {c.result['dsr']:.2f}, "
                         f"PBO {c.result['pbo']:.2f}, max DD {c.result['oos_max_dd']:.1%}"
                         + ("" if c.result.get("passed") else f". Not promoted: {c.result['reasons'][0]}"))
        lines.append("")
    if changes:
        lines.append("## Stage changes tonight")
        admits = [ch for ch in changes if ch.new == "shadow" and ch.old in (None, "", "candidate", "new")]
        for ch in changes:
            if ch not in admits:
                lines.append(f"- {ch.strategy_id}: {ch.old} → {ch.new}. {ch.reason}")
        if admits:
            lines.append(f"- {len(admits)} new strategies admitted to shadow: "
                         + ", ".join(ch.strategy_id for ch in admits[:10]) + ("…" if len(admits) > 10 else ""))
        lines.append("")

    # data quality + ops
    ev = [e for e in db.select("events_log") if str(e.get("ts", ""))[:10] == today.isoformat()
          and e.get("level") in ("WARN", "ERROR", "CRITICAL")]
    lines += ["## Operations", f"- Warnings/errors today: {len(ev)}"]
    for e in ev[:8]:
        lines.append(f"  - [{e['level']}] {e['category']}: {e['message']}")
    au = db.select("actions_usage", order="month.desc", limit=1)
    if au:
        lines.append(f"- GitHub Actions minutes this month: {au[0]['minutes_used']:.0f} (projected {au[0]['projected']:.0f} "
                     f"of the {cfg['actions']['target_minutes']} target)")
    lines += ["", "_Paper trading only. A few weeks of results are not statistically meaningful; see the checkpoint verdicts._"]
    return "\n".join(lines), m


def write_daily_report(ctx, res=None, changes=None) -> None:
    md, metrics = build_daily_report(ctx, res, changes)
    ctx.db.upsert("daily_reports", {"date": metrics["date"], "markdown": md, "metrics": metrics,
                                    "created_at": ctx.now}, "date")
