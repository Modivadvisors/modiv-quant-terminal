"""US shorting, 130/30 (D-044): hard limits, netting, books, order rules, PM short adds, the board gate,
and an end-to-end run that opens a short and covers it with the kill switch."""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest
from test_jobs import World, _baseline, _ctx, _seed_live, no_network, panel  # noqa: F401  (fixtures)

from jobs import trade_run
from jobs.fakes import FakeAlpaca
from quant import board, pm
from quant.allocator.allocator import book_targets
from quant.config import load_config
from quant.db.client import MemoryDB
from quant.execution.orders import build_orders, market_phase
from quant.ledger.ledger import VirtualBook
from quant.risk.limits import apply_limits
from quant.strategies.base import apply_short_policy
from quant.strategies.library import FAMILIES
from quant.strategies.registry import from_spec, to_spec

UTC = "UTC"


@pytest.fixture
def cfg():
    c = copy.deepcopy(load_config())
    c["risk"]["allow_short_us"] = True
    return c


@pytest.fixture
def meta() -> pd.DataFrame:
    rows = [
        ("AAPL", "US", "stock", "Information Technology"), ("MSFT", "US", "stock", "Information Technology"),
        ("NVDA", "US", "stock", "Information Technology"), ("XLK", "US", "etf", "Information Technology"),
        ("SPY", "US", "etf", "Broad US"), ("TLT", "US", "etf", "Govt Bonds"), ("JPM", "US", "stock", "Financials"),
        ("BAC", "US", "stock", "Financials"), ("RY.TO", "CA", "stock", "Financials"),
        ("XIU.TO", "CA", "etf", "Broad Canada"),
    ]
    return pd.DataFrame(rows, columns=["symbol", "market", "asset_type", "sector"]).set_index("symbol")


ALL_US = {"AAPL", "MSFT", "NVDA", "XLK", "SPY", "TLT", "JPM", "BAC"}


# ---- hard limits ---------------------------------------------------------------------------------
def test_long_only_when_shorting_is_off():
    c = copy.deepcopy(load_config())
    c["risk"]["allow_short_us"] = False
    w, log = apply_limits({"AAPL": -0.03}, pd.DataFrame(), c["risk"], {"US": 70_000}, 100_000, {"AAPL"})
    assert w == {} and log[0].rule == "long_only"


def test_shorts_only_in_us_easy_to_borrow_names(cfg, meta):
    w, log = apply_limits({"AAPL": -0.03, "MSFT": -0.03, "RY.TO": -0.03}, meta, cfg["risk"],
                          {"US": 70_000, "CA": 30_000}, 100_000, shortable={"AAPL"})
    assert w == {"AAPL": pytest.approx(-0.03)}
    why = {i.symbol: i.detail for i in log}
    assert "easy to borrow" in why["MSFT"] and "US-only" in why["RY.TO"]
    # borrow status unknown → no shorts at all (fail closed)
    w, _ = apply_limits({"AAPL": -0.03}, meta, cfg["risk"], {"US": 70_000}, 100_000, shortable=None)
    assert w == {}


def test_short_name_and_sector_caps(cfg, meta):
    w, log = apply_limits({"AAPL": -0.08, "MSFT": -0.04, "NVDA": -0.04, "XLK": -0.20, "JPM": -0.02}, meta, cfg["risk"],
                          {"US": 1_000_000}, 100_000, shortable=ALL_US)
    assert w["AAPL"] == pytest.approx(-cfg["risk"]["max_short_single"])
    assert w["XLK"] >= -cfg["risk"]["max_short_single"] - 1e-12
    tech = -(w["AAPL"] + w["MSFT"] + w["NVDA"] + w["XLK"])
    assert tech <= cfg["risk"]["max_sector"] + 1e-9
    assert w["JPM"] == pytest.approx(-0.02)
    assert "short_name_cap" in {i.rule for i in log}


def test_130_30_sleeve_limits(cfg, meta):
    # US sleeve $70k: shorts capped at 30% ($21k), longs at min(130%, 100% + shorts) = $91k
    tgt = {"SPY": 0.25, "TLT": 0.25, "XLK": 0.25, "JPM": 0.15, "BAC": 0.15,
           "AAPL": -0.05, "MSFT": -0.05, "NVDA": -0.05, "XIU.TO": 0.20}
    w, log = apply_limits(tgt, meta, cfg["risk"], {"US": 70_000, "CA": 30_000}, 100_000, shortable=ALL_US)
    us = {s: v for s, v in w.items() if not s.endswith(".TO")}
    L = sum(v for v in us.values() if v > 0) * 100_000
    S = -sum(v for v in us.values() if v < 0) * 100_000
    assert S == pytest.approx(15_000)  # under the $21k short cap: untouched
    assert L == pytest.approx(70_000 + 15_000)  # net ≤ 100%: longs ≤ equity + short proceeds
    assert L <= 1.30 * 70_000 + 1e-6 and L - S <= 70_000 + 1e-6
    assert w["XIU.TO"] == pytest.approx(0.20)
    # more shorts than 30%: scaled to $21k
    tgt2 = {s: -0.05 for s in ("AAPL", "MSFT", "NVDA", "JPM", "BAC")} | {"SPY": 0.25}
    w2, _ = apply_limits(tgt2, meta, cfg["risk"], {"US": 70_000}, 100_000, shortable=ALL_US)
    assert -sum(v for v in w2.values() if v < 0) * 100_000 == pytest.approx(21_000)
    # no shorts: US longs still stop at 100% of the sleeve (no borrowing)
    w3, log3 = apply_limits({"SPY": 0.25, "TLT": 0.25, "JPM": 0.15}, meta, cfg["risk"], {"US": 50_000}, 100_000)
    assert sum(w3.values()) * 100_000 == pytest.approx(50_000) and {i.rule for i in log3} == {"sleeve_long"}


def test_limits_hold_with_shorts_random(cfg, meta):
    rng = np.random.default_rng(7)
    r = cfg["risk"]
    for _ in range(100):
        tgt = {s: float(x) for s, x in zip(meta.index, rng.uniform(-0.15, 0.4, len(meta)))}
        eq = {"US": float(rng.uniform(1e4, 1e5)), "CA": float(rng.uniform(1e4, 5e4))}
        w, _ = apply_limits(tgt, meta, r, eq, 100_000, shortable=set(rng.choice(sorted(ALL_US), 4, replace=False)))
        for s, v in w.items():
            cap = r["max_single_etf"] if meta.at[s, "asset_type"] == "etf" else r["max_single_stock"]
            assert (0 < v <= cap + 1e-9) or (v < 0 and -v <= r["max_short_single"] + 1e-9)
            assert v > 0 or meta.at[s, "market"] == "US"
        us = [v for s, v in w.items() if meta.at[s, "market"] == "US"]
        L, S = sum(v for v in us if v > 0) * 1e5, -sum(v for v in us if v < 0) * 1e5
        assert S <= r["max_short_us"] * eq["US"] + 1e-6
        assert L <= r["max_long_us"] * eq["US"] + 1e-6 and L - S <= r["max_net_us"] * eq["US"] + 1e-6
        assert sum(v for s, v in w.items() if meta.at[s, "market"] == "CA") * 1e5 <= eq["CA"] + 1e-6


def test_book_targets_scale_long_and_short_holders(cfg, meta):
    # A is long AAPL, B shorts it: the net is long and within limits → both kept as they are
    bt = book_targets({"A": 0.3, "B": 0.3}, {"A": {"AAPL": 0.5}, "B": {"AAPL": -0.2, "MSFT": -0.1}}, meta,
                      cfg["risk"], {"US": 100_000}, 100_000, shortable={"MSFT"})
    assert bt.per_strategy["A"]["AAPL"] == pytest.approx(0.15) and bt.per_strategy["B"]["AAPL"] == pytest.approx(-0.06)
    assert bt.per_strategy["B"]["MSFT"] == pytest.approx(-0.03)
    # MSFT not borrowable → B's MSFT short is removed from its book too
    bt = book_targets({"B": 0.3}, {"B": {"MSFT": -0.1}}, meta, cfg["risk"], {"US": 100_000}, 100_000, shortable=set())
    assert "MSFT" not in bt.per_strategy["B"]


# ---- books and orders ----------------------------------------------------------------------------
def test_virtual_book_short_pnl():
    b = VirtualBook("S", "US", 0.0)
    b.fill("AAPL", -10, 100.0)  # short 10 at 100
    assert b.qty["AAPL"] == -10 and b.avg_cost["AAPL"] == 100.0 and b.cash == 1000.0
    b.fill("AAPL", -10, 110.0)
    assert b.avg_cost["AAPL"] == pytest.approx(105.0)
    b.fill("AAPL", 5, 95.0)  # cover 5: gain 5 × 10
    assert b.realized == pytest.approx(50.0) and b.qty["AAPL"] == -15
    b.fill("AAPL", 20, 90.0)  # cover 15 (gain 225) and go long 5 at 90
    assert b.realized == pytest.approx(275.0) and b.qty["AAPL"] == 5 and b.avg_cost["AAPL"] == 90.0
    assert b.value({"AAPL": 90.0}) == pytest.approx(275.0)  # all P&L realized, the long is at cost
    # long side unchanged
    b2 = VirtualBook("L", "US", 0.0)
    b2.fill("SPY", 10, 100.0)
    b2.fill("SPY", -4, 110.0)
    assert b2.realized == pytest.approx(40.0) and b2.avg_cost["SPY"] == 100.0


def _phase(now: str):
    c = load_config()
    return market_phase("US", pd.Timestamp(now, tz=UTC), c), c


def test_flip_is_split_and_shorts_wait_for_the_session():
    ph, c = _phase("2026-12-14 15:07")  # 10:07 ET
    netted = {"AAPL": {"delta": -15, "parts": {"S": -15}}, "MSFT": {"delta": -5, "parts": {"S": -5}}}
    orders, notes = build_orders(netted, {"AAPL": 100.0, "MSFT": 100.0}, {"S": "open"}, ph, "alpaca", "R", c,
                                 held={"AAPL": 10})
    o = {x.symbol: x for x in orders}
    assert o["AAPL"].side == "sell" and o["AAPL"].qty == 10 and o["AAPL"].parts == {"S": -10}
    assert any("flip" in n for n in notes)
    assert o["MSFT"].qty == 5 and o["MSFT"].tif == "day" and o["MSFT"].limit_price
    # pre-open with auction orders on: a short sale is not sent as an opening-auction order; a plain sale is
    ph2, _ = _phase("2026-12-14 14:22")  # 09:22 ET
    ca = {**c, "alpaca": {**c["alpaca"], "auction_orders": True}}
    pre = ({"MSFT": {"delta": -5, "parts": {"S": -5}}, "SPY": {"delta": -2, "parts": {"S": -2}}},
           {"MSFT": 100.0, "SPY": 600.0}, {"S": "open"}, ph2, "alpaca", "R")
    orders, notes = build_orders(*pre, ca, held={"SPY": 4})
    assert [x.symbol for x in orders] == ["SPY"] and orders[0].tif == "opg"
    assert any("regular session" in n for n in notes)
    # with auction orders off (D-047, the config default) nothing goes out before the open
    assert c["alpaca"]["auction_orders"] is False
    orders, notes = build_orders(*pre, c, held={"SPY": 4})
    assert orders == [] and any("outside the order window" in n for n in notes)


def test_fake_alpaca_follows_short_rules():
    a = FakeAlpaca(10_000, {"AAPL": 100.0, "GME": 20.0}, etb={"AAPL"})
    assert a.shortable(["AAPL", "GME"]) == {"AAPL"}
    assert a.submit("GME", 5, "sell", "day", "c1", 19.0).status == "rejected"
    assert a.submit("AAPL", 5, "sell", "day", "c2", 99.0).status == "filled"
    assert a.positions()["AAPL"]["qty"] == "-5" and float(a.account()["cash"]) == pytest.approx(10_500)
    assert a.submit("AAPL", 10, "buy", "day", "c3", 101.0).status == "rejected"  # can't flip in one order
    assert a.submit("AAPL", 5, "buy", "day", "c4", 101.0).status == "filled" and "AAPL" not in a.positions()


# ---- strategies, PM and board --------------------------------------------------------------------
def test_long_short_pairs_hold_capital_only_with_us_shorting(cfg):
    off = copy.deepcopy(load_config())
    off["risk"]["allow_short_us"] = False
    fam = FAMILIES["pair_ls"]
    us = next(fam.make(dict(p), list(u)) for p, u in fam.defaults if all(not x.endswith(".TO") for x in u))
    ca_us = fam.make({**dict(fam.defaults[0][0]), "pair": "RY/TD"}, ["RY", "TD"])  # Canada via NYSE (D-045)
    tsx = fam.make({**dict(fam.defaults[0][0]), "pair": "RY.TO/TD.TO"}, ["RY.TO", "TD.TO"])  # an old stored TSX spec
    assert apply_short_policy(copy.copy(us), off).shadow_only
    assert not apply_short_policy(copy.copy(us), cfg).shadow_only
    assert not apply_short_policy(copy.copy(ca_us), cfg).shadow_only
    assert apply_short_policy(copy.copy(tsx), cfg).shadow_only  # never shorts outside Alpaca
    s2 = from_spec(to_spec(us), cfg)
    assert s2.id == us.id and s2.long_short and not s2.shadow_only
    assert from_spec(to_spec(us), off).shadow_only
    # long-only families are unaffected
    lo = FAMILIES["tsmom"].make(*map(lambda x: x if isinstance(x, list) else dict(x), FAMILIES["tsmom"].defaults[0]))
    assert not apply_short_policy(lo, cfg).shadow_only and not lo.long_short


def _act(i, sym, w, stop, sid="S", **kw):
    a = {"id": i, "strategy_id": sid, "symbol": sym, "action": "add", "status": "active", "reason": f"why {i}",
         "weight": w, "stop_price": stop, "created_at": "2026-12-15T14:00:00+00:00",
         "expires_at": "2026-12-16T21:00:00+00:00"}
    a.update(kw)
    return a


def test_pm_short_adds(cfg):
    now = pd.Timestamp("2026-12-15 15:07", tz=UTC)
    unis = {"S": {"AAA", "BBB"}, "L": {"AAA"}}
    px = {"AAA": 100.0, "BBB": 50.0}
    acts = [_act(1, "AAA", -0.02, 105.0), _act(2, "BBB", -0.01, 45.0), _act(3, "AAA", -0.01, 110.0, sid="L"),
            _act(4, "BBB", -0.03, 60.0)]
    p = pm.plan(acts, {"S", "L"}, unis, {}, px, set(), cfg, now, short_ok={"S"})
    assert p.adds == {("S", "AAA"): -0.02}
    st = {u["id"]: u for u in p.updates}
    assert "above" in st[2]["status_reason"] and "may not short" in st[3]["status_reason"]
    assert "cap" in st[4]["status_reason"]
    # price rises through the stop → stopped out
    acts = [_act(1, "AAA", -0.02, 105.0, status_reason="accepted at 100.00")]
    p = pm.plan(acts, {"S"}, unis, {}, {"AAA": 106.0}, set(), cfg, now, short_ok={"S"})
    assert ("S", "AAA") in p.exits and p.updates[0]["status"] == "done"
    # shorting off → no short adds at all (the engine passes no short_ok set)
    p = pm.plan([_act(1, "AAA", -0.02, 105.0)], {"S"}, unis, {}, px, set(), cfg, now)
    assert p.adds == {} and "may not short" in p.updates[0]["status_reason"]


def test_board_refuses_capital_for_shadow_only_designs():
    c = load_config()
    now = pd.Timestamp("2026-12-15 15:07", tz=UTC)
    dec = [{"id": 1, "kind": "approve_strategy", "strategy_id": "ls", "votes_for": 5, "status": "approved",
            "pitch": "p", "created_at": "2026-12-14T23:30:00+00:00"}]
    rows, upd = board.apply(dec, {"ls": {"status": "shadow"}}, c, now, lambda *a: True, lambda sid: False)
    assert rows == [] and upd[0]["status"] == "invalid" and "shorting" in upd[0]["status_reason"]
    rows, upd = board.apply(dec, {"ls": {"status": "shadow"}}, c, now, lambda *a: True, lambda sid: True)
    assert rows[0]["status"] == "probation"


# ---- end to end ----------------------------------------------------------------------------------
def _run(db, world, now, shorts: bool):
    world.now = pd.Timestamp(now, tz=UTC)
    ctx = _ctx(db, now)
    ctx.cfg = copy.deepcopy(ctx.cfg)
    ctx.cfg["risk"]["allow_short_us"] = shorts
    return ctx, trade_run.run(ctx, world.deps())


def test_short_opened_by_pm_and_covered_by_the_kill_switch(panel):  # noqa: F811
    db, w = MemoryDB(), World(panel)
    _seed_live(db, _baseline())
    fam = FAMILIES["pair_ls"]
    ls = next(fam.make(dict(p), list(u)) for p, u in fam.defaults
              if len(u) == 2 and all(x in w.last and not x.endswith(".TO") for x in u))
    _seed_live(db, ls)
    sym = ls.universe[0]
    db.insert("pm_actions", _act(1, sym, -0.02, round(w.last[sym] * 1.1, 2), sid=ls.id,
                                 created_at="2026-12-14T14:00:00+00:00", expires_at="2026-12-15T21:00:00+00:00"))
    _run(db, w, "2026-12-14 15:07", shorts=True)
    q = float(w.alpaca.positions().get(sym, {}).get("qty", 0))
    assert q < 0, "the PM's short add opened a short at Alpaca"
    assert abs(q) * w.last[sym] <= 0.02 * 100_000 + w.last[sym] + 1
    expl = [e for e in db.select("trade_explanations") if e["strategy_id"] == ls.id]
    assert any("sell short" in (e["rationale_text"] or "") or "why 1" in (e["rationale_text"] or "") for e in expl)
    book = {r["sleeve"]: r for r in db.select("virtual_books") if r["strategy_id"] == ls.id}
    assert book["US"]["state"]["qty"][sym] == pytest.approx(q)
    # the same setup with shorting off: the add is refused and nothing is shorted
    db2, w2 = MemoryDB(), World(panel)
    _seed_live(db2, _baseline())
    _seed_live(db2, ls)
    db2.insert("pm_actions", _act(1, sym, -0.02, round(w2.last[sym] * 1.1, 2), sid=ls.id,
                                  created_at="2026-12-14T14:00:00+00:00", expires_at="2026-12-15T21:00:00+00:00"))
    _run(db2, w2, "2026-12-14 15:07", shorts=False)
    assert all(float(p["qty"]) > 0 for p in w2.alpaca.positions().values())
    # kill switch: close_all buys the short back
    w.alpaca.close_all()
    assert sym not in w.alpaca.positions()
