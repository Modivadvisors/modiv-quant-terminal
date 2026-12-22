"""Stops that fire while the entry signal is still true (research/lab/notes/stops.md, D-063 proposed)."""

import numpy as np
import pandas as pd
import pytest

from quant.data.panel import MarketData
from quant.features.primitives import FeatureStore, atr
from quant.strategies.base import hold_from_rules
from quant.strategies.library import make_trend_ma

COL = ["AAA"]


def _with_close(md: MarketData, close: np.ndarray) -> MarketData:
    """A copy of the panel where AAA follows ``close`` with a 1% daily range."""
    o, h, lo, c = (getattr(md, f).copy() for f in ("open", "high", "low", "close"))
    o["AAA"], c["AAA"], h["AAA"], lo["AAA"] = close, close, close * 1.005, close * 0.995
    return MarketData(o, h, lo, c, md.volume, md.close_raw, md.meta, md.aux, md.macro)


@pytest.fixture
def crash(market):
    """AAA is listed at bar 195, climbs 0.1% a day, and drops 30% at bar 400."""
    px = 100 * np.exp(0.001 * np.arange(len(market.dates)))
    px[:195] = np.nan
    px[400:] *= 0.7
    return _with_close(market, px)


def _entry(md, off=()):
    e = pd.DataFrame(True, index=md.dates, columns=COL)
    e.iloc[list(off)] = False
    return e


@pytest.mark.xfail(strict=True, reason="known bug: the stop buys straight back; fix D-063 is built and off, waiting for Kai")
def test_trend_ma_atr_stop_gets_out(crash):
    c, day = crash.close["AAA"], crash.dates[400]
    fast, slow = c.rolling(50).mean(), c.rolling(200).mean()
    buy = (fast > slow).idxmax()
    stop = c[buy] - 2.0 * atr(crash, 14).loc[buy, "AAA"]
    assert buy < day and c[day] < stop and fast[day] > slow[day]  # the stop fires while the trend signal is still on
    w = make_trend_ma({"fast": 50, "slow": 200, "atr_k": 2.0}, COL).generate_signals(crash, FeatureStore(crash))["AAA"]
    assert w[crash.dates[399]] > 0
    assert w[day] == 0


@pytest.mark.parametrize("stop", [{"atr_k": 2.0}, {"trail_pct": 0.10}])
def test_fresh_signal_keeps_a_stopped_name_out(crash, stop):
    held = hold_from_rules(crash, COL, _entry(crash, off=[500]), fresh_signal=True, **stop)["AAA"].to_numpy()
    assert held[399] and not held[400:501].any()  # sold at the crash, out while the old signal lasts
    assert held[501]                               # the signal went off at 500 and came back: a new purchase


def test_fresh_signal_applies_to_time_stops(crash):
    held = hold_from_rules(crash, COL, _entry(crash, off=[210]), time_stop=5, fresh_signal=True)["AAA"].to_numpy()
    assert held[195:200].all() and not held[200:211].any()
    assert held[211:216].all() and not held[216:].any()


def test_fresh_signal_a_missing_price_is_not_a_new_signal(crash):
    md = _with_close(crash, crash.close["AAA"].where(crash.dates != crash.dates[450]).to_numpy())
    held = hold_from_rules(md, COL, _entry(md, off=[450]), trail_pct=0.10, fresh_signal=True)["AAA"].to_numpy()
    assert not held[400:].any()


def test_without_fresh_signal_a_stopped_name_is_bought_back_the_same_day(crash):
    """Today's behaviour, which seated strategies still have. Changing the default needs Kai's yes."""
    for stop in ({"atr_k": 2.0}, {"trail_pct": 0.10}, {"time_stop": 5}):
        assert hold_from_rules(crash, COL, _entry(crash), **stop)["AAA"].iloc[195:].all()
