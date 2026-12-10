"""Allocator (SPEC §8.4): live-strategy weights, book targets, and the nightly promote/demote review.

* Weights: inverse volatility of each live strategy's daily returns (last ``vol_lookback_days``,
  live where available, otherwise its OOS backtest). Normalised to sum to 1, then each is capped at
  ``max_weight_per_strategy`` with the excess re-spread over the uncapped ones (water-filling).
  Whatever can't be placed stays in cash: one live strategy gets 30%, not 100%.
* Regime overlay: all weights × ``regime_scale[label]`` (RISK-ON 1.0 / NEUTRAL 0.75 / RISK-OFF 0.4).
* Book targets: symbol weight of total equity = Σ_strategies weight_s × w_s(symbol). Hard risk limits
  are then applied (``quant.risk.limits``), and each clip is pushed back into the strategies that
  hold that symbol, pro rata, so the virtual books stay consistent with what is actually traded.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from quant.risk.limits import Intervention, apply_limits


def strategy_weights(returns: dict[str, pd.Series], alloc_cfg: dict, regime: str | None = None) -> dict[str, float]:
    if not returns:
        return {}
    n = alloc_cfg["vol_lookback_days"]
    vol = {}
    for k, r in returns.items():
        x = pd.Series(r, dtype=float).dropna().tail(n)
        v = float(x.std()) if len(x) >= 10 else np.nan
        vol[k] = v if np.isfinite(v) and v > 0 else np.nan
    finite = [v for v in vol.values() if np.isfinite(v)]
    fallback = float(np.median(finite)) if finite else 0.01
    inv = {k: 1.0 / (v if np.isfinite(v) else fallback) for k, v in vol.items()}
    tot = sum(inv.values())
    w = {k: v / tot for k, v in inv.items()}
    w = _cap_water_fill(w, alloc_cfg["max_weight_per_strategy"])
    scale = alloc_cfg["regime_scale"].get(regime, 1.0) if regime else 1.0
    return {k: v * scale for k, v in w.items()}


def _cap_water_fill(w: dict[str, float], cap: float) -> dict[str, float]:
    w = dict(w)
    for _ in range(len(w) + 1):
        over = {k for k, v in w.items() if v > cap + 1e-12}
        if not over:
            break
        excess = sum(w[k] - cap for k in over)
        for k in over:
            w[k] = cap
        free = [k for k in w if w[k] < cap - 1e-12]
        base = sum(w[k] for k in free)
        if not free or base <= 0:
            break
        for k in free:
            w[k] += excess * w[k] / base
    return {k: min(v, cap) for k, v in w.items()}


@dataclass
class BookTargets:
    symbol_weights: dict[str, float]  # fraction of total equity, after risk limits
    per_strategy: dict[str, dict[str, float]]  # strategy → {symbol: fraction of *total* equity}
    interventions: list[Intervention]


def book_targets(strategy_w: dict[str, float], strategy_targets: dict[str, dict[str, float]], meta: pd.DataFrame,
                 risk_cfg: dict, sleeve_equity_usd: dict[str, float], total_equity_usd: float) -> BookTargets:
    per: dict[str, dict[str, float]] = {}
    combined: dict[str, float] = {}
    for sid, ws in strategy_w.items():
        t = strategy_targets.get(sid, {})
        per[sid] = {s: ws * float(v) for s, v in t.items() if v}
        for s, v in per[sid].items():
            combined[s] = combined.get(s, 0.0) + v
    clipped, log = apply_limits(combined, meta, risk_cfg, sleeve_equity_usd, total_equity_usd)
    for sid in per:
        for s in list(per[sid]):
            before = combined.get(s, 0.0)
            k = clipped.get(s, 0.0) / before if before > 0 else 0.0
            per[sid][s] *= min(k, 1.0) if per[sid][s] > 0 else 0.0
            if per[sid][s] <= 1e-12:
                per[sid].pop(s)
    return BookTargets(clipped, per, log)


# ---- nightly review --------------------------------------------------------------------------
@dataclass
class StatusChange:
    strategy_id: str
    old: str
    new: str
    reason: str

    def row(self, ts: pd.Timestamp) -> dict:
        return {"strategy_id": self.strategy_id, "status": self.new, "previous": self.old, "since": ts, "reason": self.reason}


def live_zscore(live_r: pd.Series, exp_mean: float, exp_std: float) -> float:
    """z-score of cumulative live P&L against the backtest's daily mean/std expectation."""
    x = pd.Series(live_r, dtype=float).dropna()
    n = len(x)
    if n == 0 or not exp_std or not np.isfinite(exp_std):
        return 0.0
    return float((x.sum() - exp_mean * n) / (exp_std * np.sqrt(n)))


def max_dd(r: pd.Series) -> float:
    x = pd.Series(r, dtype=float).dropna()
    if x.empty:
        return 0.0
    eq = (1 + x).cumprod()
    return float(-(eq / eq.cummax() - 1).min())


def nightly_review(status: dict[str, str], live_returns: dict[str, pd.Series], expectations: dict[str, tuple[float, float]],
                   evaluations: dict[str, dict], shadow_returns: dict[str, pd.Series], cfg: dict,
                   day0: bool, oos_returns: dict[str, pd.Series], baseline_id: str | None = None) -> list[StatusChange]:
    """Return the status changes for tonight. ``status``: strategy → candidate|shadow|live|demoted.
    ``evaluations``: strategy → evaluate() result dict. ``expectations``: strategy → (daily mean, std)
    from its OOS backtest. On Day 0 there is no shadow history, so promotion rests on the backtest alone."""
    a = cfg["allocator"]
    lim = cfg["validation"]["promotion"]["max_corr_with_live"]
    changes: list[StatusChange] = []
    live = [k for k, v in status.items() if v == "live"]

    # demotions
    for sid in live:
        r = live_returns.get(sid, pd.Series(dtype=float))
        dd = max_dd(r)
        mu, sd = expectations.get(sid, (0.0, 0.0))
        z = live_zscore(r, mu, sd)
        if dd >= a["demote_drawdown"]:
            changes.append(StatusChange(sid, "live", "demoted", f"live drawdown {dd:.1%} ≥ {a['demote_drawdown']:.0%}"))
        elif len(r.dropna()) >= 2 and z < a["demote_zscore"]:
            changes.append(StatusChange(sid, "live", "demoted",
                                        f"live P&L z-score {z:.2f} < {a['demote_zscore']} vs the backtest expectation"))
    demoted = {c.strategy_id for c in changes}
    still_live = [k for k in live if k not in demoted]

    # promotions: passed validation; shadow (if required) not contradicting; slots and correlation
    passed = sorted([k for k, e in evaluations.items() if e.get("passed") and status.get(k) != "live"],
                    key=lambda k: (evaluations[k]["dsr"], evaluations[k]["oos_sharpe"]), reverse=True)
    for sid in passed:
        if len(still_live) >= a["max_live"]:
            break
        if status.get(sid) == "demoted":
            continue  # a demoted strategy stays out for the rest of the test
        if not day0:
            sr = shadow_returns.get(sid, pd.Series(dtype=float)).dropna()
            if len(sr) < a["promote_shadow_min_days"]:
                continue
            mu, sd = expectations.get(sid, (0.0, 0.0))
            if live_zscore(sr, mu, sd) < a["demote_zscore"]:
                continue
        rc = oos_returns.get(sid)
        if rc is not None and any(abs(rc.corr(oos_returns[x])) >= lim for x in still_live if x in oos_returns):
            continue
        e = evaluations[sid]
        changes.append(StatusChange(sid, status.get(sid, "candidate"), "live",
                                    f"passed validation (OOS Sharpe {e['oos_sharpe']:.2f}, DSR {e['dsr']:.2f}, PBO {e['pbo']:.2f})"
                                    + ("" if day0 else "; shadow results consistent with the backtest")))
        still_live.append(sid)

    if not still_live and baseline_id and a.get("baseline_if_none_pass"):
        if status.get(baseline_id) != "live":
            changes.append(StatusChange(baseline_id, status.get(baseline_id, "candidate"), "live",
                                        "no strategy passed every test; running the inverse-vol baseline so capital isn't idle"))
    elif baseline_id and status.get(baseline_id) == "live" and baseline_id not in demoted \
            and any(c.new == "live" and c.strategy_id != baseline_id for c in changes):
        changes.append(StatusChange(baseline_id, "live", "shadow", "a validated strategy is now live; baseline steps aside"))
    # everything else that is evaluated but not live is simulated in shadow mode
    for sid in evaluations:
        cur = status.get(sid, "candidate")
        if cur == "candidate" and not any(c.strategy_id == sid for c in changes):
            changes.append(StatusChange(sid, "candidate", "shadow", "simulated on live prices with zero capital"))
    return changes
