"""Signal primitives (SPEC §8.2): 40+ causal features, each a date × symbol frame known at close t.

Every primitive is registered with:
- ``kind``: how the grammar thresholds it. ``z`` = rolling 252-day z-score of the raw value
  (thresholds in σ units), ``bounded`` = raw value with a natural range (RSI, IBS), ``flag`` = 0/1.
- ``desc``: plain-English template used to auto-write hypotheses.
- ``intuition``: the economic story the family relies on (also used in hypotheses).

All computations use only data up to t (rolling windows, shifts ≥ 0). The look-ahead detector
(``quant.validation.lookahead``) is run over the generator's primitive set in the test suite.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.data.panel import MarketData

BENCH = {"US": "SPY", "CA": "EWC"}  # Canada through its NYSE-listed ETF (D-045: Alpaca-only)


@dataclass(frozen=True)
class Primitive:
    name: str
    fn: Callable[..., pd.DataFrame]
    params: dict = field(default_factory=dict)
    kind: str = "z"  # z | bounded | flag
    lo: float = -2.0
    hi: float = 2.0
    desc: str = ""
    intuition: str = ""

    @property
    def key(self) -> str:
        p = ",".join(f"{k}={v}" for k, v in sorted(self.params.items()))
        return f"{self.name}({p})" if p else self.name

    @property
    def market_wide(self) -> bool:
        """The same value for every symbol: it can say when to hold, never which symbols (D-059)."""
        return self.name in MARKET_WIDE


class FeatureStore:
    """Caches primitive values (and z-scores) for one MarketData object."""

    def __init__(self, md: MarketData) -> None:
        self.md = md
        self._cache: dict[str, pd.DataFrame] = {}

    def raw(self, p: Primitive) -> pd.DataFrame:
        if p.key not in self._cache:
            v = p.fn(self.md, **p.params)
            self._cache[p.key] = v.reindex(index=self.md.dates, columns=self.md.symbols)
        return self._cache[p.key]

    def scaled(self, p: Primitive, window: int = 252) -> pd.DataFrame:
        """Value on the scale the grammar thresholds (z for kind='z', raw otherwise)."""
        if p.kind != "z":
            return self.raw(p)
        k = f"z::{p.key}"
        if k not in self._cache:
            x = self.raw(p)
            m = x.rolling(window, min_periods=60).mean()
            s = x.rolling(window, min_periods=60).std()
            self._cache[k] = (x - m) / s.replace(0, np.nan)
        return self._cache[k]


# ----------------------------------------------------------------------------------------------
# helpers (all causal)
# ----------------------------------------------------------------------------------------------
def _bcast(md: MarketData, s: pd.Series) -> pd.DataFrame:
    """Broadcast a market-wide series to every symbol column."""
    s = s.reindex(md.dates).ffill()
    return pd.DataFrame(np.repeat(s.to_numpy()[:, None], len(md.symbols), axis=1), index=md.dates, columns=md.symbols)


def ret_n(md, n=21):
    return md.px("close") / md.px("close").shift(n) - 1


def mom_skip(md, n=252, skip=21):
    return md.px("close").shift(skip) / md.px("close").shift(n) - 1


def mom_blend(md):
    """3/6/12-month momentum blend, skipping the most recent month (classic XS momentum)."""
    return (mom_skip(md, 63, 21) + mom_skip(md, 126, 21) + mom_skip(md, 252, 21)) / 3


def ma_ratio(md, n=50):
    return md.px("close") / md.px("close").rolling(n, min_periods=n).mean() - 1


def ma_cross(md, fast=20, slow=50):
    return md.px("close").rolling(fast, min_periods=fast).mean() / md.px("close").rolling(slow, min_periods=slow).mean() - 1


def rsi(md, n=14):
    d = md.px("close").diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).where(dn > 0, 100.0)


def boll_z(md, n=20):
    m = md.px("close").rolling(n, min_periods=n).mean()
    s = md.px("close").rolling(n, min_periods=n).std()
    return (md.px("close") - m) / s.replace(0, np.nan)


def realized_vol(md, n=20):
    return md.px("close").pct_change(fill_method=None).rolling(n, min_periods=n).std() * np.sqrt(252)


def atr(md, n=14):
    pc = md.px("close").shift(1)
    tr = pd.concat([(md.px("high") - md.px("low")), (md.px("high") - pc).abs(), (md.px("low") - pc).abs()]).groupby(level=0).max()
    return tr.reindex(md.dates).rolling(n, min_periods=n).mean()


def atr_pct(md, n=14):
    return atr(md, n) / md.px("close")


def breakout_high(md, n=20):
    """1 if today's close exceeds the highest high of the prior n days (Donchian breakout)."""
    return (md.px("close") > md.px("high").shift(1).rolling(n, min_periods=n).max()).astype(float)


def breakout_low(md, n=20):
    return (md.px("close") < md.px("low").shift(1).rolling(n, min_periods=n).min()).astype(float)


def ibs(md):
    rng = (md.px("high") - md.px("low")).replace(0, np.nan)
    return ((md.px("close") - md.px("low")) / rng).clip(0, 1)


def rel_strength(md, n=63):
    out = ret_n(md, n)
    for mkt, b in BENCH.items():
        cols = md.meta.index[md.meta["market"] == mkt].intersection(out.columns)
        if b in md.px("close"):
            out[cols] = out[cols].sub(ret_n(md, n)[b], axis=0)
    return out


def sector_rel_strength(md, n=63):
    r = ret_n(md, n)
    sec = md.meta["sector"].reindex(r.columns)
    out = r.copy()
    for s in sec.dropna().unique():
        cols = sec.index[sec == s]
        out[cols] = r[cols].sub(r[cols].mean(axis=1), axis=0)
    return out


def volume_surge(md, n=20):
    return md.px("volume") / md.px("volume").rolling(n, min_periods=n).mean().shift(1) - 1


def gap(md):
    return md.px("open") / md.px("close").shift(1) - 1


def dist_high(md, n=252):
    return md.px("close") / md.px("high").rolling(n, min_periods=60).max() - 1


def dist_low(md, n=252):
    return md.px("close") / md.px("low").rolling(n, min_periods=60).min() - 1


def vol_ratio(md, fast=20, slow=63):
    return realized_vol(md, fast) / realized_vol(md, slow).replace(0, np.nan)


def drawdown_n(md, n=63):
    return md.px("close") / md.px("close").rolling(n, min_periods=n).max() - 1


def xs_rank(md, n=63):
    """Cross-sectional percentile of n-day return within each symbol's group (0..1)."""
    r = ret_n(md, n)
    out = pd.DataFrame(np.nan, index=r.index, columns=r.columns)
    for g in md.meta["group"].unique():
        cols = md.meta.index[md.meta["group"] == g].intersection(r.columns)
        out[cols] = r[cols].rank(axis=1, pct=True)
    return out


def aux_trend(md, sym="CL=F", n=50):
    s = md.aux[sym] if sym in md.aux else pd.Series(np.nan, index=md.dates)
    return _bcast(md, s / s.rolling(n, min_periods=n).mean() - 1)


def macro_level(md, col="BOC_GOC_10Y", minus=None):
    m = md.macro
    if col not in m:
        return _bcast(md, pd.Series(np.nan, index=md.dates))
    s = m[col] - (m[minus] if minus and minus in m else 0)
    return _bcast(md, s)


def macro_change(md, col="DGS10", n=20):
    m = md.macro
    s = m[col] - m[col].shift(n) if col in m else pd.Series(np.nan, index=md.dates)
    return _bcast(md, s)


def vix_level(md):
    return _bcast(md, md.aux.get("^VIX", pd.Series(np.nan, index=md.dates)))


def vix_term(md):
    a = md.aux
    if "^VIX" not in a or "^VIX3M" not in a:
        return _bcast(md, pd.Series(np.nan, index=md.dates))
    return _bcast(md, a["^VIX"] / a["^VIX3M"])


def bench_trend(md, mkt="US", n=200):
    b = BENCH[mkt]
    s = md.px("close")[b] if b in md.px("close") else pd.Series(np.nan, index=md.dates)
    return _bcast(md, (s > s.rolling(n, min_periods=n).mean()).astype(float))


def credit_trend(md, n=50):
    if "HYG" not in md.px("close") or "IEF" not in md.px("close"):
        return _bcast(md, pd.Series(np.nan, index=md.dates))
    r = md.px("close")["HYG"] / md.px("close")["IEF"]
    return _bcast(md, r / r.rolling(n, min_periods=n).mean() - 1)


def regime_score(md):
    from quant.features.regime import regime_numeric
    return _bcast(md, regime_numeric(md))


def _next_sessions(md, market: str = "US") -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    """For each date t, the next exchange session after t, from the exchange calendar.

    Calendar flags describe the session we would trade INTO (decide at close t, fill at t+1).
    Exchange calendars are published in advance, so this uses no prices and no future data.
    """
    from quant.calendars import get_calendar
    cal = get_calendar(market)
    d = md.dates
    sess = cal.sessions_in_range(d.min(), d.max() + pd.Timedelta(days=40))
    pos = np.searchsorted(sess.values, d.values, side="right")
    return pd.DatetimeIndex(sess[np.minimum(pos, len(sess) - 1)]), sess


def turn_of_month(md, before=1, after=3):
    """1 if the next session is one of the last `before` or first `after` sessions of a month."""
    nxt, sess = _next_sessions(md)
    s = pd.Series(sess, index=sess)
    grp = s.dt.to_period("M")
    from_start = s.groupby(grp).cumcount()
    from_end = s.groupby(grp).cumcount(ascending=False)
    in_win = ((from_start < after) | (from_end < before)).astype(float)
    return _bcast(md, pd.Series(in_win.reindex(nxt).to_numpy(), index=md.dates))


def pre_holiday(md, market="US"):
    """1 if the next session is the last one before an exchange holiday (not a plain weekend)."""
    nxt, sess = _next_sessions(md, market)
    after = pd.Series(sess[1:].append(sess[-1:] + pd.Timedelta(days=1)), index=sess)
    gap = pd.Series((after.to_numpy() - sess.to_numpy()).astype("timedelta64[D]").astype(int), index=sess)
    weekend = (sess.dayofweek == 4) & (gap == 3)
    flag = ((gap > 1) & ~weekend).astype(float)
    return _bcast(md, pd.Series(flag.reindex(nxt).to_numpy(), index=md.dates))


def december_window(md, start_day=15):
    nxt, _ = _next_sessions(md)
    return _bcast(md, pd.Series(((nxt.month == 12) & (nxt.day >= start_day)).astype(float), index=md.dates))


def monday_flag(md):
    nxt, _ = _next_sessions(md)
    return _bcast(md, pd.Series((nxt.dayofweek == 0).astype(float), index=md.dates))


def event_soon(md, days=1):
    """1 if a verified high-impact event (FOMC/CPI/NFP/BoC) is within `days` sessions ahead.
    Only the hand-maintained events.yaml is used (known in advance → no look-ahead)."""
    from quant.config import load_events
    ev = pd.DatetimeIndex([pd.Timestamp(e["date"]) for e in load_events()
                           if e.get("verified") and e.get("category") in ("central_bank", "inflation", "employment")])
    d = md.dates
    f = np.zeros(len(d))
    for i, x in enumerate(d):
        f[i] = float(((ev > x) & (ev <= x + pd.Timedelta(days=days + 2))).any())
    return _bcast(md, pd.Series(f, index=d))


# ----------------------------------------------------------------------------------------------
# registry
# ----------------------------------------------------------------------------------------------
P = Primitive
MOM = "Trends persist because investors under-react to news and then herd (time-series momentum)."
REV = "Short-term overreactions to liquidity shocks tend to reverse once the forced flow passes."
VOL = "Low-risk assets earn more than CAPM predicts because leverage-constrained investors overpay for risky ones."
MACRO = "Cross-asset prices move first and Canadian equities with high commodity or rate beta follow."
CAL = "Predictable flows (month-end pension and payroll flows, holiday positioning) create recurring patterns."
BRK = "Breakouts to new highs signal that new information is being priced in and tends to continue."

REGISTRY: list[Primitive] = [
    *[P("ret", ret_n, {"n": n}, "z", desc=f"{n}-day return", intuition=MOM if n >= 21 else REV) for n in (1, 5, 21, 63, 126, 252)],
    P("mom_12_1", mom_skip, {"n": 252, "skip": 21}, "z", desc="12-1 month momentum", intuition=MOM),
    P("mom_blend", mom_blend, {}, "z", desc="3/6/12-month momentum blend (skip 1m)", intuition=MOM),
    *[P("ma_ratio", ma_ratio, {"n": n}, "z", desc=f"distance from the {n}-day moving average", intuition=MOM) for n in (20, 50, 200)],
    P("ma_cross", ma_cross, {"fast": 20, "slow": 50}, "z", desc="20/50-day MA spread", intuition=MOM),
    P("ma_cross", ma_cross, {"fast": 50, "slow": 200}, "z", desc="50/200-day MA spread", intuition=MOM),
    *[P("rsi", rsi, {"n": n}, "bounded", 5, 95, desc=f"RSI({n})", intuition=REV) for n in (2, 5, 14)],
    P("boll_z", boll_z, {"n": 20}, "bounded", -2.5, 2.5, desc="20-day Bollinger z-score", intuition=REV),
    *[P("rvol", realized_vol, {"n": n}, "z", desc=f"{n}-day realized volatility", intuition=VOL) for n in (20, 63)],
    P("atr_pct", atr_pct, {"n": 14}, "z", desc="ATR(14) as % of price", intuition=VOL),
    *[P("breakout_high", breakout_high, {"n": n}, "flag", 0.5, 0.5, desc=f"close above the prior {n}-day high", intuition=BRK) for n in (20, 55)],
    P("breakout_low", breakout_low, {"n": 20}, "flag", 0.5, 0.5, desc="close below the prior 20-day low", intuition=REV),
    P("ibs", ibs, {}, "bounded", 0.05, 0.95, desc="internal bar strength", intuition=REV),
    P("rel_strength", rel_strength, {"n": 63}, "z", desc="63-day return vs its market benchmark", intuition=MOM),
    P("sector_rs", sector_rel_strength, {"n": 63}, "z", desc="63-day return vs its sector peers", intuition=MOM),
    P("volume_surge", volume_surge, {"n": 20}, "z", desc="volume vs its 20-day average", intuition=BRK),
    P("gap", gap, {}, "z", desc="overnight gap", intuition=REV),
    P("dist_52w_high", dist_high, {"n": 252}, "z", desc="distance from the 52-week high", intuition=MOM),
    P("dist_52w_low", dist_low, {"n": 252}, "z", desc="distance from the 52-week low", intuition=REV),
    P("vol_ratio", vol_ratio, {"fast": 20, "slow": 63}, "z", desc="short/long volatility ratio", intuition=VOL),
    P("drawdown", drawdown_n, {"n": 63}, "z", desc="drawdown from the 63-day peak", intuition=REV),
    P("xs_rank", xs_rank, {"n": 63}, "bounded", 0.1, 0.9, desc="cross-sectional 63-day return rank in its group", intuition=MOM),
    P("wti_trend", aux_trend, {"sym": "CL=F", "n": 50}, "z", desc="WTI crude vs its 50-day MA", intuition=MACRO),
    P("gold_trend", aux_trend, {"sym": "GC=F", "n": 50}, "z", desc="gold vs its 50-day MA", intuition=MACRO),
    P("usdcad_trend", aux_trend, {"sym": "CAD=X", "n": 50}, "z", desc="USDCAD vs its 50-day MA (CAD weakening when >0)", intuition=MACRO),
    P("tsx_trend", aux_trend, {"sym": "^GSPTSE", "n": 50}, "z", desc="S&P/TSX vs its 50-day MA", intuition=MOM),
    P("goc_slope", macro_level, {"col": "BOC_GOC_10Y", "minus": "BOC_GOC_2Y"}, "z", desc="GoC 10y−2y curve slope", intuition=MACRO),
    P("us_slope", macro_level, {"col": "DGS10", "minus": "DGS2"}, "z", desc="US 10y−2y curve slope", intuition=MACRO),
    P("credit_spread", macro_level, {"col": "BAMLH0A0HYM2"}, "z", desc="US high-yield credit spread", intuition=MACRO),
    P("us10y_chg", macro_change, {"col": "DGS10", "n": 20}, "z", desc="20-day change in the US 10y yield (real-yield pressure)", intuition=MACRO),
    P("vix", vix_level, {}, "bounded", 12, 35, desc="VIX level", intuition=VOL),
    P("vix_term", vix_term, {}, "bounded", 0.8, 1.1, desc="VIX/VIX3M (>1 = backwardation/stress)", intuition=VOL),
    P("spy_trend", bench_trend, {"mkt": "US", "n": 200}, "flag", 0.5, 0.5, desc="SPY above its 200-day MA", intuition=MOM),
    P("xiu_trend", bench_trend, {"mkt": "CA", "n": 200}, "flag", 0.5, 0.5, desc="Canada (EWC) above its 200-day MA", intuition=MOM),
    P("credit_trend", credit_trend, {"n": 50}, "z", desc="HYG/IEF vs its 50-day MA (credit appetite)", intuition=MACRO),
    P("regime", regime_score, {}, "bounded", -1, 1, desc="regime score (−1 risk-off … +1 risk-on)", intuition=MACRO),
    P("tom", turn_of_month, {}, "flag", 0.5, 0.5, desc="turn-of-month window", intuition=CAL),
    P("pre_holiday", pre_holiday, {"market": "US"}, "flag", 0.5, 0.5, desc="pre-holiday session", intuition=CAL),
    P("december", december_window, {"start_day": 15}, "flag", 0.5, 0.5, desc="mid/late-December window", intuition=CAL),
    P("monday", monday_flag, {}, "flag", 0.5, 0.5, desc="next session is a Monday", intuition=CAL),
    P("event_soon", event_soon, {"days": 1}, "flag", 0.5, 0.5, desc="high-impact macro event within a day", intuition=CAL),
]


# Primitives broadcast from one market-wide series (``_bcast``). A test checks this list against the data.
MARKET_WIDE = frozenset({
    "wti_trend", "gold_trend", "usdcad_trend", "tsx_trend", "goc_slope", "us_slope", "credit_spread", "us10y_chg",
    "vix", "vix_term", "spy_trend", "xiu_trend", "credit_trend", "regime", "tom", "pre_holiday", "december",
    "monday", "event_soon"})


def by_key(key: str) -> Primitive:
    for p in REGISTRY:
        if p.key == key:
            return p
    raise KeyError(key)
