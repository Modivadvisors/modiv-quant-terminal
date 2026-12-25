"""Strategy lifecycle (D-033): candidate → shadow → probation → live, with cuts and retirements.

    candidate  evaluated by the lab, holds no seat
    shadow     simulated on live prices with $0 (a limited number of seats)
    probation  trades with ``pipeline.probation_capital`` × its normal weight
    live       full inverse-vol weight
    cut        removed from capital by the risk officer (statistical stop); can re-enter after a cooldown
    retired    left shadow without being promoted (contradicted its backtest, or ran out of time)

Everything here is a pure function of the inputs, so each decision can be replayed from the DB.
The same ``risk_check`` runs intraday (trade run) and nightly (research run).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.allocator.allocator import StatusChange, live_zscore, max_dd

CAPITAL = ("probation", "live")
SEATED = ("shadow", "probation", "live")


@dataclass
class StrategyState:
    status: str = "candidate"
    since: pd.Timestamp | None = None          # when the current status began
    forward: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))  # daily returns on live prices (any stage)
    expectation: tuple[float, float] = (0.0, 0.0)   # backtest OOS daily (mean, std)
    bt_max_dd: float = float("nan")             # backtest OOS max drawdown (fraction)
    group: str = ""                             # family / generator group (diversity + scoreboard)
    evaluation: dict | None = None              # tonight's evaluation, if it was (re-)tested
    oos: pd.Series | None = None                # backtest OOS daily returns (correlation checks)
    capital: pd.Series | None = None            # forward without simulated P&L, if it came to capital from shadow (D-068)


def first_capital_mark(ts: pd.Series, alloc: pd.Series, since) -> int:
    """Position of a book's first mark with capital. Marks without an allocation up to ``since`` (when it got its
    seat) are shadow marks; a later zero is only a halt, still real. 0 = no shadow marks; len(ts) = no capital mark yet."""
    zero = ~(pd.to_numeric(alloc, errors="coerce").fillna(0.0) > 0)
    sim = (zero & (pd.to_datetime(ts, utc=True) <= pd.to_datetime(since, utc=True))).to_numpy().nonzero()[0]
    return int(sim[-1]) + 1 if len(sim) else 0


def stage_returns(s: StrategyState) -> pd.Series:
    """Daily returns of the current stage. A capital holder's record holds no simulated shadow P&L (D-068)."""
    src = s.capital if s.capital is not None and s.status in CAPITAL else s.forward
    r = pd.Series(src, dtype=float).dropna()
    if s.since is None or r.empty:
        return r
    since = pd.Timestamp(s.since)
    since = since.tz_convert("America/New_York").tz_localize(None) if since.tzinfo else since
    idx = pd.to_datetime(r.index)
    return r[idx >= since.normalize()]


def screen_pass(ev: dict | None, cfg: dict) -> tuple[bool, str]:
    """The lab's bar for a shadow seat: looser than the strict promotion bar, because shadow trading on
    fresh data is the real test. A strict pass always clears the screen."""
    if not ev:
        return False, "not evaluated"
    if ev.get("passed"):
        return True, "passed strict validation"
    sc = cfg["pipeline"]["screen"]
    why = []
    sr, dd, pbo, tr = (ev.get(k) for k in ("oos_sharpe", "oos_max_dd", "pbo", "oos_trades"))
    if not (sr is not None and np.isfinite(sr) and sr > sc["min_oos_sharpe"]):
        why.append(f"OOS Sharpe {_f(sr)} ≤ {sc['min_oos_sharpe']}")
    if dd is not None and np.isfinite(dd) and dd >= sc["max_drawdown"]:
        why.append(f"max drawdown {dd:.0%} ≥ {sc['max_drawdown']:.0%}")
    if pbo is not None and np.isfinite(pbo) and pbo >= sc["max_pbo"]:
        why.append(f"PBO {pbo:.2f} ≥ {sc['max_pbo']}")
    if tr is not None and tr < sc["min_oos_trades"]:
        why.append(f"{tr} OOS trades < {sc['min_oos_trades']}")
    if sc["require_profit_2x_costs"] and ev.get("fragile"):
        why.append("loses money at 2× costs")
    return (not why), ("; ".join(why) or "passed the screen")


def _f(x) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.2f}"


def risk_check(r: pd.Series, expectation: tuple[float, float], bt_max_dd: float, cfg: dict) -> str | None:
    """The risk officer's statistical stop. Returns the reason to cut, or None.

    Drawdown limit = min(cap, max(floor, multiple × backtest OOS max drawdown)): a strategy is allowed the
    pain its own history says is normal, never more than the cap, and is never cut on noise below the floor.
    The z rule compares cumulative forward P&L with the backtest's daily mean and volatility."""
    ro = cfg["risk_officer"]
    x = pd.Series(r, dtype=float).dropna()
    if x.empty:
        return None
    dd = max_dd(x)
    if bt_max_dd is not None and np.isfinite(bt_max_dd) and bt_max_dd > 0:
        lim = min(ro["dd_cap"], max(ro["dd_floor"], ro["dd_multiple"] * bt_max_dd))
        basis = f"{ro['dd_multiple']}× backtest max drawdown {bt_max_dd:.1%}, cap {ro['dd_cap']:.0%}"
    else:
        lim, basis = ro["dd_cap"], f"cap {ro['dd_cap']:.0%}"
    if dd >= lim:
        return f"drawdown {dd:.1%} ≥ limit {lim:.1%} ({basis})"
    if len(x) >= ro["z_min_sessions"]:
        mu, sd = expectation
        z = live_zscore(x, mu, sd)
        if z < ro["z_cut"]:
            return f"P&L z-score {z:.2f} < {ro['z_cut']} vs the backtest expectation over {len(x)} sessions"
    return None


def _sessions_since(since: pd.Timestamp | None, now: pd.Timestamp) -> int:
    if since is None:
        return 10**6
    a = pd.Timestamp(since).tz_convert("UTC") if pd.Timestamp(since).tzinfo else pd.Timestamp(since).tz_localize("UTC")
    b = pd.Timestamp(now).tz_convert("UTC") if pd.Timestamp(now).tzinfo else pd.Timestamp(now).tz_localize("UTC")
    return int(np.busday_count(a.date(), b.date()))


def _corr_ok(sid: str, states: dict[str, StrategyState], holders: list[str], lim: float) -> bool:
    rc = states[sid].oos
    if rc is None or not len(rc):
        return True
    for h in holders:
        o = states[h].oos
        if h == sid or o is None or not len(o):
            continue
        c = rc.corr(o)
        if np.isfinite(c) and abs(c) >= lim:
            return False
    return True


def review(states: dict[str, StrategyState], cfg: dict, now: pd.Timestamp, day0: bool = False,
           baseline_id: str | None = None, admit_only: bool = False) -> list[StatusChange]:
    """Tonight's status changes. ``admit_only`` (lab runs): only fill free shadow seats.

    Order: risk cuts → probation→live → shadow→probation → shadow retirements → admissions → baseline."""
    p, a = cfg["pipeline"], cfg["allocator"]
    lim = cfg["validation"]["promotion"]["max_corr_with_live"]
    cur = {k: s.status for k, s in states.items()}
    changes: list[StatusChange] = []

    def move(sid: str, new: str, why: str) -> None:
        changes.append(StatusChange(sid, cur.get(sid, "candidate"), new, why))
        cur[sid] = new

    if not admit_only:
        # 1. risk officer: capital holders that breach their statistical stop
        for sid, s in states.items():
            if cur[sid] in CAPITAL:
                why = risk_check(stage_returns(s), s.expectation, s.bt_max_dd, cfg)
                if why:
                    move(sid, "cut", f"risk officer: {why}")
        # 2. probation → live
        for sid, s in states.items():
            if cur[sid] != "probation":
                continue
            r = stage_returns(s)
            if len(r) >= p["probation_sessions"]:
                z = live_zscore(s.forward.dropna(), *s.expectation)
                if z >= p["graduate_min_z"]:
                    move(sid, "live", f"{len(r)} probation sessions; forward z {z:+.2f} ≥ {p['graduate_min_z']} "
                                      "(at least as good as the backtest expected)")
        # 3. shadow → probation (best forward evidence first, within the capital slots). With the board
        #    (D-043), promotion needs a board approval instead, applied by the trade run (quant/board.py).
        holders = [k for k, v in cur.items() if v in CAPITAL]
        elig = []
        for sid, s in states.items():
            if cfg.get("board", {}).get("require_approval"):
                break
            if cur[sid] != "shadow" or sid == baseline_id:
                continue
            r = stage_returns(s)
            ev = s.evaluation
            strict = bool(ev and ev.get("passed"))
            need = p["strict_shadow_min_sessions"] if strict else p["shadow_min_sessions"]
            if len(r) < need or (ev is not None and not screen_pass(ev, cfg)[0]):
                continue
            z = live_zscore(r, *s.expectation)
            if z >= p["probation_min_z"]:
                elig.append((z, sid, len(r)))
        for z, sid, n in sorted(elig, reverse=True):
            if len(holders) >= a["max_live"]:
                break
            if not _corr_ok(sid, states, holders, lim):
                continue
            move(sid, "probation", f"{n} shadow sessions consistent with the backtest (z {z:+.2f} ≥ "
                                   f"{p['probation_min_z']}); trades at {p['probation_capital']:.0%} of normal size")
            holders.append(sid)
        # 4. shadow retirements
        for sid, s in states.items():
            if cur[sid] != "shadow" or sid == baseline_id:
                continue
            r = stage_returns(s)
            z = live_zscore(r, *s.expectation)
            if len(r) >= cfg["risk_officer"]["z_min_sessions"] and z < a["demote_zscore"]:
                move(sid, "retired", f"shadow results contradict the backtest (z {z:.2f} < {a['demote_zscore']})")
            elif len(r) >= p["shadow_max_sessions"]:
                move(sid, "retired", f"not promoted after {len(r)} shadow sessions; seat freed")
            elif s.evaluation is not None and not screen_pass(s.evaluation, cfg)[0]:
                move(sid, "retired", f"no longer passes the screen ({screen_pass(s.evaluation, cfg)[1]}); seat freed")
        # 4b. capacity: keep at most max_shadow seats and max_shadow_per_family per group, the strongest first
        #     (same ranking as admissions). Trims shadows left over from before the caps existed.
        seats = [k for k, v in cur.items() if v == "shadow" and k != baseline_id]
        seats.sort(key=lambda k: _rank(states[k].evaluation), reverse=True)
        kept: list[str] = []
        grp: dict[str, int] = {}
        for k in [k for k, v in cur.items() if v in CAPITAL]:
            grp[states[k].group] = grp.get(states[k].group, 0) + 1
        for sid in seats:
            g = states[sid].group
            if len(kept) >= p["max_shadow"]:
                move(sid, "retired", f"over the shadow capacity ({p['max_shadow']} seats); weaker screen result "
                                     "than the strategies kept")
            elif grp.get(g, 0) >= p["max_shadow_per_family"]:
                move(sid, "retired", f"over the per-group shadow cap ({p['max_shadow_per_family']} for {g}); "
                                     "weaker screen result than the strategies kept")
            else:
                kept.append(sid)
                grp[g] = grp.get(g, 0) + 1

    # 5. admissions: screened candidates take free shadow seats (Day 0: strict passes go straight live)
    holders = [k for k, v in cur.items() if v in CAPITAL]
    seated = [k for k, v in cur.items() if v == "shadow" and k != baseline_id]
    per_group: dict[str, int] = {}
    for k in seated + holders:
        per_group[states[k].group] = per_group.get(states[k].group, 0) + 1
    pool = []
    for sid, s in states.items():
        st_ = cur.get(sid, "candidate")
        if st_ in SEATED or sid == baseline_id:
            continue
        if st_ in ("cut", "retired") and _sessions_since(s.since, now) < p["cut_cooldown_sessions"]:
            continue
        ok, _ = screen_pass(s.evaluation, cfg)
        if ok:
            ev = s.evaluation
            pool.append((_rank(ev), sid))
    for _, sid in sorted(pool, reverse=True):
        s, ev = states[sid], states[sid].evaluation
        if day0 and not admit_only and ev.get("passed") and len(holders) < a["max_live"] and _corr_ok(sid, states, holders, lim):
            move(sid, "live", f"passed validation (OOS Sharpe {ev['oos_sharpe']:.2f}, DSR {ev['dsr']:.2f}, "
                              f"PBO {ev['pbo']:.2f})")
            holders.append(sid)
            continue
        if len(seated) >= p["max_shadow"]:
            break
        if per_group.get(s.group, 0) >= p["max_shadow_per_family"]:
            continue
        move(sid, "shadow", f"screen passed ({screen_pass(ev, cfg)[1]}; OOS Sharpe {_f(ev.get('oos_sharpe'))}, "
                            f"DSR {_f(ev.get('dsr'))}); simulated on live prices with $0")
        seated.append(sid)
        per_group[s.group] = per_group.get(s.group, 0) + 1

    # 6. baseline: holds capital only while nothing else does; steps aside once a strategy is fully live
    if baseline_id and not admit_only:
        others_live = [k for k, v in cur.items() if v == "live" and k != baseline_id]
        holders = [k for k, v in cur.items() if v in CAPITAL]
        if not holders and a.get("baseline_if_none_pass") and cur.get(baseline_id) != "cut":
            move(baseline_id, "live", "no strategy holds capital; running the inverse-vol baseline so capital isn't idle")
        elif cur.get(baseline_id) == "live" and others_live:
            move(baseline_id, "shadow", "a strategy has graduated to full capital; the baseline steps aside")
    return changes


def _rank(ev: dict | None) -> tuple:
    """Seat priority: a strict pass first, then DSR, then OOS Sharpe."""
    ev = ev or {}
    return (bool(ev.get("passed")), _num(ev.get("dsr")), _num(ev.get("oos_sharpe")))


def _num(x) -> float:
    return float(x) if x is not None and np.isfinite(x) else -np.inf


def scoreboard_events(changes: list[StatusChange], evaluations: dict[str, dict], groups: dict[str, str],
                      cfg: dict, fresh: set[str] | None = None) -> list[tuple[str, str]]:
    """(group, event) pairs for the feedback scoreboard: the screen result of each strategy evaluated for the
    first time (all of them when ``fresh`` is None) plus every lifecycle transition that carries information
    about a group's quality."""
    ev_out = []
    for sid, ev in evaluations.items():
        if fresh is not None and sid not in fresh:
            continue
        g = groups.get(sid)
        if g:
            ev_out.append((g, "screen_pass" if screen_pass(ev, cfg)[0] else "screen_fail"))
    for c in changes:
        g = groups.get(c.strategy_id)
        if g and c.new in ("probation", "live", "cut", "retired") and "baseline" not in c.reason:
            ev_out.append((g, "graduated" if c.new == "live" else c.new))
    return ev_out
