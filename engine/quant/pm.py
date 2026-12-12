"""Portfolio manager's intraday actions (D-043), applied by every trade run within compliance.

The PM agent checks in hourly during market hours and may write ``pm_actions`` rows:

- ``exit``: sell this strategy's position in a symbol (take profit, cut a loser) and keep it flat until
  ``expires_at``. On the idea book ('council') it closes the board-approved position.
- ``skip``: don't add to this strategy's position in the symbol until ``expires_at`` (hold or reduce only).
- ``add``: act on an approved strategy's logic intraday. An extra position inside that strategy's book,
  sized as a fraction of the total book. Allowed only for a strategy that holds capital, for a symbol in
  that strategy's universe, at most ``pm.max_add_weight`` per action and ``pm.max_add_total`` across all
  open adds, with a stop below the price. It ends at the stop, the target or ``expires_at`` (at most
  ``pm.max_add_days``); the strategy's own signal decides after that.
  A negative weight is a short add (D-044): only for a long/short strategy that may short (US shorting on,
  ``short_ok``), with the stop *above* the price and any target below it.

Exits and skips only ever reduce risk. Adds are capped and stop-protected, and every hard limit
(per-name and sector caps, buying power, the kill switch) still applies after them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class PMPlan:
    exits: dict[tuple[str, str], str] = field(default_factory=dict)   # (strategy, symbol) → reason
    skips: dict[tuple[str, str], str] = field(default_factory=dict)
    adds: dict[tuple[str, str], float] = field(default_factory=dict)  # (strategy, symbol) → fraction of book
    notes: dict[tuple[str, str], str] = field(default_factory=dict)
    updates: list[dict] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


def plan(actions: list[dict], capital_ids: set[str], universes: dict[str, set[str]], books: dict,
         prices: dict[str, float], stale: set[str], cfg: dict, now: pd.Timestamp,
         short_ok: set[str] | None = None) -> PMPlan:
    c = cfg.get("pm", {})
    out = PMPlan()
    add_total = 0.0

    def upd(a: dict, **kw) -> None:
        a.update(kw)
        out.updates.append({"id": a["id"], **kw, "updated_at": now})

    for a in sorted(actions, key=lambda a: a["id"]):
        if a.get("status") != "active":
            continue
        sid, sym, act = a["strategy_id"], a["symbol"], a["action"]
        key = (sid, sym)
        if pd.Timestamp(a["expires_at"]) <= now:
            upd(a, status="expired")
            continue
        if sid != "council" and sid not in capital_ids:
            upd(a, status="invalid", status_reason=f"{sid} holds no capital (not an approved strategy)")
            continue
        if act == "exit":
            out.exits[key] = f"PM: {a['reason']}"
            continue
        if act == "skip":
            out.skips[key] = f"PM: {a['reason']}"
            continue
        # add
        if sid == "council":
            upd(a, status="invalid", status_reason="the idea book adds only through a board-approved pitch")
            continue
        if sym not in universes.get(sid, set()):
            upd(a, status="invalid", status_reason=f"{sym} is not in {sid}'s universe")
            continue
        w = float(a.get("weight") or 0)
        px = prices.get(sym)
        short = w < 0
        if short and sid not in (short_ok or set()):
            upd(a, status="invalid", status_reason=f"{sid} may not short (long-only strategy, or US shorting is off)")
            continue
        if not 0 < abs(w) <= c.get("max_add_weight", 0.02):
            upd(a, status="invalid", status_reason=f"weight {w:.2%} outside the ±{c.get('max_add_weight', 0.02):.0%} cap")
            continue
        if add_total + abs(w) > c.get("max_add_total", 0.10) + 1e-12:
            upd(a, status="invalid", status_reason=f"PM adds would exceed {c.get('max_add_total', 0.10):.0%} of the book")
            continue
        if (pd.Timestamp(a["expires_at"]) - pd.Timestamp(a["created_at"])).days > c.get("max_add_days", 7):
            upd(a, status="invalid", status_reason=f"an add may last at most {c.get('max_add_days', 7)} days")
            continue
        stop = float(a.get("stop_price") or 0)
        if px is None:
            continue
        if not a.get("status_reason"):  # first run that sees it: the stop must start on the losing side
            if not (stop > px if short else 0 < stop < px):
                upd(a, status="invalid",
                    status_reason=f"the stop must be {'above' if short else 'below'} the current price")
                continue
            upd(a, status_reason=f"accepted at {px:,.2f}")
        if sym not in stale:
            tgt = a.get("target_price")
            if (px >= stop) if short else (px <= stop):
                upd(a, status="done", status_reason=f"stop hit at {px:,.2f}")
                out.exits[key] = f"PM add stopped out at {px:,.2f} (stop {stop:,.2f})"
                continue
            if tgt and ((px <= float(tgt)) if short else (px >= float(tgt))):
                upd(a, status="done", status_reason=f"target reached at {px:,.2f}")
                out.exits[key] = f"PM add reached its target {float(tgt):,.2f}"
                continue
        add_total += abs(w)
        out.adds[key] = out.adds.get(key, 0.0) + w
        out.notes[key] = f"PM, acting on the approved strategy's logic: {a['reason']}"
    for k, why in out.exits.items():
        out.notes[k] = why
    for k, why in out.skips.items():
        out.notes.setdefault(k, why)
    return out


def apply_to_signals(pm: PMPlan, sig: dict[str, dict[str, float] | None], sw: dict[str, float]) -> None:
    """Fold PM adds into the strategies' own target weights (fractions of each strategy's book)."""
    for (sid, sym), w in pm.adds.items():
        if not sw.get(sid) or sig.get(sid) is None:
            continue
        sig[sid][sym] = sig[sid].get(sym, 0.0) + w / sw[sid]


def adjust_target(pm: PMPlan, sid: str, sym: str, t: int, c: int) -> int:
    """A share target after PM exits (→ 0) and skips (no increase in absolute size)."""
    if (sid, sym) in pm.exits:
        return 0
    if (sid, sym) in pm.skips and abs(t) > abs(c):
        return c
    return t
