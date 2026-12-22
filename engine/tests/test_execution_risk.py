"""Milestone 6: ledger, brokers, order timing, hard risk limits, kill switch, allocator, DB clients."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from jobs.common import slot_run_id
from jobs.fakes import FakeAlpaca
from quant.allocator import lifecycle as lc
from quant.allocator.allocator import book_targets, strategy_weights
from quant.backtest.costs import build_cost_model
from quant.config import LiveTradingRefused
from quant.db.client import MemoryDB, PostgrestDB, _jsonable
from quant.execution.alpaca_broker import AlpacaBroker, BrokerError, make_client_order_id, marketable_limit
from quant.execution.orders import build_orders, desired_now, enforce_buying_power, market_phase, tif_for
from quant.execution.tsx_sim_broker import SimOrder, TSXSimBroker
from quant.ledger.ledger import (
    SleeveLedger,
    VirtualBook,
    allocate_fill,
    net_targets,
    norbert_cost,
    sleeve_rebalance_amount,
)
from quant.risk.limits import (
    apply_limits,
    evaluate_kill,
    in_earnings_blackout,
    stale_symbols,
    trading_allowed,
)
from quant.strategies.library import base_strategies
from quant.strategies.registry import from_spec, to_spec

UTC = "UTC"


def ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s, tz=UTC)


@pytest.fixture
def meta() -> pd.DataFrame:
    rows = [
        ("AAPL", "US", "stock", "Information Technology"), ("MSFT", "US", "stock", "Information Technology"),
        ("XLK", "US", "etf", "Information Technology"), ("SPY", "US", "etf", "Broad US"),
        ("TLT", "US", "etf", "Govt Bonds"), ("JPM", "US", "stock", "Financials"),
        ("RY.TO", "CA", "stock", "Financials"), ("TD.TO", "CA", "stock", "Financials"),
        ("XIU.TO", "CA", "etf", "Broad Canada"),
    ]
    return pd.DataFrame(rows, columns=["symbol", "market", "asset_type", "sector"]).set_index("symbol")


# ---- ledger ----------------------------------------------------------------------------------
def test_day0_transfer_costs_exactly_the_fx_fee(cfg):
    led = SleeveLedger()
    t = led.to_ca(30_000, 1.40, cfg["fx"], ts=ts("2026-12-14 14:07"))
    assert t.fx_cost_usd == pytest.approx(30_000 * cfg["fx"]["cost_pct"])
    assert t.cad == pytest.approx((30_000 - t.fx_cost_usd) * 1.40)
    assert led.reserved_usd == 30_000
    assert t.norbert_cost_usd == pytest.approx(norbert_cost(30_000, cfg["fx"]))
    assert t.norbert_cost_usd < t.fx_cost_usd
    # consolidated = Alpaca equity − reserved + CAD/USDCAD; it drops by exactly the FX cost
    assert led.consolidated_usd(100_000, 0.0, 1.40) == pytest.approx(100_000 - t.fx_cost_usd)
    assert led.ca_weight(100_000, 0.0, 1.40) == pytest.approx(t.cad / 1.40 / (100_000 - t.fx_cost_usd))
    assert led.us_equity(100_000) == 70_000


def test_reserved_usd_guard_and_reverse_transfer(cfg):
    led = SleeveLedger()
    led.to_ca(30_000, 1.40, cfg["fx"])
    assert led.us_buying_power(100_000) == 70_000
    assert led.us_buying_power(20_000) == 0.0  # never negative
    with pytest.raises(ValueError):
        led.to_us(led.ca_cash_cad + 1, 1.40, cfg["fx"])
    with pytest.raises(ValueError):
        led.to_ca(-5, 1.40, cfg["fx"])
    t = led.to_us(14_000, 1.40, cfg["fx"])
    assert t.usd == pytest.approx(10_000 * (1 - cfg["fx"]["cost_pct"]))
    assert led.reserved_usd == pytest.approx(30_000 - t.usd)
    st = SleeveLedger.from_state(json.loads(json.dumps(led.state())))
    assert st.reserved_usd == pytest.approx(led.reserved_usd) and st.ca_cash_cad == pytest.approx(led.ca_cash_cad)


def test_sleeve_rebalance_is_weekly_bounded_and_thresholded(cfg):
    # the TSX sleeve is off since D-045; the rule itself is still tested with the old 0-40% band
    sc = {**cfg["sleeves"], "ca_min": 0.0, "ca_max": 0.40}
    assert sleeve_rebalance_amount(0.30, 0.31, 100_000, sc, None) == 0.0  # inside threshold
    assert sleeve_rebalance_amount(0.30, 0.90, 100_000, sc, None) == pytest.approx((sc["ca_max"] - 0.30) * 100_000)
    assert sleeve_rebalance_amount(0.30, -1.0, 100_000, sc, None) == pytest.approx((sc["ca_min"] - 0.30) * 100_000)
    assert sleeve_rebalance_amount(0.30, 0.40, 100_000, sc, sc["rebalance_min_days"] - 1) == 0.0  # too soon


def test_virtual_book_pnl():
    b = VirtualBook("s1", "US", 0.0)
    b.fill("AAA", 10, 100.0)
    b.fill("AAA", 10, 110.0)
    assert b.avg_cost["AAA"] == pytest.approx(105.0)
    b.fill("AAA", -5, 120.0, fee=1.0)
    assert b.realized == pytest.approx(5 * 15.0)
    assert b.cash == pytest.approx(-1000 - 1100 + 600 - 1.0)
    # value of a zero-cash book is its P&L: realized 75 + unrealized 15×15 − fee
    assert b.value({"AAA": 120.0}) == pytest.approx(75 + 225 - 1.0)
    b.fill("AAA", -15, 100.0)
    assert "AAA" not in b.qty and b.realized == pytest.approx(75 - 75)
    b2 = VirtualBook.from_state(json.loads(json.dumps(b.state())))
    assert b2 == b


def test_net_targets_and_fill_allocation():
    a, b = VirtualBook("A", "US", 0.0), VirtualBook("B", "US", 0.0, qty={"X": 5.0})
    n = net_targets([a, b], {"A": {"X": 10}, "B": {}})
    assert n == {"X": {"delta": 5, "parts": {"A": 10, "B": -5}}}
    assert allocate_fill({"A": 10, "B": -5}, 5) == {"A": 10, "B": -5}  # B's 5 crossed internally to A
    assert allocate_fill({"A": 10, "B": -5}, 2) == {"A": 7, "B": -5}  # partial fill
    assert allocate_fill({"A": 6, "C": 4}, 5) == {"A": 3, "C": 2}  # pro rata, whole shares
    assert sum(allocate_fill({"A": 7, "C": 7, "D": 7}, 10).values()) == 10
    assert allocate_fill({"A": -6, "C": -4}, -10) == {"A": -6, "C": -4}
    # fully crossed: no order at all
    assert net_targets([a, b], {"A": {"X": 5}, "B": {}}) == {"X": {"delta": 0, "parts": {"A": 5, "B": -5}}}


# ---- Alpaca broker -------------------------------------------------------------------------------
@pytest.mark.parametrize("url", ["https://api.alpaca.markets", "https://api.alpaca.markets/v2",
                                 "http://paper-api.alpaca.markets", "https://paper-api.alpaca.markets.evil.com", ""])
def test_alpaca_broker_refuses_anything_but_paper(url):
    with pytest.raises(LiveTradingRefused):
        AlpacaBroker("k", "s", url)


def test_alpaca_broker_accepts_paper_url_forms():
    for u in ("https://paper-api.alpaca.markets", "https://paper-api.alpaca.markets/v2",
              "https://paper-api.alpaca.markets/"):
        assert AlpacaBroker("k", "s", u).base_url == "https://paper-api.alpaca.markets"
    with pytest.raises(BrokerError):
        AlpacaBroker("", "", "https://paper-api.alpaca.markets")


class _Resp:
    def __init__(self, code: int, body=None, text: str = ""):
        self.status_code, self._body = code, body
        self.text = text or (json.dumps(body) if body is not None else "")
        self.content = self.text.encode()

    def json(self):
        return self._body


class _Session:
    """Scripted stand-in for requests.Session: records calls, keeps an order book by client id."""

    def __init__(self, post_code: int = 200, post_text: str = ""):
        self.calls, self.orders, self.post_code, self.post_text = [], {}, post_code, post_text
        self.headers = {}

    def request(self, method, url, params=None, json=None, timeout=None, **kw):
        self.calls.append((method, url, params, json))
        if url.endswith("/v2/orders:by_client_order_id"):
            o = self.orders.get(params["client_order_id"])
            return _Resp(200, o) if o else _Resp(404, {"message": "not found"})
        if method == "POST" and url.endswith("/v2/orders"):
            if self.post_code != 200:
                return _Resp(self.post_code, None, self.post_text)
            o = {"id": f"id{len(self.orders)}", "client_order_id": json["client_order_id"], "status": "accepted",
                 "filled_qty": "0", "filled_avg_price": None}
            self.orders[json["client_order_id"]] = o
            return _Resp(200, o)
        raise AssertionError(f"unexpected {method} {url}")


def _broker(sess) -> AlpacaBroker:
    b = AlpacaBroker("k", "s", "https://paper-api.alpaca.markets")
    b.s = sess
    return b


def test_alpaca_submit_is_idempotent_by_client_order_id():
    sess = _Session()
    b = _broker(sess)
    cid = make_client_order_id("T202612141500", "trendma-1a2b3c4d", "SPY", "buy")
    assert cid == "T202612141500-trendma-1a2b3c4d-SPY-buy"
    r1 = b.submit("SPY", 10, "buy", "day", cid, 601.2)
    r2 = b.submit("SPY", 10, "buy", "day", cid, 601.2)
    posts = [c for c in sess.calls if c[0] == "POST"]
    assert len(posts) == 1 and not r1.duplicate and r2.duplicate and r2.status == "accepted"
    body = posts[0][3]
    assert body["type"] == "limit" and body["limit_price"] == "601.2" and body["qty"] == "10"
    with pytest.raises(BrokerError):
        b.submit("SPY", 1.5, "buy", "day", "x")


def test_alpaca_duplicate_422_resolves_to_existing_and_403_is_a_rejection():
    sess = _Session(post_code=422, post_text='{"message":"client_order_id must be unique"}')
    sess_orders = sess.orders
    b = _broker(sess)
    # race: the lookup misses, the POST says duplicate, and the second lookup finds it
    orig = sess.request

    def req(method, url, params=None, json=None, timeout=None, **kw):
        r = orig(method, url, params=params, json=json, timeout=timeout)
        if method == "POST":
            sess_orders["c1"] = {"id": "z", "client_order_id": "c1", "status": "filled", "filled_qty": "3",
                                 "filled_avg_price": "10.5"}
        return r

    sess.request = req
    r = b.submit("AAA", 3, "buy", "day", "c1", 10.6)
    assert r.duplicate and r.status == "filled" and r.filled_avg_price == 10.5
    b2 = _broker(_Session(post_code=403, post_text='{"message":"insufficient buying power"}'))
    r = b2.submit("AAA", 3, "buy", "day", "c2", 10.6)
    assert r.status == "rejected" and "buying power" in r.error


def test_marketable_limit_and_id_length():
    assert marketable_limit(100.0, "buy", 15) == 100.15
    assert marketable_limit(100.0, "sell", 15) == 99.85
    assert marketable_limit(0.5, "buy", 15) == pytest.approx(0.5008, abs=1e-4)
    assert len(make_client_order_id("R" * 60, "S" * 60, "SYM", "sell")) == 128


def test_fake_alpaca_never_double_orders():
    f = FakeAlpaca(10_000, {"SPY": 100.0})
    r1 = f.submit("SPY", 10, "buy", "day", "c1", 100.15)
    r2 = f.submit("SPY", 10, "buy", "day", "c1", 100.15)
    assert r1.status == "filled" and r2.duplicate and f.pos["SPY"]["qty"] == 10
    assert float(f.account()["equity"]) == pytest.approx(10_000)
    f.submit("SPY", 5, "sell", "opg", "c2")
    assert f.orders["c2"]["status"] == "accepted"
    f.auction({"SPY": 101.0})
    assert f.pos["SPY"]["qty"] == 5


# ---- order timing ------------------------------------------------------------------------------
def test_market_phases(cfg):
    p = market_phase("US", ts("2026-12-14 14:07"), cfg)  # 09:07 ET
    assert p.pre_open and p.opg_ok and not p.open_
    p = market_phase("US", ts("2026-12-14 14:27"), cfg)  # 09:27 ET: past the opg cutoff
    assert p.pre_open and not p.opg_ok
    p = market_phase("US", ts("2026-12-14 20:07"), cfg)  # 15:07 ET
    assert p.open_ and p.cls_window and not p.after_flat
    p = market_phase("US", ts("2026-12-14 20:47"), cfg)  # 15:47 ET
    assert p.open_ and not p.cls_window and p.after_flat
    p = market_phase("US", ts("2026-12-14 21:07"), cfg)
    assert p.closed and not p.open_
    assert not market_phase("US", ts("2026-12-12 15:07"), cfg).is_session  # Saturday


def test_early_close_and_tsx_only_holiday(cfg):
    p = market_phase("US", ts("2026-12-24 17:07"), cfg)  # 12:07 ET, NYSE closes 13:00
    assert p.open_ and p.cls_window and not p.after_flat
    p = market_phase("US", ts("2026-12-24 17:52"), cfg)  # 12:52 ET
    assert p.open_ and p.after_flat and not p.cls_window
    assert market_phase("US", ts("2026-12-24 18:07"), cfg).closed
    # TSX is closed on 2026-12-28 (Boxing Day observed) while NYSE trades
    assert market_phase("US", ts("2026-12-28 15:07"), cfg).open_
    assert not market_phase("CA", ts("2026-12-28 15:07"), cfg).is_session


def test_desired_now_and_tif(cfg):
    pre = market_phase("US", ts("2026-12-14 14:07"), cfg)
    late_pre = market_phase("US", ts("2026-12-14 14:27"), cfg)
    mid = market_phase("US", ts("2026-12-14 16:07"), cfg)
    cls = market_phase("US", ts("2026-12-14 20:07"), cfg)
    flat = market_phase("US", ts("2026-12-14 20:47"), cfg)
    t = {"SPY": 10}
    assert desired_now("open", pre, t, {}) == t and tif_for("open", pre, "buy") == "opg"
    assert desired_now("open", late_pre, t, {}) is None
    assert desired_now("open", mid, t, {}) == t and tif_for("open", mid, "buy") == "day"
    # overnight: sold at the open, bought into the close
    assert desired_now("close", pre, t, {"SPY": 10}) == {} and tif_for("close", pre, "sell") == "opg"
    assert desired_now("close", cls, t, {}) == t and tif_for("close", cls, "buy") == "cls"
    assert tif_for("close", cls, "sell") == "day"
    assert desired_now("close", flat, t, {"SPY": 10}) is None  # past the cls cutoff: hold overnight
    # intraday: trade during the session, flat by 15:45
    assert desired_now("intraday", pre, t, {}) is None and tif_for("intraday", pre, "buy") is None
    assert desired_now("intraday", mid, t, {}) == t
    assert desired_now("intraday", flat, t, {"SPY": 10}) == {}
    # auction orders off (D-047): wait for the open, then day limits; overnight buys use day limits
    assert tif_for("open", pre, "buy", auction=False) is None and tif_for("close", pre, "sell", auction=False) is None
    assert tif_for("open", mid, "buy", auction=False) == "day" and tif_for("close", cls, "buy", auction=False) == "day"
    closed = market_phase("US", ts("2026-12-14 21:07"), cfg)
    assert all(desired_now(e, closed, t, {}) is None for e in ("open", "close", "intraday"))


def test_build_orders_nets_and_guards(cfg):
    mid = market_phase("US", ts("2026-12-14 16:07"), cfg)
    netted = {"SPY": {"delta": 20, "parts": {"a-1": 25, "b-2": -5}}, "TLT": {"delta": -3, "parts": {"a-1": -3}},
              "AAPL": {"delta": 1, "parts": {"a-1": 1}}, "MSFT": {"delta": 50, "parts": {"a-1": 50}},
              "JPM": {"delta": 0, "parts": {"a-1": 4, "b-2": -4}}}
    prices = {"SPY": 600.0, "TLT": 90.0, "AAPL": 50.0, "MSFT": 400.0, "JPM": 300.0}
    orders, notes = build_orders(netted, prices, {"a-1": "open", "b-2": "open"}, mid, "alpaca", "T1", cfg, {"MSFT"})
    by = {o.symbol: o for o in orders}
    assert set(by) == {"SPY", "TLT"}  # AAPL below min size, MSFT stale, JPM fully crossed
    assert by["SPY"].side == "buy" and by["SPY"].qty == 20 and by["SPY"].strategy_tag == "NET"
    assert by["SPY"].tif == "day" and by["SPY"].limit_price == marketable_limit(600.0, "buy", cfg["alpaca"]["limit_buffer_bps"])
    assert by["TLT"].side == "sell" and by["TLT"].client_order_id == "T1-a-1-TLT-sell"
    assert any("stale" in n for n in notes) and any("minimum" in n for n in notes)
    kept, n2 = enforce_buying_power(orders, 6_000.0)
    assert sum(o.qty * o.limit_price for o in kept if o.side == "buy") <= 6_000
    assert any(o.side == "sell" for o in kept) and n2
    kept, _ = enforce_buying_power(orders, 0.0)
    assert all(o.side == "sell" for o in kept)


# ---- TSX sim -------------------------------------------------------------------------------------
@pytest.fixture
def sim(cfg, market) -> TSXSimBroker:
    return TSXSimBroker(build_cost_model(cfg, market.meta), commission_cad=0.0)


def _q(sym, last, t):
    return pd.DataFrame({"last": [last], "quote_ts": [ts(t)]}, index=[sym])


def test_sim_market_order_fills_on_the_next_observed_price(sim):
    sub = ts("2026-12-14 15:07")
    r = sim.submit("RY.TO", 10, "buy", "day", "c1", None, sub)
    assert r.status == "new" and sim.submit("RY.TO", 10, "buy", "day", "c1", None, sub).duplicate
    assert sim.process(_q("RY.TO", 180.0, "2026-12-14 14:55"), None, sub) == []  # quote predates the order
    f = sim.process(_q("RY.TO", 181.0, "2026-12-14 15:10"), None, ts("2026-12-14 15:22"))
    o = f[0]
    assert o.status == "filled" and o.filled_qty == 10 and o.source_price == 181.0
    assert o.source_ts == ts("2026-12-14 15:10") and o.filled_avg_price > 181.0 and o.slippage_bps >= 8.0
    # a quote observed > 20 min after it printed is DELAYED and pays extra slippage
    sim.submit("TD.TO", 10, "sell", "day", "c2", None, sub)
    o2 = sim.process(_q("TD.TO", 100.0, "2026-12-14 15:10"), None, ts("2026-12-14 15:52"))[0]
    assert o2.delayed and o2.slippage_bps > o.slippage_bps and o2.filled_avg_price < 100.0


def test_sim_limit_fills_only_when_crossed_and_day_orders_expire(sim):
    sub = ts("2026-12-14 15:07")
    sim.submit("RY.TO", 5, "buy", "day", "L1", 99.0, sub)
    assert sim.process(_q("RY.TO", 100.0, "2026-12-14 15:10"), None, ts("2026-12-14 15:22")) == []
    o = sim.process(_q("RY.TO", 98.9, "2026-12-14 15:30"), None, ts("2026-12-14 15:37"))[0]
    assert o.filled_avg_price <= 99.0
    sim.submit("TD.TO", 5, "buy", "day", "L2", 50.0, sub)
    sim.process(_q("TD.TO", 60.0, "2026-12-14 20:30"), None, ts("2026-12-14 21:07"))  # after the 16:00 ET close
    assert sim.orders["L2"].status == "expired"
    assert sim.submit("TD.TO", 1.5, "buy", "day", "bad", None, sub).status == "rejected"


def test_sim_auction_orders_fill_at_the_official_price(sim):
    sim.submit("RY.TO", 7, "buy", "opg", "O1", None, ts("2026-12-14 14:07"))  # before the open: today's open
    sim.submit("TD.TO", 7, "buy", "cls", "C1", None, ts("2026-12-14 20:07"))
    daily = pd.DataFrame({"date": [pd.Timestamp("2026-12-14")] * 2, "symbol": ["RY.TO", "TD.TO"],
                          "open": [180.5, 90.0], "close": [182.0, 91.0]})
    assert sim.process(None, daily, ts("2026-12-14 14:20")) == []  # before the open
    f = {o.client_order_id: o for o in sim.process(None, daily, ts("2026-12-14 21:07"))}
    assert f["O1"].filled_avg_price == 180.5 and f["C1"].filled_avg_price == 91.0
    # an opg order sent after the open targets the next session
    o = sim.submit("RY.TO", 1, "buy", "opg", "O2", None, ts("2026-12-14 15:07"))
    assert pd.Timestamp(o.raw["session"]) == pd.Timestamp("2026-12-15")
    # round trip through the DB row
    assert SimOrder.from_row(json.loads(json.dumps(_jsonable(sim.orders["O1"].row())))).filled_avg_price == 180.5


def test_sim_cancel_all(sim):
    sim.submit("RY.TO", 1, "buy", "day", "k1", None, ts("2026-12-14 15:07"))
    assert sim.cancel_all() == 1 and sim.open_orders() == []


# ---- hard risk limits ----------------------------------------------------------------------------
def _cap(cfg, **kw):
    return {**cfg["risk"], **kw}


def test_long_only(cfg, meta):
    w, log = apply_limits({"AAPL": -0.05, "SPY": 0.1}, meta, _cap(cfg, allow_short_us=False), {"US": 70_000, "CA": 30_000},
                          100_000)
    assert "AAPL" not in w and log[0].rule == "long_only"


def test_single_name_caps(cfg, meta):
    w, log = apply_limits({"JPM": 0.20, "SPY": 0.30, "TLT": 0.10}, meta, cfg["risk"], {"US": 100_000}, 100_000)
    assert w["JPM"] == pytest.approx(cfg["risk"]["max_single_stock"])
    assert w["SPY"] == pytest.approx(cfg["risk"]["max_single_etf"])
    assert w["TLT"] == pytest.approx(0.10)
    assert {i.rule for i in log} == {"single_name_cap"}


def test_sector_cap_spans_countries_and_exempts_broad_etfs(cfg, meta):
    tgt = {"XLK": 0.20, "AAPL": 0.12, "MSFT": 0.10, "SPY": 0.25, "JPM": 0.15, "RY.TO": 0.10, "TD.TO": 0.10}
    w, log = apply_limits(tgt, meta, cfg["risk"], {"US": 200_000, "CA": 200_000}, 100_000)
    it = w["XLK"] + w["AAPL"] + w["MSFT"]
    fin = w["JPM"] + w["RY.TO"] + w["TD.TO"]
    assert it == pytest.approx(cfg["risk"]["max_sector"]) and fin == pytest.approx(cfg["risk"]["max_sector"])
    assert w["XLK"] / w["AAPL"] == pytest.approx(0.20 / 0.12)  # scaled proportionally
    assert w["SPY"] == pytest.approx(0.25)  # Broad US is not a sector
    assert {i.rule for i in log} == {"sector_cap"}


def test_sleeve_gross_no_leverage(cfg, meta):
    tgt = {"SPY": 0.25, "TLT": 0.25, "JPM": 0.15, "XIU.TO": 0.25}
    w, log = apply_limits(tgt, meta, _cap(cfg, allow_short_us=False), {"US": 50_000, "CA": 30_000}, 100_000)
    us = (w["SPY"] + w["TLT"] + w["JPM"]) * 100_000
    assert us == pytest.approx(50_000) and w["XIU.TO"] * 100_000 == pytest.approx(25_000)
    assert all(i.rule == "sleeve_gross" and i.symbol != "XIU.TO" for i in log)


def test_limits_hold_after_all_rules(cfg, meta):
    rng = np.random.default_rng(3)
    for _ in range(50):
        tgt = {s: float(x) for s, x in zip(meta.index, rng.uniform(-0.1, 0.5, len(meta)))}
        eq = {"US": float(rng.uniform(1e4, 1e5)), "CA": float(rng.uniform(1e4, 5e4))}
        w, _ = apply_limits(tgt, meta, cfg["risk"], eq, 100_000)
        for s, v in w.items():
            assert 0 < v <= (cfg["risk"]["max_single_etf"] if meta.at[s, "asset_type"] == "etf"
                             else cfg["risk"]["max_single_stock"]) + 1e-9
        for sec in ("Information Technology", "Financials"):
            assert sum(v for s, v in w.items() if meta.at[s, "sector"] == sec) <= cfg["risk"]["max_sector"] + 1e-9
        for m in ("US", "CA"):
            assert sum(v for s, v in w.items() if meta.at[s, "market"] == m) * 100_000 <= eq[m] + 1e-6


def test_stale_and_earnings_blackout(cfg, meta):
    st = stale_symbols({"SPY": 5.0, "AAPL": 31.0, "RY.TO": 33.0, "TD.TO": 40.0, "JPM": None}, meta, cfg["data"])
    assert st == {"AAPL", "TD.TO", "JPM"}
    earn = {"AAPL": [pd.Timestamp("2026-12-16")]}
    assert in_earnings_blackout("AAPL", pd.Timestamp("2026-12-14"), earn, 2)
    assert in_earnings_blackout("AAPL", pd.Timestamp("2026-12-18"), earn, 2)
    assert not in_earnings_blackout("AAPL", pd.Timestamp("2026-12-10"), earn, 2)
    assert not in_earnings_blackout("MSFT", pd.Timestamp("2026-12-16"), earn, 2)


def test_kill_switches(cfg):
    r = cfg["risk"]
    assert evaluate_kill(100_000, 100_000, 100_000, r).action == "none"
    assert evaluate_kill(96_900, 100_000, 100_000, r).action == "flatten_daily"
    assert evaluate_kill(97_100, 100_000, 100_000, r).action == "none"
    k = evaluate_kill(92_900, 95_000, 100_000, r)  # −2.2% today, −7.1% on the week
    assert k.action == "halt_weekly" and k.week_return == pytest.approx(-0.071)
    now = ts("2026-12-15 15:07")
    assert trading_allowed({"TRADING_ENABLED": True}, now) == (True, "")
    assert not trading_allowed({"TRADING_ENABLED": False}, now)[0]
    assert not trading_allowed({"halt_until": "2026-12-16 14:30:00+00:00"}, now)[0]
    assert trading_allowed({"halt_until": "2026-12-15 14:30:00+00:00"}, now)[0]


# ---- allocator -----------------------------------------------------------------------------------
def _r(vol, n=80, seed=0):
    return pd.Series(np.random.default_rng(seed).normal(0, 1, n)).pipe(lambda x: x / x.std() * vol)


def test_strategy_weights_inverse_vol_capped(cfg):
    a = cfg["allocator"]
    w = strategy_weights({"A": _r(0.01, seed=1), "B": _r(0.02, seed=2), "C": _r(0.04, seed=3)}, a)
    assert all(v <= a["max_weight_per_strategy"] + 1e-9 for v in w.values())
    assert sum(w.values()) <= 1 + 1e-9
    one = strategy_weights({"A": _r(0.01)}, a)
    assert one["A"] == pytest.approx(a["max_weight_per_strategy"])  # the rest stays in cash
    six = strategy_weights({k: _r(0.01 * (i + 1), seed=i) for i, k in enumerate("ABCDEF")}, a)
    assert sum(six.values()) == pytest.approx(1.0) and six["A"] > six["F"]
    off = strategy_weights({"A": _r(0.01)}, a, "RISK-OFF")
    assert off["A"] == pytest.approx(a["max_weight_per_strategy"] * a["regime_scale"]["RISK-OFF"])


def test_book_targets_push_clips_back_into_strategies(cfg, meta):
    sw = {"A": 0.30, "B": 0.30}
    tgt = {"A": {"JPM": 1.0}, "B": {"JPM": 0.5, "SPY": 0.5}}
    bt = book_targets(sw, tgt, meta, cfg["risk"], {"US": 70_000, "CA": 30_000}, 100_000)
    assert bt.symbol_weights["JPM"] == pytest.approx(cfg["risk"]["max_single_stock"])
    tot_jpm = bt.per_strategy["A"]["JPM"] + bt.per_strategy["B"]["JPM"]
    assert tot_jpm == pytest.approx(bt.symbol_weights["JPM"])
    assert bt.per_strategy["A"]["JPM"] / bt.per_strategy["B"]["JPM"] == pytest.approx(2.0)
    assert bt.per_strategy["B"]["SPY"] == pytest.approx(0.15)


def _ev(passed, sr=1.2, dsr=0.97, dd=0.10, pbo=0.1, trades=80, fragile=False):
    return {"passed": passed, "oos_sharpe": sr, "dsr": dsr, "pbo": pbo, "oos_max_dd": dd, "oos_trades": trades,
            "fragile": fragile}


NOW = pd.Timestamp("2027-02-01 22:13", tz="UTC")


def _days(vals, end="2027-02-01"):
    return pd.Series(vals, index=pd.bdate_range(end=end, periods=len(vals)), dtype=float)


def _st(status="candidate", fwd=(), exp=(0.0005, 0.01), bt_dd=0.10, group="g", ev=None, since=None, oos=None):
    return lc.StrategyState(status, pd.Timestamp(since, tz="UTC") if since else None, _days(list(fwd)), exp, bt_dd,
                            group, ev, oos)


def test_screen_is_looser_than_strict_but_still_a_bar(cfg):
    assert lc.screen_pass(_ev(True), cfg)[0]
    assert lc.screen_pass(_ev(False, sr=0.7, dsr=0.0, dd=0.20, pbo=0.4), cfg)[0]  # failed strict, clears the screen
    ok, why = lc.screen_pass(_ev(False, sr=0.4, dd=0.30, pbo=0.6, trades=10, fragile=True), cfg)
    assert not ok and all(w in why for w in ("Sharpe", "drawdown", "PBO", "trades", "2× costs"))
    assert not lc.screen_pass(None, cfg)[0]


def test_risk_officer_drawdown_limit_scales_with_the_backtest(cfg):
    ro = cfg["risk_officer"]
    # backtest max DD 4% → limit max(3% floor, 1.5 × 4%) = 6%: a 7% drawdown is cut, a 5% one isn't
    assert "drawdown" in lc.risk_check(_days([0.0, -0.035, -0.035]), (0.0, 0.05), 0.04, cfg)
    assert lc.risk_check(_days([0.0, -0.025, -0.025]), (0.0, 0.05), 0.04, cfg) is None
    # a deep backtest drawdown never allows more than the cap
    assert "limit 10.0%" in lc.risk_check(_days([-0.06, -0.06]), (0.0, 0.05), 0.40, cfg)
    # z rule: needs z_min_sessions, then cuts results far below the backtest
    bad = [-0.02] * ro["z_min_sessions"]
    assert "z-score" in lc.risk_check(_days(bad), (0.001, 0.005), 0.5, {**cfg, "risk_officer": {**ro, "dd_cap": 1.0}})
    assert lc.risk_check(_days(bad[:-1]), (0.001, 0.005), 0.5, {**cfg, "risk_officer": {**ro, "dd_cap": 1.0}}) is None
    assert lc.risk_check(_days([]), (0.0, 0.01), 0.1, cfg) is None


def test_lifecycle_day0_strict_pass_goes_live_and_screened_take_shadow_seats(cfg):
    states = {"S": _st(ev=_ev(True)), "M": _st(ev=_ev(False, sr=0.8, dsr=0.0), group="h"),
              "F": _st(ev=_ev(False, sr=0.2)), "BASE": _st(ev=_ev(False, sr=0.6))}
    by = {c.strategy_id: c for c in lc.review(states, cfg, NOW, day0=True, baseline_id="BASE")}
    assert by["S"].new == "live" and "passed validation" in by["S"].reason
    assert by["M"].new == "shadow" and "screen passed" in by["M"].reason
    assert "F" not in by  # failed the screen: no seat, stays a candidate
    assert "BASE" not in by  # something holds capital, so the baseline isn't needed


def test_lifecycle_baseline_fallback_and_step_aside(cfg):
    ch = lc.review({"X": _st(ev=_ev(False, sr=0.2)), "BASE": _st()}, cfg, NOW, day0=True, baseline_id="BASE")
    assert [(c.strategy_id, c.new) for c in ch] == [("BASE", "live")]
    # probation doesn't displace the baseline; full live does
    p = cfg["pipeline"]
    good = [0.002] * p["probation_sessions"]
    states = {"BASE": _st("live", [0.0] * 3), "P": _st("probation", good, since="2026-12-01")}
    ch = {c.strategy_id: c.new for c in lc.review(states, cfg, NOW, baseline_id="BASE")}
    assert ch == {"P": "live", "BASE": "shadow"}


def test_lifecycle_shadow_to_probation_needs_sessions_and_consistency(cfg):
    cfg = {**cfg, "board": {**cfg["board"], "require_approval": False}}  # automatic path (pre-D-043)
    p = cfg["pipeline"]
    n = p["shadow_min_sessions"]
    ev = _ev(False, sr=0.8, dsr=0.0)
    early = {"A": _st("shadow", [0.001] * (n - 1), ev=ev, since="2026-12-01")}
    assert not lc.review(early, cfg, NOW)  # not enough sessions yet
    ok = {"A": _st("shadow", [0.001] * n, ev=ev, since="2026-12-01")}
    ch = lc.review(ok, cfg, NOW)
    assert ch[0].new == "probation" and f"{p['probation_capital']:.0%}" in ch[0].reason
    # a strict pass needs fewer shadow sessions
    strict = {"A": _st("shadow", [0.001] * p["strict_shadow_min_sessions"], ev=_ev(True), since="2026-12-01")}
    assert lc.review(strict, cfg, NOW)[0].new == "probation"
    # results far below the backtest retire it instead
    bad = {"A": _st("shadow", [-0.02] * n, exp=(0.001, 0.005), ev=ev, since="2026-12-01")}
    assert lc.review(bad, cfg, NOW)[0].new == "retired"
    # out of time
    old = {"A": _st("shadow", [0.0] * p["shadow_max_sessions"], exp=(0.0, 0.01), since="2026-10-01")}
    old["A"].forward.iloc[0] = -0.05  # z below probation_min_z but not a contradiction
    assert lc.review(old, cfg, NOW)[0].new == "retired"


def test_lifecycle_capital_slots_correlation_and_cuts(cfg):
    cfg = {**cfg, "board": {**cfg["board"], "require_approval": False}}  # automatic path (pre-D-043)
    p, a = cfg["pipeline"], cfg["allocator"]
    r = _r(0.01, n=300, seed=5)
    n = p["shadow_min_sessions"]
    states = {f"L{i}": _st("live", [0.001] * 3, oos=_r(0.01, n=300, seed=10 + i)) for i in range(a["max_live"] - 1)}
    states["A"] = _st("shadow", [0.001] * n, ev=_ev(False, sr=0.8), since="2026-12-01", oos=r)
    states["B"] = _st("shadow", [0.0015] * n, ev=_ev(False, sr=0.8), since="2026-12-01", oos=r * 1.1)
    ch = {c.strategy_id: c.new for c in lc.review(states, cfg, NOW)}
    assert list(ch.values()).count("probation") == 1  # one free slot, and A/B are too correlated anyway
    # the risk officer cuts a capital holder nightly too
    states = {"L": _st("live", [-0.05, -0.05], bt_dd=0.04, since="2027-01-20")}
    ch = lc.review(states, cfg, NOW)
    assert ch[0].new == "cut" and ch[0].reason.startswith("risk officer:")


def test_lifecycle_admission_seats_diversity_and_cooldown(cfg):
    p = cfg["pipeline"]
    ev = _ev(False, sr=0.8, dsr=0.0)
    states = {f"G{i}": _st(ev=ev, group="same") for i in range(p["max_shadow_per_family"] + 2)}
    states["H"] = _st(ev=ev, group="other")
    states["C"] = _st("cut", ev=ev, group="third", since="2027-01-25")  # cut 5 sessions ago: cooling down
    ch = lc.review(states, cfg, NOW, admit_only=True)
    seated = [c.strategy_id for c in ch if c.new == "shadow"]
    assert len([s for s in seated if s.startswith("G")]) == p["max_shadow_per_family"] and "H" in seated
    assert "C" not in seated
    states["C"].since = pd.Timestamp("2026-11-01", tz="UTC")
    assert "C" in [c.strategy_id for c in lc.review(states, cfg, NOW, admit_only=True)]
    # admit_only never promotes or cuts
    states = {"L": _st("live", [-0.05, -0.05], bt_dd=0.04), "S": _st("shadow", [0.001] * 30, ev=ev, since="2026-12-01")}
    assert lc.review(states, cfg, NOW, admit_only=True) == []


def test_review_trims_leftover_shadows_to_the_caps(cfg):
    """Shadows from before the caps (D-033): failing ones retire, then the weakest beyond the seat and
    per-group caps; the strongest are kept and the baseline is untouched."""
    p = cfg["pipeline"]
    states = {f"g{i % 8}-{i}": _st("shadow", fwd=[0.0] * 3, group=f"g{i % 8}", ev=_ev(False, sr=0.6 + i / 100),
                                   since="2027-01-28") for i in range(40)}
    states["bad"] = _st("shadow", fwd=[0.0] * 3, group="gx", ev=_ev(False, sr=0.2), since="2027-01-28")
    states["base"] = _st("live", fwd=[0.0] * 3, group="inverse_vol", ev=_ev(False, sr=0.9), since="2027-01-28")
    ch = lc.review(states, cfg, NOW, baseline_id="base")
    new = {c.strategy_id: c.new for c in ch}
    assert new["bad"] == "retired"
    left = [k for k, v in states.items() if new.get(k, v.status) == "shadow"]
    assert len(left) <= p["max_shadow"] and "base" not in new
    groups = pd.Series([states[k].group for k in left]).value_counts()
    assert groups.max() <= p["max_shadow_per_family"]
    for g in groups.index:  # within each group the best screen results are the ones kept
        kept = sorted(states[k].evaluation["oos_sharpe"] for k in left if states[k].group == g)
        gone = [states[k].evaluation["oos_sharpe"] for k in states if states[k].group == g and k not in left]
        assert not gone or min(kept) > max(gone)
    assert all("cap" in c.reason or "capacity" in c.reason or "screen" in c.reason for c in ch if c.new == "retired")


def test_scoreboard_thompson_floor_decay_and_events(cfg):
    from quant.generator import scoreboard as sb

    ev = {"a1": _ev(False, sr=0.8), "a2": _ev(False, sr=0.8), "b1": _ev(False, sr=0.1)}
    changes = lc.review({k: _st(ev=e, group=k[0]) for k, e in ev.items()}, cfg, NOW, admit_only=True)
    events = lc.scoreboard_events(changes, ev, {"a1": "a", "a2": "a", "b1": "b"}, cfg)
    assert sorted(events) == [("a", "screen_pass"), ("a", "screen_pass"), ("b", "screen_fail")]
    # a re-test of an already-known strategy is not new evidence
    again = lc.scoreboard_events([], ev, {"a1": "a", "a2": "a", "b1": "b"}, cfg, fresh={"b1"})
    assert again == [("b", "screen_fail")]
    sc = sb.update({}, events + [("a", "graduated"), ("b", "cut")], cfg)
    assert sb.mean(sc["a"]) > sb.mean(sc["b"]) and sc["a"]["n"]["screen_pass"] == 2
    rng = np.random.default_rng(0)
    alloc = [sb.allocate(["a", "b", "c"], sc, 300, cfg, rng) for _ in range(200)]
    assert all(sum(x.values()) == 300 for x in alloc)
    assert np.mean([x["a"] for x in alloc]) > np.mean([x["b"] for x in alloc])
    assert min(x["b"] for x in alloc) >= int(cfg["scoreboard"]["explore_floor"] * 300)  # never starved
    d = sb.decay(sc, cfg)
    a0, b0 = cfg["scoreboard"]["prior"]
    assert a0 < d["a"]["alpha"] < sc["a"]["alpha"] and b0 < d["b"]["beta"] < sc["b"]["beta"]


def test_mark_out_closes_simulated_shares_keeping_pnl():
    from quant.ledger.ledger import VirtualBook

    b = VirtualBook("S", "US", 0.0, shadow=True)
    b.fill("SPY", 10, 100.0)
    b.mark_out({"SPY": 105.0})
    assert b.qty == {} and b.cash == pytest.approx(50.0) and b.value({}) == pytest.approx(50.0)


# ---- registry, run ids, DB --------------------------------------------------------------------
def test_registry_round_trip_keeps_ids(cfg):
    for s in base_strategies(cfg):
        spec = json.loads(json.dumps(_jsonable(to_spec(s))))
        s2 = from_spec(spec, cfg)
        assert s2.id == s.id and s2.execution == s.execution and s2.shadow_only == s.shadow_only


def test_slot_run_id_is_stable_within_a_slot():
    assert slot_run_id("T", ts("2026-12-14 15:07")) == slot_run_id("T", ts("2026-12-14 15:14:59")) == "T202612141500"
    assert slot_run_id("T", ts("2026-12-14 15:22")) == "T202612141515"


def test_postgrest_filters_and_requests():
    assert PostgrestDB._filters({"a": 1, "b": True, "c": None, "d": "x"}, {"ts": ts("2026-12-14")}) == {
        "a": "eq.1", "b": "eq.true", "c": "is.null", "d": "eq.x", "ts": "gte.2026-12-14T00:00:00+00:00"}
    db = PostgrestDB("https://example.supabase.co/", "svc")
    seen = []

    class S:
        headers = {}

        def request(self, method, url, params=None, data=None, headers=None, timeout=None):
            seen.append((method, url, params, data, headers))
            return _Resp(200, [{"key": "k", "value": 1}]) if method == "GET" else _Resp(201)

    db.s = S()
    db.upsert("settings", {"key": "k", "value": np.float64(np.nan)}, "key")
    m, url, params, data, headers = seen[-1]
    assert url == "https://example.supabase.co/rest/v1/settings" and params == {"on_conflict": "key"}
    assert "merge-duplicates" in headers["Prefer"] and json.loads(data) == [{"key": "k", "value": None}]
    assert db.get_setting("k") == 1
    assert seen[-1][2] == {"select": "*", "key": "eq.k", "limit": "1"}
    seen.clear()
    db.insert("positions", [{"a": 1}, {"a": 2, "shadow": True}, {"a": 3}])  # mixed key sets → 2 requests
    bodies = [json.loads(c[3]) for c in seen]
    assert sorted(len(b) for b in bodies) == [1, 2] and all(len({tuple(sorted(r)) for r in b}) == 1 for b in bodies)


def test_memory_db_upsert_select_update():
    db = MemoryDB()
    db.upsert("t", [{"id": 1, "v": "a", "ts": ts("2026-12-14")}, {"id": 2, "v": "b", "ts": ts("2026-12-15")}], "id")
    db.upsert("t", {"id": 1, "v": "c"}, "id")
    assert len(db.select("t")) == 2 and db.select("t", eq={"id": 1})[0]["v"] == "c"
    assert [r["id"] for r in db.select("t", order="id.desc")] == [2, 1]
    assert [r["id"] for r in db.select("t", gte={"ts": ts("2026-12-15")})] == [2]
    db.update("t", {"v": "z"}, {"id": 2})
    db.delete("t", {"id": 1})
    assert db.select("t") == [{"id": 2, "v": "z", "ts": "2026-12-15T00:00:00+00:00"}]
    db.set_setting("TRADING_ENABLED", False)
    assert db.get_setting("TRADING_ENABLED") is False and db.get_setting("missing", 5) == 5


def test_lifecycle_needs_a_board_vote_when_required(cfg):
    """D-043: with the board on, shadow strategies are never promoted automatically."""
    n = cfg["pipeline"]["shadow_min_sessions"]
    ok = {"A": _st("shadow", [0.001] * (n + 5), ev=_ev(False, sr=0.8, dsr=0.0), since="2026-12-01")}
    assert not [c for c in lc.review(ok, cfg, NOW) if c.new == "probation"]


def test_owner_picked_holder_replaces_the_baseline_and_falls_back(cfg):
    """D-055: Kai put a strategy that hasn't passed every test in the live seat. The nightly review leaves it
    there even if its screen slips, the baseline stays out, and the baseline returns if the risk officer cuts it."""
    ok = {"PICK": _st("live", ev=_ev(False, sr=0.2)), "BASE": _st("shadow")}
    assert lc.review(ok, cfg, NOW, baseline_id="BASE") == []
    bad = {"PICK": _st("live", fwd=(-0.06, -0.06), ev=_ev(False, sr=0.2)), "BASE": _st("shadow")}
    assert {c.strategy_id: c.new for c in lc.review(bad, cfg, NOW, baseline_id="BASE")} == {"PICK": "cut", "BASE": "live"}
