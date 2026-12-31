"""Final verdict (SPEC §12): a fixed template filled from DB rows after the last test session closes.

No LLM. Every number below is computed here from `equity_curve`, `fills`, `orders`, `market_snapshots`,
`sleeve_transfers`, `backtests`, `regime` and `runs`; the readiness checklist is a fixed rubric whose
inputs are those same numbers plus regulatory facts checked on 2026-12-10 (sources cited in the text and
in research/NOTES.md). Written to `final_report` (one row, keyed by the last session date).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant.allocator.allocator import live_zscore
from quant.allocator.lifecycle import first_capital_mark
from quant.validation.bootstrap import periods_to_significance, stationary_bootstrap_ci
from quant.validation.pbo import pbo_cscv

ET = "America/New_York"

SOURCES = {
    "alpaca": "Alpaca forum, staff reply: not accepting accounts from Canada (Canadian registration required) "
              "https://forum.alpaca.markets/t/live-trading-availability-for-canadian-residents/7027 ; "
              "non-US live trading is an invite-only beta https://alpaca.markets/blog/non-us-live-trading-beta",
    "ibkr": "Interactive Brokers API docs, 'Canadian Residents Restricted From Programmatically Trading Canadian "
            "Products' (CIRO/IIROC DMR 3200 A.1.(b)(i)) "
            "https://www.interactivebrokers.com/docs/tws-api/doc/notes-limitations/limitations/"
            "canadian-residents-restricted-from-programmatically-trading-canadian-products",
    "questrade": "Questrade API docs: trade execution is for partner developers only; personal apps get account "
                 "and market data https://www.questrade.com/api/documentation/getting-started",
    "tfsa": "TFSA business-income risk (Canadian Western Trust, Tax Court of Canada; EY TaxMatters Jul 2023) "
            "https://www.ey.com/en_ca/tax/taxmatters/taxmatters-jul-2023",
}


# ------------------------------------------------------------------------------------------------ helpers
def _usd(x) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{'-' if x < 0 else ''}${abs(x):,.2f}"


def _pct(x, d: int = 2) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{x:+.{d}%}"


def _num(x, d: int = 2) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def _frame(rows: list[dict], ts: str = "ts") -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if len(df) and ts in df:
        df[ts] = pd.to_datetime(df[ts], utc=True, format="ISO8601")
    return df


def _window(ctx, sess: list[pd.Timestamp]) -> tuple[pd.Timestamp, pd.Timestamp]:
    from quant.calendars import get_calendar

    cal = get_calendar("US")
    start = cal.session_open(sess[0]) - pd.Timedelta(minutes=ctx.cfg["schedule"]["preopen_window_minutes"] + 1)
    end = cal.session_close(sess[-1]) + pd.Timedelta(minutes=31)
    return start, end


def _px_at(snap: pd.DataFrame, sym: str, when: pd.Timestamp, after: bool) -> tuple[float | None, pd.Timestamp | None]:
    s = snap[snap["symbol"] == sym].sort_values("ts")
    s = s[s["ts"] >= when] if after else s[s["ts"] <= when]
    if s.empty:
        return None, None
    r = s.iloc[0] if after else s.iloc[-1]
    return float(r["last"]), r["ts"]


def _spans(tot: pd.DataFrame, gaps: list) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """(first mark, last mark) of each stretch of trading between the pauses."""
    day = tot["ts"].dt.tz_convert(ET).dt.tz_localize(None).dt.normalize()
    live = ~sum(((day >= a) & (day <= b) for a, b in gaps), pd.Series(False, index=tot.index)).astype(bool)
    stretch = sum(((day > b).astype(int) for _, b in gaps), pd.Series(0, index=tot.index))
    return [(g["ts"].iloc[0], g["ts"].iloc[-1]) for _, g in tot[live].groupby(stretch[live])]


def replay_round_trips(fills: pd.DataFrame, usdcad: float) -> pd.DataFrame:
    """Average-cost replay per (broker, symbol): each sell realises qty × (price − avg cost). USD."""
    out = []
    if fills.empty:
        return pd.DataFrame(columns=["symbol", "pnl"])
    for (broker, sym), g in fills.sort_values("ts").groupby(["broker", "symbol"]):
        qty, avg = 0.0, 0.0
        fx = usdcad if broker == "tsx_sim" else 1.0
        for _, f in g.iterrows():
            q, p = float(f["qty"]), float(f["price"])
            if q > 0:
                avg = (qty * avg + q * p) / (qty + q) if qty + q else 0.0
                qty += q
            elif qty > 0:
                sold = min(-q, qty)
                out.append({"symbol": sym, "pnl": sold * (p - avg) / fx})
                qty -= sold
    return pd.DataFrame(out, columns=["symbol", "pnl"])


# ------------------------------------------------------------------------------------------------ report
def build_verdict(ctx, sess: list[pd.Timestamp], md=None, title: str = "FINAL VERDICT") -> tuple[str, dict]:
    from jobs.window import exclude_pause_pnl, excluded_pauses

    db, cfg = ctx.db, ctx.cfg
    start, end = _window(ctx, sess)
    cap = float(cfg["capital"]["starting_usd"])
    n_days = len(sess)
    m: dict = {"sessions": [str(s.date()) for s in sess]}
    L = [f"# MODIV QUANT TERMINAL: {title} ({sess[0].date()} to {sess[-1].date()})", "",
         f"_Paper trading only. {n_days} live sessions. Generated {ctx.now.tz_convert(ET):%Y-%m-%d %H:%M} ET from the "
         "database by a fixed template; no language model wrote any of it._", ""]

    eq = _frame(db.select("equity_curve", order="ts.asc"))
    eq = eq[(eq["ts"] >= start) & (eq["ts"] <= end)] if len(eq) else eq
    usdcad = float(eq["usdcad"].dropna().iloc[-1]) if len(eq) and eq["usdcad"].notna().any() else 1.38

    gaps = excluded_pauses(cfg, db)

    def scope(name: str) -> pd.DataFrame:  # marks as test results: pause P&L is taken out (D-051)
        return exclude_pause_pnl(eq[eq["scope"] == name].sort_values("ts"), gaps) if len(eq) else eq

    tot = scope("total")
    if tot.empty:
        L += ["No equity was recorded during the test window, so there is nothing to judge.", ""]
        return "\n".join(L), m

    # ---------------------------------------------------------------- 1. performance
    L.append("## 1. Performance")
    rows = []
    books = [("total", "Total book")]
    if cfg["sleeves"].get("tsx_sim", False):  # off since D-045: money moved between sleeves would read as a return (D-066)
        books += [("us", "US sleeve (Alpaca paper)"), ("ca", "CA sleeve (TSX sim)")]
    for name, label in books:
        s = scope(name)
        if s.empty:
            continue
        first = cap if name == "total" else float(s["equity_usd"].iloc[0])
        last = float(s["equity_usd"].iloc[-1])
        rows.append((label, first, last))
        m[f"{name}_ret"] = last / first - 1
        m[f"{name}_pnl"] = last - first
    L += ["| Book | Start (USD) | End (USD) | P&L | Return |", "|---|---:|---:|---:|---:|"]
    L += [f"| {lab} | {_usd(a)} | {_usd(b)} | {_usd(b - a)} | {_pct(b / a - 1)} |" for lab, a, b in rows]
    L += ["", "The total starts from the $100,000 paper deposit. On Dec 11 it included a simulated TSX sleeve and its "
          "FX cost; from Dec 12 (D-045) the book is exactly the Alpaca paper account.", ""]
    pause_usd = float(tot["pause_usd"].iloc[-1])
    if pause_usd:
        m["pause_usd"], m["account_usd"] = pause_usd, float(tot["equity_usd"].iloc[-1]) + pause_usd
        L += [f"Trading pauses moved the account by {_usd(pause_usd)}, so it actually holds {_usd(m['account_usd'])}. "
              "Nothing was being traded then, so that move is left out of every return here and out of the benchmarks "
              "(D-051). Closed round trips below still use real fill prices, so a position held through a pause "
              "includes it.", ""]

    snap = _frame(db.select("market_snapshots", gte={"ts": start}, order="ts.asc"))
    snap = snap[snap["ts"] <= end] if len(snap) else snap
    bench = {}
    if len(snap):
        spans = _spans(tot, gaps)  # the same trading stretches as the book, so pauses are skipped here too
        for sym in ("SPY", "EWC", "IEF"):  # EWC: MSCI Canada on NYSE Arca, in USD (was XIU.TO before D-045)
            growth = 1.0
            for t0, t1 in spans:
                a, _ = _px_at(snap, sym, t0, after=True)
                b, _ = _px_at(snap, sym, t1, after=False)
                growth = growth * b / a if a and b else float("nan")
            if np.isfinite(growth):
                bench[sym] = growth - 1
        if "SPY" in bench and "EWC" in bench:
            bench["70/30 SPY/EWC"] = 0.7 * bench["SPY"] + 0.3 * bench["EWC"]
        if "SPY" in bench and "IEF" in bench:
            bench["60/40 SPY/IEF"] = 0.6 * bench["SPY"] + 0.4 * bench["IEF"]
    m["benchmarks"] = bench
    if bench:
        L += ["| Benchmark (same window, buy and hold) | Return | Book minus benchmark |", "|---|---:|---:|"]
        for k, v in bench.items():
            L.append(f"| {k} | {_pct(v)} | {_pct(m['total_ret'] - v)} |")
        L.append("")

    daily = tot.assign(d=tot["ts"].dt.tz_convert(ET).dt.date).groupby("d")["equity_usd"].last()
    r = pd.concat([pd.Series([cap]), daily.reset_index(drop=True)]).pct_change().dropna().reset_index(drop=True)
    eqv = tot["equity_usd"].astype(float).to_numpy()
    mdd = float(-(eqv / np.maximum.accumulate(eqv) - 1).min()) if len(eqv) else 0.0
    fills = _frame(db.select("fills", gte={"ts": start}, order="ts.asc"))
    fills = fills[fills["ts"] <= end] if len(fills) else fills
    rt = replay_round_trips(fills, usdcad) if len(fills) else pd.DataFrame(columns=["symbol", "pnl"])
    wins, losses = rt[rt["pnl"] > 0]["pnl"], rt[rt["pnl"] < 0]["pnl"]
    notional = 0.0
    slip_cost = fees = 0.0
    if len(fills):
        fx = np.where(fills["broker"] == "tsx_sim", usdcad, 1.0)
        val = (fills["qty"].astype(float).abs() * fills["price"].astype(float)) / fx
        notional = float(val.sum())
        slip_cost = float((val * fills["slippage_bps"].astype(float).fillna(0.0) / 1e4).sum())
        fees = float((fills["fees"].astype(float).fillna(0.0) / fx).sum())
    tr = _frame(db.select("sleeve_transfers", order="ts.asc"))
    fx_cost = float(tr["fx_cost"].astype(float).sum()) if len(tr) else 0.0
    norbert = float(tr["norbert_cost_usd"].astype(float).fillna(0).sum()) if len(tr) else 0.0
    turnover = notional / float(np.mean(eqv)) if len(eqv) else 0.0
    m.update({"max_dd": mdd, "round_trips": len(rt), "turnover": turnover, "slippage_cost": slip_cost,
              "commissions": fees, "fx_cost": fx_cost})
    pf = float(wins.sum() / -losses.sum()) if len(losses) and losses.sum() < 0 else (float("inf") if len(wins) else float("nan"))
    L += ["| Statistic | Value |", "|---|---:|",
          f"| Max drawdown (every run) | {_pct(-mdd)} |",
          f"| Up days / sessions | {(r > 0).sum()} / {len(r)} |",
          f"| Closed round trips (sells vs average cost) | {len(rt)} |",
          f"| Win rate | {f'{len(wins) / len(rt):.0%}' if len(rt) else 'n/a (no position was closed)'} |",
          f"| Average win / average loss | {_usd(wins.mean() if len(wins) else np.nan)} / {_usd(losses.mean() if len(losses) else np.nan)} |",
          f"| Profit factor | {_num(pf)} |",
          f"| Turnover (traded notional ÷ average equity) | {turnover:.2f}× |",
          f"| Commissions | {_usd(fees)} |",
          f"| Slippage vs decision price | {_usd(slip_cost)} |",
          f"| FX conversion cost | {_usd(fx_cost)} (Norbert's Gambit would have cost {_usd(norbert)}) |", ""]

    # ---------------------------------------------------------------- 2. per strategy
    L.append("## 2. Per-strategy breakdown")
    status = {x["strategy_id"]: x for x in db.select("strategy_status")}
    strat = {x["strategy_id"]: x for x in db.select("strategies")}
    bts: dict[str, dict] = {}
    for b in db.select("backtests", order="created_at.desc"):
        bts.setdefault(b["strategy_id"], b)
    ever_live = sorted({s.split(":", 1)[1] for s in eq["scope"].unique() if s.startswith("strategy:")}
                       & {k for k, v in status.items() if v["status"] in ("live", "demoted")})
    per = []
    L += ["| Strategy | Family | Status now | Live P&L | Share of book P&L | Backtest-expected P&L | Gap z |",
          "|---|---|---|---:|---:|---:|---:|"]
    for sid in ever_live:
        s = scope(f"strategy:{sid}")
        if s.empty:
            continue
        if status[sid]["status"] == "live" and status[sid].get("since"):  # no simulated shadow P&L in a live row (D-071)
            k = first_capital_mark(s["ts"], s["alloc_usd"], status[sid]["since"])
            s = s.iloc[k:] if k < len(s) else s
        pnl = float(s["equity_usd"].iloc[-1]) - float(s["equity_usd"].iloc[0])
        dd = s.assign(d=s["ts"].dt.tz_convert(ET).dt.date).groupby("d").agg(v=("equity_usd", "last"), a=("alloc_usd", "last"))
        lr = (dd["v"].diff() / dd["a"].shift()).dropna()
        met = (bts.get(sid) or {}).get("metrics") or {}
        mu, sd = met.get("oos_mean_daily"), met.get("oos_vol_daily")
        alloc = float(dd["a"].dropna().mean()) if dd["a"].notna().any() else 0.0
        exp = mu * alloc * len(dd) if mu is not None else None
        z = live_zscore(lr, mu or 0.0, sd or 0.0) if sd else None
        info = strat.get(sid, {})
        per.append({"id": sid, "family": info.get("family"), "pnl": pnl, "z": z})
        share = pnl / m["total_pnl"] if m.get("total_pnl") else None
        L.append(f"| {info.get('name', sid)} | {info.get('family', '')} | {status[sid]['status']} | {_usd(pnl)} | "
                 f"{_pct(share, 0) if share is not None else 'n/a'} | {_usd(exp) if exp is not None else 'n/a'} | {_num(z)} |")
    if not per:
        L.append("| (no strategy held capital) | | | | | | |")
    L += ["", "Gap z = (Σ daily live return − n·μ) ÷ (σ·√n), with μ and σ the strategy's daily OOS backtest mean and "
          "volatility (the nightly review demotes below −2). Book P&L also includes the FX cost and cash, so the shares "
          "need not add up to 100%.", ""]
    m["strategies"] = per

    # ---------------------------------------------------------------- 3. statistical honesty
    L.append("## 3. Statistical honesty")
    mu_d, sd_d = float(r.mean()) if len(r) else 0.0, float(r.std(ddof=1)) if len(r) > 1 else 0.0
    sr = mu_d / sd_d * np.sqrt(252) if sd_d > 0 else float("nan")
    ci = stationary_bootstrap_ci(r, stat="total", n_samples=cfg["validation"]["bootstrap_samples"], mean_block=2)
    n_need = periods_to_significance(mu_d, sd_d) if sd_d > 0 else float("inf")
    weeks = n_need / 5
    m.update({"sharpe_5d": sr, "ci_lo": ci["lo"], "ci_hi": ci["hi"], "weeks_to_significance": weeks})
    live_bt = [bts[s] for s in ever_live if s in bts]
    L += [f"- Annualized Sharpe from {len(r)} daily returns: **{_num(sr)} — NOT MEANINGFUL.** Five observations cannot "
          "pin down a mean or a volatility; the standard error of a Sharpe ratio over 5 days is roughly ±7 annualized.",
          f"- Week's return {_pct(ci['point'])}, stationary-bootstrap 95% interval **[{_pct(ci['lo'])}, {_pct(ci['hi'])}]** "
          f"({cfg['validation']['bootstrap_samples']:,} resamples of the daily returns). With five points this interval "
          "is itself fragile; read it as a statement of how wide the uncertainty is.",
          ("- Taking this week's mean and volatility at face value, telling the edge apart from zero at 95% "
           f"confidence would take about **{n_need:,.0f} trading days (≈ {weeks:,.0f} weeks)** of live data "
           "(n = (1.96·σ/μ)²)." if np.isfinite(n_need) else
           "- This week's mean return is zero or undefined, so no amount of data at this mean would separate it from zero.")]
    if live_bt:
        L.append("- Validation of the strategies that held capital: " + "; ".join(
            f"{strat.get(b['strategy_id'], {}).get('name', b['strategy_id'])}: DSR {_num(b.get('dsr'))}, PBO {_num(b.get('pbo'))}"
            for b in live_bt) + ".")
    if len(ever_live) >= 2:
        curves = {}
        for sid in ever_live:
            be = _frame(db.select("backtest_equity", eq={"strategy_id": sid}, order="ts.asc"))
            if len(be):
                curves[sid] = be.set_index("ts")["equity"].astype(float).pct_change()
        M = pd.DataFrame(curves).dropna()
        if M.shape[1] >= 2 and len(M) >= 64:
            pb = pbo_cscv(M, n_blocks=cfg["validation"]["pbo_blocks"])["pbo"]
            m["pbo_live_set"] = pb
            L.append(f"- PBO across the live set's OOS backtests (CSCV, S={cfg['validation']['pbo_blocks']}): {_num(pb)}.")
    baseline_only = all((strat.get(s, {}).get("family") == "inverse_vol") for s in ever_live) if ever_live else True
    L += ["- **Does this week prove anything? No.** Reasons: (1) five daily returns are far too few to estimate a "
          "Sharpe ratio or separate skill from noise; (2) one week sits inside a single market regime, so it says "
          "nothing about the others; (3) paper fills ignore queue position and market impact; (4) the CA sleeve is "
          "simulated on delayed quotes; (5) the strategies were selected from "
          f"{int(ctx.db.get_setting('n_trials_total') or 0):,} trials, and only out-of-sample evidence over many months "
          "can show the selection wasn't luck."
          + (" (6) Only the inverse-volatility baseline held capital, because no searched strategy passed every "
             "validation gate: this week tested the plumbing, not an edge." if baseline_only else ""), ""]

    # ---------------------------------------------------------------- 4. robustness
    L.append("## 4. Robustness")
    pnl_total = m["total_pnl"]
    tr_usd = float(tr["usd"].astype(float).sum()) if len(tr) else 0.0
    fx_rate = cfg["fx"]["conversion_cost"] if "fx" in cfg and "conversion_cost" in cfg["fx"] else (fx_cost / tr_usd if tr_usd else 0.015)
    L += [f"- **2× costs:** paying the slippage and commissions twice would turn the week's {_usd(pnl_total)} into "
          f"{_usd(pnl_total - slip_cost - fees)}; also doubling the FX cost gives {_usd(pnl_total - slip_cost - fees - fx_cost)}."]
    if tr_usd:
        L.append("- **FX cost assumption** (USD {:,.0f} moved to the CA sleeve):".format(tr_usd))
        L += ["", "| FX cost | Cost (USD) | Week's P&L |", "|---|---:|---:|"]
        for lab, rate in (("Norbert's Gambit ≈0.1%", 0.001), ("0.5%", 0.005), (f"{fx_rate:.1%} (assumed)", fx_rate), ("2.5%", 0.025)):
            L.append(f"| {lab} | {_usd(tr_usd * rate)} | {_usd(pnl_total + fx_cost - tr_usd * rate)} |")
        L.append("")
    ca = fills[fills["broker"] == "tsx_sim"] if len(fills) else fills
    if len(ca):
        lag = (ca["ts"] - pd.to_datetime(ca["quote_ts"], utc=True, format="ISO8601")).dt.total_seconds().div(60)
        extra_bps = cfg["costs"]["ca"]["delayed_extra_bps"]
        ca_notional = float((ca["qty"].astype(float).abs() * ca["price"].astype(float)).sum()) / usdcad
        L.append(f"- **Quote delay (CA sleeve):** {len(ca)} simulated TSX fills; median quote age at fill "
                 f"{_num(float(lag.median()), 0)} min. The extra {extra_bps:.0f} bps charged for delayed quotes cost about "
                 f"{_usd(ca_notional * extra_bps / 1e4)} on {_usd(ca_notional)} traded. Fills land one run (~15 min) "
                 "after the decision, so a fast-moving TSX open shows up as slippage here.")
    else:
        L.append("- **Quote delay (CA sleeve):** no TSX fills in the window.")
    L.append("")

    # ---------------------------------------------------------------- 5. readiness
    L.append("## 5. Real-world readiness score")
    runs = db.select("runs", eq={"type": "trade"})
    runs = [x for x in runs if x.get("started_at") and start <= pd.Timestamp(x["started_at"]) <= end]
    ok_rate = sum(1 for x in runs if x.get("status") in ("ok", "skipped", "halted")) / len(runs) if runs else 0.0
    # holding capital isn't proof: the seat can come from the board or from Kai (D-055), so read the test result (D-066)
    searched = [s for s in ever_live if strat.get(s, {}).get("family") != "inverse_vol"]
    validated = [s for s in searched if (bts.get(s) or {}).get("passed")]
    adv_ok = None
    if md is not None and len(fills):
        dv = (md.close * md.volume).tail(20).mean()
        per_sym = fills.assign(n=fills["qty"].astype(float).abs() * fills["price"].astype(float)).groupby("symbol")["n"].max()
        part = {s: per_sym[s] / dv[s] for s in per_sym.index if s in dv and dv[s] > 0}
        adv_ok = {k: max(part.values()) * k / 100_000 for k in (10_000, 100_000, 1_000_000)} if part else None
    items = [
        ("Live sample ≥ 60 sessions", 15, 0, f"have {n_days}"),
        ("Strategies passed strict validation (not only the baseline)", 15, 15 if validated else 0,
         f"{len(validated)} of {len(searched)} searched strategy(ies) that held capital passed every gate"),
        ("Beat the 70/30 benchmark this week", 5, 5 if bench.get("70/30 SPY/EWC") is not None
         and m["total_ret"] > bench["70/30 SPY/EWC"] else 0, "one week is noise either way"),
        ("Still profitable at 2× costs", 5, 5 if pnl_total - slip_cost - fees > 0 else 0, ""),
        ("Operations: ≥ 98% of trade runs completed", 10, 10 if ok_rate >= 0.98 else round(10 * ok_rate),
         f"{ok_rate:.0%} of {len(runs)} runs"),
        ("US sleeve has a legal automated route", 15, 10,
         "Alpaca live is not open to Canadian residents [1]; IBKR Canada's API restriction covers Canadian-exchange "
         "products only [2], so US listings via IBKR Canada are the route (account and setup not done)"),
        ("Canada exposure has a legal automated route", 20, 13,
         "since D-045 Canada is held through NYSE/Nasdaq listings, so it shares the US route (IBKR Canada for US "
         "listings, account and setup not done); TSX orders by API stay blocked [2][3]"),
        ("Capacity: largest order < 1% of 20-day dollar volume at $100k", 10,
         10 if adv_ok and adv_ok[100_000] < 0.01 else 0,
         ", ".join(f"${k:,}: {v:.3%}" for k, v in adv_ok.items()) if adv_ok else "not measurable from this run"),
        ("Pre-registered live test with a drawdown limit", 5, 5, "limits fixed in config.yaml before Day 1"),
    ]
    score = sum(p for _, _, p, _ in items)
    m["readiness_score"] = score
    L += [f"**Score: {score} / 100.** Fixed rubric; points are earned only from the facts in the last column.", "",
          "| Check | Max | Earned | Why |", "|---|---:|---:|---|"]
    L += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in items]
    L += ["",
          "- **Taxes (general information, not advice):** the CRA can treat frequent trading inside a TFSA as carrying "
          "on a business, which makes the gains taxable [4]. Talk to a tax professional before running anything like "
          "this in a registered account.",
          "- **Operational risk:** GitHub Actions cron can start several minutes late or skip under load; Yahoo/TSX data "
          "are ~15 min delayed; a broker outage would leave orders unfilled (the engine re-reconciles every run). "
          "Real money would need a monitored scheduler and paging.",
          "- **What has to be true before risking real money:** a pre-registered live test of at least 60 sessions "
          "(≈3 months) with the same code and limits; at least one strategy that passes DSR > 0.95 and PBO < 0.3; a "
          "live-vs-backtest z above −1 over that period; a maximum drawdown tolerance written down in advance (the "
          "config's −7% weekly halt); and a broker route that is legal for a Canadian resident for every sleeve.",
          "", "Sources: " + " ".join(f"[{i}] {SOURCES[k]}" for i, k in enumerate(("alpaca", "ibkr", "questrade", "tfsa"), 1)), ""]

    # ---------------------------------------------------------------- 6. lessons
    L.append("## 6. Lessons learned (generated from the data)")
    fam: dict[str, float] = {}
    for sc in eq["scope"].unique():
        if not sc.startswith("strategy:"):
            continue
        s = scope(sc)
        f = strat.get(sc.split(":", 1)[1], {}).get("family", "?")
        fam[f] = fam.get(f, 0.0) + float(s["equity_usd"].iloc[-1]) - float(s["equity_usd"].iloc[0])
    if fam:
        ranked = sorted(fam.items(), key=lambda kv: kv[1], reverse=True)
        L.append("- Families by simulated P&L this week (live and shadow books): " +
                 ", ".join(f"{k} {_usd(v)}" for k, v in ranked[:6]) + ".")
        losers = [k for k, v in ranked if v < 0]
        if losers:
            L.append(f"- Lost money this week: {', '.join(losers[:6])}.")
    allb = db.select("backtests")
    if allb:
        bf = pd.DataFrame(allb)
        bf["family"] = bf["strategy_id"].map(lambda s: strat.get(s, {}).get("family", s.split("-")[0]))
        frag = bf.groupby("family")["fragile"].mean().sort_values(ascending=False)
        died = [f for f, v in frag.items() if v >= 0.5]
        if died:
            L.append(f"- Died to costs (≥ half their variants FRAGILE at 2× costs): {', '.join(died[:8])}. These trade often "
                     "enough that the spread decides the result.")
        passed = bf[bf["passed"].astype(bool)]
        L.append(f"- {len(passed)} of {len(bf)} stored backtests passed every gate after "
                 f"{int(db.get_setting('n_trials_total') or 0):,} trials; the DSR bar rises with every trial.")
    reg = _frame(db.select("regime", order="ts.asc"))
    if len(reg):
        wk = reg[(reg["ts"] >= start - pd.Timedelta(days=3)) & (reg["ts"] <= end)]
        labels = wk["label"].value_counts().to_dict() if len(wk) else {reg["label"].iloc[-1]: 1}
        L.append("- Regime during the week: " + ", ".join(f"{k} ({v} reading{'s' if v > 1 else ''})" for k, v in labels.items())
                 + f". At RISK-OFF the allocator scales exposure to {cfg['allocator']['regime_scale']['RISK-OFF']:.0%}, "
                 "which caps both gains and losses.")
    L += ["", "_Paper trading only. Nothing here is investment, tax or legal advice._"]
    return "\n".join(L), m


def write_verdict(ctx, sess: list[pd.Timestamp], md=None, title: str = "FINAL VERDICT") -> None:
    md_text, metrics = build_verdict(ctx, sess, md, title)
    clean = {k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in metrics.items()}
    ctx.db.upsert("final_report", {"date": str(pd.Timestamp(sess[-1]).date()), "markdown": md_text, "metrics": clean,
                                   "created_at": ctx.now}, "date")
    ctx.log.info("report", f"{title.capitalize()} written (readiness {metrics.get('readiness_score')}/100)")
