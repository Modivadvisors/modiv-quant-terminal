"""Milestone 6: end-to-end trade runs (MemoryDB + FakeAlpaca + TSX sim + synthetic data), kill switch,
research run storage/review and the daily report. No network."""

from __future__ import annotations

import pandas as pd
import pytest
from test_strategies import real_meta_market

import jobs.market_snapshot as snap
from jobs import kill, trade_run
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
    monkeypatch.setattr(snap, "monitor_snapshot", lambda ctx: 0)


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
    ctx, out = _run(db, w, "2026-12-14 15:07")  # Monday 10:07 ET, both markets open
    assert out["status"] == "ok" and out["live"] == 1

    # Day-0 transfer: 30% reserved in USD, CAD credited net of the 1.5% FX cost
    tr = db.select("sleeve_transfers")
    assert len(tr) == 1 and tr[0]["usd"] == pytest.approx(30_000) and tr[0]["cad"] == pytest.approx(29_550 * 1.40)
    assert db.get_setting("first_run_checked")["equity"] == pytest.approx(100_000)

    orders = db.select("orders")
    us = [o for o in orders if o["broker"] == "alpaca"]
    ca = [o for o in orders if o["broker"] == "tsx_sim"]
    assert us and ca and all(o["side"] == "buy" for o in orders)
    assert all(o["client_order_id"].startswith(ctx.run_id) for o in orders)
    # every order carries a written reason
    expl = db.select("trade_explanations")
    assert {e["client_order_id"] for e in expl} == {o["client_order_id"] for o in orders}
    assert all(s.hypothesis in e["rationale_text"] for e in expl)
    # US day orders filled through the fake broker; the reserved USD was never spent
    assert all(o["status"] == "filled" for o in us)
    acct = w.alpaca.account()
    assert float(acct["cash"]) >= 30_000 - 1e-6
    # one live strategy: ≤ 30% of the book (× regime scale), and no single ETF above 25%
    total = out["equity_usd"]
    invested = sum(float(p["market_value"]) for p in w.alpaca.positions().values())
    assert invested <= 0.30 * total + 1
    eq = db.select("equity_curve")
    assert {r["scope"] for r in eq} >= {"total", "us", "ca", f"strategy:{s.id}"}
    # CA orders wait for the next observed TSX quote
    assert all(o["status"] == "new" for o in ca)
    n_alpaca = len(w.alpaca.orders)

    # rerun of the same slot (GitHub re-run): same run id, nothing new submitted
    _run(db, w, "2026-12-14 15:12")
    assert len(w.alpaca.orders) == n_alpaca
    assert len(db.select("sleeve_transfers")) == 1

    # 15:22: the (16-min delayed) TSX quote is from 15:06, before the order, so nothing fills yet
    _run(db, w, "2026-12-14 15:22")
    assert all(o["status"] == "new" for o in db.select("orders") if o["broker"] == "tsx_sim")
    # 15:37: the 15:21 quote is the first one after the order: CA fills; books reconcile to Alpaca
    _, out2 = _run(db, w, "2026-12-14 15:37")
    ca_rows = [o for o in db.select("orders") if o["broker"] == "tsx_sim"]
    assert all(o["status"] == "filled" for o in ca_rows)
    fills = db.select("fills")
    assert any(f["source"] == "tsx_sim:yfinance" and f["quote_ts"] for f in fills)
    led = db.get_setting("ledger")
    assert led["reserved_usd"] == pytest.approx(30_000) and led["ca_cash_cad"] < 29_550 * 1.40
    pos = db.get_setting("ca_positions")
    assert pos and all(p["qty"] > 0 for p in pos.values())
    books = {(r["strategy_id"], r["sleeve"]): r["state"] for r in db.select("virtual_books")}
    us_book = books[(s.id, "US")]["qty"]
    real = {k: float(v["qty"]) for k, v in w.alpaca.positions().items()}
    assert {k: v for k, v in us_book.items() if v} == real
    assert len(w.alpaca.orders) == n_alpaca  # inside the rebalance band: no churn
    assert db.get_setting("reconcile_mismatch_runs") == 0
    assert db.select("risk_metrics") and db.select("market_snapshots") and db.select("heartbeats")


def test_daily_kill_switch_flattens_and_halts_until_next_session(panel):
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    _run(db, w, "2026-12-14 15:07")
    _run(db, w, "2026-12-14 15:37")
    assert w.alpaca.pos and db.get_setting("ca_positions")
    # yesterday's close was 4% higher than today: a −4% day
    db.insert("equity_curve", {"ts": pd.Timestamp("2026-12-14 21:00", tz="UTC"), "scope": "total",
                               "equity_usd": 104_000.0})
    _, out = _run(db, w, "2026-12-15 15:07")
    assert w.alpaca.closed_all == 1 and not w.alpaca.pos
    hu = pd.Timestamp(db.get_setting("halt_until"))
    assert hu == pd.Timestamp("2026-12-16 14:30", tz="UTC")
    assert db.get_setting("TRADING_ENABLED") is not False
    assert any(e["level"] == "CRITICAL" and e["category"] == "kill_switch" for e in db.select("events_log"))
    kills = [o for o in db.select("orders") if o.get("strategy_tag") == "KILL"]
    assert kills and all(o["side"] == "sell" for o in kills)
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
    assert db.select("backtest_equity")
    assert len(db.select("instruments")) == 115 and db.select("macro_series")
    rpt = db.select("daily_reports")
    assert rpt and "DAILY REPORT" in rpt[0]["markdown"] and "Trials counted" in rpt[0]["markdown"]
    # the strategies research stored can be traded by the next trade run
    w = World(panel)
    _, tr = _run(db, w, "2026-12-14 15:07")
    assert tr["status"] == "ok" and tr["live"] >= 1 and tr["shadow"] >= 1
    md_, m = build_daily_report(_ctx(db, "2026-12-14 21:30"))
    assert m["orders"] > 0 and "## Trading" in md_


def test_live_test_window_gate(panel):
    from jobs.window import finished, in_window, is_last_session, test_sessions

    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    cfg = _ctx(db, "2026-12-11 15:07").cfg
    sess = test_sessions(cfg, {})
    assert [d.day for d in sess] == [14, 15, 16, 17, 18]
    assert is_last_session(cfg, {}, pd.Timestamp("2026-12-18 15:07", tz="UTC"))
    assert not finished(cfg, {}, pd.Timestamp("2026-12-18 20:59", tz="UTC"))
    assert finished(cfg, {}, pd.Timestamp("2026-12-18 21:00", tz="UTC"))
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
    for heading in ("FINAL VERDICT", "## 1.", "## 2.", "## 3.", "## 4.", "## 5.", "## 6."):
        assert heading in md_, heading
    assert "NOT MEANINGFUL" in md_ and "Score:" in md_ and "SPY" in md_
    assert "100% of 25 runs" in md_ and "Does this week prove anything? No." in md_
    # rerunning replaces the row instead of adding one
    write_verdict(ctx, [pd.Timestamp(f"2026-12-{d}") for d in (14, 15, 16, 17, 18)], panel)
    assert len(db.select("final_report")) == 1
