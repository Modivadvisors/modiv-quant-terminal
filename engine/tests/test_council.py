"""Council book (D-042): approved pitches trade under hard limits checked in code; exits are mechanical."""

from __future__ import annotations

import pandas as pd
import pytest
from test_jobs import World, _baseline, _run, _seed_live, no_network, panel  # noqa: F401  (fixtures)

from quant.config import load_config
from quant.council import COUNCIL_ID, plan, validate
from quant.db.client import MemoryDB
from quant.ledger.ledger import VirtualBook

NOW = pd.Timestamp("2026-12-15 15:07", tz="UTC")


def _meta():
    return pd.DataFrame({"market": ["US", "US", "CA"], "asset_type": ["stock", "stock", "etf"]},
                        index=["AAA", "BBB", "XIU.TO"])


def _pitch(i, sym="AAA", status="approved", **kw):
    p = {"id": i, "kind": "entry", "symbol": sym, "weight": 0.03, "ref_price": 100.0, "entry_limit": 102.0,
         "stop_price": 92.0, "target_price": 115.0, "max_hold_days": 10, "votes_for": 3, "status": status,
         "thesis": f"thesis {i}", "created_at": "2026-12-14T23:00:00+00:00"}
    p.update(kw)
    return p


def test_validate_rejects_pitches_outside_the_hard_limits():
    cfg, meta = load_config(), _meta()
    assert validate(_pitch(1), cfg, meta, 3) is None
    assert "universe" in validate(_pitch(1, sym="ZZZ"), cfg, meta, 3)
    assert "votes" in validate(_pitch(1, votes_for=2), cfg, meta, 3)
    assert "weight" in validate(_pitch(1, weight=0.05), cfg, meta, 3)
    assert "stop" in validate(_pitch(1, stop_price=103.0), cfg, meta, 3)
    assert "max hold" in validate(_pitch(1, max_hold_days=90), cfg, meta, 3)


def test_plan_entries_caps_and_one_position_per_symbol():
    cfg, meta = load_config(), _meta()
    ps = [_pitch(1), _pitch(2, sym="BBB"), _pitch(3, sym="XIU.TO", ref_price=40, entry_limit=41, stop_price=37,
                                                   target_price=45), _pitch(4, sym="BBB"), _pitch(5, sym="AAA")]
    prices = {"AAA": 100.0, "BBB": 50.0, "XIU.TO": 40.0}
    pl = plan(ps, {}, cfg, meta, prices, set(), 100_000, 1.4, NOW)
    assert pl.targets == pytest.approx({"AAA": 0.03, "BBB": 0.03, "XIU.TO": 0.03})
    st = {u["id"]: u for u in pl.updates}
    assert st[4]["status"] == "invalid" and "already has" in st[4]["status_reason"]
    assert st[5]["status"] == "invalid"
    assert pl.weight == pytest.approx(0.09) and sum(pl.sig.values()) == pytest.approx(1.0)
    # a fourth symbol would breach the 10% cap
    meta2 = pd.concat([meta, pd.DataFrame({"market": ["US"], "asset_type": ["stock"]}, index=["CCC"])])
    pl = plan(ps[:3] + [_pitch(6, sym="CCC")], {}, cfg, meta2, {**prices, "CCC": 100.0}, set(), 100_000, 1.4, NOW)
    assert {u["id"]: u for u in pl.updates}[6]["status_reason"].startswith("the council book would exceed")
    # above the entry limit: wait, no target; old unfilled pitches expire
    pl = plan([_pitch(1)], {}, cfg, meta, {"AAA": 103.0}, set(), 100_000, 1.4, NOW)
    assert pl.targets == {} and "waiting" in pl.events[0]
    old = _pitch(1, created_at="2026-12-09T23:00:00+00:00")
    pl = plan([old], {}, cfg, meta, prices, set(), 100_000, 1.4, NOW)
    assert pl.updates[0]["status"] == "expired"


def test_plan_holds_shares_then_exits_on_stop_target_time_or_vote():
    cfg, meta = load_config(), _meta()
    book = VirtualBook(COUNCIL_ID, "US", 0.0)
    book.fill("AAA", 30, 100.0)
    books = {(COUNCIL_ID, "US"): book}
    p = _pitch(1)
    pl = plan([p], books, cfg, meta, {"AAA": 101.0}, set(), 100_000, 1.4, NOW)
    assert p["status"] == "open" and p["shares"] == 30 and p["entry_price"] == 100.0
    assert int(pl.targets["AAA"] * 100_000 / 101.0) == 30          # holds the share count exactly
    for px, why in ((91.0, "stop-loss"), (116.0, "target reached")):
        q = dict(p)
        pl = plan([q], books, cfg, meta, {"AAA": px}, set(), 100_000, 1.4, NOW)
        assert q["status"] == "closing" and why in q["status_reason"] and "AAA" not in pl.targets
    q = dict(p, opened_at="2026-11-25T15:00:00+00:00")
    plan([q], books, cfg, meta, {"AAA": 101.0}, set(), 100_000, 1.4, NOW)
    assert "maximum holding period" in q["status_reason"]
    q = dict(p)
    stale = plan([q], books, cfg, meta, {"AAA": 50.0}, {"AAA"}, 100_000, 1.4, NOW)  # stale price: no exit
    assert q["status"] == "open" and "AAA" in stale.targets
    q, cl = dict(p), {"id": 9, "kind": "close", "parent_id": 1, "symbol": "AAA", "status": "approved",
                      "votes_for": 3, "thesis": "thesis broke"}
    plan([q, cl], books, cfg, meta, {"AAA": 101.0}, set(), 100_000, 1.4, NOW)
    assert q["status"] == "closing" and "council voted to close" in q["status_reason"] and cl["status"] == "closed"
    # once sold: closed with realized P&L
    q = dict(p, status="closing")
    plan([q], {}, cfg, meta, {"AAA": 110.0}, set(), 100_000, 1.4, NOW)
    assert q["status"] == "closed" and q["pnl_usd"] == pytest.approx(300.0)
    assert plan([], {}, cfg, meta, {}, set(), 100_000, 1.4, NOW) is None


def test_council_pitch_trades_through_the_engine(panel):  # noqa: F811
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    sym = next(s for s in panel.symbols if not s.endswith(".TO") and s not in ("SPY",))
    px = w.last[sym]
    db.insert("council_pitches", {"id": 1, "kind": "entry", "meeting_date": "2026-12-13", "symbol": sym,
                                  "weight": 0.03, "ref_price": px, "entry_limit": px * 1.02, "stop_price": px * 0.9,
                                  "target_price": px * 1.2, "max_hold_days": 10, "votes_for": 4, "status": "approved",
                                  "thesis": "test thesis", "created_at": "2026-12-13T23:00:00+00:00"})
    _, out = _run(db, w, "2026-12-14 15:07")
    assert out["status"] == "ok"
    mine = [e for e in db.select("trade_explanations") if e["strategy_id"] == COUNCIL_ID]
    assert mine and "test thesis" in mine[0]["rationale_text"]
    _run(db, w, "2026-12-14 15:22")
    p = db.select("council_pitches")[0]
    held = int(w.alpaca.positions()[sym]["qty"])
    assert p["status"] == "open" and p["shares"] > 0 and held >= p["shares"]
    assert p["shares"] * px == pytest.approx(0.03 * out["equity_usd"], rel=0.1)
    # price collapses through the stop: sold, then closed
    w.last[sym] = px * 0.85
    _run(db, w, "2026-12-14 15:37")
    assert db.select("council_pitches")[0]["status"] == "closing"
    _run(db, w, "2026-12-14 15:52")
    p = db.select("council_pitches")[0]
    assert p["status"] == "closed" and p["pnl_usd"] < 0
    from test_jobs import _ctx

    from quant.reports.daily import build_daily_report

    md_, m = build_daily_report(_ctx(db, "2026-12-14 21:30"))
    assert "## Claude council book" in md_ and "CLOSED" in md_ and m["council"]["open"] == 0
