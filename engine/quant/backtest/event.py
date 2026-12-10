"""Event-driven daily simulator: whole shares, cash, explicit fills.

Slower than the vectorized engine but closer to how the live book behaves (integer shares, cash
drag, per-order costs). Used to (1) cross-check the vectorized engine on promoted strategies and
(2) as the reference model for shadow sub-ledgers.

Each day d: orders computed from targets W[d-1] fill at the open of d (adjusted open) with
slippage; the book is marked at the close of d.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant.backtest.costs import CostModel
from quant.data.panel import MarketData


def run_event_driven(md: MarketData, target: pd.DataFrame, capital: float, cost_model: CostModel | None = None,
                     min_order_usd: float = 0.0) -> pd.DataFrame:
    """Returns a daily frame: equity, cash, gross_exposure, n_orders, costs."""
    W = target.reindex(index=md.dates, columns=md.symbols).fillna(0.0).clip(lower=0)
    gross = W.sum(axis=1)
    W = W.div(gross.where(gross > 1, 1.0), axis=0)
    O, C = md.open[W.columns], md.close[W.columns]
    slip = cost_model.slippage_bps() if cost_model else pd.Series(0.0, index=W.columns)

    cash = capital
    shares = pd.Series(0, index=W.columns, dtype=np.int64)
    last_close = pd.Series(np.nan, index=W.columns)
    rows = []
    for i, d in enumerate(W.index):
        o, c = O.loc[d], C.loc[d]
        n_orders, day_cost = 0, 0.0
        if i > 0:
            tgt = W.iloc[i - 1]
            px_mark = o.fillna(last_close)
            equity_open = cash + float((shares * px_mark.fillna(0)).sum())
            for sym in W.columns:
                px = o[sym]
                if not np.isfinite(px) or px <= 0:
                    continue  # closed / no data: can't trade today
                want = int(np.floor(tgt[sym] * equity_open / px))
                delta = want - int(shares[sym])
                if delta == 0 or abs(delta) * px < min_order_usd:
                    continue
                side = 1 if delta > 0 else -1
                fill = px * (1 + side * slip.get(sym, 0.0) / 1e4 * (cost_model.multiplier if cost_model else 1))
                comm = cost_model.commission(sym) if cost_model else 0.0
                if side > 0 and delta * fill + comm > cash:  # never borrow: shrink to affordable size
                    delta = int(np.floor((cash - comm) / fill))
                    if delta <= 0:
                        continue
                cash -= delta * fill + comm
                day_cost += abs(delta) * abs(fill - px) + comm
                shares[sym] += delta
                n_orders += 1
        last_close = c.where(c.notna(), last_close)
        mv = float((shares * last_close.fillna(0)).sum())
        rows.append({"date": d, "equity": cash + mv, "cash": cash, "gross_exposure": mv / (cash + mv) if cash + mv else 0,
                     "n_orders": n_orders, "costs": day_cost})
    return pd.DataFrame(rows).set_index("date")
