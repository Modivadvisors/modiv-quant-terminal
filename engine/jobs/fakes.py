"""In-process stand-in for the Alpaca paper API, for ``make trade-dry`` and the job tests.

Same method surface as ``AlpacaBroker``. Day limit orders fill immediately if marketable against the
injected last price; ``opg``/``cls`` orders stay ``accepted`` until ``auction(prices)`` is called
(the tests call it to simulate the opening/closing auction). Never talks to the network.

Short sales follow Alpaca's rules as documented (D-044, research/NOTES.md): a sell beyond the long
position opens a short only in an easy-to-borrow symbol (``etb``), and one order may not go from long
to short (or short to long): it is rejected, the long must be closed first.
"""

from __future__ import annotations

import itertools

from quant.execution.alpaca_broker import OrderResult


class FakeAlpaca:
    name = "alpaca"

    def __init__(self, cash: float = 100_000.0, prices: dict[str, float] | None = None,
                 etb: set[str] | None = None) -> None:
        self.cash = float(cash)
        self.etb = set(prices or {}) if etb is None else set(etb)  # easy to borrow (shortable)
        self.pos: dict[str, dict] = {}
        self.prices = dict(prices or {})
        self.orders: dict[str, dict] = {}
        self._ids = itertools.count(1)
        self.closed_all = 0

    # reads -----------------------------------------------------------------------------------
    def _mv(self) -> float:
        return sum(p["qty"] * self.prices.get(s, p["avg"]) for s, p in self.pos.items())

    def account(self) -> dict:
        eq = self.cash + self._mv()
        return {"equity": f"{eq:.2f}", "cash": f"{self.cash:.2f}", "buying_power": f"{2 * eq:.2f}",
                "pattern_day_trader": False, "daytrade_count": 0, "trading_blocked": False, "status": "ACTIVE"}

    def clock(self) -> dict:
        return {"is_open": True}

    def positions(self) -> dict[str, dict]:
        out = {}
        for s, p in self.pos.items():
            px = self.prices.get(s, p["avg"])
            out[s] = {"symbol": s, "qty": str(p["qty"]), "avg_entry_price": str(p["avg"]), "current_price": str(px),
                      "market_value": str(p["qty"] * px), "unrealized_pl": str(p["qty"] * (px - p["avg"]))}
        return out

    def order_by_client_id(self, cid: str) -> dict | None:
        return self.orders.get(cid)

    def shortable(self, symbols: list[str]) -> set[str]:
        return {s for s in symbols if s in self.etb}

    # writes ----------------------------------------------------------------------------------
    def submit(self, symbol, qty, side, tif, client_order_id, limit_price=None) -> OrderResult:
        if client_order_id in self.orders:
            return self._res(self.orders[client_order_id], duplicate=True)
        o = {"id": f"fake-{next(self._ids)}", "client_order_id": client_order_id, "symbol": symbol, "qty": int(qty),
             "side": side, "time_in_force": tif, "limit_price": limit_price, "status": "accepted", "filled_qty": "0",
             "filled_avg_price": None}
        self.orders[client_order_id] = o
        if side == "buy" and tif == "day" and (limit_price or 0) * qty > self.cash:
            o["status"] = "rejected"
            return self._res(o)
        held = self.pos.get(symbol, {}).get("qty", 0)
        after = held + (qty if side == "buy" else -qty)
        if (held > 0 > after) or (held < 0 < after):
            o.update(status="rejected", error="cannot flip long/short in one order")
            return self._res(o)
        if after < 0 and side == "sell" and symbol not in self.etb:
            o.update(status="rejected", error="asset cannot be sold short")
            return self._res(o)
        if tif == "day":
            px = self.prices.get(symbol)
            if px is not None and (limit_price is None or (side == "buy" and px <= limit_price)
                                   or (side == "sell" and px >= limit_price)):
                self._fill(o, px)
        return self._res(o)

    def auction(self, prices: dict[str, float]) -> None:
        for o in self.orders.values():
            if o["status"] == "accepted" and o["time_in_force"] in ("opg", "cls") and o["symbol"] in prices:
                self._fill(o, prices[o["symbol"]])

    def _fill(self, o: dict, px: float) -> None:
        q = o["qty"] if o["side"] == "buy" else -o["qty"]
        p = self.pos.setdefault(o["symbol"], {"qty": 0, "avg": 0.0})
        if p["qty"] == 0 or (p["qty"] > 0) == (q > 0):  # opening or adding (long or short)
            p["avg"] = (abs(p["qty"]) * p["avg"] + abs(q) * px) / (abs(p["qty"]) + abs(q))
        p["qty"] += q
        if p["qty"] == 0:
            self.pos.pop(o["symbol"])
        self.cash -= q * px
        o.update({"status": "filled", "filled_qty": str(o["qty"]), "filled_avg_price": str(px)})

    def poll(self, cids, seconds: float = 0.0, every: float = 0.0) -> dict[str, OrderResult]:
        return {c: self._res(self.orders[c]) for c in cids if c in self.orders}

    def cancel(self, broker_order_id: str) -> None:
        for o in self.orders.values():
            if o["id"] == broker_order_id and o["status"] == "accepted":
                o["status"] = "canceled"

    def close_all(self) -> list[dict]:
        self.closed_all += 1
        for o in self.orders.values():
            if o["status"] == "accepted":
                o["status"] = "canceled"
        for s, p in list(self.pos.items()):
            px = self.prices.get(s, p["avg"])
            self.cash += p["qty"] * px
            self.pos.pop(s)
        return []

    @staticmethod
    def _res(o: dict, duplicate: bool = False) -> OrderResult:
        fp = o.get("filled_avg_price")
        return OrderResult(o["client_order_id"], o["id"], o["status"], float(o.get("filled_qty") or 0),
                           float(fp) if fp else None, o, duplicate=duplicate)
