"""Feedback scoreboard (D-033): which strategy groups deserve more of the search budget.

Each group (a base family such as ``xs_momentum``, or a generator group such as ``gen:momentum``) keeps a
Beta(α, β) belief about "a strategy from this group turns out good". Evidence arrives as events: passing
or failing the lab's screen, promotion to probation or live, a risk-officer cut, a retirement from
shadow. Forward events (shadow and capital results on fresh data) weigh far more than backtest screens,
because they can't be overfit.

Every run decays the evidence toward the prior, so a group's reputation fades unless it keeps
earning it. The search budget is split by Thompson sampling (draw from each group's Beta and share the
budget in proportion) with an exploration floor, so no group is ever starved and luck doesn't lock in.

This only steers *where the lab looks*. It never changes a validation gate, and every trial it causes
is counted toward the multiple-testing correction like any other.
"""

from __future__ import annotations

import numpy as np

KEY = "family_scores"


def load(db) -> dict[str, dict]:
    return dict(db.get_setting(KEY) or {})


def save(db, scores: dict[str, dict]) -> None:
    db.set_setting(KEY, scores)


def decay(scores: dict[str, dict], cfg: dict) -> dict[str, dict]:
    sb = cfg["scoreboard"]
    a0, b0 = sb["prior"]
    d = sb["decay"]
    out = {}
    for g, s in scores.items():
        out[g] = {**s, "alpha": a0 + (s["alpha"] - a0) * d, "beta": b0 + (s["beta"] - b0) * d}
    return out


def update(scores: dict[str, dict], events: list[tuple[str, str]], cfg: dict) -> dict[str, dict]:
    sb = cfg["scoreboard"]
    a0, b0 = sb["prior"]
    w = sb["weights"]
    out = {g: dict(s) for g, s in scores.items()}
    for g, ev in events:
        s = out.setdefault(g, {"alpha": a0, "beta": b0, "n": {}})
        s.setdefault("n", {})
        s["n"][ev] = s["n"].get(ev, 0) + 1
        if ev in ("screen_pass", "probation", "graduated"):
            s["alpha"] += w[ev]
        elif ev in ("screen_fail", "cut", "retired"):
            s["beta"] += w[ev]
    return out


def mean(s: dict) -> float:
    return s["alpha"] / (s["alpha"] + s["beta"])


def allocate(groups: list[str], scores: dict[str, dict], total: int, cfg: dict,
             rng: np.random.Generator) -> dict[str, int]:
    """Split ``total`` units of search across ``groups`` by Thompson sampling with an exploration floor."""
    if not groups or total <= 0:
        return {}
    sb = cfg["scoreboard"]
    a0, b0 = sb["prior"]
    draws = np.array([rng.beta(scores.get(g, {}).get("alpha", a0), scores.get(g, {}).get("beta", b0)) for g in groups])
    share = draws / draws.sum() if draws.sum() > 0 else np.full(len(groups), 1 / len(groups))
    floor = min(sb["explore_floor"], 1.0 / len(groups))
    share = floor + (1 - floor * len(groups)) * share
    raw = share * total
    n = np.floor(raw).astype(int)
    for i in np.argsort(-(raw - n))[: total - int(n.sum())]:  # largest remainders
        n[i] += 1
    return {g: int(k) for g, k in zip(groups, n, strict=True)}


def table(scores: dict[str, dict]) -> list[dict]:
    """Rows for reports and the dashboard, best first."""
    rows = [{"group": g, "score": round(mean(s), 3), "alpha": round(s["alpha"], 2), "beta": round(s["beta"], 2),
             **{f"n_{k}": v for k, v in (s.get("n") or {}).items()}} for g, s in scores.items()]
    return sorted(rows, key=lambda r: -r["score"])
