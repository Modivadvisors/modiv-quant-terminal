"""Simulated TSX broker (SPEC §9.2): same interface as the Alpaca broker, CAD, whole fills only.

Fill rules
----------
* **Market-style** (``limit_price=None``, tif ``day``): fills at the *next observed* price after
  submission, i.e. the first quote whose timestamp is later than the order. Buys pay
  ``last × (1 + slippage)`` and sells get ``last × (1 − slippage)``. Slippage = max(8 bps, ½ spread),
  plus 5 bps if the quote is DELAYED (from the cost model).
* **Limit** (tif ``day``): fills only if a later observed price crosses the limit. The fill price is the
  limit or better, after slippage (a buy never pays more than its limit).
* **opg / cls**: fill at the official open / close of the target session (the daily bar), once it exists.
* Day orders that are still open after their session closes expire.

Every fill records the source quote's price and timestamp, so the dashboard and the verdict can
show exactly which observation it came from. Quotes come from yfinance ``.TO`` 1-minute bars, which
are often ~15 minutes delayed, so a CA market order typically fills on the *next* trade run.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from quant.calendars import get_calendar


@dataclass
class SimOrder:
    client_order_id: str
    symbol: str
    qty: int
    side: str  # buy | sell
    tif: str  # day | opg | cls
    limit_price: float | None
    submitted_at: pd.Timestamp
    session: pd.Timestamp  # the TSX session this order targets
    status: str = "new"  # new | filled | expired | rejected
    filled_qty: int = 0
    filled_avg_price: float | None = None
    filled_at: pd.Timestamp | None = None
    source_price: float | None = None
    source_ts: pd.Timestamp | None = None
    slippage_bps: float = 0.0
    fees: float = 0.0
    delayed: bool = False
    reason: str = ""

    def row(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_row(cls, r: dict) -> SimOrder:
        f = dict(r)
        for k in ("submitted_at", "session", "filled_at", "source_ts"):
            if f.get(k) is not None:
                f[k] = pd.Timestamp(f[k])
        s = f["session"]  # a session label is a naive date; the DB stores it as midnight UTC
        f["session"] = (s.tz_convert("UTC").tz_localize(None) if s.tzinfo else s).normalize()
        f["qty"] = int(f["qty"])
        f["filled_qty"] = int(f.get("filled_qty") or 0)
        return cls(**{k: f[k] for k in cls.__dataclass_fields__ if k in f})


@dataclass
class SimResult:
    client_order_id: str
    broker_order_id: str | None
    status: str
    filled_qty: float
    filled_avg_price: float | None
    raw: dict
    error: str | None = None
    duplicate: bool = False


class TSXSimBroker:
    name = "tsx_sim"

    def __init__(self, cost_model, orders: list[SimOrder] | None = None, commission_cad: float | None = None) -> None:
        self.cm = cost_model
        self.orders: dict[str, SimOrder] = {o.client_order_id: o for o in (orders or [])}
        self.commission = commission_cad
        self.cal = get_calendar("CA")

    def _session_for(self, ts: pd.Timestamp, tif: str) -> pd.Timestamp:
        """Session an order submitted at ``ts`` targets: today's if it's a session and (for opg)
        before the open / (for day, cls) before the close; otherwise the next session."""
        ts = pd.Timestamp(ts).tz_convert("UTC")
        day = ts.tz_convert("America/Toronto").tz_localize(None).normalize()
        if self.cal.is_session(day):
            open_, close = self.cal.session_open(day), self.cal.session_close(day)
            if (tif == "opg" and ts < open_) or (tif in ("day", "cls") and ts < close):
                return day
        return self.cal.next_session(day) if self.cal.is_session(day) else self.cal.date_to_session(day, "next")

    def submit(self, symbol: str, qty: int, side: str, tif: str, client_order_id: str,
               limit_price: float | None = None, now: pd.Timestamp | None = None) -> SimResult:
        if client_order_id in self.orders:
            return self._result(self.orders[client_order_id], duplicate=True)
        if qty <= 0 or int(qty) != qty or side not in ("buy", "sell") or tif not in ("day", "opg", "cls"):
            return SimResult(client_order_id, None, "rejected", 0, None, {}, error="invalid order")
        now = pd.Timestamp(now or pd.Timestamp.now(tz="UTC"))
        o = SimOrder(client_order_id, symbol, int(qty), side, tif, limit_price, now, self._session_for(now, tif))
        self.orders[client_order_id] = o
        return self._result(o)

    def process(self, quotes: pd.DataFrame, daily: pd.DataFrame | None, now: pd.Timestamp,
                delayed_after_min: float = 20.0) -> list[SimOrder]:
        """Try to fill every open order. ``quotes``: index symbol, columns last, quote_ts (UTC).
        ``daily``: long frame (date, symbol, open, close) of official TSX daily bars (raw, unadjusted)."""
        now = pd.Timestamp(now)
        filled = []
        for o in self.orders.values():
            if o.status != "new":
                continue
            if o.tif in ("opg", "cls"):
                px = self._official(daily, o.symbol, o.session, "open" if o.tif == "opg" else "close")
                ready = now >= (self.cal.session_open(o.session) if o.tif == "opg" else self.cal.session_close(o.session))
                if px is not None and ready:
                    src_ts = self.cal.session_open(o.session) if o.tif == "opg" else self.cal.session_close(o.session)
                    self._fill(o, px, px, src_ts, slip_bps=0.0, delayed=False)
                    filled.append(o)
                elif ready and now > self.cal.session_close(o.session) + pd.Timedelta(days=3):
                    o.status, o.reason = "expired", "official price unavailable"
                continue
            if quotes is not None and o.symbol in quotes.index:
                q = quotes.loc[o.symbol]
                qts = pd.Timestamp(q["quote_ts"])
                last = float(q["last"])
                in_session = self.cal.session_open(o.session) <= qts <= self.cal.session_close(o.session)
                if qts > o.submitted_at and in_session and last > 0:
                    delayed = (now - qts).total_seconds() / 60 > delayed_after_min
                    slip = float(self.cm.slippage_bps(pd.Series({o.symbol: delayed})).get(o.symbol, 8.0)) * self.cm.multiplier
                    px = last * (1 + slip / 1e4) if o.side == "buy" else last * (1 - slip / 1e4)
                    if o.limit_price is None:
                        self._fill(o, px, last, qts, slip, delayed)
                        filled.append(o)
                    elif (o.side == "buy" and last <= o.limit_price) or (o.side == "sell" and last >= o.limit_price):
                        px = min(px, o.limit_price) if o.side == "buy" else max(px, o.limit_price)
                        self._fill(o, px, last, qts, slip, delayed)
                        filled.append(o)
            if o.status == "new" and now > self.cal.session_close(o.session):
                o.status, o.reason = "expired", "no crossing price before the close"
        return filled

    def _fill(self, o: SimOrder, px: float, src_px: float, src_ts: pd.Timestamp, slip_bps: float, delayed: bool) -> None:
        o.status, o.filled_qty, o.filled_avg_price = "filled", o.qty, round(float(px), 4)
        o.filled_at, o.source_price, o.source_ts = src_ts, float(src_px), pd.Timestamp(src_ts)
        o.slippage_bps, o.delayed = float(slip_bps), bool(delayed)
        o.fees = float(self.commission) if self.commission is not None else float(self.cm.commission(o.symbol))

    @staticmethod
    def _official(daily: pd.DataFrame | None, sym: str, session: pd.Timestamp, field: str) -> float | None:
        if daily is None or daily.empty:
            return None
        m = daily[(daily["symbol"] == sym) & (pd.to_datetime(daily["date"]) == pd.Timestamp(session))]
        if m.empty or pd.isna(m.iloc[0][field]):
            return None
        return float(m.iloc[0][field])

    def cancel_all(self) -> int:
        n = 0
        for o in self.orders.values():
            if o.status == "new":
                o.status, o.reason = "canceled", "kill switch"
                n += 1
        return n

    def open_orders(self) -> list[SimOrder]:
        return [o for o in self.orders.values() if o.status == "new"]

    def _result(self, o: SimOrder, duplicate: bool = False) -> SimResult:
        return SimResult(o.client_order_id, o.client_order_id, o.status, o.filled_qty, o.filled_avg_price, o.row(),
                         duplicate=duplicate)
