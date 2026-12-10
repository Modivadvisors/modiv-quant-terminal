"""Alpaca market-data client (REST v2, read-only).

- Live quotes/trades/snapshots: ``feed=iex`` (all a paper-only account gets live).
- History: ``feed=sip`` is allowed on the free plan for data older than ~15 minutes
  (verified 2026-12-10; see research/NOTES.md). We keep a 16-minute safety margin.
"""

from __future__ import annotations

import time
from typing import Any

import pandas as pd
import requests

DATA_URL = "https://data.alpaca.markets"


class AlpacaDataError(RuntimeError):
    pass


class AlpacaData:
    def __init__(self, key: str, secret: str, base_url: str = DATA_URL, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        self.timeout = timeout

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(4):
            r = self.s.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
            if r.status_code == 429:  # rate limited: back off
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise AlpacaDataError(f"GET {path} -> {r.status_code}: {r.text[:200]}")
            return r.json()
        raise AlpacaDataError(f"GET {path}: rate limited after retries")

    def bars(
        self,
        symbols: list[str],
        timeframe: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp | None = None,
        feed: str = "sip",
        adjustment: str = "all",
    ) -> pd.DataFrame:
        """Long frame: symbol, ts (UTC), open, high, low, close, volume, vwap, trades."""
        rows: list[dict[str, Any]] = []
        for i in range(0, len(symbols), 50):
            chunk = symbols[i : i + 50]
            params: dict[str, Any] = {
                "symbols": ",".join(chunk),
                "timeframe": timeframe,
                "start": pd.Timestamp(start).isoformat() if not isinstance(start, str) else start,
                "feed": feed,
                "adjustment": adjustment,
                "limit": 10000,
            }
            if end is not None:
                params["end"] = pd.Timestamp(end).isoformat() if not isinstance(end, str) else end
            token = None
            while True:
                if token:
                    params["page_token"] = token
                d = self._get("/v2/stocks/bars", params)
                for sym, bars in (d.get("bars") or {}).items():
                    for b in bars:
                        rows.append({
                            "symbol": sym, "ts": b["t"], "open": b["o"], "high": b["h"], "low": b["l"],
                            "close": b["c"], "volume": b["v"], "vwap": b.get("vw"), "trades": b.get("n"),
                        })
                token = d.get("next_page_token")
                if not token:
                    break
        df = pd.DataFrame(rows)
        if not df.empty:
            df["ts"] = pd.to_datetime(df["ts"], utc=True)
        return df

    def latest_quotes(self, symbols: list[str], feed: str = "iex") -> pd.DataFrame:
        out = {}
        for i in range(0, len(symbols), 100):
            d = self._get("/v2/stocks/quotes/latest", {"symbols": ",".join(symbols[i : i + 100]), "feed": feed})
            for sym, q in (d.get("quotes") or {}).items():
                out[sym] = {"bid": q.get("bp"), "ask": q.get("ap"), "bid_size": q.get("bs"),
                            "ask_size": q.get("as"), "quote_ts": pd.Timestamp(q.get("t"))}
        return pd.DataFrame.from_dict(out, orient="index")

    def snapshots(self, symbols: list[str], feed: str = "iex") -> pd.DataFrame:
        """Latest trade, quote and daily bar per symbol (one call per 100 symbols)."""
        out = {}
        for i in range(0, len(symbols), 100):
            d = self._get("/v2/stocks/snapshots", {"symbols": ",".join(symbols[i : i + 100]), "feed": feed})
            for sym, s in (d or {}).items():
                if not s:
                    continue
                lt, lq = s.get("latestTrade") or {}, s.get("latestQuote") or {}
                db, pdb = s.get("dailyBar") or {}, s.get("prevDailyBar") or {}
                out[sym] = {
                    "last": lt.get("p"), "trade_ts": pd.Timestamp(lt["t"]) if lt.get("t") else pd.NaT,
                    "bid": lq.get("bp"), "ask": lq.get("ap"),
                    "quote_ts": pd.Timestamp(lq["t"]) if lq.get("t") else pd.NaT,
                    "day_open": db.get("o"), "day_volume": db.get("v"), "day_close": db.get("c"),
                    "prev_close": pdb.get("c"),
                }
        return pd.DataFrame.from_dict(out, orient="index")
