"""D-064: a name that was sold needs a fresh entry signal, so a stop really gets out (research/lab/notes/stops.md)."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from quant.config import load_config
from quant.data.panel import MarketData
from quant.features.primitives import FeatureStore, atr
from quant.generator.generator import Genome, describe_genome, genome_hash, genome_to_strategy
from quant.reports.explain import steps
from quant.strategies.base import hold_from_rules
from quant.strategies.library import FAMILIES, _basket_universe, make_trend_ma
from quant.strategies.registry import from_spec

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
def test_a_stopped_name_stays_out_until_a_fresh_signal(crash, stop):
    held = hold_from_rules(crash, COL, _entry(crash, off=[500]), **stop)["AAA"].to_numpy()
    assert held[399] and not held[400:501].any()  # sold at the crash, out while the old signal lasts
    assert held[501]                               # the signal went off at 500 and came back: a new purchase


def test_time_stop_waits_for_a_fresh_signal(crash):
    held = hold_from_rules(crash, COL, _entry(crash, off=[210]), time_stop=5)["AAA"].to_numpy()
    assert held[195:200].all() and not held[200:211].any()
    assert held[211:216].all() and not held[216:].any()


def test_a_missing_price_is_not_a_fresh_signal(crash):
    md = _with_close(crash, crash.close["AAA"].where(crash.dates != crash.dates[450]).to_numpy())
    held = hold_from_rules(md, COL, _entry(md, off=[450]), trail_pct=0.10)["AAA"].to_numpy()
    assert not held[400:].any()


GEN = dict(kind="rule", conds=[("atr_pct(n=14)", "<", 1.0)], universe="us_stock", max_pos=8)


def test_generated_rule_with_a_stop_gets_out(crash):
    """The entry (RSI above -1: always on) is still true when the trailing stop fires."""
    g = Genome(kind="rule", conds=[("rsi(n=2)", ">", -1.0)], universe="us_stock", trail=0.10, exit_opposite=False)
    s = genome_to_strategy(g)
    s.universe = COL
    w = s.generate_signals(crash)["AAA"]
    assert w[crash.dates[399]] > 0 and w[crash.dates[400]] == 0


@pytest.mark.parametrize("stop", [{"time_stop": 10}, {"atr_k": 2.0}, {"trail": 0.05}])
def test_generated_rules_with_a_stop_say_so_and_get_a_new_id(stop):
    def old_hash(g):
        return hashlib.md5(json.dumps(g.__dict__, sort_keys=True, default=str).encode()).hexdigest()

    g, plain, rank = Genome(**GEN, **stop), Genome(**GEN), Genome(kind="rank", rank_key="ret(n=21)", **stop)
    assert "fresh signal" in describe_genome(g)[0] and genome_hash(g) != old_hash(g)  # a new, counted trial
    for x in (plain, rank):  # nothing changed for them
        assert "fresh signal" not in describe_genome(x)[0] and genome_hash(x) == old_hash(x)


def test_only_generated_seats_with_a_stop_change_id():
    """The three shadows whose rules changed get a new id (and are retested); all other seats keep theirs (D-064)."""
    base = {"filt": "none", "kind": "rule", "rank_dir": 1, "rank_key": "", "rebalance": "weekly"}
    stops = {
        "generated-301bfd27": {**base, "atr_k": None, "trail": 0.05, "time_stop": 10, "sizing": "invvol", "max_pos": 8, "universe": "ca_banks",
                               "conds": [["vix", "<", 29.25], ["xiu_trend(mkt=CA,n=200)", ">", 0.5]], "exit_opposite": False},
        "generated-b9002ed3": {**base, "atr_k": 3.0, "trail": 0.1, "time_stop": 40, "sizing": "equal", "max_pos": 8, "universe": "us_stock",
                               "conds": [["atr_pct(n=14)", "<", 1.0]], "exit_opposite": True}}
    cfg = load_config()
    for old, g in stops.items():
        assert from_spec({"kind": "genome", "genome": g}, cfg).id != old
    rank = {**base, "kind": "rank", "rank_key": "xs_rank(n=63)", "conds": [["ma_ratio(n=200)", "<", 1.5]], "atr_k": None, "trail": None, "time_stop": None,
            "sizing": "invvol", "max_pos": 8, "universe": "us_stock", "rebalance": "monthly", "exit_opposite": True}
    assert from_spec({"kind": "genome", "genome": rank}, cfg).id == "generated-a5860c53"
    pairs = [{"kind": "family", "family": "pairs", "universe": _basket_universe(b),
              "params": {"basket": b, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.1}} for b in ("us_consumer_other", "etf")]
    assert [from_spec(x, cfg).id for x in pairs] == ["pairs-9c953b5e", "pairs-c6becdb9"]


def test_explanations_say_a_stopped_name_waits():
    for name in ("trend_ma", "donchian", "rsi2", "ibs", "boll_z", "sector_rel", "pairs"):
        p, u = FAMILIES[name].defaults[0]
        assert "fresh signal" in steps(FAMILIES[name].make(dict(p), list(u)))["Sells when"], name
    assert "fresh signal" in steps(genome_to_strategy(Genome(**GEN, time_stop=10)))["Sells when"]
    assert "fresh signal" not in steps(genome_to_strategy(Genome(**GEN)))["Sells when"]
