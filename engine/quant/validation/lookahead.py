"""Look-ahead detector (truncation test).

A causal strategy's weight on day t depends only on data up to t. So if we cut the history at t
and recompute, the weight on t must be identical. Any strategy that peeks at the future (e.g. a
``shift(-1)``, a full-sample normalization, a centered rolling window) changes its past weights
when the future is removed, and fails here.

Every strategy family is run through this before its variants can be promoted, and the leaky
canary in ``tests/test_backtest.py`` proves the check catches cheating.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from quant.data.panel import MarketData


def check_no_lookahead(signal_fn: Callable[[MarketData], pd.DataFrame], md: MarketData,
                       n_probes: int = 4, tol: float = 1e-9, min_history: int = 300) -> dict:
    full = signal_fn(md).reindex(index=md.dates, columns=md.symbols).fillna(0.0)
    dates = md.dates[min_history:-1]
    if len(dates) == 0:
        return {"ok": True, "probes": [], "max_diff": 0.0}
    probes = [dates[int(i)] for i in np.linspace(0, len(dates) - 1, n_probes)]
    worst = 0.0
    for t in probes:
        part = signal_fn(md.until(t)).reindex(columns=md.symbols).fillna(0.0)
        if t not in part.index:
            continue
        diff = float((part.loc[t] - full.loc[t]).abs().max())
        worst = max(worst, diff)
    return {"ok": worst <= tol, "probes": [str(p.date()) for p in probes], "max_diff": worst}
