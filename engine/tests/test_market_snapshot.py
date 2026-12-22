"""Every market snapshot names the feed its price came from."""

from __future__ import annotations

import pandas as pd

from jobs.common import make_ctx
from jobs.market_snapshot import monitor_snapshot, write_snapshot
from quant.data import yahoo
from quant.db.client import MemoryDB

NOW = pd.Timestamp("2026-12-22 17:07", tz="UTC")


def _quotes(symbols):
    return pd.DataFrame({"last": 100.0, "quote_ts": NOW}, index=list(symbols))


def _ctx():
    return make_ctx("trade", "T", dry=True, now=NOW, db=MemoryDB())


def _sources(ctx):
    return {r["symbol"]: r["source"] for r in ctx.db.select("market_snapshots")}


def test_monitor_quotes_are_all_labelled_yfinance(monkeypatch):
    """Regression: the dollar index and the US sector ETFs come from Yahoo but were tagged alpaca:iex."""
    monkeypatch.setattr(yahoo, "latest_quotes", _quotes)
    monkeypatch.setattr(yahoo, "download_daily", lambda syms, start: {"close_raw": pd.DataFrame(
        99.0, index=[pd.Timestamp("2020-01-02")], columns=syms)})
    ctx = _ctx()
    assert monitor_snapshot(ctx) > 0
    src = _sources(ctx)
    assert {"DX-Y.NYB", "XLK", "^VIX"} <= set(src)
    assert set(src.values()) == {"yfinance"}


def test_trade_run_quotes_keep_the_alpaca_label():
    ctx = _ctx()
    write_snapshot(ctx, _quotes(["SPY"]), ctx.meta, NOW)
    assert _sources(ctx) == {"SPY": "alpaca:iex"}
