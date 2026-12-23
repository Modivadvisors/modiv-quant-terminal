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


def _fake_yahoo(monkeypatch, state):
    """Yahoo stand-in: 100.0 raw every day; ``state`` sets the adjustment before ``ex`` and the dropped dates."""
    from quant.data import panel

    days = pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=400)
    asked = []

    def download(tickers, start, end=None):
        asked.append((sorted(tickers), start))
        idx = days[(days >= pd.Timestamp(start)) & ~days.isin(state.get("dropped", []))]
        out = {f: pd.DataFrame(100.0, index=idx, columns=sorted(tickers)) for f in panel.yahoo.FIELDS}
        for f in ("open", "high", "low", "close"):
            if "ex" in state and "SPY" in out[f]:
                out[f].loc[out[f].index < state["ex"], "SPY"] *= 0.98
        return out

    monkeypatch.setattr(panel.yahoo, "download_daily", download)
    monkeypatch.setattr(panel, "fred_series", lambda *a, **k: pd.Series(dtype=float))
    monkeypatch.setattr(panel, "boc_series", lambda *a, **k: pd.DataFrame())
    return panel, days, asked


UNI = [{"symbol": s, "yahoo": s, "market": "US"} for s in ("AAPL", "SPY")]


def test_a_dividend_rescales_the_whole_cached_history(cfg, tmp_path, monkeypatch):
    """D-065: only the last days were refreshed, so older closes stayed too high after every ex-dividend date and
    SPY read as below its 200-day average when it was above."""
    state = {}
    panel, days, asked = _fake_yahoo(monkeypatch, state)
    cache = ParquetCache(tmp_path)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    state["ex"] = days[-2]
    md = panel.build_daily_panel(UNI, cfg, cache=cache)
    assert (md.close["SPY"].iloc[:-2] == 98.0).all() and (md.close["SPY"].iloc[-2:] == 100.0).all()
    assert (md.close["AAPL"] == 100.0).all() and (md.close_raw["SPY"] == 100.0).all()
    assert asked[-1] == (["SPY"], cfg["data"]["history_start"])  # only the ticker that moved
    n = len(asked)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    assert len(asked) == n + 1  # healed: back to one small refresh


def test_a_dropped_bar_just_before_an_ex_dividend_date_is_rescaled_too(cfg, tmp_path, monkeypatch):
    """Found by the board's quant: the kept bar was compared with the first new-scale day, so it stayed too high."""
    state = {"dropped": list(pd.bdate_range(end=pd.Timestamp.now().normalize(), periods=1))}  # today: not out yet
    panel, days, _ = _fake_yahoo(monkeypatch, state)
    cache = ParquetCache(tmp_path)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    state.update(ex=days[-1], dropped=[days[-2]])  # today goes ex-dividend and Yahoo loses yesterday
    md = panel.build_daily_panel(UNI, cfg, cache=cache)
    assert md.close.loc[days[-2], "SPY"] == 98.0 and md.close.loc[days[-1], "SPY"] == 100.0
    assert md.close.loc[days[-2], "AAPL"] == 100.0


def test_a_failed_download_after_a_dividend_leaves_no_false_step(cfg, tmp_path, monkeypatch):
    """Found by the board's devil's advocate: new-scale rows sat on old-scale history and were never flagged again."""
    state = {}
    panel, days, _ = _fake_yahoo(monkeypatch, state)
    cache = ParquetCache(tmp_path)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    state["ex"] = days[-2]
    good = panel.yahoo.download_daily

    def flaky(tickers, start, end=None):
        out = good(tickers, start, end)
        return {f: pd.DataFrame() for f in out} if start == cfg["data"]["history_start"] else out

    monkeypatch.setattr(panel.yahoo, "download_daily", flaky)
    md = panel.build_daily_panel(UNI, cfg, cache=cache)
    assert (md.close["SPY"].iloc[:-2] == 98.0).all() and (md.close["SPY"].iloc[-2:] == 100.0).all()


def test_an_old_cache_without_a_full_download_marker_reloads_once(cfg, tmp_path, monkeypatch):
    """The nightly save made the cache look fresh for ever, so the 30-day full reload never ran (D-065)."""
    state = {}
    panel, days, asked = _fake_yahoo(monkeypatch, state)
    cache = ParquetCache(tmp_path)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    for _, p in cache.versions("daily_full"):
        p.unlink()
    state.update(ex=days[-30], dropped=[days[-40], days[-2]])  # Yahoo also lost one bar on each side of the ex-date
    md = panel.build_daily_panel(UNI, cfg, cache=cache)
    assert asked[-1][1] == cfg["data"]["history_start"] and len(md.close) == len(days)
    assert md.close.loc[days[-40], "SPY"] == 98.0 and md.close.loc[days[-2], "SPY"] == 100.0
    assert (md.close["SPY"].iloc[:-30] == 98.0).all() and (md.close["SPY"].iloc[-30:] == 100.0).all()
    panel.build_daily_panel(UNI, cfg, cache=cache)
    assert asked[-1][1] != cfg["data"]["history_start"]


def test_a_partial_full_download_keeps_the_cache_and_is_retried(cfg, tmp_path, monkeypatch):
    panel, days, asked = _fake_yahoo(monkeypatch, {})
    cache = ParquetCache(tmp_path)
    panel.build_daily_panel(UNI, cfg, cache=cache)
    for _, p in cache.versions("daily_full"):
        p.unlink()
    good = panel.yahoo.download_daily

    def partial(tickers, start, end=None):
        out = good(tickers, start, end)
        return {f: df.assign(AAPL=np.nan) for f, df in out.items()}

    monkeypatch.setattr(panel.yahoo, "download_daily", partial)
    md = panel.build_daily_panel(UNI, cfg, cache=cache)
    assert (md.close["AAPL"] == 100.0).all()
    assert not cache.versions("daily_full")
