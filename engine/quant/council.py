"""Claude council book (D-042): discretionary paper trades pitched by the manager agent and approved by
a five-member council vote, executed here by the deterministic engine.

The agent only writes rows to ``council_pitches``. Every trade run turns those rows into target weights
for one extra strategy book, ``council``, after re-checking the hard limits in code:

- symbol in our universe; at most ``max_per_pitch`` of the book per pitch and ``max_total`` in all;
- approved by at least ``min_votes`` of the council; stop < entry limit and stop < target;
- one open position per symbol; an entry not filled within ``entry_expiry_sessions`` expires;
- exits are mechanical: stop-loss, price target, maximum holding period, or an approved 'close' pitch.

Everything else (risk caps per name and sector, the daily and weekly kill switch, buying power, stale
data, the last-session flattening) applies to this book exactly as to every other strategy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from quant.calendars import get_calendar
from quant.strategies.base import Strategy

COUNCIL_ID = "council"
ACTIVE = ("approved", "open", "closing")


class CouncilStrategy(Strategy):
    """A Strategy shell so the order machinery can explain and execute council trades."""

    @property
    def id(self) -> str:  # fixed id: one council book
        return COUNCIL_ID


def _no_signal(md, fs, s):  # never called: council targets come from plan()
    raise RuntimeError("council targets come from quant.council.plan")


@dataclass
class CouncilPlan:
    strategy: Strategy
    weight: float                                    # total fraction of the book (sum of positions)
    targets: dict[str, float]                        # symbol → fraction of the total book
    notes: dict[str, str] = field(default_factory=dict)   # symbol → reason shown with each order
    updates: list[dict] = field(default_factory=list)     # council_pitches rows to write back
    events: list[str] = field(default_factory=list)       # log lines

    @property
    def sig(self) -> dict[str, float]:
        return {s: w / self.weight for s, w in self.targets.items()} if self.weight > 0 else {}


def _sessions_between(a: pd.Timestamp, b: pd.Timestamp) -> int:
    """Completed NYSE sessions after a's date up to and including b's date."""
    cal = get_calendar("US")
    d0 = pd.Timestamp(a).tz_convert("America/New_York").tz_localize(None).normalize()
    d1 = pd.Timestamp(b).tz_convert("America/New_York").tz_localize(None).normalize()
    if d1 <= d0:
        return 0
    return len(cal.sessions_in_range(d0 + pd.Timedelta(days=1), d1))


def validate(p: dict, cfg: dict, meta: pd.DataFrame, votes_needed: int) -> str | None:
    """Reason an approved entry pitch may not trade, or None."""
    c = cfg["council"]
    sym = p.get("symbol")
    if sym not in meta.index:
        return f"{sym} is not in the instrument universe"
    if int(p.get("votes_for") or 0) < votes_needed:
        return f"only {p.get('votes_for')} of 5 council votes (needs {votes_needed})"
    w = float(p.get("weight") or 0)
    if not 0 < w <= c["max_per_pitch"] + 1e-12:
        return f"weight {w:.2%} outside (0, {c['max_per_pitch']:.0%}]"
    stop, tgt = float(p.get("stop_price") or 0), float(p.get("target_price") or 0)
    lim = float(p.get("entry_limit") or p.get("ref_price") or 0)
    if not (0 < stop < tgt) or (lim and stop >= lim):
        return "stop must be below the entry limit and the target"
    if not 1 <= int(p.get("max_hold_days") or 0) <= c["max_hold_days"]:
        return f"max hold must be 1–{c['max_hold_days']} sessions"
    return None


def plan(pitches: list[dict], books: dict, cfg: dict, meta: pd.DataFrame, prices: dict[str, float],
         stale: set[str], total: float, usdcad: float, now: pd.Timestamp,
         pm_exits: dict[str, str] | None = None) -> CouncilPlan | None:
    """Council targets for this run, and the status changes to write back. None when there is nothing
    approved, open or closing and the book holds no shares."""
    c = cfg["council"]
    held = {}
    for sleeve in ("US", "CA"):
        b = books.get((COUNCIL_ID, sleeve))
        if b is not None:
            held.update({s: q for s, q in b.qty.items() if abs(q) > 1e-9})
    entries = sorted((p for p in pitches if p.get("kind", "entry") == "entry" and p["status"] in ACTIVE),
                     key=lambda p: p["id"])
    closes = [p for p in pitches if p.get("kind") == "close" and p["status"] == "approved"]
    if not entries and not closes and not held:
        return None

    s = CouncilStrategy(family="council", name="Idea book (board)", params={}, universe=sorted(held),
                        signal_fn=_no_signal, execution="open", expected_hold_days=c["max_hold_days"],
                        hypothesis="Discretionary paper trades pitched by the manager agent and approved by a "
                                   "majority of a five-member Claude council (D-042).",
                        rules_text="council pitch: entry limit, stop-loss, target and maximum holding period")
    out = CouncilPlan(s, 0.0, {})

    def fx(sym: str) -> float:
        mkt = meta.at[sym, "market"] if sym in meta.index and "market" in meta.columns else \
            ("CA" if sym.endswith(".TO") else "US")
        return usdcad if mkt == "CA" else 1.0

    def upd(p: dict, **kw) -> None:
        p.update(kw)
        out.updates.append({"id": p["id"], **kw, "updated_at": now})

    # approved 'close' pitches: mark their position for exit
    by_id = {p["id"]: p for p in entries}
    for cp in closes:
        parent = by_id.get(cp.get("parent_id"))
        if parent is not None and parent["status"] in ("approved", "open"):
            upd(parent, status="closing", status_reason=f"council voted to close: {cp.get('thesis', '')[:300]}")
            upd(cp, status="closed", status_reason="executed: parent marked for exit")
        else:
            upd(cp, status="invalid", status_reason="no open position to close")

    used = 0.0
    seen: set[str] = set()
    for p in entries:
        sym = p["symbol"]
        px = prices.get(sym)
        q = held.get(sym, 0.0)
        if p["status"] == "approved":
            why = validate(p, cfg, meta, c["min_votes"])
            if why is None and sym in seen:
                why = f"{sym} already has an open council position"
            if why is None and used + float(p["weight"]) > c["max_total"] + 1e-12:
                why = f"the council book would exceed its {c['max_total']:.0%} cap"
            if why:
                upd(p, status="invalid", status_reason=why)
                out.events.append(f"pitch {p['id']} {sym} invalid: {why}")
                continue
            if q > 0:  # filled since the last run
                b = books.get((COUNCIL_ID, "CA" if fx(sym) != 1.0 else "US"))
                upd(p, status="open", opened_at=now, shares=q,
                    entry_price=float(b.avg_cost.get(sym, px or 0)) if b else px)
            elif _sessions_between(pd.Timestamp(p["created_at"]), now) > c["entry_expiry_sessions"]:
                upd(p, status="expired", status_reason=f"not filled within {c['entry_expiry_sessions']} sessions")
                continue
        seen.add(sym)
        used += float(p.get("weight") or 0)
        if p["status"] == "open":
            if q <= 0:  # sold (exit, kill switch or last-session flattening)
                upd(p, status="closed", closed_at=now, exit_price=px,
                    pnl_usd=(float(p.get("shares") or 0) * ((px or 0) - float(p.get("entry_price") or 0))) / fx(sym),
                    status_reason=p.get("status_reason") or "position sold")
                continue
            if pm_exits and sym in pm_exits:  # the PM judged the target met or the thesis broken
                upd(p, status="closing", status_reason=pm_exits[sym])
            elif px and sym not in stale:
                held_days = _sessions_between(pd.Timestamp(p["opened_at"]), now)
                if px <= float(p["stop_price"]):
                    upd(p, status="closing", status_reason=f"stop-loss: {px:,.2f} ≤ {float(p['stop_price']):,.2f}")
                elif px >= float(p["target_price"]):
                    upd(p, status="closing", status_reason=f"target reached: {px:,.2f} ≥ {float(p['target_price']):,.2f}")
                elif held_days >= int(p["max_hold_days"]):
                    upd(p, status="closing", status_reason=f"maximum holding period ({p['max_hold_days']} sessions)")
        if p["status"] == "closing":
            if q <= 0:
                upd(p, status="closed", closed_at=now, exit_price=px,
                    pnl_usd=(float(p.get("shares") or 0) * ((px or 0) - float(p.get("entry_price") or 0))) / fx(sym))
            else:
                out.notes[sym] = p.get("status_reason") or "council exit"
            continue  # target 0: sold by this or the next run
        if p["status"] == "open":
            # hold the share count (+½ share so whole-share rounding keeps it exactly)
            out.targets[sym] = (q + 0.5) * px / fx(sym) / total if px and total else 0.0
            out.notes[sym] = f"council pitch #{p['id']}: {p.get('thesis', '')[:400]}"
        elif p["status"] == "approved" and px:
            lim = float(p.get("entry_limit") or 0)
            if lim and px > lim:
                out.events.append(f"pitch {p['id']} {sym}: {px:,.2f} above entry limit {lim:,.2f}; waiting")
                continue
            out.targets[sym] = float(p["weight"])
            out.notes[sym] = f"council pitch #{p['id']} ({p.get('votes_for')}/5 votes): {p.get('thesis', '')[:400]}"
    out.weight = sum(out.targets.values())
    s.symbol_notes = out.notes
    s.universe = sorted(set(held) | set(out.targets))
    return out
