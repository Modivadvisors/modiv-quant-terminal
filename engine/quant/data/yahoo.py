"""yfinance loaders: long daily history (US + TSX + monitor symbols) and TSX/monitor live quotes.

Prices for signals/backtests are dividend- and split-adjusted (Yahoo's ``Adj Close`` ratio applied
to O/H/L/C). Raw close is kept for order sizing (SPEC §7.3).
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

FIELDS = ("open", "high", "low", "close", "volume", "close_raw")


def download_daily(tickers: list[str], start: str, end: str | None = None) -> dict[str, pd.DataFrame]:
    """Return wide frames (date x ticker) for each field in ``FIELDS``.

    Adjusted OHLC = raw OHLC x (Adj Close / Close). Volume is left unadjusted.
    """
    tickers = sorted(set(tickers))
    raw = yf.download(
        tickers,
        start=start,
        end=end,
        auto_adjust=False,
        actions=False,
        group_by="column",
        threads=True,
        progress=False,
    )
    if raw is None or raw.empty:
        return {f: pd.DataFrame() for f in FIELDS}
    if not isinstance(raw.columns, pd.MultiIndex):  # single ticker → make it wide
        raw.columns = pd.MultiIndex.from_product([raw.columns, tickers])

    def field(name: str) -> pd.DataFrame:
        df = raw[name].copy() if name in raw.columns.get_level_values(0) else pd.DataFrame(index=raw.index)
        return df.reindex(columns=tickers).astype(float)

    close_raw = field("Close")
    adj_close = field("Adj Close")
    factor = (adj_close / close_raw).replace([np.inf, -np.inf], np.nan)
    out = {
        "open": field("Open") * factor,
        "high": field("High") * factor,
        "low": field("Low") * factor,
        "close": adj_close,
        "volume": field("Volume"),
        "close_raw": close_raw,
    }
    for k, v in out.items():
        v.index = pd.DatetimeIndex(v.index).tz_localize(None).normalize()
        v.index.name = "date"
        out[k] = v.sort_index()
    return out


def latest_quotes(tickers: list[str], interval: str = "1m", period: str = "1d") -> pd.DataFrame:
    """Latest price per ticker from the most recent intraday bar, with its timestamp.

    yfinance has no true quote feed for TSX; the last 1-minute bar is the freshest observable
    price. ``quote_ts`` is that bar's start time in UTC. Callers compute the delay and label
    anything older than the configured threshold as DELAYED.
    """
    tickers = sorted(set(tickers))
    if not tickers:
        return pd.DataFrame(columns=["last", "quote_ts", "volume", "open_today"])
    raw = yf.download(
        tickers, period=period, interval=interval, auto_adjust=False, group_by="column",
        threads=True, progress=False, prepost=False,
    )
    rows = {}
    if raw is not None and not raw.empty:
        if not isinstance(raw.columns, pd.MultiIndex):
            raw.columns = pd.MultiIndex.from_product([raw.columns, tickers])
        idx = pd.DatetimeIndex(raw.index)
        idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
        for t in tickers:
            try:
                c = pd.Series(raw["Close"][t].to_numpy(), index=idx).dropna()
                o = pd.Series(raw["Open"][t].to_numpy(), index=idx).dropna()
                v = pd.Series(raw["Volume"][t].to_numpy(), index=idx).fillna(0)
            except KeyError:
                continue
            if c.empty:
                continue
            rows[t] = {
                "last": float(c.iloc[-1]),
                "quote_ts": c.index[-1],
                "volume": float(v.sum()),
                "open_today": float(o.iloc[0]) if not o.empty else np.nan,
            }
    return pd.DataFrame.from_dict(rows, orient="index")


def download_intraday(tickers: list[str], interval: str = "15m", period: str = "5d") -> dict[str, pd.DataFrame]:
    """Recent intraday bars (yfinance keeps ~60 days of 15m bars). Index is UTC."""
    tickers = sorted(set(tickers))
    raw = yf.download(tickers, period=period, interval=interval, auto_adjust=True, group_by="column",
                      threads=True, progress=False, prepost=False)
    if raw is None or raw.empty:
        return {}
    if not isinstance(raw.columns, pd.MultiIndex):
        raw.columns = pd.MultiIndex.from_product([raw.columns, tickers])
    idx = pd.DatetimeIndex(raw.index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    out = {}
    for name in ("Open", "High", "Low", "Close", "Volume"):
        df = raw[name].reindex(columns=tickers).astype(float)
        df.index = idx
        out[name.lower()] = df
    return out


def earnings_dates(ticker: str, limit: int = 8) -> list[pd.Timestamp]:
    """Upcoming/recent earnings dates (best effort; empty on failure, logged by caller)."""
    try:
        df = yf.Ticker(ticker).get_earnings_dates(limit=limit)
    except Exception:
        return []
    if df is None or df.empty:
        return []
    idx = pd.DatetimeIndex(df.index)
    idx = idx.tz_convert("America/New_York") if idx.tz is not None else idx
    return sorted({pd.Timestamp(d.date()) for d in idx})
