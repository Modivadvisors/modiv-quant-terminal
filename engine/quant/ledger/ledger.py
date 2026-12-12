"""Sleeves, FX transfers and consolidated equity (SPEC §4.2), plus per-strategy virtual books (§8.4).

Money model
-----------
* Alpaca paper holds all the real (paper) USD. Moving capital to the Canada sleeve does not move
  anything at Alpaca. Instead, that USD is marked **reserved**, and US strategies may never spend it
  (``us_buying_power`` is what the US order check uses).
* The TSX sim holds CAD cash and TSX positions.
* Transfer USD→CAD of X: reserved += X, CA cash += X·(1 − fx_cost)·USDCAD.
  Transfer CAD→USD of Y: CA cash −= Y, reserved −= Y/USDCAD·(1 − fx_cost).
  Each direction loses exactly the FX cost from consolidated equity.
* Consolidated equity (USD) = Alpaca equity − reserved + CA value (CAD) / USDCAD.

Virtual books
-------------
Each strategy (live or shadow) keeps its own cash and share counts, filled at the prices the real
brokers (or, for shadows, the observed quotes) produced. Live books are netted into one order per
symbol per broker; their sum reconciles to the real positions up to whole-share rounding.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Transfer:
    ts: pd.Timestamp
    direction: str  # USD->CAD | CAD->USD
    usd: float
    fx_rate: float  # USDCAD (CAD per 1 USD)
    fx_cost_usd: float
    cad: float
    norbert_cost_usd: float  # what Norbert's Gambit would have cost instead
    reserved_after: float

    def row(self) -> dict:
        return {"ts": self.ts, "direction": self.direction, "usd": self.usd, "fx_rate": self.fx_rate,
                "fx_cost": self.fx_cost_usd, "cad": self.cad, "norbert_cost_usd": self.norbert_cost_usd,
                "reserved_after": self.reserved_after}


def norbert_cost(usd: float, fx_cfg: dict) -> float:
    return abs(usd) * fx_cfg["norbert_gambit_pct"] + fx_cfg["norbert_gambit_commissions_usd"]


@dataclass
class SleeveLedger:
    reserved_usd: float = 0.0
    ca_cash_cad: float = 0.0
    transfers: list[Transfer] = field(default_factory=list)

    def to_ca(self, usd: float, usdcad: float, fx_cfg: dict, ts: pd.Timestamp | None = None) -> Transfer:
        if usd <= 0 or usdcad <= 0:
            raise ValueError("transfer amount and FX rate must be positive")
        cost = usd * fx_cfg["cost_pct"]
        cad = (usd - cost) * usdcad
        self.reserved_usd += usd
        self.ca_cash_cad += cad
        t = Transfer(ts or pd.Timestamp.now(tz="UTC"), "USD->CAD", usd, usdcad, cost, cad, norbert_cost(usd, fx_cfg),
                     self.reserved_usd)
        self.transfers.append(t)
        return t

    def to_us(self, cad: float, usdcad: float, fx_cfg: dict, ts: pd.Timestamp | None = None) -> Transfer:
        if cad <= 0 or usdcad <= 0:
            raise ValueError("transfer amount and FX rate must be positive")
        if cad > self.ca_cash_cad + 1e-6:
            raise ValueError(f"CA sleeve has only {self.ca_cash_cad:.2f} CAD cash")
        gross_usd = cad / usdcad
        cost = gross_usd * fx_cfg["cost_pct"]
        usd = gross_usd - cost
        self.ca_cash_cad -= cad
        self.reserved_usd = max(self.reserved_usd - usd, 0.0)
        t = Transfer(ts or pd.Timestamp.now(tz="UTC"), "CAD->USD", usd, usdcad, cost, cad, norbert_cost(gross_usd, fx_cfg),
                     self.reserved_usd)
        self.transfers.append(t)
        return t

    # equity ---------------------------------------------------------------------------------
    def us_equity(self, alpaca_equity: float) -> float:
        return alpaca_equity - self.reserved_usd

    def us_buying_power(self, alpaca_cash: float) -> float:
        """Cash US strategies may spend: Alpaca cash minus the reserved CA allocation (never < 0).
        Alpaca reports 2× margin buying power on this account; we deliberately ignore it."""
        return max(alpaca_cash - self.reserved_usd, 0.0)

    def ca_equity_cad(self, ca_positions_value_cad: float) -> float:
        return self.ca_cash_cad + ca_positions_value_cad

    def consolidated_usd(self, alpaca_equity: float, ca_positions_value_cad: float, usdcad: float) -> float:
        return alpaca_equity - self.reserved_usd + self.ca_equity_cad(ca_positions_value_cad) / usdcad

    def ca_weight(self, alpaca_equity: float, ca_positions_value_cad: float, usdcad: float) -> float:
        total = self.consolidated_usd(alpaca_equity, ca_positions_value_cad, usdcad)
        return (self.ca_equity_cad(ca_positions_value_cad) / usdcad) / total if total > 0 else 0.0

    # persistence ----------------------------------------------------------------------------
    def state(self) -> dict:
        return {"reserved_usd": self.reserved_usd, "ca_cash_cad": self.ca_cash_cad}

    @classmethod
    def from_state(cls, s: dict | None) -> SleeveLedger:
        s = s or {}
        return cls(float(s.get("reserved_usd", 0.0)), float(s.get("ca_cash_cad", 0.0)))


def sleeve_rebalance_amount(current_ca_weight: float, desired_ca_weight: float, consolidated_usd: float,
                            sleeves_cfg: dict, days_since_last: float | None) -> float:
    """USD to move to Canada (>0) or back (<0), or 0. Moves at most once per
    ``rebalance_min_days`` and only when the target differs by more than ``rebalance_threshold``."""
    target = min(max(desired_ca_weight, sleeves_cfg["ca_min"]), sleeves_cfg["ca_max"])
    if days_since_last is not None and days_since_last < sleeves_cfg["rebalance_min_days"]:
        return 0.0
    if abs(target - current_ca_weight) <= sleeves_cfg["rebalance_threshold"]:
        return 0.0
    return (target - current_ca_weight) * consolidated_usd


# ---- per-strategy virtual books --------------------------------------------------------------
@dataclass
class VirtualBook:
    strategy_id: str
    sleeve: str  # US | CA  (a strategy spanning both sleeves keeps one book per sleeve)
    cash: float
    qty: dict[str, float] = field(default_factory=dict)
    avg_cost: dict[str, float] = field(default_factory=dict)
    realized: float = 0.0
    fees: float = 0.0
    shadow: bool = False

    def value(self, prices: dict[str, float]) -> float:
        return self.cash + sum(q * float(prices.get(s, self.avg_cost.get(s, 0.0))) for s, q in self.qty.items())

    def weights(self, prices: dict[str, float]) -> dict[str, float]:
        v = self.value(prices)
        return {s: q * float(prices.get(s, 0.0)) / v for s, q in self.qty.items() if v > 0 and q}

    def fill(self, symbol: str, qty: float, price: float, fee: float = 0.0) -> None:
        """Apply a fill (qty > 0 buy, < 0 sell). Works for longs and shorts (D-044): a fill that adds to
        the position (same side) moves the average cost; one that reduces it realizes P&L against the
        average cost (a short gains when it is bought back lower); crossing zero opens the rest at ``price``."""
        q0 = self.qty.get(symbol, 0.0)
        c0 = self.avg_cost.get(symbol, price)
        if q0 == 0 or (q0 > 0) == (qty > 0):
            self.avg_cost[symbol] = (abs(q0) * c0 + abs(qty) * price) / (abs(q0) + abs(qty))
        else:
            closed = min(abs(qty), abs(q0))
            self.realized += closed * (price - c0) * (1 if q0 > 0 else -1)
            if abs(qty) > abs(q0):
                self.avg_cost[symbol] = price
        self.qty[symbol] = q0 + qty
        if abs(self.qty[symbol]) < 1e-9:
            self.qty.pop(symbol)
            self.avg_cost.pop(symbol, None)
        self.cash -= qty * price + fee
        self.fees += fee

    def mark_out(self, prices: dict[str, float]) -> None:
        """Close every position on paper at ``prices`` (no orders). Used when a shadow book starts holding
        capital (D-033): its simulated shares must never be mixed with real ones; its P&L stays in cash."""
        for s, q in list(self.qty.items()):
            self.fill(s, -q, float(prices.get(s, self.avg_cost.get(s, 0.0))))

    def target_qty(self, weights: dict[str, float], prices: dict[str, float], equity: float | None = None) -> dict[str, int]:
        """Whole-share targets for target weights of this book's equity (floors toward zero)."""
        eq = self.value(prices) if equity is None else equity
        out = {}
        for s, w in weights.items():
            px = float(prices.get(s, 0.0))
            if px > 0 and w:
                out[s] = int(w * eq / px)
        return out

    def state(self) -> dict:
        return {"strategy_id": self.strategy_id, "sleeve": self.sleeve, "cash": self.cash, "qty": self.qty,
                "avg_cost": self.avg_cost, "realized": self.realized, "fees": self.fees, "shadow": self.shadow}

    @classmethod
    def from_state(cls, s: dict) -> VirtualBook:
        return cls(s["strategy_id"], s["sleeve"], float(s["cash"]), {k: float(v) for k, v in (s.get("qty") or {}).items()},
                   {k: float(v) for k, v in (s.get("avg_cost") or {}).items()}, float(s.get("realized", 0.0)),
                   float(s.get("fees", 0.0)), bool(s.get("shadow", False)))


def net_targets(books: list[VirtualBook], targets: dict[str, dict[str, int]],
                pending: dict[str, dict[str, int]] | None = None) -> dict[str, dict]:
    """Net per-strategy share deltas into one order per symbol.

    ``targets``: strategy_id → {symbol: target qty}. ``pending``: strategy_id → {symbol: signed
    shares still on order (submitted earlier, not yet filled)}; they count as already held, so a
    run never re-orders what an earlier run's open order will deliver. Returns symbol →
    {"delta": net qty, "parts": {strategy_id: delta}}. Opposite deltas cross internally (no order).
    """
    out: dict[str, dict] = {}
    pending = pending or {}
    for b in books:
        t = targets.get(b.strategy_id, {})
        pend = pending.get(b.strategy_id, {})
        for s in set(t) | set(b.qty) | set(pend):
            d = int(t.get(s, 0)) - int(round(b.qty.get(s, 0.0))) - int(pend.get(s, 0))
            if d:
                e = out.setdefault(s, {"delta": 0, "parts": {}})
                e["delta"] += d
                e["parts"][b.strategy_id] = e["parts"].get(b.strategy_id, 0) + d
    return out


def allocate_fill(parts: dict[str, int], filled_qty: int) -> dict[str, int]:
    """Split a (possibly partial) netted fill back to strategies.

    Strategies on the order's side get the filled shares pro rata (largest-remainder, whole shares).
    Strategies on the opposite side were crossed internally at the same price, so they always get
    their full delta.
    """
    net = sum(parts.values())
    if net == 0:
        return dict(parts)
    sign = 1 if net > 0 else -1
    same = {k: v for k, v in parts.items() if v * sign > 0}
    opp = {k: v for k, v in parts.items() if v * sign <= 0}
    need = sum(abs(v) for v in same.values())
    # the shares the same-side strategies receive = the fill plus whatever crossed internally
    avail = abs(filled_qty) + sum(abs(v) for v in opp.values())
    avail = min(avail, need)
    raw = {k: abs(v) * avail / need for k, v in same.items()} if need else {}
    alloc = {k: int(x) for k, x in raw.items()}
    rem = avail - sum(alloc.values())
    for k in sorted(raw, key=lambda k: raw[k] - alloc[k], reverse=True)[: int(rem)]:
        alloc[k] += 1
    out = {k: sign * v for k, v in alloc.items()}
    out.update(opp)
    return out
