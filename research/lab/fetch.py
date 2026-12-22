"""Download the research dataset (read-only market data) into engine/.cache/research (gitignored).

    python research/lab/fetch.py assets | daily | halfhour | news      (development years, 2016-2023)
    python research/lab/fetch.py halfhour_exam | news_exam             (2024 on, sealed)

Throttled below Alpaca's 200 requests a minute, and it stops during the trading window because the live
engine shares the key. Finished chunks are kept, so a rerun resumes where it stopped."""
from __future__ import annotations

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

OUT = Path(__file__).resolve().parents[2] / "engine" / ".cache" / "research"
DATA = "https://data.alpaca.markets"
START, END = "2016-01-01", os.environ.get("LAB_END", "2026-12-19")  # LAB_END: first day not included
PER_MIN = int(os.environ.get("LAB_PER_MIN", "150"))
_lock, _next = threading.Lock(), [0.0]
_s = requests.Session()


def _headers() -> dict:
    return {"APCA-API-KEY-ID": os.environ["ALPACA_KEY"], "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET"]}


def get(url: str, params: dict) -> dict | list:
    for attempt in range(8):
        now = pd.Timestamp.now(tz="UTC")
        if now.day_of_week < 5 and 13.8 <= now.hour + now.minute / 60 <= 21.3:
            raise SystemExit("trading hours: the live engine needs the rate limit; rerun after 21:20 UTC")
        with _lock:
            wait = max(0.0, _next[0] - time.monotonic())
            _next[0] = max(_next[0], time.monotonic()) + 60 / PER_MIN
        time.sleep(wait)
        try:
            r = _s.get(url, params=params, headers=_headers(), timeout=60)
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"gave up on {url}")


def assets() -> None:
    rows = []
    for status in ("active", "inactive"):
        rows += get("https://paper-api.alpaca.markets/v2/assets", {"status": status, "asset_class": "us_equity"})
    df = pd.DataFrame(rows)[["symbol", "name", "exchange", "status", "tradable", "shortable", "easy_to_borrow"]]
    df.to_parquet(OUT / "assets.parquet")
    print(df.groupby(["exchange", "status"]).size())


def _bars(symbols: list[str], timeframe: str, adjustment: str, start: str = START, end: str = END) -> pd.DataFrame:
    rows, token = [], None
    while True:
        p = {"symbols": ",".join(symbols), "timeframe": timeframe, "start": start, "end": end, "feed": "sip",
             "adjustment": adjustment, "limit": 10000}
        if token:
            p["page_token"] = token
        d = get(f"{DATA}/v2/stocks/bars", p)
        for s, bars in (d.get("bars") or {}).items():
            rows += [(s, b["t"], b["o"], b["h"], b["l"], b["c"], b["v"], b.get("vw"), b.get("n")) for b in bars]
        token = d.get("next_page_token")
        if not token:
            break
    df = pd.DataFrame(rows, columns=["symbol", "ts", "open", "high", "low", "close", "volume", "vwap", "trades"])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df.astype({c: "float32" for c in ("open", "high", "low", "close", "volume", "vwap", "trades")})


def bars(name: str, timeframe: str, adjustment: str, symbols: list[str], chunk: int, start: str = START,
         end: str = END) -> None:
    d = OUT / name
    d.mkdir(exist_ok=True)
    parts = [symbols[i:i + chunk] for i in range(0, len(symbols), chunk)]

    def one(k: int) -> None:
        p = d / f"{k:04d}.parquet"
        if p.exists():
            return
        df = _bars(parts[k], timeframe, adjustment, start, end)
        df.to_parquet(p.with_suffix(".tmp"))
        p.with_suffix(".tmp").replace(p)
        if k % 20 == 0:
            print(name, k, "/", len(parts), len(df), flush=True)

    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, range(len(parts))))
    print(name, "done", len(parts), flush=True)


def news(name: str, start: str, end: str) -> None:
    """Headlines with their timestamps and tickers, one file per week."""
    d = OUT / name
    d.mkdir(exist_ok=True)
    weeks = pd.date_range(start, end, freq="7D")

    def one(w: pd.Timestamp) -> None:
        p = d / f"{w:%Y%m%d}.parquet"
        if p.exists():
            return
        stop, rows, token = min(w + pd.Timedelta(days=7), pd.Timestamp(end)), [], None
        while True:
            q = {"start": f"{w:%Y-%m-%d}T00:00:00Z", "end": f"{stop:%Y-%m-%d}T00:00:00Z", "limit": 50, "sort": "asc",
                 **({"page_token": token} if token else {})}
            r = get(f"{DATA}/v1beta1/news", q)
            rows += [(a["id"], a["created_at"], a["headline"], a["author"], ",".join(a["symbols"])) for a in r["news"]]
            token = r.get("next_page_token")
            if not token:
                break
        df = pd.DataFrame(rows, columns=["id", "created_at", "headline", "author", "symbols"]).drop_duplicates("id")
        df.to_parquet(p.with_suffix(".tmp"))
        p.with_suffix(".tmp").replace(p)
        print(name, w.date(), len(df), flush=True)

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(one, weeks))


def listed() -> list[str]:
    a = pd.read_parquet(OUT / "assets.parquet")
    a = a[a["exchange"].isin(["NYSE", "NASDAQ", "ARCA", "AMEX", "BATS"])]
    ok = a["symbol"].str.fullmatch(r"[A-Z]{1,5}(\.[AB])?")
    return sorted(a[ok]["symbol"].unique())


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    what = sys.argv[1]
    if what == "assets":
        assets()
    elif what == "daily":
        bars("daily", "1Day", "all", listed(), 60)
    elif what in ("halfhour", "halfhour_exam"):
        names = (OUT / "liquid_intraday.txt").read_text().split()
        span = (START, "2024-01-01") if what == "halfhour" else ("2024-01-01", END)
        bars(what, "30Min", "split", names, 1, *span)  # a page holds only ~17 days, so go by name, most liquid first
    elif what == "news":
        news("news", START, "2024-01-01")
    elif what == "news_exam":
        news("news_exam", "2024-01-01", END)
