"""Strategy base class and shared building blocks (SPEC §8).

A strategy turns market data into **target weights of its own book** (date × symbol, each row
summing to ≤ 1 in absolute value, long-only unless it is a long/short design). A long/short strategy
holds capital only when US shorting is on and its universe is US-only (``apply_short_policy``, D-044);
otherwise it is simulated in shadow only. Weights decided at
close t are traded at t+1 by the backtester and by the live engine alike.

Shared helpers:
- ``hold_from_rules``: entry/exit state machine with time, ATR and trailing stops.
- ``size_positions``: equal or inverse-vol weights across held names, capped at ``max_positions``.
- ``rebalance_mask``: restrict ranking strategies to weekly/monthly rebalance days.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from quant.data.panel import MarketData
from quant.features.primitives import FeatureStore, atr


@dataclass
class Strategy:
    family: str
    name: str
    params: dict
    universe: list[str]  # group names ("us_etf"), "sector:<Sector>@<US|CA>", or explicit symbols
    signal_fn: Callable[[MarketData, FeatureStore, "Strategy"], pd.DataFrame]
    hypothesis: str
    exit_rules: dict = field(default_factory=dict)
    timeframe: str = "1d"
    execution: str = "open"  # open | close (overnight)
    expected_hold_days: int = 5
    origin: str = "base"  # base | optuna | genetic | walkforward
    parent_id: str | None = None
    shadow_only: bool = False  # never traded with capital (e.g. long/short while shorting is off)
    long_short: bool = False  # its signals may be negative (shorts)
    single_stock_short_horizon: bool = False  # subject to the earnings blackout
    rules_text: str = ""

    @property
    def id(self) -> str:
        """Deterministic id: the same rules always map to the same id across runs."""
        payload = json.dumps({"f": self.family, "p": self.params, "u": self.universe, "x": self.exit_rules,
                              "e": self.execution, "r": self.rules_text}, sort_keys=True, default=str)
        return f"{self.family}-{hashlib.sha1(payload.encode()).hexdigest()[:8]}"

    def symbols(self, md: MarketData) -> list[str]:
        out: list[str] = []
        for u in self.universe:
            if u in ("us_etf", "us_stock", "ca_etf", "ca_stock"):
                out += md.group(u)
            elif u.startswith("sector:"):
                sec, _, mkt = u[len("sector:"):].partition("@")
                m = md.meta
                mask = m["sector"] == sec
                if mkt:
                    mask &= m["market"] == mkt
                out += [s for s in m.index[mask] if s in md.close.columns]
            elif u in md.close.columns:
                out.append(u)
        active = md.meta.get("active")
        if active is not None:
            out = [s for s in out if bool(active.get(s, True))]
        return list(dict.fromkeys(out))

    @property
    def sleeves(self) -> set[str]:
        # ca_stock / ca_etf are NYSE-listed Canadian names since D-045, so they sit in the US sleeve
        return {"CA" if (u.endswith(".TO") or u.endswith("@CA")) else "US" for u in self.universe}

    def generate_signals(self, md: MarketData, store: FeatureStore | None = None) -> pd.DataFrame:
        store = store or FeatureStore(md)
        syms = self.symbols(md)
        w = self.signal_fn(md, store, self)
        w = w.reindex(index=md.dates, columns=md.symbols).fillna(0.0)
        keep = [c for c in w.columns if c in syms]
        out = pd.DataFrame(0.0, index=md.dates, columns=md.symbols)
        out[keep] = w[keep]
        if not (self.shadow_only or self.long_short):
            out = out.clip(lower=0.0)
        gross = out.abs().sum(axis=1)
        return out.div(gross.where(gross > 1.0, 1.0), axis=0)

    def describe(self) -> dict[str, Any]:
        return {"strategy_id": self.id, "family": self.family, "name": self.name, "params": self.params,
                "universe": self.universe, "exit_rules": self.exit_rules, "timeframe": self.timeframe,
                "execution": self.execution, "hypothesis": self.hypothesis, "origin": self.origin,
                "parent_id": self.parent_id, "shadow_only": self.shadow_only, "rules": self.rules_text,
                "expected_hold_days": self.expected_hold_days, "long_short": self.long_short}


def apply_short_policy(s, cfg: dict | None, family_shadow_only: bool = False):
    """Decide whether a strategy may hold capital (D-044). Long/short designs are shadow-only unless US
    shorting is on (``risk.allow_short_us``) and every symbol they trade is US-listed (the TSX sim
    can't short). Long-only strategies keep whatever their family says."""
    if not getattr(s, "long_short", False):
        s.shadow_only = bool(getattr(s, "shadow_only", False) or family_shadow_only)
        return s
    on = bool(((cfg or {}).get("risk") or {}).get("allow_short_us", False))
    s.shadow_only = not (on and s.sleeves == {"US"})
    return s


# ----------------------------------------------------------------------------------------------
def hold_from_rules(md: MarketData, cols: list[str], entry: pd.DataFrame, exit_: pd.DataFrame | None = None,
                    time_stop: int | None = None, atr_k: float | None = None, trail_pct: float | None = None,
                    atr_n: int = 14, fresh_signal: bool = False) -> pd.DataFrame:
    """Position state machine evaluated at each close (decision at t, trade at t+1).

    Enter when flat and ``entry`` is true. Exit when any of: ``exit_`` true; held ``time_stop``
    bars; close < entry close − k·ATR(at entry); close < peak close since entry × (1 − p).

    By default a name whose ``entry`` is still true on the bar it is sold is bought back at that same close, so a
    stop does nothing while the signal lasts. ``fresh_signal`` (D-063, proposed; no strategy uses it yet) keeps a
    sold name out until ``entry`` has been false on a bar with a price.
    """
    E = entry.reindex(index=md.dates, columns=cols).fillna(False).to_numpy(bool)
    X = (exit_.reindex(index=md.dates, columns=cols).fillna(False).to_numpy(bool)
         if exit_ is not None else np.zeros_like(E))
    C = md.close[cols].to_numpy(float)
    A = atr(md, atr_n)[cols].to_numpy(float) if atr_k else None
    T, N = E.shape
    held = np.zeros((T, N), bool)
    in_pos = np.zeros(N, bool)
    age = np.zeros(N, int)
    entry_px = np.full(N, np.nan)
    stop_px = np.full(N, -np.inf)
    peak = np.full(N, np.nan)
    armed = np.ones(N, bool)  # may be bought: not sold since the entry signal was last off
    for t in range(T):
        c = C[t]
        valid = np.isfinite(c)
        # exits (only for symbols with a price today; otherwise carry)
        if in_pos.any():
            age[in_pos] += 1
            peak = np.where(in_pos & valid, np.fmax(peak, c), peak)
            out = in_pos & valid & X[t]
            if time_stop:
                out |= in_pos & valid & (age >= time_stop)
            if atr_k:
                out |= in_pos & valid & (c < stop_px)
            if trail_pct:
                out |= in_pos & valid & (c < peak * (1 - trail_pct))
            in_pos &= ~out
            if fresh_signal:
                armed &= ~out
        armed |= valid & ~E[t]
        # entries
        new = ~in_pos & valid & E[t] & armed
        if new.any():
            in_pos |= new
            age[new] = 0
            entry_px[new] = c[new]
            peak[new] = c[new]
            if atr_k:
                stop_px[new] = c[new] - atr_k * np.nan_to_num(A[t][new], nan=0.0)
        held[t] = in_pos
    return pd.DataFrame(held, index=md.dates, columns=cols)


def size_positions(held: pd.DataFrame, md: MarketData, sizing: str = "equal", max_positions: int = 10,
                   score: pd.DataFrame | None = None, vol_n: int = 63, share_ties: bool = False) -> pd.DataFrame:
    """Weights for held names. If more than ``max_positions`` are held, keep the best by ``score``
    (higher = better). Each slot is 1/max_positions of the book, so few signals ⇒ partly in cash.

    Names tied at the cut-off: by default the first columns win. ``share_ties`` (every generated strategy, D-060,
    and the 52-week-high family, D-061) keeps all of them and splits the same exposure over more names, so column
    order never matters."""
    h = held.astype(float)
    slots: float | pd.Series = max_positions
    if score is not None:
        s = score.reindex_like(h).where(h > 0)
        rank = s.rank(axis=1, ascending=False, method="min" if share_ties else "first")
        h = h.where(rank <= max_positions, 0.0)
        if share_ties:
            slots = h.sum(axis=1).clip(lower=max_positions)
    else:
        rank = h.cumsum(axis=1)  # deterministic: first columns win
        h = h.where(rank <= max_positions, 0.0)
    if sizing == "invvol":
        vol = md.px("close")[h.columns].pct_change(fill_method=None).rolling(vol_n, min_periods=20).std()
        iv = (1.0 / vol.replace(0, np.nan)).where(h > 0)
        n_held = (h > 0).sum(axis=1)
        w = iv.div(iv.sum(axis=1), axis=0).mul(n_held / slots, axis=0)
        return w.fillna(0.0)
    return h.div(slots, axis=0) if share_ties else h / max_positions


def rebalance_mask(dates: pd.DatetimeIndex, freq: str, market: str = "US") -> pd.Series:
    """True on the last session of each week/month (decide at that close, trade next open).

    "Last session" is judged against the exchange calendar's *next* session (published in
    advance), not the next row of the data, so the answer on day t never depends on data after t.
    """
    if freq == "daily":
        return pd.Series(True, index=dates)
    from quant.calendars import get_calendar
    sess = get_calendar(market).sessions_in_range(dates.min(), dates.max() + pd.Timedelta(days=40))
    pos = np.searchsorted(sess.values, dates.values, side="right")
    nxt = pd.DatetimeIndex(sess[np.minimum(pos, len(sess) - 1)])
    per = "W-FRI" if freq == "weekly" else "M"
    return pd.Series(dates.to_period(per) != nxt.to_period(per), index=dates)


def hold_between_rebalances(w: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    """Keep weights only on rebalance days, then carry them forward."""
    m = mask.reindex(w.index).fillna(False).to_numpy(bool)
    return w.loc[m].reindex(w.index).ffill().fillna(0.0)
