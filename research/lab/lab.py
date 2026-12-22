"""The original-research lab: data, a cost-aware tester, known-factor controls and the trial ledger.

    from lab import load, test, gates
    d = load()                       # dev data only (2016-2023)
    r = test("my-idea-v1", weights, d, who="flows", hypothesis="...")

Timing: ``weights`` on day t may use anything up to and including day t's close. They are traded at the
**open of t+1** (``execution="open"``), or at the **close of t+1** (``"close"``), and held until changed.
``execution="overnight"`` buys at the close of t+1 and sells at the next open; ``"intraday"`` buys at the
open of t+1 and sells at that close. Every call to ``test`` is written to the trial ledger, good or bad.
"""
from __future__ import annotations

import fcntl
import json
import os
import time
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "engine" / ".cache" / "research"
TRIALS = HERE / "trials"
ANN = np.sqrt(252)
MAX_ABS_RET = 3.0  # above this it is a data error. Real squeezes (GME +135%) stay in, or short books would look too good
BAD_DAYS = pd.read_csv(HERE / "bad_days.csv", parse_dates=["date"])  # false jumps: checked against a second vendor
BORROW = 0.005     # yearly borrow fee on shorts
MEASURED_ETFS = ["SPY", "IWM", "EFA", "EEM", "VNQ", "TLT", "IEF", "LQD", "HYG", "EWC", "GLD"]
DELIST_LOSS = -0.30  # paid by a holder when a collapsed stock stops trading for good (Shumway 1997)


@dataclass
class Data:
    split: str

    def _f(self, name: str) -> pd.DataFrame:
        return pd.read_parquet(ROOT / "panel" / self.split / f"{name}.parquet")

    open = cached_property(lambda s: s._f("open").astype(float))
    high = cached_property(lambda s: s._f("high").astype(float))
    low = cached_property(lambda s: s._f("low").astype(float))
    close = cached_property(lambda s: s._f("close").astype(float))
    volume = cached_property(lambda s: s._f("volume").astype(float))
    vwap = cached_property(lambda s: s._f("vwap").astype(float))
    adv = cached_property(lambda s: s._f("adv").astype(float))      # median $ volume, known at the previous close
    rank = cached_property(lambda s: s._f("rank").astype(float))    # liquidity rank that day (1 = most traded)
    member = cached_property(lambda s: s._f("member").astype(bool))
    meta = cached_property(lambda s: s._f("meta"))

    @cached_property
    def trades(self) -> pd.DataFrame:
        """Trade counts. Broken prints (2021-10-25: about 490 stocks) are blanked against their own past."""
        x = self._f("trades").astype(float)
        return x.where(x >= 0.05 * x.rolling(21, min_periods=5).median().shift(1).fillna(0))

    @cached_property
    def stocks(self) -> pd.DataFrame:
        """Tradable mask without ETFs."""
        return self.member & ~self.meta["etf"].astype(bool).reindex(self.member.columns).to_numpy()

    @cached_property
    def ret(self) -> pd.DataFrame:
        return _clean(self.close / self.close.ffill(limit=5).shift(1) - 1, jump=True)

    @cached_property
    def gap(self) -> pd.DataFrame:  # previous close → open
        return _clean(self.open / self.close.ffill(limit=5).shift(1) - 1, jump=True)

    @cached_property
    def intra(self) -> pd.DataFrame:  # open → close
        return _clean(self.close / self.open - 1)

    @cached_property
    def px(self) -> pd.DataFrame:
        """A clean price index built from ``ret``: use it, not ``close``, for any return over several days."""
        return (1 + self.ret.fillna(0)).cumprod().where(self.close.ffill(limit=5).notna())

    @cached_property
    def cost_bps(self) -> pd.DataFrame:
        """One-way cost by liquidity rank, from quotes measured at 09:45 (notes/costs.md): stocks 6.5 bps in the top 300,
        9.5 to rank 600, 13.5 to 1,000, 21.5 beyond; the eleven measured ETFs 2; other ETFs 5 / 8 / 12 / 20 as before."""
        r, bands = self.rank, lambda a, b, c, d: np.select([self.rank <= 300, self.rank <= 600, self.rank > 1000], [a, b, d], c)
        etf = self.meta["etf"].astype(bool).reindex(r.columns, fill_value=False).to_numpy()
        out = pd.DataFrame(np.where(etf, bands(5.0, 8.0, 12.0, 20.0), bands(6.5, 9.5, 13.5, 21.5)), index=r.index, columns=r.columns)
        out.loc[:, out.columns.isin(MEASURED_ETFS)] = 2.0
        return out

    @cached_property
    def delisting(self) -> pd.DataFrame:
        return _delisting(self)

    @cached_property
    def factors(self) -> pd.DataFrame:
        return _factors(self)


def _clean(x: pd.DataFrame, jump: bool = False) -> pd.DataFrame:
    x = x.where(x.abs() <= MAX_ABS_RET)
    if jump:  # moves that include the overnight step
        for s, t in zip(BAD_DAYS["symbol"], BAD_DAYS["date"]):
            if s in x.columns and t in x.index:
                x.at[t, s] = np.nan
    return x


def load() -> Data:
    """The development data. The exam period (2024 on) is sealed; see ``exam.py``.

    ``LAB_PANEL=dev_next`` gives the replication universe instead (ranks 1,001-2,000)."""
    split = os.environ.get("LAB_PANEL", "dev")
    if split not in ("dev", "dev_next"):
        raise PermissionError(split)
    return Data(split)


def neutral(score: pd.DataFrame, mask: pd.DataFrame, gross: float = 1.0, q: float | None = None) -> pd.DataFrame:
    """Dollar-neutral weights from a score: rank-weighted, or the top/bottom quantile ``q`` equally weighted."""
    s = score.where(mask)
    p = s.rank(axis=1, pct=True)
    w = p.sub(p.mean(axis=1), axis=0) if q is None else (p > 1 - q).astype(float) - (p <= q).astype(float)
    w = w.where(s.notna(), 0.0)
    pos, neg = w.clip(lower=0), w.clip(upper=0)
    side = gross / 2
    return pos.div(pos.sum(axis=1).replace(0, np.nan), axis=0).mul(side).fillna(0) \
        + neg.div(-neg.sum(axis=1).replace(0, np.nan), axis=0).mul(side).fillna(0)


def _delisting(d: Data) -> pd.DataFrame:
    """The loss on the first session after a stock's last trade. Takeovers end near their price and cost nothing;
    a stock that had lost half its value in six months is assumed to be worth 30% less than its last print."""
    out = pd.DataFrame(0.0, d.close.index, d.close.columns)
    last = d.close.apply(pd.Series.last_valid_index)
    end = len(d.close) - 10
    for s, t in last.dropna().items():
        i = d.close.index.get_loc(t)
        if i < end:
            past = d.px[s].iloc[max(0, i - 126)]
            if past > 0 and d.px[s].iloc[i] / past < 0.5:
                out.iat[i + 1, out.columns.get_loc(s)] = DELIST_LOSS
    return out


def simulate(w: pd.DataFrame, d: Data, execution: str = "open", mult: float = 1.0) -> pd.DataFrame:
    """Daily gross, cost, net and turnover of a weight matrix (fractions of the book).

    The book is traded back to its target every day, so turnover is measured from yesterday's weights after
    they drifted with prices, not from yesterday's targets."""
    w = w.reindex(index=d.close.index, columns=d.close.columns).fillna(0.0)
    h = w.shift(1).fillna(0.0).where(d.open.notna() & d.close.notna(), 0.0)  # decided at t, traded on t+1
    bps = d.cost_bps * mult / 1e4
    prev = h.shift(1).fillna(0)
    gap, intra = d.gap.fillna(0) + d.delisting, d.intra.fillna(0)
    if execution in ("open", "close"):
        if execution == "open":
            g = (prev * gap).sum(axis=1) + (h * intra).sum(axis=1)
            r = (1 + intra.shift(1).fillna(0)) * (1 + gap) - 1  # open to open
        else:
            r = d.ret.fillna(0) + d.delisting
            g = (prev * r).sum(axis=1)
        drifted = (prev * (1 + r)).div(1 + (prev * r).sum(axis=1), axis=0)
        dw = (h - drifted).abs()
    elif execution == "overnight":
        g = (prev * gap).sum(axis=1)
        dw = 2 * h.abs()
    elif execution == "intraday":
        g = (h * intra).sum(axis=1)
        dw = 2 * h.abs()
    else:
        raise ValueError(execution)
    cost = (dw * bps).sum(axis=1)
    if execution in ("open", "close"):
        cost += h.clip(upper=0).abs().sum(axis=1) * BORROW / 252
    return pd.DataFrame({"gross": g, "cost": cost, "net": g - cost, "turnover": dw.sum(axis=1), "exposure": h.abs().sum(axis=1)})


def sharpe(r: pd.Series) -> float:
    r = r.dropna()
    return float(r.mean() / r.std() * ANN) if len(r) > 20 and r.std() > 0 else float("nan")


def _factors(d: Data) -> pd.DataFrame:
    """Gross daily returns of the ideas everyone already knows, built on the same universe and timing."""
    m, c, r = d.stocks, d.px, d.ret
    vol = r.rolling(63, min_periods=40).std()
    ideas = {
        "momentum": c.shift(21) / c.shift(252) - 1, "reversal_1w": -(c / c.shift(5) - 1),
        "reversal_1m": -(c / c.shift(21) - 1), "low_vol": -vol, "size": -d.adv,
        "high_52w": c / c.rolling(252, min_periods=126).max(), "max_effect": -r.rolling(21).max(),
        "volume_shock": d.volume / d.volume.rolling(63, min_periods=40).mean(),
    }
    out = {"market": r["SPY"]}
    for k, s in ideas.items():
        out[k] = simulate(neutral(s, m, q=0.2), d)["gross"]
    out["overnight_mkt"] = d.gap["SPY"]
    return pd.DataFrame(out)


def attribution(net: pd.Series, d: Data, lags: int = 5) -> dict:
    """Regress on the known factors. ``alpha_t`` (Newey-West) says how much is genuinely new."""
    f = d.factors.loc[:, d.factors.std() > 0]
    j = pd.concat([net.rename("y"), f], axis=1, sort=True).dropna()
    j = j[j["y"].ne(0).cummax()]
    if len(j) < 250:
        return {}
    X = np.column_stack([np.ones(len(j)), j.drop(columns="y").to_numpy()])
    y = j["y"].to_numpy()
    XtX = np.linalg.pinv(X.T @ X)
    b = XtX @ X.T @ y
    e = y - X @ b
    u = X * e[:, None]
    S = u.T @ u
    for k in range(1, lags + 1):
        g = u[k:].T @ u[:-k]
        S += (1 - k / (lags + 1)) * (g + g.T)
    se = np.sqrt(np.clip(np.diag(XtX @ S @ XtX), 1e-18, None))
    names = ["alpha", *j.columns.drop("y")]
    return {"alpha_ann": float(b[0] * 252), "alpha_t": float(b[0] / se[0]), "r2": float(1 - e.var() / y.var()),
            "resid_sharpe": float((b[0] / e.std()) * ANN),
            "betas": {n: round(float(x), 3) for n, x in zip(names[1:], b[1:]) if abs(x) > 0.02}}


def summarize(s: pd.DataFrame, d: Data) -> dict:
    on = s["exposure"].gt(0).cummax()
    s = s[on]
    net = s["net"]
    eq = (1 + net).cumprod()
    to = s["turnover"].mean()
    half = len(net) // 2
    return {"start": str(net.index[0].date()), "end": str(net.index[-1].date()), "days": len(net),
            "sharpe": sharpe(net), "sharpe_gross": sharpe(s["gross"]), "t": sharpe(net) * np.sqrt(len(net) / 252),
            "ret_ann": float(net.mean() * 252), "vol_ann": float(net.std() * ANN), "max_dd": float((eq / eq.cummax() - 1).min()),
            "turnover_day": float(to), "exposure": float(s["exposure"].mean()),
            "breakeven_bps": float(s["gross"].mean() / to * 1e4) if to > 0 else float("nan"),
            "sharpe_2x_cost": sharpe(s["gross"] - 2 * s["cost"]),
            "sharpe_halves": [round(sharpe(net.iloc[:half]), 2), round(sharpe(net.iloc[half:]), 2)],
            "by_year": {int(y): round(sharpe(g), 2) for y, g in net.groupby(net.index.year)},
            **attribution(net, d)}


def log_trial(row: dict) -> int:
    TRIALS.mkdir(exist_ok=True)
    p = TRIALS / f"{row['who']}.jsonl"
    with open(TRIALS / ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        n = sum(1 for f in TRIALS.glob("*.jsonl") for _ in open(f)) + 1
        with open(p, "a") as f:
            f.write(json.dumps({"n": n, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row}, default=float) + "\n")
    return n


def test(name: str, w: pd.DataFrame, d: Data, who: str, hypothesis: str, execution: str = "open",
         show: bool = True, extra: dict | None = None) -> dict:
    """Simulate, summarize, attribute and log one trial. Returns the summary (``series`` holds the daily rows)."""
    if d.split not in ("dev", "dev_next"):
        raise PermissionError("only the dev split can be tested here")
    s = simulate(w, d, execution)
    if not s["exposure"].gt(0).any():
        raise ValueError(f"{name}: the weights are empty")
    r = summarize(s, d)
    n = log_trial({"who": who, "name": name, "hypothesis": hypothesis, "execution": execution, "panel": d.split, **(extra or {}), **r})
    if show:
        print(f"[trial {n}] {name}: Sharpe {r['sharpe']:.2f} net / {r['sharpe_gross']:.2f} gross / {r['sharpe_2x_cost']:.2f} at 2x cost"
              f" | t {r['t']:.1f} | alpha t {r.get('alpha_t', float('nan')):.1f} (R2 {r.get('r2', float('nan')):.2f})"
              f" | ret {r['ret_ann']:.1%} dd {r['max_dd']:.1%} | turnover {r['turnover_day']:.2f}/day, breakeven {r['breakeven_bps']:.1f} bps"
              f" | halves {r['sharpe_halves']} | years {r['by_year']}")
    return {**r, "series": s}


def gates(r: dict) -> list[str]:
    """What still stops a dev result from being a finalist (empty list = it may request the exam)."""
    bad = []
    if not r["sharpe"] > 1.0:
        bad.append("net Sharpe ≤ 1.0")
    if not r["sharpe_2x_cost"] > 0.3:
        bad.append("Sharpe at 2x cost ≤ 0.3")
    if not r.get("alpha_t", 0) > 3.0:
        bad.append("alpha t vs known factors ≤ 3")
    if min(r["sharpe_halves"]) < 0.4:
        bad.append("one half of the sample is weak")
    if r["max_dd"] < -0.15:
        bad.append("drawdown over 15%")
    return bad
