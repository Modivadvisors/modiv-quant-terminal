"""From target share counts to broker orders (SPEC §9.2, §9.4 steps 9–10).

Timing (all times America/New_York; NYSE and TSX share 09:30–16:00):

* ``open`` strategies (decide at close t, fill at t+1 open): pre-open runs before the ``opg`` cutoff
  (09:25) submit ``opg`` orders. During the session they submit marketable-limit ``day`` orders
  (which also covers a missed pre-open run). After the close they wait.
* ``close`` (overnight) strategies: buy into the close with ``cls`` from 15:00 until the ``cls`` cutoff
  (15:45), and exit at the next open (``opg`` pre-open, or ``day`` if the pre-open run was missed).
* ``intraday`` strategies: ``day`` orders during the session, flat from ``intraday_flat_by_et``.

US orders are marketable limits (last ± ``limit_buffer_bps``); ``opg``/``cls`` are plain market-on-open
or market-on-close orders (the official auction is the price). Whole shares only. With
``alpaca.auction_orders: false`` (the default since D-047: the paper account doesn't run auctions) no
``opg``/``cls`` order is sent: pre-open runs wait and in-session runs send ``day`` limits.

Shorts (D-044, Alpaca's rules in research/NOTES.md): Alpaca can't hold a long and a short in the same
symbol and rejects an order that would go through zero, so a flip is split: this run closes the
current position, the next run opens the other side. Sales that open or add to a short go in only as
``day`` limit orders during the regular session (never ``opg``/``cls``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from quant.calendars import get_calendar
from quant.execution.alpaca_broker import make_client_order_id, marketable_limit
from quant.ledger.ledger import allocate_fill

ET = "America/New_York"


@dataclass
class Phase:
    session_day: pd.Timestamp | None
    is_session: bool
    pre_open: bool  # session day, before the open
    opg_ok: bool  # before the opg cutoff
    open_: bool  # regular session in progress
    cls_window: bool  # [15:00, cls cutoff) on a session
    after_flat: bool  # past intraday flat time
    closed: bool  # after the close or no session today


def market_phase(market: str, now: pd.Timestamp, cfg: dict) -> Phase:
    cal = get_calendar(market)
    now = pd.Timestamp(now).tz_convert("UTC")
    day = now.tz_convert(ET).tz_localize(None).normalize()
    if not cal.is_session(day):
        return Phase(None, False, False, False, False, False, False, True)
    o, c = cal.session_open(day), cal.session_close(day)
    et = now.tz_convert(ET)
    hhmm = et.strftime("%H:%M")
    a = cfg["alpaca"]
    pre = now < o
    open_ = o <= now < c
    close_et = c.tz_convert(ET).strftime("%H:%M")  # 13:00 on early-close days
    cls_start = min("15:00", _minus(close_et, 60))
    cls_cut = min(a["cls_submit_cutoff_et"], _minus(close_et, 15))  # same 15-min margin as 15:45 on a full day
    flat = min(cfg["schedule"]["intraday_flat_by_et"], _minus(close_et, 15))
    return Phase(day, True, pre, pre and hhmm < a["opg_submit_cutoff_et"], open_,
                 open_ and cls_start <= hhmm < cls_cut, hhmm >= flat, now >= c)


def closing_out(phase: Phase) -> bool:
    """True from the start of the closing window (15:00 ET, or close - 60 min) until the close. On the last
    session before a break, everything is sold in this span and nothing is re-bought after the cls cutoff."""
    return phase.open_ and (phase.cls_window or phase.after_flat)


def _minus(hhmm: str, minutes: int) -> str:
    t = pd.Timestamp(f"2000-01-01 {hhmm}") - pd.Timedelta(minutes=minutes)
    return t.strftime("%H:%M")


def desired_now(execution: str, phase: Phase, signal_target: dict[str, int], current: dict[str, int]) -> dict[str, int] | None:
    """Target share counts a strategy wants *right now*, or None for "no change this run"."""
    if not phase.is_session or phase.closed:
        return None
    if execution == "open":
        return signal_target if (phase.opg_ok or phase.open_) else None
    if execution == "close":
        if phase.cls_window:
            return signal_target
        if phase.opg_ok or (phase.open_ and not phase.cls_window and not _late(phase)):
            return {}  # overnight positions are sold at the open
        return None
    if execution == "intraday":
        if phase.open_ and not phase.after_flat:
            return signal_target
        if phase.open_ and phase.after_flat:
            return {}
        return None
    raise ValueError(execution)


def _late(phase: Phase) -> bool:
    return phase.after_flat


def tif_for(execution: str, phase: Phase, side: str, auction: bool = True) -> str | None:
    """Time in force for an order now, or None to wait. ``auction=False`` (``alpaca.auction_orders``,
    D-047): never send ``opg``/``cls``; pre-open runs wait and the first in-session run sends a
    marketable-limit ``day`` order instead, and overnight buys go in as ``day`` limits in the cls window."""
    if phase.opg_ok and auction:
        return "opg" if execution in ("open", "close") else None
    if not phase.open_:
        return None
    if execution == "close" and phase.cls_window and side == "buy" and auction:
        return "cls"
    return "day"


@dataclass
class OrderIntent:
    broker: str  # alpaca | tsx_sim
    symbol: str
    side: str
    qty: int
    tif: str
    limit_price: float | None
    client_order_id: str
    parts: dict[str, int]  # strategy → signed share delta it asked for
    last: float
    notional: float
    strategy_tag: str
    notes: list[str] = field(default_factory=list)

    def row(self, run_id: str, now: pd.Timestamp) -> dict:
        return {"client_order_id": self.client_order_id, "run_id": run_id, "broker": self.broker, "symbol": self.symbol,
                "side": self.side, "qty": self.qty, "type": "limit" if self.limit_price else "market",
                "limit_price": self.limit_price, "tif": self.tif, "status": "new", "submitted_at": now,
                "parts": self.parts, "strategy_tag": self.strategy_tag, "last_price": self.last}


def build_orders(netted: dict[str, dict], prices: dict[str, float], execution_of: dict[str, str], phase: Phase,
                 broker: str, run_id: str, cfg: dict, blocked: set[str] | None = None,
                 held: dict[str, int] | None = None) -> tuple[list[OrderIntent], list[str]]:
    """One order per symbol. ``netted``: symbol → {"delta", "parts"} (from ``net_targets``).
    ``held``: the broker position per symbol including open orders (signed), for the short rules."""
    out, notes = [], []
    blocked = blocked or set()
    held = held or {}
    for sym, e in sorted(netted.items()):
        d = int(e["delta"])
        if d == 0:
            continue
        h = int(held.get(sym, 0))
        parts = e["parts"]
        if h and h + d and (h > 0) != (h + d > 0):
            notes.append(f"{sym}: {h:+d} → {h + d:+d} would flip {'long to short' if h > 0 else 'short to long'}; "
                         f"Alpaca needs two orders, so this run closes the {'long' if h > 0 else 'short'} first")
            d = -h
            parts = allocate_fill(parts, d)
        opens_short = d < 0 and h + d < 0
        if sym in blocked:
            notes.append(f"{sym}: blocked (stale price), no order")
            continue
        px = float(prices.get(sym, 0.0))
        if px <= 0:
            notes.append(f"{sym}: no price, no order")
            continue
        side = "buy" if d > 0 else "sell"
        if abs(d) * px < cfg["risk"]["min_order_usd"]:
            notes.append(f"{sym}: {side} {abs(d)} (${abs(d) * px:,.0f}) below the minimum order size, skipped")
            continue
        dom = max(parts, key=lambda k: abs(parts[k]))
        tif = tif_for(execution_of.get(dom, "open"), phase, side, cfg["alpaca"].get("auction_orders", True))
        if tif is None:
            notes.append(f"{sym}: outside the order window for {execution_of.get(dom, 'open')} strategies")
            continue
        if opens_short and tif != "day":
            notes.append(f"{sym}: short sale waits for the regular session (day limit orders only)")
            continue
        tag = dom if len(parts) == 1 else "NET"
        limit = marketable_limit(px, side, cfg["alpaca"]["limit_buffer_bps"]) if tif == "day" else None
        cid = make_client_order_id(run_id, _short(tag), sym, side)
        out.append(OrderIntent(broker, sym, side, abs(d), tif, limit, cid, parts, px, abs(d) * px, tag))
    if len(out) > cfg["risk"]["max_orders_per_run"]:
        notes.append(f"{len(out)} orders > max_orders_per_run; keeping the largest {cfg['risk']['max_orders_per_run']}")
        out = sorted(out, key=lambda o: -o.notional)[: cfg["risk"]["max_orders_per_run"]]
    return out, notes


def _short(tag: str) -> str:
    """Strategy ids are '<family>-<8 hex>'; keep them whole (≤ ~30 chars) so ids stay readable."""
    return tag.replace("_", "")[:40]


def enforce_buying_power(orders: list[OrderIntent], buying_power_usd: float) -> tuple[list[OrderIntent], list[str]]:
    """Hard check before US orders: buys may not exceed cash minus the reserved CA allocation.
    Sell proceeds are not counted (they may not fill first); buys are scaled down proportionally."""
    buys = [o for o in orders if o.side == "buy"]
    need = sum(o.qty * (o.limit_price or o.last * 1.002) for o in buys)
    if need <= buying_power_usd + 1e-6 or not buys:
        return orders, []
    k = max(buying_power_usd, 0.0) / need
    kept, notes = [], [f"reserved-USD guard: buys need ${need:,.0f} > ${buying_power_usd:,.0f} available; scaled by {k:.2f}"]
    for o in orders:
        if o.side == "buy":
            q = int(o.qty * k)
            if q <= 0:
                notes.append(f"{o.symbol}: buy dropped by the reserved-USD guard")
                continue
            o.notes.append(f"scaled {o.qty}→{q} by the reserved-USD guard")
            o.qty, o.notional = q, q * o.last
        kept.append(o)
    return kept, notes
