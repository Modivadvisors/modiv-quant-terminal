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
                 risk_cfg: dict, sleeve_equity_usd: dict[str, float], total_equity_usd: float,
                 shortable: set[str] | None = None) -> BookTargets:
    per: dict[str, dict[str, float]] = {}
    combined: dict[str, float] = {}
    for sid, ws in strategy_w.items():
        t = strategy_targets.get(sid, {})
        per[sid] = {s: ws * float(v) for s, v in t.items() if v}
        for s, v in per[sid].items():
            combined[s] = combined.get(s, 0.0) + v
    clipped, log = apply_limits(combined, meta, risk_cfg, sleeve_equity_usd, total_equity_usd, shortable)
    for sid in per:
        for s in list(per[sid]):
            before, after = combined.get(s, 0.0), clipped.get(s, 0.0)
            if abs(before) <= 1e-12:
                continue  # strategies exactly offset each other here: nothing reaches the broker
            # limits only shrink a symbol's net weight toward zero, so k is in [0, 1]; every strategy holding
            # the symbol is scaled by it, long or short (a dropped short gives k = 0)
            k = min(max(after / before, 0.0), 1.0)
            per[sid][s] *= k
            if abs(per[sid][s]) <= 1e-12:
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
    peak = eq.cummax().clip(lower=1.0)  # the starting capital is the first peak: a day-one loss counts
    return float(max(0.0, -(eq / peak - 1).min()))
