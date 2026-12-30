"""Daily report (RPT panel): a fixed template filled from DB rows and research results. No LLM.

Written twice each trading day: by the last trade run after the close (~16:07 ET, so a report exists
even if research fails) and again by the nightly research run (~17:13 ET), which adds its research
section and stage changes (D-040).

Sections: TL;DR; book (the Alpaca account; US/CA sleeves only while the TSX sim is on, D-045); regime; every seated strategy with a
plain-English summary and its P&L (today and since it started trading); every trade made today, real
orders with their reason and shadow strategies' simulated fills; what to watch next session (calendar,
scheduled events, checkpoints, strategies near a stage change or a risk-officer cut, halts); pipeline;
risk usage; research; stage changes; operations. Every number comes from a table the dashboard can show.
"""

from __future__ import annotations

import re

import pandas as pd

from quant.allocator.lifecycle import first_capital_mark

ET = "America/New_York"
SHADOW_LINES = 60          # cap on simulated-trade lines (the rest are counted)
SHADOW_PER_STRATEGY = 12   # cap per strategy


def _fmt_usd(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"${x:,.2f}"


def _sgn_usd(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{'+' if x >= 0 else '−'}${abs(x):,.2f}"


def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:+.2%}"


def _curve(db, cfg, scope: str) -> pd.DataFrame:
    """A scope's marks as test results: P&L from a trading pause is taken out (D-051) and kept in ``pause_usd``."""
    from jobs.window import exclude_pause_pnl, excluded_pauses

    rows = db.select("equity_curve", eq={"scope": scope}, order="ts.asc")
    df = exclude_pause_pnl(pd.DataFrame(rows), excluded_pauses(cfg, db)) if rows else pd.DataFrame()
    if len(df):
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        df["d"] = df["ts"].dt.tz_convert(ET).dt.date
    return df


def _day_start_utc(today) -> str:
    return pd.Timestamp(today).tz_localize(ET).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _et_time(ts) -> str:
    return pd.Timestamp(ts).tz_convert(ET).strftime("%H:%M") if ts else ""


def tldr(hypothesis: str | None) -> tuple[str, str]:
    """(what it does, why it should work) from a hypothesis written as "<rule>. Rationale: <why>"."""
    h = (hypothesis or "").strip()
    if not h:
        return "", ""
    what, why = h, ""
    for marker in ("Rationale:", "Why it might work:"):  # library strategies / generated variants
        if marker in h:
            what, _, why = h.partition(marker)
            break
    why = why.strip()
    first = re.split(r"(?<=[.!?])\s+", why, maxsplit=1)[0] if why else ""
    return what.strip(), first


def strategy_pnl(db, cfg, sid: str, today, capital_since=None) -> dict:
    """Cumulative P&L (USD) of a strategy's virtual book, today's change, and the capital it trades on.
    ``capital_since`` (when a capital holder's current stage began) starts the count at its first mark with
    capital, so simulated shadow P&L never shows up as real (D-063); ``had_shadow`` says marks were left out."""
    df = _curve(db, cfg, f"strategy:{sid}")
    if df.empty:
        return {"pnl": None, "day": None, "alloc": None, "sessions": 0, "had_shadow": False}
    had_shadow = False
    if capital_since and "alloc_usd" in df:
        k = first_capital_mark(df["ts"], df["alloc_usd"], capital_since)
        if 0 < k < len(df):
            df = df.iloc[k:].copy()
            df["equity_usd"] = pd.to_numeric(df["equity_usd"]) - float(df["equity_usd"].iloc[0])
            had_shadow = True
    pnl = float(df["equity_usd"].iloc[-1])
    prev = df[df["d"] < today]
    day = pnl - (float(prev["equity_usd"].iloc[-1]) if len(prev) else 0.0) if df["d"].iloc[-1] == today else 0.0
    # the most it was allocated in its last session: a regime cut booked after the close must not shrink the base (D-070)
    alloc = pd.to_numeric(df.loc[df["d"] == df["d"].iloc[-1], "alloc_usd"], errors="coerce").max() if "alloc_usd" in df else None
    return {"pnl": pnl, "day": day, "alloc": None if alloc is None or pd.isna(alloc) else float(alloc),
            "sessions": int(df["d"].nunique()), "had_shadow": had_shadow}


# --- sections ---------------------------------------------------------------------------------------

def _account_read(db, today, m) -> list[str]:
    """Today's latest Alpaca equity read, logged by the paused trade runs (never written to equity_curve)."""
    rows = db.select("events_log", eq={"category": "account"}, order="ts.desc", gte={"ts": _day_start_utc(today)})
    rows = [r for r in rows if (r.get("payload") or {}).get("equity") is not None]  # skip failed reads
    if not rows:
        return ["- No Alpaca equity read was logged today."]
    eq = rows[0]["payload"]["equity"]
    m["alpaca_equity"] = float(eq)
    return [f"- Alpaca paper equity at {_et_time(rows[0]['ts'])} ET: {_fmt_usd(float(eq))} (read-only)"]


def _book(db, cfg, today, m) -> list[str]:
    start_cap = cfg["capital"]["starting_usd"]
    out = ["## Book"]
    tsx = bool(cfg["sleeves"].get("tsx_sim", False))
    scopes = (("total", "Total (USD)"), ("us", "US sleeve"), ("ca", "CA sleeve")) if tsx else \
        (("total", "Total (USD) = the Alpaca paper account"),)
    for scope, label in scopes:
        df = _curve(db, cfg, scope)
        if df.empty:
            out.append(f"- {label}: no equity recorded yet")
            continue
        last = float(df["equity_usd"].iloc[-1])
        prev = df[df["d"] < today]
        prev_eq = float(prev["equity_usd"].iloc[-1]) if len(prev) else float(df["equity_usd"].iloc[0])
        first = float(df["equity_usd"].iloc[0]) if scope != "total" else start_cap
        day = last / prev_eq - 1 if prev_eq else None
        since = last / first - 1 if first else None
        stale = df["d"].iloc[-1] if df["d"].iloc[-1] < today else None
        if stale:  # no mark today (e.g. a trading pause): "today" is unknown, not zero (D-049)
            day = None
        pause = float(df["pause_usd"].iloc[-1])
        value = last + pause  # the account's real value; the P&L figures beside it are test results
        m[f"{scope}_equity"], m[f"{scope}_day"], m[f"{scope}_since_start"] = value, day, since
        if scope == "total":
            m["total_day_usd"], m["total_since_start_usd"] = None if stale else last - prev_eq, last - first
            if stale:
                m["mark_date"] = stale.isoformat()
        out.append(f"- {label}: {_fmt_usd(value)} | today {_pct(day)} | since start {_pct(since)}")
        if pause:
            m[f"{scope}_pause_usd"] = pause
            out.append(f"- Trading pauses moved the account by {_sgn_usd(pause)}. That is in the value above but not in "
                       "any P&L figure in this report: nothing was being traded, so it isn't a test result (D-051).")
        if stale:
            out.append(f"- **Not marked today:** this value is from {stale:%a %b %d}, and so is every P&L figure below. "
                       "Anything still held has moved since.")
            if scope == "total":
                out += _account_read(db, today, m)
    tr = db.select("sleeve_transfers", order="ts.asc")
    if tr and not tsx:
        fx_cost = sum(float(t["fx_cost"]) for t in tr)
        out.append(f"- Since Dec 12 (D-045) the book is exactly the Alpaca paper account. The Dec 11 simulated TSX "
                   f"sleeve was unwound on paper, including its {_fmt_usd(fx_cost)} simulated FX cost.")
    elif tr:
        fx_cost = sum(float(t["fx_cost"]) for t in tr)
        nb = sum(float(t.get("norbert_cost_usd") or 0) for t in tr)
        m["fx_costs_usd"] = fx_cost
        out.append(f"- FX transfers: {len(tr)}, cost {_fmt_usd(fx_cost)} (Norbert's Gambit would have cost {_fmt_usd(nb)})")
    return out + [""]


def _strategies(db, cfg, today, status, strat, m) -> tuple[list[str], list[dict]]:
    """Every seated strategy: stage, P&L today and since it started, and a two-line summary."""
    pcap = cfg.get("pipeline", {}).get("probation_capital", 0.25)
    notional = cfg["capital"]["starting_usd"] * cfg["allocator"]["max_weight_per_strategy"]
    order = {"live": 0, "probation": 1, "shadow": 2}
    seated = sorted((s for s in status if s["status"] in order),
                    key=lambda s: (order[s["status"]], s["strategy_id"]))
    rows = []
    for s in seated:
        sid, info = s["strategy_id"], strat.get(s["strategy_id"], {})
        p = strategy_pnl(db, cfg, sid, today, capital_since=s.get("since") if s["status"] != "shadow" else None)
        met = info.get("metrics") or {}
        stage = {"live": "LIVE", "probation": f"PROBATION ({pcap:.0%} weight)", "shadow": "SHADOW ($0, simulated)"}[s["status"]]
        base = p["alloc"] if s["status"] != "shadow" and p["alloc"] else notional
        rows.append({"sid": sid, "name": info.get("name", sid), "status": s["status"], "stage": stage,
                     "since": str(s.get("since", ""))[:10], "pnl": p["pnl"], "day": None if m.get("mark_date") else p["day"], "base": base,
                     "sessions": p["sessions"], "had_shadow": p["had_shadow"], "bt_sharpe": met.get("oos_sharpe"), "bt_dd": met.get("oos_max_dd"),
                     "hypothesis": info.get("hypothesis")})
    out = [f"## Strategies ({len(rows)} seated)",
           "Capital holders trade real (paper) money. Shadow strategies trade $0 books on live prices; their P&L is "
           f"simulated on a {_fmt_usd(notional)} notional each, so it never reaches the book.", ""]
    if rows:
        out += ["| Strategy | Stage | Today | Since start | Backtest Sharpe / max DD |", "|---|---|---|---|---|"]
        for r in rows:
            today_s = "no data" if r["pnl"] is None else "n/a" if r["day"] is None else f"{_sgn_usd(r['day'])} ({_pct(r['day'] / r['base'])})"
            since_s = "no data" if r["pnl"] is None else f"{_sgn_usd(r['pnl'])} ({_pct(r['pnl'] / r['base'])})"
            bt = ("n/a" if r["bt_sharpe"] is None else f"{float(r['bt_sharpe']):.2f}") + " / " + \
                 ("n/a" if r["bt_dd"] is None else f"{float(r['bt_dd']):.1%}")
            out.append(f"| {r['name']} | {r['stage']} | {today_s} | {since_s} | {bt} |")
        out.append("")
        if new := [r["name"] for r in rows if r["had_shadow"]]:
            out += [f"P&L of {', '.join(new)} counts from the moment it got capital; its earlier simulated results are "
                    "left out.", ""]
        out.append("**What each one does (TL;DR)**")
        for r in rows:
            what, why = tldr(r["hypothesis"])
            line = f"- **{r['name']}** ({r['stage'].split(' ')[0].lower()} since {r['since']}): {what or 'no description stored.'}"
            out.append(line + (f" *Why:* {why}" if why else ""))
    else:
        out.append("- none")
    cap = [r for r in rows if r["status"] in ("live", "probation") and r["pnl"] is not None]
    sh = [r for r in rows if r["status"] == "shadow" and r["pnl"] is not None]
    m["strategies"] = {r["sid"]: {"status": r["status"], "pnl": r["pnl"], "day": r["day"]} for r in rows}
    m["capital_pnl_day"] = sum(r["day"] for r in cap) if cap and not m.get("mark_date") else None
    m["shadow_pnl_day"] = sum(r["day"] for r in sh) if sh and not m.get("mark_date") else None
    return out + [""], rows


def _trades(db, today, strat, m) -> list[str]:
    start = _day_start_utc(today)
    orders = sorted(db.select("orders", gte={"submitted_at": start}), key=lambda o: str(o.get("submitted_at")))
    fills = db.select("fills", gte={"ts": start})
    expl = db.select("trade_explanations", gte={"ts": start})
    shadow = db.select("shadow_trades", gte={"ts": start})
    m["orders"], m["fills"], m["shadow_trades"] = len(orders), len(fills), len(shadow)
    filled: dict[str, list] = {}
    for f in fills:
        filled.setdefault(f["client_order_id"], []).append(f)
    why: dict[str, list] = {}
    for e in expl:
        why.setdefault(e["client_order_id"], []).append(e)

    out = ["## Trading: every trade today",
           f"- Real (paper) orders: {len(orders)} ({sum(1 for o in orders if o['broker'] == 'alpaca')} Alpaca"
           + (f", {n_sim} TSX sim" if (n_sim := sum(1 for o in orders if o['broker'] == 'tsx_sim')) else "")
           + f"); fills: {len(fills)}"]
    rej = [o for o in orders if o.get("status") == "rejected"]
    if rej:
        out.append(f"- Rejected: {len(rej)} ({', '.join(o['symbol'] for o in rej[:8])})")
    slips = [float(f["slippage_bps"]) for f in fills if f.get("slippage_bps") is not None]
    if slips:
        out.append(f"- Average slippage vs decision price: {sum(slips) / len(slips):.1f} bps")
    if orders:
        out += ["", "| Time ET | Broker | Side | Qty | Symbol | Fill | Status | Strategy |", "|---|---|---|---|---|---|---|---|"]
        for o in orders:
            fs = filled.get(o["client_order_id"], [])
            q = sum(float(f["qty"]) for f in fs)
            fill = f"{q:g} @ {sum(float(f['qty']) * float(f['price']) for f in fs) / q:,.2f}" if q else "—"
            sids = list((o.get("parts") or {}).keys()) or [o.get("strategy_tag") or "?"]
            names = ", ".join(strat.get(s, {}).get("name", s) for s in sids)
            out.append(f"| {_et_time(o.get('submitted_at'))} | {o['broker']} | {o['side'].upper()} | {float(o['qty']):g} | "
                       f"{o['symbol']} | {fill} | {o.get('status', '')} | {names} |")
        reasons = []
        for o in orders:
            for e in why.get(o["client_order_id"], [])[:2]:
                txt = (e.get("rationale_text") or "").split(" Why:")[0]
                if txt:
                    reasons.append(f"- {o['symbol']}: {txt}")
        if reasons:
            out += ["", "**Why each order was placed**", *reasons]
    out.append("")
    out.append(f"**Shadow strategies' simulated trades: {len(shadow)}** (no money moves; they test strategies on live prices)")
    if shadow:
        by: dict[str, list] = {}
        for t in sorted(shadow, key=lambda t: str(t["ts"])):
            by.setdefault(t["strategy_id"], []).append(t)
        shown = 0
        for sid, ts in sorted(by.items(), key=lambda kv: -len(kv[1])):
            if shown >= SHADOW_LINES:
                break
            parts = [f"{'BUY' if float(t['qty']) > 0 else 'SELL'} {abs(float(t['qty'])):g} {t['symbol']} @ {float(t['price']):,.2f}"
                     for t in ts[:SHADOW_PER_STRATEGY]]
            more = f" …and {len(ts) - SHADOW_PER_STRATEGY} more" if len(ts) > SHADOW_PER_STRATEGY else ""
            out.append(f"- {strat.get(sid, {}).get('name', sid)} ({len(ts)}): " + "; ".join(parts) + more)
            shown += 1
        if len(by) > shown:
            out.append(f"- …and {len(by) - shown} more strategies")
    else:
        out.append("- none")
    return out + [""]


def _council(db, cfg, today, m) -> list[str]:
    """The Claude council book (D-042): open positions with P&L, and tonight's decisions with the vote."""
    if not cfg.get("council", {}).get("enabled"):
        return []
    try:
        rows = db.select("council_pitches")
    except Exception:  # noqa: BLE001
        return []
    p = strategy_pnl(db, cfg, "council", today)
    if m.get("mark_date"):  # the book wasn't marked today, so today's change is unknown
        p["day"] = None
    active = [r for r in rows if r["status"] in ("approved", "open", "closing")]
    recent = [r for r in rows if str(r.get("meeting_date", ""))[:10] == today.isoformat()
              or str(r.get("closed_at") or "")[:10] == today.isoformat()]
    m["council"] = {"open": sum(r["status"] == "open" for r in rows), "pnl": p["pnl"], "day": p["day"]}
    c = cfg["council"]
    out = [f"## Idea book (board-approved single stocks, max {c['max_total']:.0%} of the book)",
           f"- P&L: today {_sgn_usd(p['day'])}, since start {_sgn_usd(p['pnl'])}" if p["pnl"] is not None
           else "- No council trades yet."]
    for r in sorted(active, key=lambda r: r["id"]):
        if r.get("kind") == "close":
            continue
        out.append(f"- #{r['id']} {r['symbol']} {r['status'].upper()} ({r.get('votes_for')}/5): weight {float(r['weight']):.1%}, "
                   f"stop {float(r['stop_price']):,.2f}, target {float(r['target_price']):,.2f}, max {r['max_hold_days']} sessions"
                   + (f", entry {float(r['entry_price']):,.2f}" if r.get("entry_price") else "")
                   + (f". {r['status_reason']}" if r.get("status_reason") else ""))
    for r in sorted(recent, key=lambda r: r["id"]):
        if r["status"] in ("rejected", "invalid", "expired", "closed"):
            extra = f", P&L {_sgn_usd(r['pnl_usd'])}" if r.get("pnl_usd") is not None else ""
            out.append(f"- #{r['id']} {r.get('kind', 'entry')} {r['symbol']}: {r['status'].upper()} "
                       f"({r.get('votes_for')}/5){extra}. {r.get('status_reason') or ''}")
    return out + [""]


def _board_pm(db, cfg, today, m) -> list[str]:
    """Today's board decisions on strategies and the PM's intraday actions (D-043)."""
    start = _day_start_utc(today)
    try:
        decs = db.select("board_decisions", gte={"created_at": start})
        decs += [d for d in db.select("board_decisions", gte={"applied_at": start}) if d not in decs]
        acts = db.select("pm_actions", gte={"created_at": start})
    except Exception:  # noqa: BLE001
        return []
    m["board_decisions"], m["pm_actions"] = len(decs), len(acts)
    if not decs and not acts:
        return []
    out = ["## Board decisions and PM actions"]
    total = sum(cfg["board"]["votes"].values())
    for d in sorted(decs, key=lambda d: d["id"]):
        out.append(f"- Board #{d['id']} {d['kind'].replace('_', ' ')} {d['strategy_id']}: {d['status'].upper()} "
                   f"({d['votes_for']}/{total}){'. ' + d['status_reason'] if d.get('status_reason') else ''}")
    for a in sorted(acts, key=lambda a: a["id"]):
        extra = f" {float(a['weight']):.1%} stop {float(a['stop_price']):,.2f}" if a["action"] == "add" else ""
        out.append(f"- PM {_et_time(a['created_at'])}: {a['action'].upper()} {a['symbol']} in {a['strategy_id']}{extra} "
                   f"({a['status']}): {a['reason']}")
    return out + [""]


def _watch(ctx, today, st, rows, regime, m) -> list[str]:
    """What to look out for next session: calendar, events, checkpoints, stage changes, risk limits, halts."""
    from jobs.window import checkpoints, is_last_session, test_sessions
    from quant.calendars import is_early_close, next_session
    from quant.config import load_events

    cfg, db = ctx.cfg, ctx.db
    out = ["## Watch next session"]
    t0 = pd.Timestamp(today)
    nxt_us = pd.Timestamp(next_session("US", t0)).tz_localize(None).normalize()
    nxt_ca = pd.Timestamp(next_session("CA", t0)).tz_localize(None).normalize()
    sess = test_sessions(cfg, st)
    nxt_test = next((d for d in sess if d > t0), None)
    m["next_session"] = nxt_us.date().isoformat()

    closed = [d for d in pd.bdate_range(t0 + pd.Timedelta(days=1), nxt_us - pd.Timedelta(days=1))]
    line = f"- Next NYSE session: {nxt_us:%a %b %d}"
    if closed:
        line += f" (closed {', '.join(f'{d:%a %b %d}' for d in closed)} for a holiday)"
    if is_early_close("US", nxt_us):
        line += ", **early close at 1:00 pm ET**"
    out.append(line + ".")
    if not cfg["sleeves"].get("tsx_sim", False):
        pass  # D-045: no TSX trading, so its calendar doesn't matter
    elif nxt_ca != nxt_us:
        out.append(f"- TSX next opens {nxt_ca:%a %b %d}" + (" (closed when NYSE is open: CA sleeve idle)" if nxt_ca > nxt_us else "") + ".")
    elif is_early_close("CA", nxt_ca):
        out.append(f"- TSX closes early on {nxt_ca:%a %b %d}.")
    if nxt_test is None:
        out.append("- No further test sessions are scheduled: no trading.")
    elif nxt_test != nxt_us:
        out.append(f"- **Trading pause**: no trading until {nxt_test:%a %b %d} (test calendar).")
    if nxt_test is not None:
        noon = pd.Timestamp(f"{nxt_test.date()} 12:00", tz=ET).tz_convert("UTC")
        if is_last_session(cfg, st, noon):
            out.append(f"- **{nxt_test:%a %b %d} is the last session before a break: every position is sold in its "
                       "last hour (15:00–15:45 ET, limit orders).**")
        cps = checkpoints(cfg, st)
        if nxt_test in set(cps):
            out.append(f"- Checkpoint {cps.index(nxt_test) + 1}: the verdict is written after the {nxt_test:%b %d} close.")

    # scheduled macro events up to and including the next trading day
    horizon = max(nxt_us, nxt_ca)
    evs = [e for e in load_events() if t0 < pd.Timestamp(e["date"]) <= horizon]
    for e in sorted(evs, key=lambda e: (e["date"], e.get("time", ""))):
        tag = "" if e.get("verified", True) else " (UNVERIFIED)"
        out.append(f"- {pd.Timestamp(e['date']):%a %b %d} {e.get('time', '')} ET: {e['name']} ({e.get('country', '')}){tag}")
    m["events_next"] = [e["name"] for e in evs]

    if regime:
        scale = cfg["allocator"].get("regime_scale", {}).get(regime)
        if scale is not None:
            out.append(f"- Regime {regime}: capital strategies run at {scale:.0%} of their target exposure until it changes.")

    # strategies near a stage change or a risk-officer cut
    pl, ro = cfg.get("pipeline", {}), cfg.get("risk_officer", {})
    for r in rows:
        if r["status"] == "shadow":
            need = pl.get("shadow_min_sessions", 10)
            if r["sessions"] >= need - 1:
                state = "eligible for probation review" if r["sessions"] >= need else "close to a probation review"
                out.append(f"- {r['name']}: {r['sessions']} shadow sessions; {state} "
                           f"(needs {need} and results near its backtest).")
        elif r["status"] == "probation":
            need = pl.get("probation_sessions", 20)
            if r["sessions"] >= need - 1:
                state = "up for full capital" if r["sessions"] >= need else "close to full capital"
                out.append(f"- {r['name']}: {r['sessions']} probation sessions; {state} (needs {need}).")
        if r["status"] in ("live", "probation") and ro and r["pnl"] is not None:
            from jobs.common import forward_returns
            from quant.allocator.allocator import max_dd

            dd = max_dd(forward_returns(db, cfg, r["sid"]))
            bt = float(r["bt_dd"]) if r["bt_dd"] is not None else None
            lim = min(ro["dd_cap"], max(ro["dd_floor"], ro["dd_multiple"] * bt)) if bt else ro["dd_cap"]
            if dd >= 0.5 * lim:
                out.append(f"- **{r['name']}** is in a {dd:.1%} drawdown; the risk officer cuts it at {lim:.1%}.")

    # risk-limit use and halts
    rk = db.select("risk_metrics", order="ts.desc", limit=1)
    if rk:
        for k, v in (rk[0].get("limit_utilization") or {}).items():
            if v is not None and float(v) >= 0.8:
                out.append(f"- Risk limit {k.replace('_', ' ')} is {float(v):.0%} used: new buys there will be trimmed.")
    if str(st.get("TRADING_ENABLED", True)).lower() == "false":
        out.append("- **TRADING IS HALTED** (TRADING_ENABLED = false). Kai must set it back to true to resume.")
    hu = st.get("halt_until")
    if hu and pd.Timestamp(hu) > ctx.now:
        out.append(f"- Daily loss halt until {pd.Timestamp(hu).tz_convert(ET):%a %b %d %H:%M} ET.")
    if len(out) == 1:
        out.append("- Nothing unusual scheduled.")
    return out + [""]


def build_daily_report(ctx, res=None, changes=None) -> tuple[str, dict]:
    from jobs.common import settings

    db, cfg = ctx.db, ctx.cfg
    today = ctx.now.tz_convert(ET).date()
    m: dict = {"date": today.isoformat()}
    st = settings(ctx)

    book = _book(db, cfg, today, m)
    reg = db.select("regime", order="ts.desc", limit=1)
    regime_lines = []
    if reg:
        r = reg[0]
        votes = (r.get("components") or {}).get("votes")
        m["regime"] = r["label"]
        regime_lines = ["## Regime", f"- {r['label']} ({votes:.0f} of 6 stress votes)" if votes is not None
                        else f"- {r['label']}", ""]
    status = db.select("strategy_status")
    strat = {s["strategy_id"]: s for s in db.select("strategies")}
    strategies, rows = _strategies(db, cfg, today, status, strat, m)
    trades = _trades(db, today, strat, m)
    council = _council(db, cfg, today, m) + _board_pm(db, cfg, today, m)
    try:
        watch = _watch(ctx, today, st, rows, m.get("regime"), m)
    except Exception as exc:  # noqa: BLE001  (a calendar or config gap must not lose the whole report)
        watch = ["## Watch next session", f"- could not be built: {exc}", ""]

    # TL;DR
    with_pnl = [r for r in rows if r["pnl"] is not None and r["day"]]  # strategies that moved today
    tl = ["## TL;DR"]
    if "total_equity" in m:
        asof = f" (last marked {m['mark_date']}, not today)" if m.get("mark_date") else ""
        tl.append(f"- Book {_fmt_usd(m['total_equity'])}{asof}: today {_sgn_usd(m.get('total_day_usd'))} ({_pct(m.get('total_day'))}), "
                  f"since start {_sgn_usd(m.get('total_since_start_usd'))} ({_pct(m.get('total_since_start'))})"
                  + (f"; trading pauses added {_sgn_usd(m['total_pause_usd'])}, not counted as a result."
                     if m.get("total_pause_usd") else "."))
    tl.append(f"- Trades: {m['orders']} real (paper) orders, {m['fills']} fills; {m['shadow_trades']} simulated shadow trades.")
    n_cap = sum(r["status"] in ("live", "probation") for r in rows)
    tl.append(f"- Strategies: {n_cap} holding capital, {sum(r['status'] == 'shadow' for r in rows)} in shadow.")
    if with_pnl:
        best, worst = max(with_pnl, key=lambda r: r["day"]), min(with_pnl, key=lambda r: r["day"])
        sim = " (shadow P&L is simulated)." if "shadow" in (best["status"], worst["status"]) else "."
        tl.append(f"- Best today: {best['name']} {_sgn_usd(best['day'])}" + (
            f"; worst: {worst['name']} {_sgn_usd(worst['day'])}{sim}" if worst is not best else sim))
    if m.get("regime"):
        tl.append(f"- Regime: {m['regime']}.")
    if m.get("next_session"):
        tl.append(f"- Next session {pd.Timestamp(m['next_session']):%a %b %d}"
                  + (f"; events: {', '.join(m['events_next'])}." if m.get("events_next") else "."))

    lines = [f"# MODIV QUANT TERMINAL: DAILY REPORT {today.isoformat()}", "", *tl, "", *book, *regime_lines,
             *strategies, *council, *trades, *watch]

    # pipeline: generator → shadow → probation → live, with the risk officer cutting
    counts = {k: sum(1 for s in status if s["status"] == k) for k in ("shadow", "probation", "live", "cut", "retired")}
    m["pipeline"] = counts
    lines += ["## Pipeline",
              f"- Shadow (zero capital) {counts['shadow']} · probation {counts['probation']} · live {counts['live']} "
              f"· cut {counts['cut']} · retired {counts['retired']}"]
    pcap = cfg.get("pipeline", {}).get("probation_capital", 0.25)
    for s in status:
        if s["status"] == "probation":
            lines.append(f"- {s['strategy_id']}: probation at {pcap:.0%} weight since {str(s.get('since', ''))[:10]}")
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
    else:
        lines += ["## Research", "- Tonight's research run adds its results here (about 5:15 pm ET).", ""]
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
    ev = [e for e in db.select("events_log", gte={"ts": _day_start_utc(today)})
          if e.get("level") in ("WARN", "ERROR", "CRITICAL")]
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
