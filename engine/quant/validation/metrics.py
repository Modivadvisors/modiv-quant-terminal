"""Performance and risk metrics. Every number on the dashboard comes from one of these functions.

Conventions: daily simple returns; annualization factor 252; Sharpe uses a zero risk-free rate
(stated on the dashboard). Kurtosis is the *non-excess* (Pearson) kurtosis, normal = 3, which is
what the DSR formula expects.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

ANN = 252


def _clean(r: pd.Series) -> pd.Series:
    return pd.Series(r, dtype=float).replace([np.inf, -np.inf], np.nan).dropna()


def sharpe(r: pd.Series, ann: int = ANN) -> float:
    r = _clean(r)
    if len(r) < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * np.sqrt(ann))


def sortino(r: pd.Series, ann: int = ANN) -> float:
    r = _clean(r)
    dd = np.sqrt((np.minimum(r, 0) ** 2).mean())
    return float(r.mean() / dd * np.sqrt(ann)) if dd > 0 else 0.0


def vol_ann(r: pd.Series, ann: int = ANN) -> float:
    r = _clean(r)
    return float(r.std(ddof=1) * np.sqrt(ann)) if len(r) > 1 else 0.0


def total_return(r: pd.Series) -> float:
    return float((1 + _clean(r)).prod() - 1)


def cagr(r: pd.Series, ann: int = ANN) -> float:
    r = _clean(r)
    if r.empty:
        return 0.0
    g = (1 + r).prod()
    return float(g ** (ann / len(r)) - 1) if g > 0 else -1.0


def drawdown(r: pd.Series) -> pd.Series:
    eq = (1 + _clean(r)).cumprod()
    return eq / eq.cummax() - 1


def max_drawdown(r: pd.Series) -> float:
    dd = drawdown(r)
    return float(-dd.min()) if len(dd) else 0.0


def skew_kurt(r: pd.Series) -> tuple[float, float]:
    r = _clean(r)
    if len(r) < 4 or r.std() == 0:
        return 0.0, 3.0
    return float(stats.skew(r, bias=False)), float(stats.kurtosis(r, fisher=False, bias=False))


def var_cvar_hist(r: pd.Series, level: float = 0.95) -> tuple[float, float]:
    """Historical 1-day VaR and CVaR as positive loss fractions."""
    r = _clean(r)
    if r.empty:
        return 0.0, 0.0
    q = np.quantile(r, 1 - level)
    tail = r[r <= q]
    return float(-q), float(-tail.mean()) if len(tail) else float(-q)


def var_cvar_param(r: pd.Series, level: float = 0.95) -> tuple[float, float]:
    """Gaussian (parametric) 1-day VaR and CVaR."""
    r = _clean(r)
    if len(r) < 2:
        return 0.0, 0.0
    mu, sd = r.mean(), r.std(ddof=1)
    z = stats.norm.ppf(1 - level)
    var = -(mu + z * sd)
    cvar = -(mu - sd * stats.norm.pdf(z) / (1 - level))
    return float(var), float(cvar)


def beta(r: pd.Series, bench: pd.Series) -> float:
    df = pd.concat([_clean(r), _clean(bench)], axis=1, join="inner").dropna()
    if len(df) < 5 or df.iloc[:, 1].var() == 0:
        return 0.0
    return float(df.cov().iloc[0, 1] / df.iloc[:, 1].var())


def trade_stats(trades: pd.DataFrame) -> dict:
    if trades is None or trades.empty:
        return {"n_trades": 0, "win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0, "profit_factor": 0.0}
    t = trades["ret"].dropna()
    wins, losses = t[t > 0], t[t <= 0]
    pf = wins.sum() / -losses.sum() if losses.sum() < 0 else (np.inf if len(wins) else 0.0)
    return {
        "n_trades": int(len(t)),
        "win_rate": float(len(wins) / len(t)) if len(t) else 0.0,
        "avg_win": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss": float(losses.mean()) if len(losses) else 0.0,
        "profit_factor": float(min(pf, 99.0)),
    }


def summary(r: pd.Series, trades: pd.DataFrame | None = None, turnover: pd.Series | None = None) -> dict:
    sk, ku = skew_kurt(r)
    out = {
        "sharpe": sharpe(r), "sortino": sortino(r), "cagr": cagr(r), "vol_ann": vol_ann(r),
        "total_return": total_return(r), "max_dd": max_drawdown(r), "skew": sk, "kurtosis": ku,
        "n_days": int(len(_clean(r))),
    }
    if trades is not None:
        out.update(trade_stats(trades))
    if turnover is not None and len(turnover):
        out["turnover_ann"] = float(turnover.mean() * ANN)
    return out
