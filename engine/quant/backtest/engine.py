"""Vectorized daily backtester with strict next-bar execution.

Timing convention (SPEC §8.3, "no look-ahead"):

* A strategy returns target weights ``W[t]`` computed from data up to and including the close of
  day ``t``.
* ``execution="open"`` (default): those weights are traded at the **open of t+1**. The held weight
  on day d is ``h[d] = W[d-1]``.
* ``execution="close"`` (overnight strategies): ``W[t]`` is traded at the **close of t+1** and held
  overnight, so even "buy at the close" can't use the close it trades at.

Daily equity factor for day d (exact for a portfolio rebalanced at the open):

    (1 + Σ h[d-1]·gap[d]) · (1 − cost[d]) · (1 + Σ h[d]·intra[d]) − 1

with gap = O[d]/C[d-1] − 1 (overnight) and intra = C[d]/O[d] − 1 (open→close).

A symbol that doesn't trade on day d (its exchange is closed, or data is missing) keeps its
previous weight and earns no return that day; its next gap is measured from its last valid close.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.backtest.costs import CostModel
from quant.data.panel import MarketData


@dataclass
class BacktestResult:
    returns: pd.Series  # net daily returns of the strategy book
    gross: pd.Series
    costs: pd.Series
    weights: pd.DataFrame  # weights actually held on each day (after next-bar shift)
    turnover: pd.Series
    trades: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def n_trades(self) -> int:
        return int(len(self.trades))

    @property
    def equity(self) -> pd.Series:
        return (1 + self.returns.fillna(0)).cumprod()


def _clean_targets(target: pd.DataFrame, md: MarketData) -> pd.DataFrame:
    w = target.reindex(index=md.dates, columns=md.symbols).astype(float).fillna(0.0)
    w = w.clip(lower=0.0)  # long-only book (shorts only exist in shadow strategies' own engine)
    gross = w.sum(axis=1)
    scale = np.where(gross > 1.0, 1.0 / gross.replace(0, np.nan), 1.0)  # no leverage: Σw ≤ 1
    return w.mul(pd.Series(scale, index=w.index).fillna(1.0), axis=0)


def run_backtest(
    md: MarketData,
    target: pd.DataFrame,
    cost_model: CostModel | None = None,
    execution: str = "open",
    capital: float = 30000.0,
    adv_usd: pd.DataFrame | None = None,
    sigma: pd.DataFrame | None = None,
) -> BacktestResult:
    W = _clean_targets(target, md)
    O, C = md.open[W.columns], md.close[W.columns]
    tradable = O.notna() & C.notna()

    h = W.shift(1)  # decision at t → traded at t+1
    h = h.where(tradable).ffill().fillna(0.0)  # can't rebalance a closed symbol: carry previous weight
    h = h.where(tradable | (h != 0), 0.0)

    c_ff = C.ffill()
    gap = (O / c_ff.shift(1) - 1).where(tradable, 0.0).fillna(0.0)
    intra = (C / O - 1).where(tradable, 0.0).fillna(0.0)

    if execution == "open":
        dw = h.diff().fillna(h)
        cost = cost_model.daily_cost_frac(dw, capital, adv_usd, sigma) if cost_model else pd.Series(0.0, index=h.index)
        g_gap = (h.shift(1).fillna(0) * gap).sum(axis=1)
        g_int = (h * intra).sum(axis=1)
        gross = (1 + g_gap) * (1 + g_int) - 1
        net = (1 + g_gap) * (1 - cost) * (1 + g_int) - 1
        held = h
    elif execution == "close":
        # weight h[d] bought at close d, sold at open d+1 → earns gap[d+1]; book is flat intraday.
        # Each day trades twice (buy at close, sell at open): turnover = 2·Σh.
        dw = h * 2
        cost = cost_model.daily_cost_frac(dw, capital, adv_usd, sigma) if cost_model else pd.Series(0.0, index=h.index)
        g = (h.shift(1).fillna(0) * gap).sum(axis=1)
        gross = g
        net = (1 + g) * (1 - cost) - 1
        held = h
    else:
        raise ValueError(f"unknown execution {execution!r}")

    turnover = dw.abs().sum(axis=1)
    trades = extract_trades(held, O, C, execution)
    return BacktestResult(net.rename("net"), gross.rename("gross"), cost.rename("cost"), held, turnover, trades)


def extract_trades(held: pd.DataFrame, O: pd.DataFrame, C: pd.DataFrame, execution: str = "open") -> pd.DataFrame:
    """Round trips. ``open``: a trade opens when a symbol's held weight goes 0 → >0 (entry at that
    day's open) and closes when it returns to 0 (exit at that day's open). ``close`` (overnight):
    every held night is its own round trip, bought at the close of d and sold at the next open."""
    rows = []
    active = held > 1e-9
    idx = held.index
    for sym in held.columns:
        a = active[sym].to_numpy()
        if not a.any():
            continue
        if execution == "close":
            o_next = O[sym].shift(-1)
            for s in np.flatnonzero(a):
                px_in, px_out = C[sym].iloc[s], o_next.iloc[s]
                done = s + 1 < len(idx) and np.isfinite(px_out)
                rows.append({"symbol": sym, "entry": idx[s], "exit": idx[s + 1] if done else pd.NaT,
                             "entry_px": float(px_in), "exit_px": float(px_out) if done else np.nan,
                             "ret": float(px_out / px_in - 1) if done and px_in else np.nan,
                             "bars": 1, "open": not done})
            continue
        starts = np.flatnonzero(a & ~np.r_[False, a[:-1]])
        ends = np.flatnonzero(~a & np.r_[False, a[:-1]])  # first inactive day after a run
        for s in starts:
            e = ends[ends > s]
            e = int(e[0]) if len(e) else None
            px_in = O[sym].iloc[s]
            px_out = O[sym].iloc[e] if e is not None else C[sym].iloc[-1]
            rows.append({
                "symbol": sym, "entry": idx[s], "exit": idx[e] if e is not None else pd.NaT,
                "entry_px": float(px_in), "exit_px": float(px_out),
                "ret": float(px_out / px_in - 1) if px_in and np.isfinite(px_in) else np.nan,
                "bars": int((e if e is not None else len(idx)) - s), "open": e is None,
            })
    return pd.DataFrame(rows)


def adv_and_sigma(md: MarketData, window: int = 20) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lagged (known at t−1) average daily $ volume and daily return volatility per symbol."""
    dollar = (md.volume * md.close_raw).rolling(window, min_periods=5).mean().shift(1)
    sig = md.returns().rolling(window, min_periods=5).std().shift(1)
    return dollar, sig
