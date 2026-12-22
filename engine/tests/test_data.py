"""Data layer: cache round-trips, panel merge, freshness, no-look-ahead slicing, universe check."""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant.data.cache import ParquetCache
from quant.data.panel import (
    _merge,
    crosscheck_alpaca,
    estimate_spreads_bps,
    freshness_report,
    verify_universe,
)


def test_cache_roundtrip_and_latest(tmp_path):
    c = ParquetCache(tmp_path)
    df = pd.DataFrame({"a": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    c.save("x", df, day="2026-12-09")
    c.save("x", df * 2, day="2026-12-10")
    latest, day = c.load_latest("x")
    assert day == "20261210" and latest["a"].iloc[-1] == 4.0
    c.prune("x", keep=1)
    assert len(c.versions("x")) == 1
    assert c.load("x", day="2026-12-09") is None


def test_merge_newer_wins_and_union():
    old = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-01", "2026-01-02"]))
    new = pd.DataFrame({"A": [2.5, 3.0], "B": [9.0, 9.5]}, index=pd.to_datetime(["2026-01-02", "2026-01-03"]))
    m = _merge(old, new)
    assert list(m.index.strftime("%m-%d")) == ["01-01", "01-02", "01-03"]
    assert m.loc["2026-01-02", "A"] == 2.5  # corrected value from the newer download
    assert np.isnan(m.loc["2026-01-01", "B"])


def test_freshness_flags_stale_symbol(market):
    md = market
    md.close.loc[md.close.index[-10]:, "AAA"] = np.nan  # AAA stopped updating 10 bars ago
    rep = freshness_report(md, md.close.index[-1], max_age_days=4)
    assert rep.loc["AAA", "stale"] and not rep.loc["BBB", "stale"]


def test_until_has_no_future_rows(market):
    cut = market.close.index[500]
    md = market.until(cut)
    assert md.close.index.max() == cut and md.aux.index.max() <= cut and md.macro.index.max() <= cut


def test_verify_universe_reasons(market):
    md = market
    md.close_raw["CCC"] = 3.0  # penny stock
    md.close["DDD"] = np.nan  # no data
    v = verify_universe(md, md.close.index[-1], min_price=5.0, max_age_days=4)
    assert not v.loc["CCC", "active"] and "below" in v.loc["CCC", "reason"]
    assert not v.loc["DDD", "active"] and "no data" in v.loc["DDD", "reason"]
    assert v.loc["AAA", "active"]


def test_crosscheck_detects_disagreement(market):
    md = market
    d = md.close_raw.index[-3:]
    rows = []
    for dt in d:
        for sym in ("AAA", "BBB"):
            px = md.close_raw.loc[dt, sym] * (1.02 if sym == "BBB" else 1.0)  # BBB off by 2%
            rows.append({"symbol": sym, "ts": pd.Timestamp(dt).tz_localize("America/New_York").tz_convert("UTC")
                         + pd.Timedelta(hours=5), "close": px})
    bad = crosscheck_alpaca(md, pd.DataFrame(rows), tolerance=0.005)
    assert set(bad["symbol"]) == {"BBB"} and len(bad) == 3


def test_spread_estimate_bounded(market):
    s = estimate_spreads_bps(market)
    assert ((s >= 1) & (s <= 150)).all()


def test_symbol_added_after_the_cache_was_built_gets_its_full_history(cfg, tmp_path, monkeypatch):
    """A stock added to the universe later used to get only the last few days, so it was silently never traded."""
    from quant.data import panel
    from quant.data.cache import ParquetCache

    days = pd.bdate_range("2024-01-02", periods=400)
    asked = []

    def download(tickers, start, end=None):
        asked.append((sorted(tickers), start))
        return {f: pd.DataFrame(100.0, index=days[days >= pd.Timestamp(start)], columns=sorted(tickers))
                for f in panel.yahoo.FIELDS}

    monkeypatch.setattr(panel.yahoo, "download_daily", download)
    monkeypatch.setattr(panel, "fred_series", lambda *a, **k: pd.Series(dtype=float))
    monkeypatch.setattr(panel, "boc_series", lambda *a, **k: pd.DataFrame())
    cache = ParquetCache(tmp_path)
    old = [{"symbol": "AAPL", "yahoo": "AAPL", "market": "US"}]
    panel.build_daily_panel(old, cfg, cache=cache)
    md = panel.build_daily_panel([*old, {"symbol": "CM", "yahoo": "CM", "market": "US"}], cfg, cache=cache)
    assert md.close["CM"].notna().sum() == len(days)
    assert asked[-1] == (["CM"], cfg["data"]["history_start"])
    n = len(asked)
    panel.build_daily_panel([*old, {"symbol": "CM", "yahoo": "CM", "market": "US"}], cfg, cache=cache)
    assert len(asked) == n + 1  # healed: back to one small refresh
