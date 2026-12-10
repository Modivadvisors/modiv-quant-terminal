"""Bootstrap confidence intervals and "how long until we'd know" estimates (SPEC §12.3)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def stationary_bootstrap_ci(r: pd.Series, stat: str = "total", n_samples: int = 5000, mean_block: int = 5,
                            level: float = 0.95, seed: int = 0) -> dict:
    """Politis–Romano stationary bootstrap CI for the total (compounded) or mean return.

    Blocks of random geometric length (mean ``mean_block``) keep short-range autocorrelation.
    With only 5 daily returns this mostly shows how *wide* the uncertainty is, which is the point.
    """
    x = pd.Series(r, dtype=float).dropna().to_numpy()
    n = len(x)
    if n == 0:
        return {"lo": np.nan, "hi": np.nan, "point": np.nan, "n": 0}
    rng = np.random.default_rng(seed)
    p = 1.0 / max(mean_block, 1)
    out = np.empty(n_samples)
    for b in range(n_samples):
        idx = np.empty(n, dtype=int)
        i = rng.integers(n)
        for t in range(n):
            if t > 0 and rng.random() < p:
                i = rng.integers(n)
            idx[t] = i
            i = (i + 1) % n
        s = x[idx]
        out[b] = np.prod(1 + s) - 1 if stat == "total" else s.mean()
    a = (1 - level) / 2
    point = np.prod(1 + x) - 1 if stat == "total" else x.mean()
    return {"lo": float(np.quantile(out, a)), "hi": float(np.quantile(out, 1 - a)), "point": float(point), "n": n}


def periods_to_significance(mean: float, std: float, level: float = 0.95) -> float:
    """Observations needed for a one-sample t-test to reject 'mean = 0' at ``level`` (two-sided),
    assuming the observed mean and std are the truth: n = (z·σ/μ)²."""
    if mean == 0 or not np.isfinite(mean) or std <= 0:
        return float("inf")
    z = stats.norm.ppf(1 - (1 - level) / 2)
    return float((z * std / abs(mean)) ** 2)
