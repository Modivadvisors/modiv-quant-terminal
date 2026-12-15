"""Intraday strategies on 15-minute bars (SPEC §8.1 #5): opening-range breakout, VWAP trend, and (D-047)
opening-gap fade and intraday momentum.

Data: Alpaca SIP 15-minute bars from 2018 (the free plan serves SIP history older than 15 minutes;
see research/NOTES.md). US only, long only, always flat by the close.

Timing (the same rule as the daily engine, one bar finer): a decision uses only **completed** bars
up to bar k and is filled at the **open of bar k+1**. A position still open after the last bar is
sold at the session's closing price. Per-bar returns compound as
``(1 + h[k-1]·gap[k]) · (1 − cost[k]) · (1 + h[k]·intra[k]) − 1``, where gap = O[k]/C[k-1] − 1 and
intra = C[k]/O[k] − 1, so the backtest and the live decision function share one code path
(``session_positions``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.backtest.costs import CostModel
from quant.data.cache import ParquetCache
from quant.data.panel import MarketData

ET = "America/New_York"
INTRADAY_SYMBOLS = ["SPY", "QQQ", "IWM"]


# ---- data ------------------------------------------------------------------------------------
def load_15m(alpaca, symbols: list[str], start: str = "2018-01-01", cache: ParquetCache | None = None,
             feed: str = "sip", refresh: bool = True) -> pd.DataFrame:
    """Long frame (symbol, ts UTC, open, high, low, close, volume, vwap), regular session only.

    Cached as parquet and extended incrementally. The end is left open: Alpaca returns SIP bars
    only up to 15 minutes ago on the free plan, which is all a completed-bar strategy needs.
    """
    cache = cache or ParquetCache()
    old, _ = cache.load_latest("bars15m")
    if not refresh and old is not None:
        return _regular_session(old)
    since = start
    if old is not None and not old.empty:
        since = (old["ts"].max() - pd.Timedelta(days=3)).isoformat()
    new = alpaca.bars(symbols, "15Min", since, feed=feed, adjustment="all") if alpaca else pd.DataFrame()
    df = pd.concat([x for x in (old, new) if x is not None and not x.empty], ignore_index=True) \
        if (old is not None or not new.empty) else pd.DataFrame()
    if not df.empty:
        df = df.drop_duplicates(["symbol", "ts"], keep="last").sort_values(["symbol", "ts"]).reset_index(drop=True)
        cache.save("bars15m", df)
        cache.prune("bars15m", keep=2)
    return _regular_session(df)


def _regular_session(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["symbol", "ts", "open", "high", "low", "close", "volume", "vwap", "session", "bar"])
    d = df.copy()
    local = d["ts"].dt.tz_convert(ET)
    mins = local.dt.hour * 60 + local.dt.minute
    d = d[(mins >= 9 * 60 + 30) & (mins < 16 * 60)].copy()
    local = d["ts"].dt.tz_convert(ET)
    d["session"] = local.dt.tz_localize(None).dt.normalize()
    d["bar"] = ((local.dt.hour * 60 + local.dt.minute) - (9 * 60 + 30)) // 15
    return d.reset_index(drop=True)


# ---- decision logic (shared by backtest and live) --------------------------------------------
def session_positions(o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray,
                      vw: np.ndarray, kind: str, p: dict, allowed: bool = True,
                      prev_close: float = float("nan")) -> np.ndarray:
    """Position (0/1) to hold during each bar of one session, decided from completed bars only.

    ``pos[k]`` is decided at the close of bar k−1 (pos[0] is always 0: no decision before the first
    bar completes). Returns an array the same length as the inputs. ``prev_close`` (the previous
    session's close) is needed by the ``gap`` and ``imom`` kinds; without it they stay flat.
    """
    n = len(c)
    pos = np.zeros(n)
    if not allowed or n < 3:
        return pos
    if kind in ("gap", "imom"):
        return _gap_imom(o, c, kind, p, prev_close, pos)
    last_entry_bar = n - 1 - p.get("min_bars_left", 2)
    in_pos, entered = False, False
    if kind == "orb":
        k0 = p["or_bars"]
        if n <= k0:
            return pos
        or_hi, or_lo = np.max(h[:k0]), np.min(lo[:k0])
        if not np.isfinite(or_hi) or or_hi <= or_lo:
            return pos
        for k in range(k0 - 1, n - 1):  # decide at close of bar k → position for bar k+1
            if in_pos:
                if c[k] < or_lo or (p.get("trail_or", False) and c[k] < (or_hi + or_lo) / 2):
                    in_pos = False
            elif not entered and k >= k0 and k <= last_entry_bar and c[k] > or_hi * (1 + p.get("buffer_bps", 0) / 1e4):
                in_pos, entered = True, True
            pos[k + 1] = 1.0 if in_pos else 0.0
    elif kind == "vwap":
        pv = np.where(np.isfinite(vw), vw, (h + lo + c) / 3) * v
        cum_v = np.cumsum(v)
        svwap = np.divide(np.cumsum(pv), cum_v, out=np.full(n, np.nan), where=cum_v > 0)
        below_seen = False
        for k in range(0, n - 1):
            above = c[k] > svwap[k] * (1 + p.get("band_bps", 0) / 1e4)
            below = c[k] < svwap[k] * (1 - p.get("band_bps", 0) / 1e4)
            if in_pos:
                if below:
                    in_pos = False
            elif k >= p.get("start_bar", 2) and k <= last_entry_bar and above and below_seen \
                    and (p.get("max_entries", 1) > int(entered)):
                in_pos, entered = True, True
            below_seen = below_seen or below
            pos[k + 1] = 1.0 if in_pos else 0.0
    else:
        raise ValueError(kind)
    return pos


def _gap_imom(o: np.ndarray, c: np.ndarray, kind: str, p: dict, prev_close: float, pos: np.ndarray) -> np.ndarray:
    """D-047. Both hold one position per session at most and are flat from bar ``flat_bar`` (bar 25 =
    15:45 ET, matching ``schedule.intraday_flat_by_et``), so the backtest exits when the live engine does.

    * ``gap``: opening-gap fade. If the session opened ``gap_min`` or more below the previous close, buy
      at the next bar after bar 0 completes (optionally only once bar 0 closed above its open), and hold
      until ``flat_bar``.
    * ``imom``: intraday momentum (Gao, Han, Li & Zhou 2018). If the return from the previous close to the
      close of bar ``sig_bar`` is above ``thr``, buy at bar ``entry_bar`` and hold until ``flat_bar``.
    """
    n = len(c)
    if not np.isfinite(prev_close) or prev_close <= 0:
        return pos
    flat = min(int(p.get("flat_bar", 25)), n)
    if kind == "gap":
        gap = o[0] / prev_close - 1
        ok = np.isfinite(gap) and gap <= -p["gap_min"] and (not p.get("confirm", False) or c[0] > o[0])
        if ok and flat > 1:
            pos[1:flat] = 1.0
    else:
        k_sig, entry = int(p.get("sig_bar", 1)), int(p.get("entry_bar", 22))
        if entry <= k_sig or entry >= flat or n <= entry:
            return pos
        r = c[k_sig] / prev_close - 1
        if np.isfinite(r) and r > p["thr"]:
            pos[entry:flat] = 1.0
    return pos


def _prev_close(md: MarketData | None, sym: str, sess: pd.Timestamp) -> float:
    """The last daily close before ``sess`` from the daily panel (live trading)."""
    if md is None or sym not in md.close:
        return float("nan")
    c = md.px("close")[sym].dropna()
    c = c[c.index < sess]
    return float(c.iloc[-1]) if len(c) else float("nan")


def _daily_filter(md: MarketData | None, sym: str, n: int) -> pd.Series:
    """True on session d if the *previous* session's close was above its n-day average."""
    if md is None or sym not in md.close or not n:
        return pd.Series(dtype=bool)
    c = md.px("close")[sym]
    ok = c > c.rolling(n, min_periods=n).mean()
    return ok.shift(1).fillna(False).astype(bool)


# ---- strategy object -------------------------------------------------------------------------
@dataclass
class IntradayResult:
    returns: pd.Series
    gross: pd.Series
    costs: pd.Series
    trades: pd.DataFrame
    turnover: pd.Series

    @property
    def n_trades(self) -> int:
        return int(len(self.trades))


@dataclass
class IntradayStrategy:
    family: str
    name: str
    params: dict
    universe: list[str]
    hypothesis: str
    exit_rules: dict = field(default_factory=dict)
    timeframe: str = "15m"
    execution: str = "intraday"
    expected_hold_days: int = 0
    origin: str = "base"
    parent_id: str | None = None
    shadow_only: bool = False
    single_stock_short_horizon: bool = False
    rules_text: str = ""

    @property
    def id(self) -> str:
        import hashlib
        import json
        payload = json.dumps({"f": self.family, "p": self.params, "u": self.universe}, sort_keys=True)
        return f"{self.family}-{hashlib.sha1(payload.encode()).hexdigest()[:8]}"

    @property
    def sleeves(self) -> set[str]:
        return {"US"}

    def describe(self) -> dict:
        return {"strategy_id": self.id, "family": self.family, "name": self.name, "params": self.params,
                "universe": self.universe, "exit_rules": self.exit_rules, "timeframe": self.timeframe,
                "execution": self.execution, "hypothesis": self.hypothesis, "origin": self.origin,
                "parent_id": self.parent_id, "shadow_only": self.shadow_only, "rules": self.rules_text,
                "expected_hold_days": self.expected_hold_days}

    def backtest(self, bars: pd.DataFrame, md: MarketData | None, cost_model: CostModel | None,
                 capital: float = 30000.0) -> IntradayResult:
        """Daily returns of the strategy book (equal slot per symbol), costs included."""
        syms = [s for s in self.universe if s in set(bars["symbol"])]
        if not syms:
            empty = pd.Series(dtype=float)
            return IntradayResult(empty, empty, empty, pd.DataFrame(), empty)
        slot = 1.0 / len(syms)
        slip = (cost_model.slippage_bps().reindex(syms).fillna(5.0) / 1e4 * cost_model.multiplier) \
            if cost_model else pd.Series(0.0, index=syms)
        per_day: dict[pd.Timestamp, list[float]] = {}
        gross_day: dict[pd.Timestamp, float] = {}
        cost_day: dict[pd.Timestamp, float] = {}
        turn_day: dict[pd.Timestamp, float] = {}
        trades = []
        for sym in syms:
            b = bars[bars["symbol"] == sym]
            filt = _daily_filter(md, sym, self.params.get("trend_n", 0))
            prev_c = float("nan")  # previous session's last 15-minute close (gap / imom kinds)
            for sess, g in b.groupby("session", sort=True):
                o, h, lo, c = (g[x].to_numpy(float) for x in ("open", "high", "low", "close"))
                v = g["volume"].to_numpy(float)
                vw = g["vwap"].to_numpy(float) if "vwap" in g else np.full(len(g), np.nan)
                allowed = bool(filt.get(sess, False)) if len(filt) else True
                pos = session_positions(o, h, lo, c, v, vw, self.kind, self.params, allowed, prev_c)
                prev_c = float(c[-1]) if len(c) else prev_c
                if not pos.any():
                    per_day.setdefault(sess, [])
                    continue
                prev = np.r_[0.0, pos[:-1]]
                gap = np.r_[0.0, o[1:] / c[:-1] - 1]
                intra = c / o - 1
                dpos = np.abs(pos - prev)
                dpos[-1] += pos[-1]  # liquidate at the session close
                cost_bars = dpos * float(slip[sym])
                r_bar = (1 + prev * gap) * (1 - cost_bars) * (1 + pos * intra) - 1
                g_bar = (1 + prev * gap) * (1 + pos * intra) - 1
                r_sess = float(np.prod(1 + r_bar) - 1)
                gross_day[sess] = gross_day.get(sess, 0.0) + slot * float(np.prod(1 + g_bar) - 1)
                cost_day[sess] = cost_day.get(sess, 0.0) + slot * float(cost_bars.sum())
                turn_day[sess] = turn_day.get(sess, 0.0) + slot * float(dpos.sum())
                per_day.setdefault(sess, []).append(slot * r_sess)
                # round trips
                ts = g["ts"].to_numpy()
                starts = np.flatnonzero((pos > 0) & (prev == 0))
                for s0 in starts:
                    ends = np.flatnonzero((pos == 0) & (np.arange(len(pos)) > s0))
                    e = int(ends[0]) if len(ends) else None
                    px_in = o[s0]
                    px_out = o[e] if e is not None else c[-1]
                    trades.append({"symbol": sym, "entry": pd.Timestamp(ts[s0]), "exit": pd.Timestamp(ts[e]) if e is not None
                                   else pd.Timestamp(ts[-1]) + pd.Timedelta(minutes=15), "entry_px": px_in,
                                   "exit_px": px_out, "ret": px_out / px_in - 1, "bars": (e or len(pos)) - s0, "open": False})
        idx = pd.DatetimeIndex(sorted(per_day))
        net = pd.Series([sum(per_day[d]) for d in idx], index=idx, name="net")
        gross = pd.Series([gross_day.get(d, 0.0) for d in idx], index=idx, name="gross")
        costs = pd.Series([cost_day.get(d, 0.0) for d in idx], index=idx, name="cost")
        turn = pd.Series([turn_day.get(d, 0.0) for d in idx], index=idx, name="turnover")
        return IntradayResult(net, gross, costs, pd.DataFrame(trades), turn)

    @property
    def kind(self) -> str:
        return {"intraday_orb": "orb", "intraday_vwap": "vwap", "intraday_gap": "gap", "intraday_imom": "imom"}[self.family]

    def live_position(self, today: pd.DataFrame, md: MarketData | None) -> dict[str, float]:
        """Desired position (fraction of this strategy's book) for the *next* bar, per symbol,
        from today's completed bars. Used by the trade run; identical logic to the backtest."""
        out = {}
        syms = [s for s in self.universe if s in set(today["symbol"])]
        for sym in syms:
            g = today[today["symbol"] == sym].sort_values("ts")
            filt = _daily_filter(md, sym, self.params.get("trend_n", 0))
            sess = g["session"].iloc[-1]
            allowed = bool(filt.get(sess, False)) if len(filt) else True
            arr = [g[x].to_numpy(float) for x in ("open", "high", "low", "close", "volume")]
            vw = g["vwap"].to_numpy(float)
            # append a dummy bar so the decision at the last completed bar is returned
            pad = [np.r_[a, np.nan] for a in arr]
            pos = session_positions(*pad, np.r_[vw, np.nan], self.kind, self.params, allowed,
                                    _prev_close(md, sym, sess))
            out[sym] = float(pos[-1]) / len(syms)
        return out


def make_orb(p: dict, universe: list[str]) -> IntradayStrategy:
    mins = 15 * p["or_bars"]
    return IntradayStrategy(
        "intraday_orb", f"ORB {mins}m" + (f" ({p['trend_n']}d trend)" if p.get("trend_n") else ""), p, universe,
        hypothesis=(f"Buy when a completed 15-minute bar closes above the first {mins} minutes' high; exit if price "
                    "closes back below the opening-range low, else sell at the close. Rationale: the opening range "
                    "absorbs overnight news and order imbalances; a clean break shows that one side is still "
                    "unfilled, and that flow tends to persist into the afternoon (Crabel; Zarattini-Aziz 2023)."),
        exit_rules={"stop": "opening-range low", "eod": True})


def make_vwap(p: dict, universe: list[str]) -> IntradayStrategy:
    return IntradayStrategy(
        "intraday_vwap", f"VWAP reclaim (band {p.get('band_bps', 0)}bps)", p, universe,
        hypothesis=("Buy the first 15-minute close back above the session VWAP after trading below it; exit on a close "
                    "below VWAP or at the close. Rationale: VWAP is the execution benchmark for institutional orders, "
                    "so reclaiming it marks buy-side programs taking control; their remaining size supports price "
                    "for the rest of the session."),
        exit_rules={"stop": "close below VWAP", "eod": True})


def make_gap(p: dict, universe: list[str]) -> IntradayStrategy:
    return IntradayStrategy(
        "intraday_gap", f"Gap fade ({p['gap_min']:.2%} down" + (", confirmed" if p.get("confirm") else "") + ")", p, universe,
        hypothesis=(f"If an index ETF opens {p['gap_min']:.2%} or more below yesterday's close, buy after the first "
                    "15-minute bar and sell by 15:45. Rationale: large opening gaps in broad index funds are often "
                    "overreactions to overnight news and forced selling; liquidity providers and value buyers tend to "
                    "close part of the gap during the day. One trade a day at most, so costs stay small per trade."),
        exit_rules={"eod": "15:45 ET"})


def make_imom(p: dict, universe: list[str]) -> IntradayStrategy:
    return IntradayStrategy(
        "intraday_imom", f"Intraday momentum (>{p['thr']:.2%} by bar {p.get('sig_bar', 1)}, in at bar {p.get('entry_bar', 22)})",
        p, universe,
        hypothesis=("If the market is up strongly from yesterday's close by early morning, buy in the afternoon and sell "
                    "by 15:45. Rationale (Gao, Han, Li & Zhou 2018, 'Market intraday momentum'): the first half-hour return "
                    "predicts the last half-hour return, because informed traders and hedgers who act on overnight news "
                    "late in the day push the market the same way."),
        exit_rules={"eod": "15:45 ET"})


INTRADAY_FAMILIES = {
    "intraday_orb": (make_orb, [({"or_bars": 1, "trend_n": 20}, INTRADAY_SYMBOLS), ({"or_bars": 2, "trend_n": 0}, INTRADAY_SYMBOLS)],
                     {"or_bars": [1, 2], "trend_n": [0, 20, 50], "buffer_bps": [0, 5, 10], "trail_or": [False, True]}),
    "intraday_vwap": (make_vwap, [({"band_bps": 5, "start_bar": 2, "trend_n": 20}, INTRADAY_SYMBOLS)],
                      {"band_bps": [0, 5, 10, 20], "start_bar": [1, 2, 4], "trend_n": [0, 20, 50]}),
    # D-047 (Kai asked for more intraday strategies)
    "intraday_gap": (make_gap, [({"gap_min": 0.01, "confirm": False, "trend_n": 0, "flat_bar": 25}, INTRADAY_SYMBOLS)],
                     {"gap_min": [0.005, 0.0075, 0.01, 0.015], "confirm": [False, True], "trend_n": [0, 20, 50],
                      "flat_bar": [13, 25]}),
    "intraday_imom": (make_imom, [({"thr": 0.005, "sig_bar": 1, "entry_bar": 22, "trend_n": 0, "flat_bar": 25}, INTRADAY_SYMBOLS)],
                      {"thr": [0.0025, 0.005, 0.01], "sig_bar": [1, 3], "entry_bar": [20, 22, 24], "trend_n": [0, 20]}),
}


def base_intraday() -> list[IntradayStrategy]:
    return [mk(dict(p), list(u)) for mk, defaults, _ in INTRADAY_FAMILIES.values() for p, u in defaults]
