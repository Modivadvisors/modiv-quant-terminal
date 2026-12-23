"""MarketData: the aligned daily panel every strategy and backtest reads from.

Wide frames indexed by trading date (union of NYSE and TSX sessions), one column per symbol.
A symbol has NaN on days its own exchange was closed (e.g. TSX on Boxing Day); the backtester
treats those as "no trade, no return".

Builders:
- ``build_daily_panel``: incremental yfinance download on top of the parquet cache, plus the
  auxiliary series (VIX, futures, FX) and macro (FRED, BoC).
- ``freshness_report``, ``crosscheck_alpaca``, ``estimate_spreads_bps``, ``verify_universe``:
  the data-hygiene checks of SPEC §7.3.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.data import yahoo
from quant.data.cache import ParquetCache
from quant.data.macro import boc_series, fred_series

# Auxiliary (non-traded) series that signals depend on.
AUX_SYMBOLS = ["^VIX", "^VIX3M", "CL=F", "GC=F", "CAD=X", "^GSPTSE", "^GSPC", "^TNX"]


@dataclass
class MarketData:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    close_raw: pd.DataFrame
    meta: pd.DataFrame  # index = symbol; columns from universe.yaml
    aux: pd.DataFrame = field(default_factory=pd.DataFrame)  # date x aux symbol (adjusted close)
    macro: pd.DataFrame = field(default_factory=pd.DataFrame)  # date x macro series (ffilled)

    _px_cache: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def symbols(self) -> list[str]:
        return list(self.close.columns)

    def px(self, name: str = "close") -> pd.DataFrame:
        """Price field forward-filled across the *other* exchange's sessions (≤5 rows).

        The panel's index is the union of NYSE and TSX sessions, so a US stock has NaN on a
        TSX-only session (and vice versa). Rolling windows on the raw frame would never reach
        ``min_periods``; features use this filled view instead. Forward-filling is causal (it only
        repeats the last known value), so it adds no look-ahead. Leading NaNs (pre-listing) stay.
        """
        if name not in self._px_cache:
            self._px_cache[name] = getattr(self, name).ffill(limit=5)
        return self._px_cache[name]

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.close.index

    def returns(self) -> pd.DataFrame:
        """Close-to-close simple returns (NaN where the symbol didn't trade)."""
        return self.close.pct_change(fill_method=None)

    def subset(self, symbols: list[str]) -> MarketData:
        s = [x for x in symbols if x in self.close.columns]
        return MarketData(
            self.open[s], self.high[s], self.low[s], self.close[s], self.volume[s], self.close_raw[s],
            self.meta.loc[self.meta.index.intersection(s)], self.aux, self.macro,
        )

    def until(self, end: pd.Timestamp | str) -> MarketData:
        """Data visible at the close of ``end`` (inclusive). Used to prove no look-ahead."""
        e = pd.Timestamp(end)
        cut = lambda df: df.loc[:e]  # noqa: E731
        return MarketData(cut(self.open), cut(self.high), cut(self.low), cut(self.close), cut(self.volume),
                          cut(self.close_raw), self.meta, cut(self.aux), cut(self.macro))

    def group(self, name: str) -> list[str]:
        return [s for s in self.meta.index[self.meta["group"] == name] if s in self.close.columns]

    def market(self, m: str) -> list[str]:
        return [s for s in self.meta.index[self.meta["market"] == m] if s in self.close.columns]


def _merge(old: pd.DataFrame | None, new: pd.DataFrame) -> pd.DataFrame:
    if old is None or old.empty:
        return new
    if new is None or new.empty:
        return old
    cols = sorted(set(old.columns) | set(new.columns))
    out = old.reindex(columns=cols).combine_first(new.reindex(columns=cols))
    out.update(new.reindex(columns=cols))  # newer download wins (late corrections/adjustments)
    return out.sort_index()


def _short_history(frames: dict[str, pd.DataFrame], tickers: list[str], min_rows: int = 252) -> list[str]:
    """Tickers the cache holds less than a year of closes for (or none at all)."""
    n = frames["close"].reindex(columns=tickers).notna().sum()
    return [t for t in tickers if n[t] < min_rows]


def _readjusted(old: dict[str, pd.DataFrame], new: dict[str, pd.DataFrame], tol: float = 1e-5) -> list[str]:
    """Tickers whose adjusted close changed on the first date both downloads have: a dividend or split since
    the cache was built rescaled their history, so the cached rows before ``new`` are on the old scale."""
    out = []
    for t in new["close"].columns.intersection(old["close"].columns):
        both = pd.concat([old["close"][t], new["close"][t]], axis=1, keys=["old", "new"]).dropna()
        if len(both) and abs(both["new"].iloc[0] / both["old"].iloc[0] - 1) > tol:
            out.append(t)
    return out


def _reload(old: dict[str, pd.DataFrame], full: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Replace history with a full download, keeping cached bars Yahoo no longer returns (it dropped the
    Dec 22, 2026 bar a day later). Kept bars move to the new price scale using the next date both have."""
    out = {}
    for f in yahoo.FIELDS:
        o, n = old.get(f), full[f]
        if f != "volume" and o is not None and not o.empty and not n.empty:
            ratio = n.div(o.reindex(columns=n.columns)).replace([np.inf, -np.inf], np.nan)
            ratio = ratio.reindex(o.index.union(n.index)).bfill().ffill().fillna(1.0)
            o = o.copy()
            for t in n.columns.intersection(o.columns):
                o[t] = o[t] * ratio[t].reindex(o.index)
        out[f] = _merge(o, n)
    return out


def build_daily_panel(
    universe: list[dict],
    cfg: dict,
    cache: ParquetCache | None = None,
    fred_key: str | None = None,
    log=None,
    refresh: bool = True,
    full_reload_days: int = 30,
) -> MarketData:
    """Load cached history and incrementally refresh it.

    Dividend/split adjustments change history. A ticker whose adjusted prices moved gets its full history
    again, and everything is re-downloaded when the last *full* download (the ``daily_full`` marker) is
    missing or older than ``full_reload_days`` (D-065).
    """
    cache = cache or ParquetCache()
    start = cfg["data"]["history_start"]
    meta = pd.DataFrame(universe).set_index("symbol")
    yahoo_ids = list(meta["yahoo"])
    sym_of = dict(zip(meta["yahoo"], meta.index))
    tickers = yahoo_ids + AUX_SYMBOLS

    frames: dict[str, pd.DataFrame] = {}
    for f in yahoo.FIELDS:
        frames[f], _ = cache.load_latest(f"daily_{f}")
    _, full_day = cache.load_latest("daily_full")  # the day of the last full download, not of the last save
    stale_cache = full_day is None or (
        pd.Timestamp.now().normalize() - pd.Timestamp(full_day)).days > full_reload_days
    if refresh:
        if stale_cache or any(v is None for v in frames.values()):
            new = yahoo.download_daily(tickers, start=start)
            frames = _reload(frames, new)
            got = int(new["close"].notna().any().sum())
            if got >= 0.95 * len(set(tickers)):  # a partial answer is retried at the next run
                cache.save("daily_full", pd.DataFrame({"tickers": [got]}))
                cache.prune("daily_full", keep=1)
            if log:
                log.info("data", "Full daily history download", tickers=len(tickers), start=start)
        else:
            last = max(v.index.max() for v in frames.values() if v is not None)
            inc_start = (last - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
            new = yahoo.download_daily(tickers, start=inc_start)
            short = _short_history(frames, tickers)
            moved = [t for t in _readjusted(frames, new) if t not in short]
            before = frames
            frames = {f: _merge(frames[f], new[f]) for f in yahoo.FIELDS}
            if short:  # added to the universe after the cache was built: the refresh alone only brings a few days
                full = yahoo.download_daily(short, start=start)
                frames = {f: _merge(frames[f], full[f]) for f in yahoo.FIELDS}
                if log:
                    log.info("data", "Full history for symbols new to the cache", tickers=len(short), start=start)
            if moved:
                # Rescale the cache as it was with the prices in hand first: if the full download fails, the history
                # is still on one scale (a half-merged one would match at the next refresh and never be repaired).
                healed = _reload({f: before[f][moved] for f in yahoo.FIELDS}, {f: new[f][moved] for f in yahoo.FIELDS})
                full = yahoo.download_daily(moved, start=start)
                healed = {f: _merge(healed[f], full[f]) for f in yahoo.FIELDS}
                frames = {f: _merge(frames[f], healed[f]) for f in yahoo.FIELDS}
                if log:
                    log.info("data", "Full history for symbols whose prices were re-adjusted (dividend or split)",
                             tickers=moved, start=start)
            if log:
                log.info("data", "Incremental daily refresh", since=inc_start, tickers=len(tickers))
        for f in yahoo.FIELDS:
            cache.save(f"daily_{f}", frames[f])
            cache.prune(f"daily_{f}", keep=2)

    def traded(df: pd.DataFrame) -> pd.DataFrame:
        d = df.reindex(columns=yahoo_ids).rename(columns=sym_of)
        return d.dropna(how="all")

    close = traded(frames["close"])
    idx = close.index
    panel = {f: traded(frames[f]).reindex(idx) for f in yahoo.FIELDS}
    aux = frames["close"].reindex(columns=AUX_SYMBOLS).reindex(idx).ffill()

    macro = pd.DataFrame(index=idx)
    try:
        parts = []
        if fred_key:
            for sid in cfg["data"]["fred_series"]:
                s = fred_series(sid, fred_key, start)
                # Monthly prints (CPI, UNRATE) are dated to the reference month's first day but
                # published ~2-6 weeks later. Shift them 45 days so a backtest never "knows" a print
                # before it was public. Daily series are dated on their observation day (no shift).
                if sid in ("CPIAUCSL", "UNRATE"):
                    s.index = s.index + pd.Timedelta(days=45)
                parts.append(s)
        b = cfg["data"]["boc_series"]
        parts.append(boc_series(list(b.values()), start).rename(columns={v: f"BOC_{k.upper()}" for k, v in b.items()}))
        raw_macro = pd.concat(parts, axis=1).sort_index()
        # Forward-fill on the macro's own calendar, then sample on trading days: a value dated d is
        # only ever used from d onward, so this adds no look-ahead.
        macro = raw_macro.ffill().reindex(raw_macro.index.union(idx)).ffill().reindex(idx)
    except Exception as exc:  # macro is a signal input, not critical for trading
        if log:
            log.warn("data", "Macro download failed; continuing without it", error=str(exc))

    return MarketData(
        open=panel["open"], high=panel["high"], low=panel["low"], close=panel["close"],
        volume=panel["volume"], close_raw=panel["close_raw"], meta=meta, aux=aux, macro=macro,
    )


def freshness_report(md: MarketData, now: pd.Timestamp, max_age_days: int) -> pd.DataFrame:
    """Latest bar date per symbol and whether it is stale (older than ``max_age_days`` calendar days)."""
    last = md.close.apply(lambda s: s.last_valid_index())
    age = (pd.Timestamp(now).tz_localize(None).normalize() - pd.to_datetime(last)).dt.days
    return pd.DataFrame({"last_bar": last, "age_days": age, "stale": age > max_age_days})


def crosscheck_alpaca(md: MarketData, alpaca_daily: pd.DataFrame, tolerance: float) -> pd.DataFrame:
    """Compare yfinance raw closes with Alpaca SIP daily closes on overlapping dates.

    ``alpaca_daily``: long frame from ``AlpacaData.bars(..., adjustment='raw')``. Returns rows that
    disagree by more than ``tolerance`` (relative); each becomes a data-quality event.
    """
    if alpaca_daily is None or alpaca_daily.empty:
        return pd.DataFrame()
    a = alpaca_daily.copy()
    a["date"] = a["ts"].dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    wide = a.pivot_table(index="date", columns="symbol", values="close")
    y = md.close_raw.reindex(columns=wide.columns)
    common = wide.index.intersection(y.index)
    diff = (y.loc[common] / wide.loc[common] - 1).abs()
    bad = diff.stack()
    bad = bad[bad > tolerance]
    return bad.rename("rel_diff").reset_index()


def estimate_spreads_bps(md: MarketData, window: int = 21) -> pd.Series:
    """High–low effective spread estimate (Abdi & Ranaldo 2017), median over ``window`` days, in bps.

    s² = 4·E[(c_t − η_t)(c_t − η_{t+1})] with η = (log h + log l)/2 and c = log close.
    Negative estimates are set to 0. Used where live quotes aren't available (TSX, weekends);
    US spreads are refreshed from IEX quotes during market hours when available.
    """
    c = np.log(md.close.tail(window + 2))
    eta = (np.log(md.high.tail(window + 2)) + np.log(md.low.tail(window + 2))) / 2
    prod = (c - eta) * (c - eta.shift(-1))
    s2 = 4 * prod.clip(lower=0)
    s = np.sqrt(s2).median() * 1e4
    return s.clip(lower=1.0, upper=150.0).fillna(10.0)


def verify_universe(md: MarketData, now: pd.Timestamp, min_price: float, max_age_days: int) -> pd.DataFrame:
    """Day-0 universe check: still trading, usable data, price above $5/C$5. Returns a table with
    ``active`` and a human-readable ``reason`` per symbol."""
    fr = freshness_report(md, now, max_age_days)
    rows = []
    for sym in md.meta.index:
        if sym not in md.close.columns or md.close[sym].dropna().empty:
            rows.append((sym, False, "no data returned (ticker changed or delisted?)"))
            continue
        s = md.close_raw[sym].dropna()
        if len(s) < 260:
            rows.append((sym, False, f"only {len(s)} daily bars (need ≥ 260)"))
        elif fr.loc[sym, "stale"]:
            rows.append((sym, False, f"latest bar {fr.loc[sym, 'last_bar']:%Y-%m-%d} is stale"))
        elif s.iloc[-1] < min_price:
            rows.append((sym, False, f"price {s.iloc[-1]:.2f} below {min_price}"))
        else:
            rows.append((sym, True, "ok"))
    return pd.DataFrame(rows, columns=["symbol", "active", "reason"]).set_index("symbol")
