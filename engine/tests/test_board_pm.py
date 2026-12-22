"""The board applies strategy approvals within compliance; the PM's intraday actions are capped (D-043)."""

from __future__ import annotations

import pandas as pd
import pytest
from test_jobs import World, _baseline, _run, _seed_live, no_network, panel  # noqa: F401  (fixtures)

from quant import board, pm
from quant.config import load_config
from quant.db.client import MemoryDB
from quant.strategies.library import FAMILIES
from quant.strategies.registry import to_spec

NOW = pd.Timestamp("2026-12-15 15:07", tz="UTC")


def _dec(i, sid, kind="approve_strategy", votes=5, status="approved", created="2026-12-14T23:30:00+00:00"):
    return {"id": i, "kind": kind, "strategy_id": sid, "votes_for": votes, "status": status, "pitch": f"pitch {i}",
            "created_at": created}


def test_board_approval_moves_shadow_to_probation_within_compliance():
    cfg = load_config()
    status = {"base": {"status": "live"}, "s1": {"status": "shadow"}, "s2": {"status": "retired"},
              "s3": {"status": "shadow"}, "s4": {"status": "shadow"}}
    decs = [_dec(1, "s1"), _dec(2, "s2"), _dec(3, "s3", votes=4), _dec(4, "s4"), _dec(5, "base", "revoke_strategy", 6)]
    rows, upd = board.apply(decs, status, cfg, NOW, lambda sid, holders: sid != "s4")
    new = {r["strategy_id"]: r for r in rows}
    assert new["s1"]["status"] == "probation" and "board approved 5/8" in new["s1"]["reason"]
    assert new["base"]["status"] == "cut" and "board revoked 6/8" in new["base"]["reason"]
    u = {x["id"]: x for x in upd}
    assert u[1]["status"] == "applied" and u[5]["status"] == "applied"
    assert u[2]["status"] == "invalid" and "not in shadow" in u[2]["status_reason"]
    assert u[3]["status"] == "invalid" and u[4]["status"] == "invalid" and "correlated" in u[4]["status_reason"]
    # capital slots full: the approval waits, then lapses
    full = {f"L{i}": {"status": "live"} for i in range(cfg["allocator"]["max_live"])} | {"s1": {"status": "shadow"}}
    rows, upd = board.apply([_dec(1, "s1")], full, cfg, NOW, lambda *a: True)
    assert rows == [] and upd == []
    rows, upd = board.apply([_dec(1, "s1", created="2026-12-01T00:00:00+00:00")], full, cfg, NOW, lambda *a: True)
    assert upd[0]["status"] == "invalid" and "slot" in upd[0]["status_reason"]


def test_pm_and_quant_have_more_votes_but_cannot_pass_a_strategy_alone():
    b = load_config()["board"]
    v = b["votes"]
    assert v["pm"] == v["quant"] == 2 and all(n == 1 for k, n in v.items() if k not in ("pm", "quant"))
    assert v["pm"] + v["quant"] < b["min_votes"] and 2 * b["min_votes"] > sum(v.values())


def _act(i, action, sid="S", sym="AAA", **kw):
    a = {"id": i, "strategy_id": sid, "symbol": sym, "action": action, "status": "active", "reason": f"why {i}",
         "created_at": "2026-12-15T14:00:00+00:00", "expires_at": "2026-12-16T21:00:00+00:00"}
    a.update(kw)
    return a


def test_pm_actions_are_capped_and_only_inside_approved_strategies():
    cfg = load_config()
    unis = {"S": {"AAA", "BBB", "CCC"}}
    px = {"AAA": 100.0, "BBB": 50.0, "CCC": 20.0}
    acts = [_act(1, "exit"), _act(2, "skip", sym="BBB"), _act(3, "add", sym="CCC", weight=0.02, stop_price=18.0),
            _act(4, "add", sid="X", sym="CCC", weight=0.01, stop_price=18.0),
            _act(5, "add", sym="ZZZ", weight=0.01, stop_price=1.0),
            _act(6, "add", sym="BBB", weight=0.02, stop_price=55.0),
            _act(7, "exit", expires_at="2026-12-15T15:00:00+00:00"),
            _act(8, "add", sid="council", sym="AAA", weight=0.01, stop_price=90.0)]
    p = pm.plan(acts, {"S"}, unis, {}, px, set(), cfg, NOW)
    assert p.exits == {("S", "AAA"): "PM: why 1"} and ("S", "BBB") in p.skips
    assert p.adds == {("S", "CCC"): 0.02}
    st = {u["id"]: u for u in p.updates}
    assert st[4]["status"] == "invalid" and "holds no capital" in st[4]["status_reason"]
    assert "universe" in st[5]["status_reason"] and "stop" in st[6]["status_reason"]
    assert st[7]["status"] == "expired" and st[8]["status"] == "invalid"
    # exits go to zero, skips never grow a position, adds fold into the strategy's book
    assert pm.adjust_target(p, "S", "AAA", 40, 30) == 0
    assert pm.adjust_target(p, "S", "BBB", 40, 30) == 30 and pm.adjust_target(p, "S", "BBB", 10, 30) == 10
    sig, sw = {"S": {"AAA": 0.5}}, {"S": 0.2}
    pm.apply_to_signals(p, sig, sw)
    assert sig["S"]["CCC"] == pytest.approx(0.1)
    # total cap and the stop
    many = [_act(i, "add", sym="CCC", weight=0.02, stop_price=18.0) for i in range(10, 17)]
    assert sum(pm.plan(many, {"S"}, unis, {}, px, set(), cfg, NOW).adds.values()) == pytest.approx(0.10)
    a = _act(3, "add", sym="CCC", weight=0.02, stop_price=18.0)
    assert ("S", "CCC") in pm.plan([a], {"S"}, unis, {}, px, set(), cfg, NOW).adds
    p = pm.plan([a], {"S"}, unis, {}, {"CCC": 17.5}, set(), cfg, NOW)   # later run: price fell through the stop
    assert ("S", "CCC") in p.exits and a["status"] == "done" and "stop hit" in a["status_reason"]


def test_board_and_pm_through_the_engine(panel):  # noqa: F811
    db, w = MemoryDB(), World(panel)
    base = _baseline()
    _seed_live(db, base)
    fam = FAMILIES["tsmom"]
    params, uni = fam.defaults[0]
    s = fam.make(dict(params), list(uni))
    db.upsert("strategies", {"strategy_id": s.id, "spec": to_spec(s), "metrics": {"oos_vol_daily": 0.006},
                             "name": s.name, "family": s.family}, "strategy_id")
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "shadow", "reason": "screen"}, "strategy_id")
    db.insert("board_decisions", _dec(1, s.id, created="2026-12-13T23:30:00+00:00"))
    _run(db, w, "2026-12-14 15:07")
    st = {r["strategy_id"]: r["status"] for r in db.select("strategy_status")}
    assert st[s.id] == "probation" and db.select("board_decisions")[0]["status"] == "applied"
    # the PM exits one of the baseline's US holdings: sold and kept flat
    book = {r["sleeve"]: r for r in db.select("virtual_books") if r["strategy_id"] == base.id}
    sym = next(k for k, q in book["US"]["state"]["qty"].items() if q > 0)
    db.insert("pm_actions", _act(1, "exit", sid=base.id, sym=sym, created_at="2026-12-14T15:10:00+00:00",
                                 expires_at="2026-12-15T21:00:00+00:00"))
    _run(db, w, "2026-12-14 15:22")
    book = {r["sleeve"]: r for r in db.select("virtual_books") if r["strategy_id"] == base.id}
    assert book["US"]["state"]["qty"].get(sym, 0) == 0
    expl = [e for e in db.select("trade_explanations") if e["strategy_id"] == base.id and "why 1" in (e["rationale_text"] or "")]
    assert expl
