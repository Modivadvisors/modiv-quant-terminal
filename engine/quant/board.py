"""The board (D-043): the PM and five Claude members vote on strategies the analysts found, with the vote
weights in ``config.board.votes`` (D-057). A majority approval
moves a strategy from shadow to probation (quarter size), replacing the shadow waiting period; a
majority revocation cuts a capital holder. The vote happens in the nightly agent session. This module
only applies decisions, and only within compliance: the strategy must still be in shadow (it passes the
analysts' statistical screen tonight), a capital slot must be free (``allocator.max_live``), and its
backtest returns must not be too correlated with a current holder. Pure function of its inputs."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from quant.allocator.lifecycle import CAPITAL


def apply(decisions: list[dict], status: dict[str, dict], cfg: dict, now: pd.Timestamp,
          corr_ok: Callable[[str, list[str]], bool],
          can_hold_capital: Callable[[str], bool] | None = None) -> tuple[list[dict], list[dict]]:
    """Returns (strategy_status rows to upsert, board_decisions updates)."""
    p, a = cfg["pipeline"], cfg["allocator"]
    b = cfg["board"]
    need, total, expiry_days = b["min_votes"], sum(b["votes"].values()), b["approval_expiry_days"]
    st_rows: list[dict] = []
    dec: list[dict] = []
    cur = {k: v.get("status") for k, v in status.items()}

    def set_status(sid: str, new: str, why: str) -> None:
        st_rows.append({"strategy_id": sid, "status": new, "since": now, "reason": why, "previous": cur.get(sid)})
        cur[sid] = new
        status.setdefault(sid, {}).update({"status": new, "since": now, "reason": why})

    for d in sorted(decisions, key=lambda d: d["id"]):
        if d.get("status") != "approved":
            continue
        sid = d["strategy_id"]
        if int(d.get("votes_for") or 0) < need:
            dec.append({"id": d["id"], "status": "invalid", "status_reason": f"only {d.get('votes_for')} of {total} votes, {need} needed"})
            continue
        votes = f"board approved {d['votes_for']}/{total}"
        if d["kind"] == "revoke_strategy":
            if cur.get(sid) in CAPITAL:
                set_status(sid, "cut", f"board revoked {d['votes_for']}/{total}: {d.get('pitch', '')[:300]}")
                dec.append({"id": d["id"], "status": "applied", "applied_at": now})
            else:
                dec.append({"id": d["id"], "status": "invalid", "status_reason": f"{sid} holds no capital"})
            continue
        if cur.get(sid) in CAPITAL:
            dec.append({"id": d["id"], "status": "applied", "applied_at": now, "status_reason": "already holds capital"})
            continue
        if cur.get(sid) != "shadow":
            dec.append({"id": d["id"], "status": "invalid",
                        "status_reason": f"{sid} is {cur.get(sid) or 'unknown'}, not in shadow: it no longer passes "
                                         "the analysts' screen"})
            continue
        if can_hold_capital is not None and not can_hold_capital(sid):
            dec.append({"id": d["id"], "status": "invalid",
                        "status_reason": "shadow-only design: it shorts, and US shorting is off (or it trades "
                                         "Canadian names, which can't be shorted)"})
            continue
        holders = [k for k, v in cur.items() if v in CAPITAL]
        age_days = (pd.Timestamp(now) - pd.Timestamp(d["created_at"])).days
        if len(holders) >= a["max_live"]:
            if age_days > expiry_days:
                dec.append({"id": d["id"], "status": "invalid", "status_reason": "no free capital slot before expiry"})
            continue  # wait for a slot (retried every run)
        if not corr_ok(sid, holders):
            dec.append({"id": d["id"], "status": "invalid",
                        "status_reason": "backtest returns too correlated with a strategy that already holds capital"})
            continue
        set_status(sid, "probation", f"{votes}; trades at {p['probation_capital']:.0%} of normal size for "
                                     f"{p['probation_sessions']} sessions. Pitch: {d.get('pitch', '')[:300]}")
        dec.append({"id": d["id"], "status": "applied", "applied_at": now})
    return st_rows, dec
