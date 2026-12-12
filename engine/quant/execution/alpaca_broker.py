"""Alpaca **paper** broker (SPEC §9.2). There is no live path: construction fails unless the base URL
is exactly ``https://paper-api.alpaca.markets``.

Endpoints used (checked in the Alpaca docs, see research/NOTES.md §5):
``GET /v2/account``, ``GET /v2/clock``, ``GET /v2/positions``, ``GET /v2/orders``,
``GET /v2/orders:by_client_order_id?client_order_id=…``, ``POST /v2/orders``,
``DELETE /v2/orders/{id}``, ``DELETE /v2/positions?cancel_orders=true`` (kill switch).

Idempotency: every order carries ``client_order_id = {run_id}-{strategy}-{symbol}-{side}``. Before
submitting, the broker looks the id up. If it already exists, the existing order is returned and
nothing is submitted. Alpaca also rejects a duplicate id (HTTP 422 "client_order_id must be unique"),
and that case is resolved by the same lookup. So a rerun of the same run never double-orders.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import requests

from quant.config import assert_paper_endpoint, normalize_base_url


class BrokerError(RuntimeError):
    pass


@dataclass
class OrderResult:
    client_order_id: str
    broker_order_id: str | None
    status: str  # new | accepted | filled | partially_filled | rejected | canceled | expired | ...
    filled_qty: float
    filled_avg_price: float | None
    raw: dict
    error: str | None = None
    duplicate: bool = False  # the id already existed: nothing new was submitted


def make_client_order_id(run_id: str, strategy: str, symbol: str, side: str) -> str:
    cid = f"{run_id}-{strategy}-{symbol}-{side}"
    return cid[:128]  # Alpaca's client_order_id limit


def marketable_limit(last: float, side: str, buffer_bps: float) -> float:
    """Buy at last + buffer, sell at last − buffer, rounded to a valid tick (1¢ ≥ $1, else 0.01¢)."""
    px = last * (1 + buffer_bps / 1e4) if side == "buy" else last * (1 - buffer_bps / 1e4)
    return round(px, 2) if px >= 1 else round(px, 4)


class AlpacaBroker:
    name = "alpaca"

    def __init__(self, key: str, secret: str, base_url: str, timeout: float = 20.0, log=None) -> None:
        self.base_url = normalize_base_url(base_url)
        assert_paper_endpoint(self.base_url)  # raises LiveTradingRefused for anything else
        if not key or not secret:
            raise BrokerError("Alpaca key/secret missing")
        self.s = requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        self.timeout = timeout
        self.log = log

    # ---- low level ---------------------------------------------------------------------------
    def _req(self, method: str, path: str, **kw) -> requests.Response:
        last = None
        for attempt in range(3):
            try:
                r = self.s.request(method, f"{self.base_url}{path}", timeout=self.timeout, **kw)
            except requests.RequestException as exc:
                last = exc
                time.sleep(1.0 + attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                last = BrokerError(f"HTTP {r.status_code}")
                time.sleep(1.0 + 2 * attempt)
                continue
            return r
        raise BrokerError(f"{method} {path} failed: {last}")

    def _json(self, method: str, path: str, **kw) -> Any:
        r = self._req(method, path, **kw)
        if r.status_code >= 400:
            raise BrokerError(f"{method} {path}: HTTP {r.status_code} {r.text[:200]}")
        return r.json() if r.content else None

    # ---- reads -------------------------------------------------------------------------------
    def account(self) -> dict:
        return self._json("GET", "/v2/account")

    def clock(self) -> dict:
        return self._json("GET", "/v2/clock")

    def positions(self) -> dict[str, dict]:
        return {p["symbol"]: p for p in self._json("GET", "/v2/positions")}

    def open_orders(self) -> list[dict]:
        return self._json("GET", "/v2/orders", params={"status": "open", "limit": 500})

    def shortable(self, symbols: list[str]) -> set[str]:
        """Symbols Alpaca will let us short now: tradable, shortable and easy to borrow (D-044; Alpaca
        opens shorts only in easy-to-borrow names). Any error → not shortable (fail closed)."""
        out = set()
        for s in symbols:
            try:
                a = self._json("GET", f"/v2/assets/{s}")
            except Exception:  # noqa: BLE001
                continue
            if a and a.get("tradable") and a.get("shortable") and a.get("easy_to_borrow"):
                out.add(s)
        return out

    def order_by_client_id(self, cid: str) -> dict | None:
        r = self._req("GET", "/v2/orders:by_client_order_id", params={"client_order_id": cid})
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise BrokerError(f"lookup {cid}: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    # ---- writes ------------------------------------------------------------------------------
    def submit(self, symbol: str, qty: int, side: str, tif: str, client_order_id: str,
               limit_price: float | None = None) -> OrderResult:
        if qty <= 0 or int(qty) != qty:
            raise BrokerError(f"whole positive share quantities only (got {qty})")
        if side not in ("buy", "sell"):
            raise BrokerError(side)
        existing = self.order_by_client_id(client_order_id)
        if existing:
            return self._result(existing, duplicate=True)
        body = {"symbol": symbol, "qty": str(int(qty)), "side": side, "time_in_force": tif,
                "client_order_id": client_order_id}
        if limit_price is not None:
            body.update({"type": "limit", "limit_price": f"{limit_price}"})
        else:
            body["type"] = "market"
        r = self._req("POST", "/v2/orders", json=body)
        if r.status_code == 422 and "client_order_id" in r.text:
            existing = self.order_by_client_id(client_order_id)
            if existing:
                return self._result(existing, duplicate=True)
        if r.status_code in (403, 422):
            # 403 = forbidden (e.g. buying power / PDT-style rejection), 422 = invalid. Log, don't crash.
            return OrderResult(client_order_id, None, "rejected", 0.0, None, {"http": r.status_code},
                               error=r.text[:300])
        if r.status_code >= 400:
            raise BrokerError(f"submit {client_order_id}: HTTP {r.status_code} {r.text[:200]}")
        return self._result(r.json())

    def cancel(self, broker_order_id: str) -> None:
        r = self._req("DELETE", f"/v2/orders/{broker_order_id}")
        if r.status_code not in (200, 204, 404, 422):
            raise BrokerError(f"cancel {broker_order_id}: HTTP {r.status_code}")

    def poll(self, cids: list[str], seconds: float = 60.0, every: float = 3.0) -> dict[str, OrderResult]:
        """Poll orders until all are terminal or ``seconds`` elapse."""
        out: dict[str, OrderResult] = {}
        deadline = time.time() + seconds
        pending = list(cids)
        while pending:
            for cid in list(pending):
                o = self.order_by_client_id(cid)
                if o is None:
                    pending.remove(cid)
                    continue
                res = self._result(o)
                out[cid] = res
                if res.status in ("filled", "canceled", "expired", "rejected", "done_for_day", "replaced"):
                    pending.remove(cid)
            if not pending or time.time() >= deadline:
                break
            time.sleep(every)
        return out

    def close_all(self) -> list[dict]:
        """Kill switch: cancel every open order and liquidate every position."""
        r = self._req("DELETE", "/v2/positions", params={"cancel_orders": "true"})
        if r.status_code >= 400:
            raise BrokerError(f"close_all: HTTP {r.status_code} {r.text[:200]}")
        return r.json() if r.content else []

    @staticmethod
    def _result(o: dict, duplicate: bool = False) -> OrderResult:
        fp = o.get("filled_avg_price")
        return OrderResult(o.get("client_order_id", ""), o.get("id"), o.get("status", "unknown"),
                           float(o.get("filled_qty") or 0.0), float(fp) if fp not in (None, "") else None, o,
                           duplicate=duplicate)
