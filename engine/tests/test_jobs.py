"""Milestone 6: end-to-end trade runs (MemoryDB + FakeAlpaca + synthetic data; Alpaca-only since D-045), kill switch,
research run storage/review and the daily report. No network."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from test_strategies import real_meta_market

import jobs.market_snapshot as snap
from jobs import kill, research_run, trade_run
from jobs.common import finish, make_ctx
from jobs.fakes import FakeAlpaca
from jobs.trade_run import Deps, SafetyStop
from quant.db.client import MemoryDB
from quant.reports.daily import build_daily_report
from quant.strategies.library import FAMILIES
from quant.strategies.registry import to_spec

PANEL_END = "2026-12-11"


@pytest.fixture(scope="module")
def panel():
    md = real_meta_market(n_days=700, seed=21)
    idx = pd.bdate_range(end=PANEL_END, periods=len(md.dates))
    for f in ("open", "high", "low", "close", "volume", "close_raw", "aux", "macro"):
        getattr(md, f).index = idx
    md._px_cache.clear()
    return md


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never touch the network, even when a developer's .env holds real Alpaca keys: no live
    monitor snapshot and no 15-minute bar download (CI has no keys, so local runs must match it)."""
    monkeypatch.setattr(snap, "monitor_snapshot", lambda ctx: 0)
    monkeypatch.setattr(research_run, "load_bars15", lambda ctx, refresh=True: None)


def _baseline():
    fam = FAMILIES["inverse_vol"]
    params, uni = fam.defaults[0]
    return fam.make(dict(params), list(uni))


class World:
    """Mutable fake market: the deps read prices and quote times from here."""

    def __init__(self, md, cash=100_000.0):
        self.md = md
        self.last = {s: float(md.close[s].dropna().iloc[-1]) for s in md.symbols}
        self.alpaca = FakeAlpaca(cash, {s: p for s, p in self.last.items() if not s.endswith(".TO")})
        self.now = None

    def quotes(self, symbols, lag_min):
        rows = {s: {"last": self.last[s], "quote_ts": self.now - pd.Timedelta(minutes=lag_min)}
                for s in symbols if s in self.last}
        return pd.DataFrame.from_dict(rows, orient="index", columns=["last", "quote_ts"])

    def deps(self) -> Deps:
        return Deps(self.alpaca, lambda: self.md, lambda s: self.quotes(s, 1), lambda s: self.quotes(s, 16),
                    lambda s, n: pd.DataFrame(), lambda: (1.40, "test"), lambda s: {}, lambda s: pd.DataFrame())


def _ctx(db, now):
    return make_ctx("trade", "T", dry=True, now=pd.Timestamp(now, tz="UTC"), db=db)


def _seed_live(db, s, vol=0.006):
    db.upsert("strategies", {"strategy_id": s.id, "spec": to_spec(s), "metrics": {"oos_vol_daily": vol},
                             "name": s.name, "family": s.family}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "live", "reason": "test"}, "strategy_id")


def _run(db, world, now):
    world.now = pd.Timestamp(now, tz="UTC")
    ctx = _ctx(db, now)
    return ctx, trade_run.run(ctx, world.deps())


def test_first_run_equity_check_stops_and_disables_trading(panel):
    db, w = MemoryDB(), World(panel, cash=50_000)
    with pytest.raises(SafetyStop):
        _run(db, w, "2026-12-14 15:07")
    assert db.get_setting("TRADING_ENABLED") is False
    assert w.alpaca.orders == {}


def test_closed_markets_exit_fast(panel):
    db, w = MemoryDB(), World(panel)
    _, out = _run(db, w, "2026-12-12 15:07")  # Saturday
    assert out["status"] == "skipped"
    _, out = _run(db, w, "2026-12-14 13:22")  # 08:22 ET: more than 30 min before the open
    assert out["status"] == "skipped"
    assert db.select("orders") == [] and db.get_setting("first_run_checked") is None


def test_trade_run_end_to_end(panel):
    db, w = MemoryDB(), World(panel)
    s = _baseline()
    _seed_live(db, s)
    ctx, out = _run(db, w, "2026-12-14 15:07")  # Monday 10:07 ET, NYSE open
    assert out["status"] == "ok" and out["live"] == 1

    # D-045: no sleeve transfer and no TSX sim; the whole book is the Alpaca paper account
    assert db.select("sleeve_transfers") == [] and db.get_setting("ledger_initialized") is True
    assert db.get_setting("first_run_checked")["equity"] == pytest.approx(100_000)
    orders = db.select("orders")
    assert orders and all(o["broker"] == "alpaca" for o in orders) and all(o["side"] == "buy" for o in orders)
    assert all(o["client_order_id"].startswith(ctx.run_id) for o in orders)
    assert "EWC" in w.alpaca.pos  # Canada through its NYSE listing
    # every order carries a written reason
    expl = db.select("trade_explanations")
    assert {e["client_order_id"] for e in expl} == {o["client_order_id"] for o in orders}
    assert all(s.hypothesis in e["rationale_text"] for e in expl)
    assert all(o["status"] == "filled" for o in orders)
    # the book is the Alpaca account, to the cent
    total = out["equity_usd"]
    assert total == pytest.approx(float(w.alpaca.account()["equity"]), abs=0.01)
    # one live strategy: ≤ 30% of the book (× regime scale), and no single ETF above 25%
    invested = sum(float(p["market_value"]) for p in w.alpaca.positions().values())
    assert invested <= 0.30 * total + 1
    eq = db.select("equity_curve")
    assert {r["scope"] for r in eq} >= {"total", "us", f"strategy:{s.id}"} and "ca" not in {r["scope"] for r in eq}
    n_alpaca = len(w.alpaca.orders)

    # rerun of the same slot (GitHub re-run): same run id, nothing new submitted
    _run(db, w, "2026-12-14 15:12")
    assert len(w.alpaca.orders) == n_alpaca
    _, out2 = _run(db, w, "2026-12-14 15:37")
    led = db.get_setting("ledger")
    assert led["reserved_usd"] == 0 and led["ca_cash_cad"] == 0 and not db.get_setting("ca_positions")
    books = {(r["strategy_id"], r["sleeve"]): r["state"] for r in db.select("virtual_books")}
    us_book = books[(s.id, "US")]["qty"]
    real = {k: float(v["qty"]) for k, v in w.alpaca.positions().items()}
    assert {k: v for k, v in us_book.items() if v} == real
    assert len(w.alpaca.orders) == n_alpaca  # inside the rebalance band: no churn
    assert db.get_setting("reconcile_mismatch_runs") == 0
    assert db.select("risk_metrics") and db.select("market_snapshots") and db.select("heartbeats")
    votes = [e for e in db.select("events_log") if e["category"] == "regime"]
    assert votes and "SPY_vs_ma200_pct" in votes[-1]["payload"] and "votes" in votes[-1]["payload"]  # D-067


def test_retired_tsx_sleeve_is_cleared_so_the_book_matches_alpaca(panel):
    """D-045: a ledger left over from the TSX days (reserve, CA cash, CA positions, CA books) is
    cleared on the next run, so the reported book equals the Alpaca account."""
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    db.set_setting("first_run_checked", {"ts": "2026-12-11", "equity": 100_000})
    db.set_setting("ledger_initialized", True)
    db.set_setting("ledger", {"reserved_usd": 30_000.0, "ca_cash_cad": 35_849.86})
    db.set_setting("ca_positions", {"XIU.TO": {"qty": 31.0, "avg_cost": 52.05}})
    db.upsert("virtual_books", {"strategy_id": "old-ca", "sleeve": "CA", "updated_at": "2026-12-11",
                                "state": {"strategy_id": "old-ca", "sleeve": "CA", "cash": -1613.6, "qty": {"XIU.TO": 31.0},
                                          "avg_cost": {"XIU.TO": 52.05}, "realized": 0.0, "fees": 0.0, "shadow": False}},
              "strategy_id,sleeve")
    _, out = _run(db, w, "2026-12-14 15:07")
    assert db.get_setting("ledger") == {"reserved_usd": 0.0, "ca_cash_cad": 0.0}
    assert db.get_setting("ca_positions") == {}
    ca = [r for r in db.select("virtual_books") if r["sleeve"] == "CA"]
    assert ca and all(not r["state"]["qty"] and r["state"]["cash"] == 0 for r in ca)
    assert out["equity_usd"] == pytest.approx(float(w.alpaca.account()["equity"]), abs=0.01)
    assert any(e["category"] == "ledger" and "D-045" in e["message"] for e in db.select("events_log"))
    assert not [o for o in db.select("orders") if o["broker"] == "tsx_sim"]


def test_daily_kill_switch_flattens_and_halts_until_next_session(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    _run(db, w, "2026-12-14 15:07")
    _run(db, w, "2026-12-14 15:37")
    assert w.alpaca.pos
    # yesterday's close was 4% higher than today: a −4% day
    db.insert("equity_curve", {"ts": pd.Timestamp("2026-12-14 21:00", tz="UTC"), "scope": "total",
                               "equity_usd": 104_000.0})
    _, out = _run(db, w, "2026-12-15 15:07")
    assert w.alpaca.closed_all == 1 and not w.alpaca.pos
    hu = pd.Timestamp(db.get_setting("halt_until"))
    assert hu == pd.Timestamp("2026-12-16 14:30", tz="UTC")
    assert db.get_setting("TRADING_ENABLED") is not False
    assert any(e["level"] == "CRITICAL" and e["category"] == "kill_switch" for e in db.select("events_log"))
    assert not [o for o in db.select("orders") if o["broker"] == "tsx_sim"]  # Alpaca-only (D-045)
    # later the same day: still halted, no new orders
    n = len(w.alpaca.orders)
    _run(db, w, "2026-12-15 16:07")
    assert len(w.alpaca.orders) == n


def test_weekly_kill_switch_needs_kai(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    db.insert("equity_curve", {"ts": pd.Timestamp("2026-12-11 21:00", tz="UTC"), "scope": "total",
                               "equity_usd": 110_000.0})
    _run(db, w, "2026-12-14 15:07")
    assert db.get_setting("TRADING_ENABLED") is False
    assert not w.alpaca.pos


def test_manual_kill_job(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    _run(db, w, "2026-12-14 15:07")
    _run(db, w, "2026-12-14 15:37")
    ctx = _ctx(db, "2026-12-14 15:45")
    kill.run(ctx, w.alpaca)
    assert db.get_setting("TRADING_ENABLED") is False and not w.alpaca.pos
    _, out = _run(db, w, "2026-12-14 15:52")
    assert out["orders"] == 0


def test_research_run_stores_and_reviews(panel, monkeypatch):
    from jobs import research_run

    db = MemoryDB()
    ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp("2026-12-12 15:13", tz="UTC"), db=db)
    out = research_run.run(ctx, budget=12, optuna_trials=2, md=panel, bars15=None)
    assert out["candidates"] > 0 and db.get_setting("n_trials_total") == out["n_trials_total"]
    strategies = db.select("strategies")
    backtests = db.select("backtests")
    assert len(strategies) == out["candidates"] and len(backtests) == out["candidates"]
    assert all(b["passed"] or b["rejection_reason"] for b in backtests)
    status = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    assert sum(v == "live" for v in status.values()) >= 1  # passed strategies, or the baseline fallback
    assert all(r["reason"] for r in db.select("strategy_status"))
    # every seated strategy has its backtest equity stored, the baseline included (even if nothing passes)
    with_eq = {r["strategy_id"] for r in db.select("backtest_equity")}
    seated = {k for k, v in status.items() if v in ("live", "probation", "shadow")}
    assert seated and seated <= with_eq
    assert len(db.select("instruments")) == 127 and db.select("macro_series")
    rpt = db.select("daily_reports")
    assert rpt and "DAILY REPORT" in rpt[0]["markdown"] and "Trials counted" in rpt[0]["markdown"]
    # the strategies research stored can be traded by the next trade run
    w = World(panel)
    _, tr = _run(db, w, "2026-12-14 15:07")
    # shadow seats go only to screen passes (D-033), so how many there are depends on the synthetic data;
    # the trade run must simulate exactly the seats the review assigned
    n_shadow = sum(v == "shadow" for v in status.values())
    assert tr["status"] == "ok" and tr["live"] >= 1 and tr["shadow"] == n_shadow
    md_, m = build_daily_report(_ctx(db, "2026-12-14 21:30"))
    assert m["orders"] > 0 and "## Trading" in md_


def test_live_test_window_gate(panel):
    from jobs.window import checkpoints, due_checkpoint, finished, in_window, is_last_session, test_sessions

    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    cfg = _ctx(db, "2026-12-11 15:07").cfg
    # the live setup (D-052): trading resumes Dec 22, and Dec 21 alone is skipped
    assert not in_window(cfg, {}, pd.Timestamp("2026-12-21 15:07", tz="UTC"))
    assert in_window(cfg, {}, pd.Timestamp("2026-12-22 15:07", tz="UTC"))
    # the rest pins a longer pause so it doesn't depend on the current calendar
    cfg = {**cfg, "test_window": {**cfg["test_window"], "pauses": [["2026-12-19", "2027-01-03"]]}}
    # continuous (D-033): Dec 14-18, then the holiday pause, then from Jan 4; never "finished" while open-ended
    sess = test_sessions(cfg, {})
    assert [d.day for d in sess[:6]] == [14, 15, 16, 17, 18, 4] and sess[5] == pd.Timestamp("2027-01-04")
    assert is_last_session(cfg, {}, pd.Timestamp("2026-12-18 15:07", tz="UTC"))  # last before the pause
    assert not is_last_session(cfg, {}, pd.Timestamp("2026-12-17 15:07", tz="UTC"))
    assert not finished(cfg, {}, pd.Timestamp("2027-03-01 21:00", tz="UTC"))
    assert not in_window(cfg, {}, pd.Timestamp("2026-12-22 15:07", tz="UTC"))  # paused
    assert in_window(cfg, {}, pd.Timestamp("2027-01-04 15:07", tz="UTC"))
    cps = checkpoints(cfg, {})
    assert cps[0] == pd.Timestamp("2026-12-18") and cps[1] == pd.Timestamp("2027-01-08")  # then every Friday
    assert due_checkpoint(cfg, {}, pd.Timestamp("2026-12-18 22:13", tz="UTC")) == (1, pd.Timestamp("2026-12-18"))
    assert due_checkpoint(cfg, {}, pd.Timestamp("2026-12-18 20:00", tz="UTC")) is None
    # a Friday start (D-034): no one-session verdict; the first checkpoint needs N sessions
    fri = {"test_start_date": "2026-12-11"}
    s_fri = test_sessions(cfg, fri)
    assert [d.day for d in s_fri[:7]] == [11, 14, 15, 16, 17, 18, 4]
    assert checkpoints(cfg, fri)[:2] == [pd.Timestamp("2026-12-18"), pd.Timestamp("2027-01-08")]
    assert in_window(cfg, fri, pd.Timestamp("2026-12-11 15:07", tz="UTC"))
    assert not in_window(cfg, {}, pd.Timestamp("2026-12-11 15:07", tz="UTC"))
    # an end date makes it finite again
    st_end = {"test_end_date": "2027-03-31"}
    assert finished(cfg, st_end, pd.Timestamp("2027-03-31 21:00", tz="UTC"))
    assert is_last_session(cfg, st_end, pd.Timestamp("2027-03-31 15:07", tz="UTC"))
    # fixed mode keeps the original five-session behaviour
    fx = {"test_mode": "fixed"}
    assert [d.day for d in test_sessions(cfg, fx)] == [14, 15, 16, 17, 18]
    assert not finished(cfg, fx, pd.Timestamp("2026-12-18 20:59", tz="UTC"))
    assert finished(cfg, fx, pd.Timestamp("2026-12-18 21:00", tz="UTC"))
    assert in_window(cfg, {"test_start_date": "2026-12-11", "test_trading_days": 1}, pd.Timestamp("2026-12-11 15:07", tz="UTC"))
    # Friday Dec 11 is before the test: a real (non-dry) run exits without touching the broker
    w.now = pd.Timestamp("2026-12-11 15:07", tz="UTC")
    out = trade_run.run(_ctx(db, "2026-12-11 15:07"), w.deps(), enforce_window=True)
    assert out == {"status": "skipped", "reason": "outside test window"} and w.alpaca.orders == {}
    w.now = pd.Timestamp("2026-12-14 15:07", tz="UTC")
    assert trade_run.run(_ctx(db, "2026-12-14 15:07"), w.deps(), enforce_window=True)["status"] == "ok"


def test_post_close_run_is_bookkeeping_only(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    _run(db, w, "2026-12-14 15:07")
    n = len(w.alpaca.orders)
    _, out = _run(db, w, "2026-12-14 21:07")  # 16:07 ET: after the close
    assert out["status"] == "ok" and out["orders"] == 0 and len(w.alpaca.orders) == n
    assert any(r["ts"] == "2026-12-14T21:07:00+00:00" for r in db.select("equity_curve", eq={"scope": "total"}))
    _, out = _run(db, w, "2026-12-14 21:52")  # long after: skipped
    assert out["status"] == "skipped"


def test_actions_minutes_projection():
    from jobs.common import log_actions_minutes

    db = MemoryDB()
    now = pd.Timestamp("2026-12-11 00:00", tz="UTC")  # 10 days elapsed
    log_actions_minutes(db, 0.2, now)  # a skipped run still bills a whole minute
    row = log_actions_minutes(db, 2.5, now)
    assert row["minutes_used"] == 4 and row["projected"] == pytest.approx(4 / 10 * 31, abs=0.1)


def test_public_repo_has_no_minutes_budget_and_private_lab_steps_aside(monkeypatch):
    from jobs import research_run
    from jobs.common import research_depth

    db = MemoryDB()
    month = pd.Timestamp.now(tz="UTC").strftime("%Y-%m")
    db.upsert("actions_usage", {"month": month, "minutes_used": 2500, "projected": 3000}, "month")
    ctx = make_ctx("lab", "L", dry=True, db=db)
    monkeypatch.setenv("REPO_PRIVATE", "false")
    assert research_depth(ctx) == 1.0  # standard runners are free on public repos
    for private in ("true", ""):  # unknown visibility counts as private
        monkeypatch.setenv("REPO_PRIVATE", private)
        assert research_depth(ctx) == pytest.approx(0.5)
    monkeypatch.setattr(research_run, "make_ctx", lambda *a, **k: ctx)
    monkeypatch.setattr(research_run, "run", lambda *a, **k: pytest.fail("lab should not run"))
    assert research_run.main(["--lab", "--dry"]) == 0
    assert "skipped" in db.select("runs")[0]["summary"]


def test_daily_report_shows_the_pipeline():
    from quant.generator import scoreboard

    db = MemoryDB()
    now = "2026-12-15 21:30"
    for sid, st, since in (("a", "live", "2026-12-14"), ("b", "probation", "2026-12-15"), ("c", "shadow", "2026-12-15"),
                           ("d", "cut", "2026-12-15 16:07"), ("e", "retired", "2026-12-14")):
        db.upsert("strategy_status", {"strategy_id": sid, "status": st, "since": since, "reason": f"why {sid}"}, "strategy_id")
    cfg = _ctx(db, now).cfg
    scores = scoreboard.update({}, [("gen:momentum", "graduated"), ("gen:meanrev", "cut")], cfg)
    scoreboard.save(db, scores)
    md_, m = build_daily_report(_ctx(db, now))
    assert m["pipeline"] == {"shadow": 1, "probation": 1, "live": 1, "cut": 1, "retired": 1}
    assert "## Pipeline" in md_ and "Risk officer cut d: why d" in md_ and "probation at 25% weight" in md_
    assert m["scoreboard_top"][0] == "gen:momentum"


def test_daily_report_leaves_shadow_pnl_out_of_a_new_capital_holder():
    """D-063: a strategy that took capital after the close showed its simulated day as real money (Dec 22)."""
    db = MemoryDB()
    sid = "pick"
    db.upsert("strategies", {"strategy_id": sid, "name": "Pick", "hypothesis": "Rule."}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": sid, "status": "live", "since": "2026-12-16 20:53:22+00:00"}, "strategy_id")
    for ts, pnl, alloc in (("2026-12-15 21:07", -250.0, 0.0), ("2026-12-16 20:52", -6.0, 0.0),
                           ("2026-12-16 21:07", -15.0, 12_000.0)):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": f"strategy:{sid}", "equity_usd": pnl,
                                   "alloc_usd": alloc})
    md_, m = build_daily_report(_ctx(db, "2026-12-16 21:30"))
    assert m["strategies"][sid]["day"] == 0 and m["strategies"][sid]["pnl"] == 0 and m["capital_pnl_day"] == 0
    assert "P&L of Pick counts from the moment it got capital" in md_
    # the next days are real; a halt (no allocation for a while) must not restart the count
    for ts, pnl, alloc in (("2026-12-17 15:07", 5.0, 0.0), ("2026-12-17 21:07", 25.0, 12_000.0)):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": f"strategy:{sid}", "equity_usd": pnl,
                                   "alloc_usd": alloc})
    _, m = build_daily_report(_ctx(db, "2026-12-17 21:30"))
    assert m["strategies"][sid]["day"] == 40 and m["strategies"][sid]["pnl"] == 40


def test_daily_report_percent_uses_the_capital_held_during_the_session():
    """D-070: on Dec 30 the regime cut the allocation after the close, and the day's loss was divided by the smaller number."""
    db, sid = MemoryDB(), "pick"
    db.upsert("strategies", {"strategy_id": sid, "name": "Pick", "hypothesis": "Rule."}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": sid, "status": "live", "since": "2026-12-15 14:00:00+00:00"}, "strategy_id")
    for ts, pnl, alloc in (("2026-12-15 21:07", 0.0, 30_000.0), ("2026-12-16 20:52", -290.0, 30_000.0),
                           ("2026-12-16 21:07", -300.0, 22_500.0)):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": f"strategy:{sid}", "equity_usd": pnl,
                                   "alloc_usd": alloc})
    md_, _ = build_daily_report(_ctx(db, "2026-12-16 21:30"))
    assert "(-1.00%)" in md_ and "(-1.33%)" not in md_


def test_daily_report_says_eligible_only_once_the_sessions_are_done():
    """The Dec 25 report called shadows with 9 of the 10 sessions needed "eligible"."""
    db = MemoryDB()
    db.upsert("strategies", {"strategy_id": "s", "name": "Seat", "hypothesis": "Rule."}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": "s", "status": "shadow", "since": "2026-12-01"}, "strategy_id")
    days = pd.bdate_range("2026-12-01", periods=10)
    for d in days[:9]:
        db.insert("equity_curve", {"ts": d.tz_localize("UTC") + pd.Timedelta("21h"), "scope": "strategy:s",
                                   "equity_usd": 0.0, "alloc_usd": 0.0})
    md_, _ = build_daily_report(_ctx(db, "2026-12-14 21:30"))
    assert "Seat: 9 shadow sessions; close to a probation review" in md_
    db.insert("equity_curve", {"ts": days[9].tz_localize("UTC") + pd.Timedelta("21h"), "scope": "strategy:s",
                               "equity_usd": 0.0, "alloc_usd": 0.0})
    md_, _ = build_daily_report(_ctx(db, "2026-12-14 21:30"))
    assert "Seat: 10 shadow sessions; eligible for probation review" in md_


def test_risk_record_of_a_new_capital_holder_has_no_simulated_pnl():
    """D-068: the live record starts with real money. Simulated P&L before the seat is left out, a real loss on the
    seat day is not, and a graduation from probation keeps the old behaviour."""
    from jobs.common import capital_returns, forward_returns
    from quant.allocator.lifecycle import StrategyState, stage_returns

    db, sid = MemoryDB(), "pick"
    cfg = _ctx(db, "2026-12-17 21:30").cfg

    def mark(ts, pnl, alloc):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": f"strategy:{sid}", "equity_usd": pnl,
                                   "alloc_usd": alloc})

    def record(since, previous="shadow"):
        row = {"status": "live", "since": since, "previous": previous}
        st = StrategyState("live", pd.Timestamp(since), forward_returns(db, cfg, sid), capital=capital_returns(db, cfg, sid, row))
        return {str(k.date()): round(v, 6) for k, v in stage_returns(st).items()}

    late = "2026-12-15 20:53:22+00:00"
    mark("2026-12-14 21:07", -250.0, 0.0)
    mark("2026-12-15 20:52", -6.0, 0.0)
    assert record(late) == {}                                # no mark with capital yet
    mark("2026-12-15 21:07", -15.0, 30_000.0)
    assert record(late) == {}                                # one mark: nothing real happened that day
    mark("2026-12-16 15:07", 0.0, 0.0)                       # a halt is still real
    mark("2026-12-16 21:07", -615.0, 30_000.0)
    mark("2026-12-17 21:07", -315.0, 30_000.0)
    assert record(late) == {"2026-12-16": -0.02, "2026-12-17": 0.01}
    # a seat taken earlier on a day with later marks: the real part of that day counts, losses included
    early = "2026-12-16 15:00:00+00:00"
    db2 = [r for r in db.select("equity_curve")]
    db.delete("equity_curve", {"scope": f"strategy:{sid}"})
    for r in db2[:3]:
        db.insert("equity_curve", {**r, "alloc_usd": 0.0})
    mark("2026-12-16 15:07", -100.0, 30_000.0)
    mark("2026-12-16 21:07", -1_000.0, 30_000.0)
    assert record(early) == {"2026-12-16": -0.03}
    assert capital_returns(db, cfg, sid, {"status": "live", "since": early, "previous": "probation"}) is None
    assert capital_returns(db, cfg, sid, {"status": "shadow", "since": early, "previous": "candidate"}) is None


def test_daily_report_lists_strategies_trades_and_next_session():
    """D-040: every seated strategy with a TL;DR and its P&L, every real and simulated trade, and what to
    watch next session (Thu Dec 17 → Fri Dec 18: checkpoint, last session before the pause, events)."""
    from quant.reports.daily import tldr

    db = MemoryDB()
    now = "2026-12-17 21:30"
    for sid, st, name, hyp in (
            ("base", "live", "Inverse-vol baseline", "Hold a basket sized by inverse volatility. Rationale: risk parity "
                                                     "diversifies. Second sentence."),
            ("pp", "shadow", "Pairs KO/PEP", "Buy the laggard of KO/PEP when the spread z < -2. Rationale: they share "
                                             "drivers, so gaps close.")):
        db.upsert("strategies", {"strategy_id": sid, "name": name, "hypothesis": hyp,
                                 "metrics": {"oos_sharpe": 0.7, "oos_max_dd": 0.18}}, "strategy_id")
        db.upsert("strategy_status", {"strategy_id": sid, "status": st, "since": "2026-12-11"}, "strategy_id")
    for ts, sid, pnl in (("2026-12-16 21:07", "base", 100.0), ("2026-12-17 21:07", "base", 40.0),
                         ("2026-12-16 21:07", "pp", 0.0), ("2026-12-17 21:07", "pp", 75.5)):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": f"strategy:{sid}", "equity_usd": pnl,
                                   "alloc_usd": 70_000.0 if sid == "base" else None})
    for ts, eq in (("2026-12-16 21:07", 100_500.0), ("2026-12-17 21:07", 100_300.0)):
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": "total", "equity_usd": eq})
    t = pd.Timestamp("2026-12-17 15:07", tz="UTC")
    db.upsert("orders", {"client_order_id": "r1-base-SPY-buy", "broker": "alpaca", "symbol": "SPY", "side": "buy",
                         "qty": 3, "status": "filled", "submitted_at": t, "parts": {"base": 3}}, "client_order_id")
    db.insert("fills", {"client_order_id": "r1-base-SPY-buy", "ts": t, "qty": 3, "price": 600.5, "slippage_bps": 2.0})
    db.insert("trade_explanations", {"client_order_id": "r1-base-SPY-buy", "strategy_id": "base", "ts": t,
                                     "rationale_text": "Baseline wants to buy 3 SPY: target 20%. Why: long text"})
    db.insert("orders", {"client_order_id": "old", "broker": "alpaca", "symbol": "TLT", "side": "buy", "qty": 1,
                         "submitted_at": pd.Timestamp("2026-12-16 15:07", tz="UTC"), "parts": {"base": 1}})
    db.insert("shadow_trades", [{"ts": t, "strategy_id": "pp", "sleeve": "US", "symbol": "KO", "qty": 40,
                                 "price": 70.1, "currency": "USD"},
                                {"ts": t, "strategy_id": "pp", "sleeve": "US", "symbol": "PEP", "qty": -10,
                                 "price": 150.2, "currency": "USD"}])
    md_, m = build_daily_report(_ctx(db, now))

    assert m["orders"] == 1 and m["fills"] == 1 and m["shadow_trades"] == 2  # yesterday's TLT order excluded
    assert "## TL;DR" in md_ and "## Strategies (2 seated)" in md_ and "## Watch next session" in md_
    assert "| Inverse-vol baseline | LIVE | −$60.00" in md_                    # 40 − 100
    assert "Pairs KO/PEP | SHADOW ($0, simulated) | +$75.50" in md_
    assert "Buy the laggard of KO/PEP when the spread z < -2. *Why:* they share drivers, so gaps close." in md_
    assert "| BUY | 3 | SPY | 3 @ 600.50 | filled | Inverse-vol baseline |" in md_
    assert "SPY: Baseline wants to buy 3 SPY: target 20%." in md_ and "long text" not in md_
    assert "Pairs KO/PEP (2): BUY 40 KO @ 70.10; SELL 10 PEP @ 150.20" in md_
    assert "Best today: Pairs KO/PEP +$75.50" in md_
    assert m["next_session"] == "2026-12-18"
    assert "last session before a break" in md_ and "Checkpoint 1" in md_
    assert "US PPI" not in md_ and "Fri Dec 18" in md_
    assert m["total_day_usd"] == pytest.approx(-200.0)
    assert tldr("Rule only.") == ("Rule only.", "") and tldr(None) == ("", "")
    assert tldr("Generated variant. ENTER x. Why it might work: Flows recur. Trends persist.") == \
        ("Generated variant. ENTER x.", "Flows recur.")


def test_shadow_fills_are_recorded(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    params, uni = FAMILIES["tsmom"].defaults[0]
    s = FAMILIES["tsmom"].make(dict(params), list(uni))
    db.upsert("strategies", {"strategy_id": s.id, "spec": to_spec(s), "metrics": {}, "name": s.name,
                             "family": s.family}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "shadow", "reason": "test"}, "strategy_id")
    _run(db, w, "2026-12-14 15:07")
    rows = db.select("shadow_trades")
    assert rows and {r["strategy_id"] for r in rows} == {s.id}
    assert all(r["qty"] != 0 and r["price"] > 0 and r["currency"] in ("USD", "CAD") for r in rows)
    # small price moves next run: the rebalance band and minimum order apply to shadow books too, so no
    # single-share churn (as seen on AAPL on Dec 14)
    w.last = {k: v * 1.02 for k, v in w.last.items()}
    w.alpaca.prices.update({k: v for k, v in w.last.items() if not k.endswith(".TO")})
    _run(db, w, "2026-12-14 15:22")
    assert len(db.select("shadow_trades")) == len(rows)


def test_final_verdict_after_five_sessions(panel):
    """Milestone 9: run the whole five-session test week, then the template verdict (SPEC §12)."""
    import numpy as np

    from quant.reports.final import write_verdict
    from quant.reports.verdict import maybe_write_verdict

    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    rng = np.random.default_rng(7)
    for day in (14, 15, 16, 17, 18):
        for hm in ("14:37", "15:07", "15:37", "18:07", "21:07"):
            w.last = {k: v * float(np.exp(rng.normal(0, 0.004))) for k, v in w.last.items()}
            w.alpaca.prices.update({k: v for k, v in w.last.items() if not k.endswith(".TO")})
            ctx, out = _run(db, w, f"2026-12-{day} {hm}")
            finish(ctx, out["status"], summary=out)
    def rctx(now):  # the verdict is written at the end of a research run
        return make_ctx("research", "R", dry=True, now=pd.Timestamp(now, tz="UTC"), db=db)

    before = rctx("2026-12-18 20:30")
    assert maybe_write_verdict(before) is False and db.select("final_report") == []

    ctx = rctx("2026-12-18 22:13")
    assert maybe_write_verdict(ctx, panel) is True
    rows = db.select("final_report")
    assert len(rows) == 1
    md_ = rows[0]["markdown"]
    for heading in ("CHECKPOINT 1 VERDICT", "## 1.", "## 2.", "## 3.", "## 4.", "## 5.", "## 6."):
        assert heading in md_, heading
    assert "NOT MEANINGFUL" in md_ and "Score:" in md_ and "SPY" in md_
    assert "100% of 25 runs" in md_ and "Does this week prove anything? No." in md_
    # once written, the checkpoint isn't rewritten; an explicit rewrite replaces the row instead of adding one
    assert maybe_write_verdict(rctx("2026-12-19 15:13"), panel) is False
    write_verdict(ctx, [pd.Timestamp(f"2026-12-{d}") for d in (14, 15, 16, 17, 18)], panel)
    assert len(db.select("final_report")) == 1


# ---- D-033: lifecycle in the trade run ---------------------------------------------------------------
def _seed(db, s, status="live", vol=0.006, max_dd=0.04, mean=0.0005, since="2026-12-14 14:00"):
    db.upsert("strategies", {"strategy_id": s.id, "spec": to_spec(s), "name": s.name, "family": s.family,
                             "metrics": {"oos_vol_daily": vol, "oos_max_dd": max_dd, "oos_mean_daily": mean}},
              "strategy_id")
    db.upsert("strategy_status", {"strategy_id": s.id, "status": status, "reason": "test",
                                  "since": pd.Timestamp(since, tz="UTC")}, "strategy_id")


def _shock(w, f):
    w.last = {k: v * f for k, v in w.last.items()}
    w.alpaca.prices.update({k: v for k, v in w.last.items() if not k.endswith(".TO")})


def test_risk_officer_cuts_intraday_and_winds_down(panel):
    db, w = MemoryDB(), World(panel)
    s = _baseline()
    _seed(db, s)
    _run(db, w, "2026-12-14 15:07")
    assert w.alpaca.positions()
    _shock(w, 0.90)  # a 10% drop in everything it holds
    _run(db, w, "2026-12-15 15:07")  # records the loss
    assert db.select("strategy_status")[0]["status"] == "live"
    n = len(w.alpaca.orders)
    _, out = _run(db, w, "2026-12-15 15:22")  # the risk officer sees it and cuts, then the shares are sold
    row = db.select("strategy_status")[0]
    assert row["status"] == "cut" and row["reason"].startswith("risk officer: drawdown")
    assert out["cut"] == [s.id] and s.id in out["winding_down"]
    new = list(w.alpaca.orders.values())[n:]
    assert new and all(o["side"] == "sell" for o in new)
    assert w.alpaca.positions() == {}
    expl = [e for e in db.select("trade_explanations") if e["client_order_id"] in {o["client_order_id"] for o in new}]
    assert expl and all("winding down" in e["rationale_text"] for e in expl)
    assert any(e["category"] == "risk_officer" for e in db.select("events_log"))
    # CA sim sells are pending until the next observed quote, then the book is flat and nothing more is sold
    _run(db, w, "2026-12-15 15:37")
    _run(db, w, "2026-12-15 15:52")
    books = [r for r in db.select("virtual_books") if r["strategy_id"] == s.id]
    assert all(not any(r["state"]["qty"].values()) for r in books)


def test_probation_trades_a_quarter_and_drops_simulated_shares(panel):
    db, w = MemoryDB(), World(panel)
    s = _baseline()
    _seed(db, s, status="shadow")
    _, out = _run(db, w, "2026-12-14 15:07")
    assert out["shadow"] == 1 and w.alpaca.positions() == {}  # shadow: simulated only
    sim = {r["sleeve"]: r["state"] for r in db.select("virtual_books") if r["strategy_id"] == s.id}
    assert sim["US"]["shadow"] and sim["US"]["qty"]
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "probation", "since": pd.Timestamp("2026-12-14 15:30", tz="UTC"),
                                  "reason": "test"}, "strategy_id")
    _, out = _run(db, w, "2026-12-14 15:37")
    assert out["probation"] == 1
    total = out["equity_usd"]
    a = db.get_setting("ledger")
    assert a is not None
    invested = sum(float(p["market_value"]) for p in w.alpaca.positions().values())
    cfg = _ctx(db, "2026-12-14 15:37").cfg
    full = cfg["allocator"]["max_weight_per_strategy"] * total
    assert 0 < invested <= cfg["pipeline"]["probation_capital"] * full + 1
    books = {(r["strategy_id"], r["sleeve"]): r["state"] for r in db.select("virtual_books")}
    us = books[(s.id, "US")]
    assert not us["shadow"]
    assert {k: v for k, v in us["qty"].items() if v} == {k: float(v["qty"]) for k, v in w.alpaca.positions().items()}
    assert db.get_setting("reconcile_mismatch_runs") == 0


def test_last_session_before_the_pause_goes_flat(panel):
    db, w = MemoryDB(), World(panel)
    _seed(db, _baseline())
    _run(db, w, "2026-12-18 15:07")
    assert w.alpaca.positions()
    _run(db, w, "2026-12-18 20:07")  # 15:07 ET on the last session before the holiday pause
    _run(db, w, "2026-12-18 20:22")
    _run(db, w, "2026-12-18 20:37")
    assert w.alpaca.positions() == {}
    _run(db, w, "2026-12-18 20:52")  # 15:52 ET, past the cls cutoff: must not buy back (bug seen live Dec 18)
    _run(db, w, "2026-12-18 21:07")  # post-close bookkeeping run
    assert w.alpaca.positions() == {}
    assert not any(p["qty"] for p in (db.get_setting("ca_positions") or {}).values())
    expl = db.select("trade_explanations")
    assert any("break in trading" in e["rationale_text"] for e in expl)
    w.now = pd.Timestamp("2026-12-21 15:07", tz="UTC")
    out = trade_run.run(_ctx(db, "2026-12-21 15:07"), w.deps(), enforce_window=True)
    assert out == {"status": "skipped", "reason": "outside test window"}


def test_paused_day_reads_the_account_and_the_report_says_the_book_is_not_marked(panel):
    """Seen live Dec 21: positions held over the pause, but the report said "today +0.00%" from Friday's mark."""
    db, w = MemoryDB(), World(panel)
    _seed(db, _baseline())
    _run(db, w, "2026-12-18 15:07")
    n_orders, n_marks = len(w.alpaca.orders), len(db.select("equity_curve"))
    w.now = pd.Timestamp("2026-12-21 15:07", tz="UTC")
    trade_run.run(_ctx(db, "2026-12-21 15:07"), w.deps(), enforce_window=True)
    assert len(w.alpaca.orders) == n_orders and len(db.select("equity_curve")) == n_marks  # read-only, off-test
    md_, m = build_daily_report(_ctx(db, "2026-12-21 22:13"))
    assert m["mark_date"] == "2026-12-18" and m["total_day"] is None and m["total_day_usd"] is None
    assert m["alpaca_equity"] == float(w.alpaca.account()["equity"])
    assert m["capital_pnl_day"] is None and all(v["day"] is None for v in m["strategies"].values())
    assert "| LIVE | n/a |" in md_ and "today +$0.00" not in md_
    db.insert("events_log", {"ts": pd.Timestamp("2026-12-21 21:07", tz="UTC"), "level": "WARN", "category": "account",
                             "message": "paused account read failed", "payload": {"error": "x"}})
    assert build_daily_report(_ctx(db, "2026-12-21 22:13"))[1]["alpaca_equity"] == m["alpaca_equity"]
    assert "last marked 2026-12-18, not today" in md_ and "Not marked today" in md_ and "today n/a" in md_
    _, live = build_daily_report(_ctx(db, "2026-12-18 22:13"))
    assert "mark_date" not in live and live["total_day"] is not None


def _marks(db, scope, vals, alloc=None):
    for ts, v in vals:
        db.insert("equity_curve", {"ts": pd.Timestamp(ts, tz="UTC"), "scope": scope, "equity_usd": v, "equity_cad": v * 1.4,
                                   "alloc_usd": alloc, "usdcad": 1.4})


def _pause_db():
    """Flat $100k; −$100 on Dec 18; −$2,000 over the pause; +$50 on Jan 4. The live strategy holds all of it."""
    db = MemoryDB()
    _seed(db, _baseline())
    db.set_setting("test_pauses", [["2026-12-19", "2027-01-03"]])
    sid = db.select("strategies")[0]["strategy_id"]
    steps = [("2026-12-17 21:07", 0.0), ("2026-12-18 14:07", 0.0), ("2026-12-18 21:07", -100.0),
             ("2027-01-04 14:07", -2100.0), ("2027-01-04 21:07", -2050.0)]
    _marks(db, "total", [(t, 100_000 + v) for t, v in steps])
    _marks(db, f"strategy:{sid}", steps, alloc=30_000.0)
    for (t, _), spy in zip(steps, (100, 100, 101, 200, 202)):  # SPY doubles over the pause, +1% on each traded day
        for sym in ("SPY", "EWC", "IEF"):
            db.insert("market_snapshots", {"ts": pd.Timestamp(t, tz="UTC"), "symbol": sym, "last": float(spy)})
    return db, sid


def test_pause_pnl_is_left_out_of_every_test_result_but_stays_in_the_account_value(panel):
    from jobs.common import forward_returns
    from quant.reports.final import build_verdict

    db, sid = _pause_db()
    ctx = _ctx(db, "2027-01-04 22:13")
    md_, m = build_daily_report(ctx)
    assert m["total_equity"] == 97_950 and m["total_pause_usd"] == -2000
    assert m["total_day_usd"] == pytest.approx(50) and m["total_since_start_usd"] == pytest.approx(-50)
    assert m["strategies"][sid]["day"] == pytest.approx(50) and m["strategies"][sid]["pnl"] == pytest.approx(-50)
    assert "$97,950.00" in md_ and "Trading pauses moved the account by −$2,000.00" in md_
    r = forward_returns(db, ctx.cfg, sid)
    assert list(r.round(6)) == [round(-100 / 30_000, 6), round(50 / 30_000, 6)]

    sess = [pd.Timestamp(d) for d in ("2026-12-17", "2026-12-18", "2027-01-04")]
    text, v = build_verdict(ctx, sess)
    assert v["total_pnl"] == pytest.approx(-50) and v["account_usd"] == 97_950 and v["pause_usd"] == -2000
    assert v["max_dd"] == pytest.approx(100 / 100_000)
    assert v["benchmarks"]["SPY"] == pytest.approx(1.01 * 1.01 - 1)  # the doubling is skipped for benchmarks too
    assert v["strategies"][0]["pnl"] == pytest.approx(-50) and "left out of every return" in text

    # with the switch off, the pause counts again
    ctx.cfg = {**ctx.cfg, "test_window": {**ctx.cfg["test_window"], "exclude_pause_pnl": False}}
    _, off = build_daily_report(ctx)
    assert off["total_day_usd"] == pytest.approx(-1950) and "total_pause_usd" not in off


def test_regime_margins_agree_with_the_votes(panel):
    from quant.features.regime import regime_components, regime_margins

    comp, gaps = regime_components(panel).iloc[-1], regime_margins(panel)
    for sym, vote in (("SPY", "spy_below_200"), ("EWC", "canada_below_200")):
        assert (gaps[f"{sym}_vs_ma200_pct"] < 0) == bool(comp[vote])
    if "HYG/IEF_vs_ma50_pct" in gaps:
        assert (gaps["HYG/IEF_vs_ma50_pct"] < 0) == bool(comp["credit_weak"])


def test_verdict_credits_only_strategies_that_passed_and_hides_retired_sleeves():
    """D-066: a seat given without passing the tests earned the 'strict validation' points, and the unwound sleeves
    showed money moved between them as a +43% return."""
    from quant.reports.final import build_verdict

    db, sid = _pause_db()
    db.update("strategies", {"family": "high52"}, eq={"strategy_id": sid})
    _marks(db, "us", [("2026-12-17 21:07", 70_000.0), ("2027-01-04 21:07", 100_000.0)])
    db.insert("backtests", {"backtest_id": "b1", "strategy_id": sid, "passed": False, "fragile": False, "metrics": {},
                            "created_at": pd.Timestamp("2026-12-17", tz="UTC")})
    ctx = _ctx(db, "2027-01-04 22:13")
    sess = [pd.Timestamp(d) for d in ("2026-12-17", "2026-12-18", "2027-01-04")]
    text, failed = build_verdict(ctx, sess)
    assert "0 of 1 searched strategy(ies) that held capital passed every gate" in text
    assert "US sleeve (Alpaca paper)" not in text and "us_ret" not in failed
    db.update("backtests", {"passed": True}, eq={"backtest_id": "b1"})
    _, ok = build_verdict(ctx, sess)
    assert ok["readiness_score"] == failed["readiness_score"] + 15


def test_loss_limits_still_see_the_real_account_after_a_pause(panel):
    db, _ = _pause_db()
    k = trade_run._kill_check(_ctx(db, "2027-01-04 14:07"), 90_000.0)
    assert k.action == "halt_weekly" and k.week_return == pytest.approx(90_000 / 99_900 - 1)


def test_exclude_pause_pnl_edge_cases():
    from jobs.window import exclude_pause_pnl

    gap = [(pd.Timestamp("2026-12-19"), pd.Timestamp("2027-01-03"))]
    ts = pd.to_datetime(["2026-12-18 21:07", "2026-12-22 15:00", "2027-01-04 14:07"], utc=True)
    df = exclude_pause_pnl(pd.DataFrame({"ts": ts, "equity_usd": [10.0, 14.0, 13.0]}), gap)
    assert list(df["equity_usd"]) == [10, 10, 10] and list(df["pause_usd"]) == [0, 4, 3]
    late = exclude_pause_pnl(pd.DataFrame({"ts": ts[2:], "equity_usd": [13.0]}), gap)  # started after the pause
    assert list(late["equity_usd"]) == [13] and list(late["pause_usd"]) == [0]
    assert exclude_pause_pnl(pd.DataFrame(), gap).empty


def test_lab_run_records_trials_skips_seen_genomes_and_learns(panel):
    from jobs import research_run

    db = MemoryDB()
    ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp("2026-12-12 15:13", tz="UTC"), db=db)
    research_run.run(ctx, budget=12, optuna_trials=2, md=panel, bars15=None)
    n1 = len(db.select("trials"))
    assert n1 == db.get_setting("n_trials_total") and db.get_setting("family_scores")
    assert all(t["grp"] for t in db.select("trials"))
    lab = make_ctx("lab", "L", dry=True, now=pd.Timestamp("2026-12-12 18:43", tz="UTC"), db=db)
    out = research_run.run(lab, budget=10, md=panel, lab=True)
    trials = db.select("trials")
    assert out["mode"] == "lab" and len(trials) > n1 and db.get_setting("n_trials_total") == len(trials)
    gen = [t["genome_hash"] for t in trials if t["origin"] == "genetic"]
    assert len(gen) == len(set(gen))  # the lab never re-tests a genome
    assert not any(r["status"] in ("live", "probation") and r.get("previous") == "shadow" for r in db.select("strategy_status"))
    scores = db.get_setting("family_scores")
    assert scores and all(0 < v["alpha"] and 0 < v["beta"] for v in scores.values())


def test_shadow_whose_rules_changed_is_retired_and_tested_as_a_new_trial(panel):
    """D-060: results earned under old rules keep no shadow seat; the retest raises the trial count. A strategy
    holding capital is never moved by this."""
    from jobs import research_run
    from quant.backtest.costs import build_cost_model
    from quant.generator.generator import Genome, genome_to_strategy
    from quant.generator.pipeline import ResearchResult
    from quant.strategies.registry import to_spec

    db = MemoryDB()
    ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp("2026-12-12 15:13", tz="UTC"), db=db)
    s = genome_to_strategy(Genome("rule", conds=[("vix", ">", 0.0)], universe="us_sectors", max_pos=3))
    rank = {"kind": "genome", "genome": Genome("rank", rank_key="vix").__dict__}
    seats = {"generated-old": ("shadow", to_spec(s)), "generated-rank": ("shadow", rank), s.id: ("shadow", to_spec(s)),
             "generated-paid": ("live", to_spec(s))}
    for sid, (st, spec) in seats.items():
        db.upsert("strategies", {"strategy_id": sid, "family": "generated", "spec": spec}, "strategy_id")
        db.upsert("strategy_status", {"strategy_id": sid, "status": st, "since": ctx.now, "reason": "x"}, "strategy_id")
    res = ResearchResult([], [], 500, [], [])
    out = research_run.existing_candidates(ctx, panel, build_cost_model(ctx.cfg, panel.meta), None, set(), res)
    status = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    assert status == {"generated-old": "retired", "generated-rank": "retired", s.id: "shadow", "generated-paid": "live"}
    assert res.n_trials == 501 and [t.trial_no for t in res.trials] == [501]
    assert sorted(c.trial_no or 0 for c in out) == [0, 0, 501] and {c.id for c in out} == {s.id}


def test_retested_seats_get_their_own_familys_pbo(cfg):
    """D-068: a re-tested seat is compared with its family's trials (D-011), not with every trial of the night."""
    from jobs.research_run import retest_families
    from quant.generator.evaluate import Candidate, evaluate
    from quant.generator.pipeline import ResearchResult

    idx = pd.bdate_range("2017-01-02", "2024-12-31")
    rng = np.random.default_rng(3)
    fam = pd.DataFrame(rng.normal(0, 0.01, (len(idx), 6)), idx, [f"t{i}" for i in range(6)])
    small = fam[["t0", "t1"]]
    pool = pd.DataFrame(rng.normal(0, 0.01, (len(idx), 12)), idx, [f"t{i}" for i in range(12)])
    res = ResearchResult([], [], 20, [], [], family_returns={"high52": fam, "inverse_vol": small})

    class S:
        id, family, name, params, timeframe = "x", "high52", "x", {}, "1d"

    def cand(family, trial_no=None):
        s = S()
        s.family = family
        r = fam["t0"].rename(None)
        return Candidate(s, "existing", r, r, pd.DataFrame(), None, None, trial_no, family)

    extra = [cand("high52"), cand("inverse_vol"), cand("generated", 21)]
    pools = retest_families(res, extra)
    assert list(pools["generated"].columns) == ["t21"] and "generated" not in res.family_returns
    evaluate(extra, [0.1, 0.2, 0.3], pools, pool, 20, cfg, [])
    scopes = [c.result["pbo_scope"] for c in extra]
    assert scopes == ["family high52 (6 trials)", "all trials", "all trials"]  # under 5 trials: the pool, as D-011 says


def test_email_report_sends_once_per_trading_day(monkeypatch):
    """D-041: the nightly email renders the report, sends it once, and skips weekends and missing secrets."""
    from jobs import email_report
    from quant.reports.email import md_to_html

    db = MemoryDB()
    db.upsert("daily_reports", {"date": "2026-12-15", "markdown": "# T\n\n## TL;DR\n- **a** *b*\n  - c\n\n| x | y |\n|---|---|\n| 1 | 2 |",
                                "metrics": {"total_equity": 99530.6, "total_day": -0.0002, "orders": 7}}, "date")
    sent = []
    ctx = _ctx(db, "2026-12-15 22:40")
    ctx.dry = False
    assert email_report.run(ctx)["reason"] == "disabled in config"  # D-042: the manager agent emails instead
    ctx.cfg = {**ctx.cfg, "report_email": {**ctx.cfg["report_email"], "enabled": True}}
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    assert email_report.run(ctx, sender=lambda *a: sent.append(a))["reason"] == "smtp secrets missing"
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-x")
    monkeypatch.delenv("REPORT_EMAIL_TO", raising=False)
    out = email_report.run(ctx, sender=lambda *a: sent.append(a))
    assert out["status"] == "ok" and len(sent) == 1
    msg, host, port = sent[0][0], sent[0][1], sent[0][2]
    assert (host, port) == ("smtp.gmail.com", 465) and msg["To"] == "bot@example.com"
    assert msg["Subject"] == "MQT daily report 2026-12-15: book $99,531 (today -0.02%), 7 orders"
    assert email_report.run(ctx, sender=lambda *a: sent.append(a))["reason"] == "already sent" and len(sent) == 1
    sat = _ctx(db, "2026-12-19 16:00")
    sat.cfg = ctx.cfg
    assert email_report.run(sat, sender=lambda *a: sent.append(a))["reason"] == "no session today"
    h = md_to_html("## TL;DR\n- **a** *b*\n  - c\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\n_note_ <i>")
    assert "<b>a</b> <i>b</i>" in h and h.count("<ul") == 2 and "<td" in h and "---" not in h
    assert "<i>note</i>" in h and "&lt;i&gt;" in h


def test_verdict_leaves_shadow_pnl_out_of_a_strategy_that_came_to_capital():
    """D-071: checkpoint 3 counted a holder from its first shadow mark, so simulated money showed up as "Live P&L"."""
    from quant.reports.final import build_verdict

    db = MemoryDB()
    _seed(db, _baseline(), since="2026-12-15 20:53")
    sid = db.select("strategies")[0]["strategy_id"]
    _marks(db, "total", [("2026-12-14 21:07", 100_000.0), ("2026-12-16 21:07", 99_960.0)])
    _marks(db, f"strategy:{sid}", [("2026-12-14 21:07", 500.0), ("2026-12-15 20:52", 100.0)], alloc=0.0)
    _marks(db, f"strategy:{sid}", [("2026-12-15 21:07", 90.0), ("2026-12-16 21:07", 50.0)], alloc=12_000.0)
    db.insert("backtests", {"backtest_id": "b1", "strategy_id": sid, "passed": False, "fragile": False,
                            "metrics": {"oos_mean_daily": 0.0, "oos_vol_daily": 0.01},
                            "created_at": pd.Timestamp("2026-12-14", tz="UTC")})
    sess = [pd.Timestamp(d) for d in ("2026-12-14", "2026-12-15", "2026-12-16")]
    _, v = build_verdict(_ctx(db, "2026-12-16 22:13"), sess)
    assert v["strategies"][0]["pnl"] == pytest.approx(-40)
    assert v["strategies"][0]["z"] == pytest.approx(-40 / 12_000 / 0.01)  # n/a before: shadow days have no allocation
