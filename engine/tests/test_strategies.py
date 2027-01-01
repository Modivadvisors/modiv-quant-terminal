"""Milestone 5: primitives, regime, strategy library, generator, intraday and promotion tests."""

from __future__ import annotations

import random

import numpy as np
import pandas as pd
import pytest

from quant.backtest.costs import build_cost_model
from quant.backtest.engine import run_backtest
from quant.config import load_config, load_universe
from quant.data.panel import MarketData
from quant.features.primitives import REGISTRY, FeatureStore
from quant.features.regime import regime_components, regime_labels
from quant.generator.evaluate import Candidate, evaluate, select_live
from quant.generator.generator import (
    Genome,
    RejectedGenome,
    TrialLog,
    describe_genome,
    genetic_search,
    genome_hash,
    genome_to_strategy,
    random_genome,
)
from quant.strategies.base import hold_between_rebalances, hold_from_rules, rebalance_mask, size_positions
from quant.strategies.intraday import (
    INTRADAY_FAMILIES,
    IntradayStrategy,
    make_gap,
    make_orb,
    session_positions,
)
from quant.strategies.library import FAMILIES, base_strategies
from quant.strategies.ml_ranker import make_ml_ranker
from quant.validation.lookahead import check_no_lookahead
from quant.validation.walkforward import make_windows

SYMS = ["SPY", "QQQ", "IWM", "HYG", "IEF", "TLT", "GLD", "EFA", "XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB",
        "XLRE", "XLC", "SMH", "AAPL", "MSFT", "JPM", "XOM", "CVX", "KO", "PEP", "V", "MA", "BAC",
        "EWC", "RY", "TD", "BMO", "BNS", "CM", "CNQ", "SU", "CVE", "IMO", "AEM", "WPM", "FNV", "B", "CP", "CNI", "NTR"]


def real_meta_market(n_days: int = 760, seed: int = 11, start: str = "2016-01-04") -> MarketData:
    uni = [u for u in load_universe() if u["symbol"] in SYMS]
    meta = pd.DataFrame(uni).set_index("symbol")
    syms = list(meta.index)
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n_days)
    common = rng.normal(0.0003, 0.008, n_days)[:, None]
    rets = common + rng.normal(0.0001, 0.012, size=(n_days, len(syms)))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=syms)
    # TSX closed on a few US sessions and vice versa: the union-calendar NaNs the panel really has
    ca = [s for s in syms if s.endswith(".TO")]
    us = [s for s in syms if not s.endswith(".TO")]
    close.iloc[100:101, [syms.index(s) for s in ca]] = np.nan
    close.iloc[400:401, [syms.index(s) for s in us]] = np.nan
    gap = rng.normal(0, 0.004, size=close.shape)
    open_ = close.shift(1).ffill().bfill() * np.exp(gap)
    open_ = open_.where(close.notna())
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.004, size=close.shape)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.004, size=close.shape)))
    vol = pd.DataFrame(rng.integers(1e5, 1e6, size=close.shape).astype(float), index=idx, columns=syms).where(close.notna())
    aux = pd.DataFrame({
        "^VIX": np.clip(17 + np.cumsum(rng.normal(0, 0.6, n_days)) * 0.2, 9, 60),
        "^VIX3M": np.clip(19 + np.cumsum(rng.normal(0, 0.4, n_days)) * 0.2, 10, 50),
        "CL=F": 60 * np.exp(np.cumsum(rng.normal(0, 0.02, n_days))),
        "GC=F": 1500 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, n_days))),
        "CAD=X": 1.3 * np.exp(np.cumsum(rng.normal(0, 0.003, n_days))),
        "^GSPTSE": 16000 * np.exp(np.cumsum(rng.normal(0.0002, 0.009, n_days))),
        "^GSPC": 2000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n_days))),
        "^TNX": 2 + np.cumsum(rng.normal(0, 0.03, n_days)),
    }, index=idx)
    macro = pd.DataFrame({"BOC_GOC_2Y": 1.0 + np.cumsum(rng.normal(0, 0.01, n_days)),
                          "BOC_GOC_10Y": 1.8 + np.cumsum(rng.normal(0, 0.01, n_days)),
                          "DGS10": 2.2 + np.cumsum(rng.normal(0, 0.02, n_days)),
                          "DGS2": 1.2 + np.cumsum(rng.normal(0, 0.02, n_days)),
                          "BAMLH0A0HYM2": 4 + np.cumsum(rng.normal(0, 0.02, n_days))}, index=idx)
    return MarketData(open_, high, low, close, vol, close.copy(), meta, aux, macro)


@pytest.fixture(scope="module")
def rmd() -> MarketData:
    return real_meta_market()


@pytest.fixture(scope="module")
def cfg_m() -> dict:
    return load_config()


# ---- primitives & regime -----------------------------------------------------------------------
def test_registry_has_40_plus_primitives_with_text():
    assert len(REGISTRY) >= 40
    keys = [p.key for p in REGISTRY]
    assert len(keys) == len(set(keys))
    for p in REGISTRY:
        assert p.desc and p.intuition and p.kind in ("z", "bounded", "flag")


@pytest.mark.parametrize("prim", REGISTRY, ids=lambda p: p.key)
def test_every_primitive_is_causal(rmd, prim):
    res = check_no_lookahead(lambda m: prim.fn(m, **prim.params), rmd, n_probes=3, min_history=300)
    assert res["ok"], f"{prim.key} changed its past values when the future was removed: {res}"


def test_rolling_windows_survive_union_calendar(rmd):
    # a 200-day MA must exist despite the cross-exchange NaN rows (regression: min_periods never met)
    ma = rmd.px("close")["SPY"].rolling(200, min_periods=200).mean()
    assert ma.notna().sum() > 400


def test_regime_labels_and_stress(rmd):
    lab = regime_labels(rmd)
    assert set(lab.unique()) <= {"RISK-ON", "NEUTRAL", "RISK-OFF"}
    md2 = MarketData(rmd.open.copy(), rmd.high.copy(), rmd.low.copy(), rmd.close.copy(), rmd.volume.copy(),
                     rmd.close_raw.copy(), rmd.meta, rmd.aux.copy(), rmd.macro)
    # crash the last 60 days: SPY and Canada (EWC) fall 40%, VIX 45 and backwardated
    n = 60
    for s in ("SPY", "EWC", "HYG"):
        md2.close.iloc[-n:, md2.close.columns.get_loc(s)] *= np.linspace(1, 0.6, n)
    md2.aux.iloc[-n:, md2.aux.columns.get_loc("^VIX")] = 45
    md2.aux.iloc[-n:, md2.aux.columns.get_loc("^VIX3M")] = 35
    comp = regime_components(md2)
    assert comp["votes"].iloc[-1] >= 3
    assert regime_labels(md2).iloc[-1] == "RISK-OFF"


# ---- strategy building blocks ------------------------------------------------------------------
def test_hold_from_rules_time_atr_and_trailing_stops(market):
    cols = ["AAA"]
    md = market
    entry = pd.DataFrame(False, index=md.dates, columns=cols)
    entry.iloc[300] = True
    held = hold_from_rules(md, cols, entry, time_stop=5)["AAA"]
    assert held.iloc[300] and held.iloc[304] and not held.iloc[305]
    # ATR stop: force a crash after entry
    md2 = MarketData(md.open.copy(), md.high.copy(), md.low.copy(), md.close.copy(), md.volume, md.close_raw,
                     md.meta, md.aux, md.macro)
    md2.close.iloc[303:, 0] = md2.close.iloc[302, 0] * 0.7
    h2 = hold_from_rules(md2, cols, entry, atr_k=2.0)["AAA"]
    assert h2.iloc[302] and not h2.iloc[303]
    h3 = hold_from_rules(md2, cols, entry, trail_pct=0.10)["AAA"]
    assert not h3.iloc[303]


def test_size_positions_caps_and_sums(market):
    held = pd.DataFrame(True, index=market.dates, columns=market.symbols)
    w = size_positions(held, market, "equal", 3, score=market.close)
    assert (w.gt(0).sum(axis=1) <= 3).all()
    assert (w.sum(axis=1) <= 1 + 1e-9).all()
    wi = size_positions(held, market, "invvol", 3, score=market.close)
    assert (wi.sum(axis=1) <= 1 + 1e-9).all()
    row = wi.iloc[-1][wi.iloc[-1] > 0]
    vol = market.close[row.index].pct_change().rolling(63, min_periods=20).std().iloc[-1]
    assert np.allclose((row * vol).to_numpy(), (row * vol).iloc[0], rtol=1e-6)  # w ∝ 1/σ


def test_rebalance_mask_uses_exchange_calendar():
    d = pd.DatetimeIndex(["2025-04-16", "2025-04-17", "2025-04-21", "2025-05-29", "2025-05-30", "2025-06-02"])
    wk = rebalance_mask(d, "weekly")
    assert bool(wk["2025-04-17"])  # Thursday before Good Friday is the week's last session
    assert not bool(wk["2025-04-16"])
    mo = rebalance_mask(d, "monthly")
    assert bool(mo["2025-05-30"]) and not bool(mo["2025-05-29"])


def test_hold_between_rebalances_carries_weights():
    idx = pd.bdate_range("2024-01-01", periods=6)
    w = pd.DataFrame({"A": [1.0, 0.0, 0.0, 0.5, 0.0, 0.0]}, index=idx)
    m = pd.Series([True, False, False, True, False, False], index=idx)
    out = hold_between_rebalances(w, m)
    assert out["A"].tolist() == [1.0, 1.0, 1.0, 0.5, 0.5, 0.5]


# ---- library ------------------------------------------------------------------------------------
def test_every_base_strategy_runs_is_causal_and_valid(rmd):
    strategies = base_strategies()
    fams = {s.family for s in strategies}
    for need in ("trend_ma", "donchian", "tsmom", "xs_momentum", "rsi2", "ibs", "boll_z", "reversal_5d", "pairs",
                 "pairs_ls", "overnight", "calendar", "low_vol", "ca_energy_wti", "ca_banks_curve", "ca_cad_regime",
                 "ca_gold_miners", "inverse_vol", "pair", "pair_ls", "sector_rel", "dual_momentum", "vol_target",
                 "high52"):
        assert need in fams
    for s in strategies:
        assert len(s.hypothesis) > 80, s.name
        w = s.generate_signals(rmd)
        assert (w.abs().sum(axis=1) <= 1 + 1e-9).all(), s.name
        if not s.shadow_only:
            assert (w >= -1e-12).all().all(), s.name
        assert set(w.columns[(w.abs() > 0).any()]) <= set(s.symbols(rmd)), s.name
        res = check_no_lookahead(lambda m, s=s: s.generate_signals(m), rmd, n_probes=2, min_history=320)
        assert res["ok"], f"{s.name}: {res}"


def _at_their_high(md: MarketData, n_high: int) -> tuple[MarketData, list[str]]:
    """``n_high`` US stocks rise every day, so all sit exactly at their 1-year high; the others stay about 5% below theirs."""
    us = md.group("us_stock")
    close = md.close.copy()
    t = np.arange(len(md.dates))
    for i, sym in enumerate(us):
        close[sym] = 100 * 1.001 ** t if i % 2 == 0 and i // 2 < n_high else np.where(t % 20 == 0, 100.0, 95.0 - i / 100)
    out = MarketData(md.open, md.high, md.low, close, md.volume, md.close_raw, md.meta, md.aux, md.macro)
    return out, [x for i, x in enumerate(us) if i % 2 == 0 and i // 2 < n_high]


@pytest.mark.parametrize("n_high", [3, 4, 5])  # from 4 on, the average rank passes n=2 and used to drop every tied name
def test_high52_holds_every_stock_tied_at_its_high(rmd, n_high):
    """D-061: more stocks at their 1-year high than slots: all are held in smaller slices, whatever the list order."""
    md, top = _at_their_high(rmd, n_high)
    s = FAMILIES["high52"].make({"n": 2, "min_ratio": 0.85}, ["us_stock"])
    w = s.generate_signals(md)
    last = w.iloc[-1]
    assert len(top) == n_high and sorted(last.index[last > 0]) == sorted(top)
    assert np.allclose(last[top], 1 / n_high)
    pd.testing.assert_frame_equal(w, s.generate_signals(_shuffled(md, 3))[md.symbols])


def test_high52_without_excess_ties_fills_its_slots_with_the_closest(rmd):
    md, top = _at_their_high(rmd, 2)
    last = FAMILIES["high52"].make({"n": 3, "min_ratio": 0.85}, ["us_stock"]).generate_signals(md).iloc[-1]
    assert set(top) < set(last.index[last > 0]) and np.allclose(last[last > 0], 1 / 3) and (last > 0).sum() == 3


def test_high52_tie_rule_keeps_the_seated_ids():
    """Kai's live strategy (D-055) and its shadow sibling keep their ids, so their seats and records stay attached."""
    from quant.strategies.registry import from_spec

    path = [{"from": d, "params": {"n": 15, "min_ratio": 0.85}} for d in ("2025-01-01", "2025-07-01", "2026-01-01", "2026-07-01")]
    live = {"kind": "family", "family": "high52", "params": {"n": 15, "min_ratio": 0.85}, "universe": ["us_stock"],
            "walk_forward": True, "wf_meta": {"exit_rules": {"rebalance": "monthly", "walk_forward_path": path}}}
    shadow = {"kind": "family", "family": "high52", "params": {"n": 10, "min_ratio": 0.9}, "universe": ["us_stock"]}
    assert [from_spec(x, load_config()).id for x in (live, shadow)] == ["high52-66a79029", "high52-a93fa6f2"]


def test_strategy_ids_are_deterministic():
    a = FAMILIES["trend_ma"].make({"fast": 20, "slow": 50, "atr_k": 3}, ["us_etf"])
    b = FAMILIES["trend_ma"].make({"fast": 20, "slow": 50, "atr_k": 3}, ["us_etf"])
    c = FAMILIES["trend_ma"].make({"fast": 20, "slow": 100, "atr_k": 3}, ["us_etf"])
    assert a.id == b.id != c.id
    assert a.id.startswith("trend_ma-")


def test_sleeves_and_shadow_flags():
    ls = FAMILIES["pairs_ls"].make({"entry_z": 2, "exit_z": 0.5, "max_hold": 20, "max_p": 0.05, "long_short": True},
                                   ["us_stock", "ca_stock"])
    assert ls.shadow_only and ls.sleeves == {"US"}  # ca_stock = NYSE-listed Canadian names (D-045)
    assert FAMILIES["ca_energy_wti"].make({"n": 50}, ["CNQ", "SU"]).sleeves == {"US"}
    assert FAMILIES["ca_energy_wti"].make({"n": 50}, ["XEG.TO"]).sleeves == {"CA"}  # an old stored TSX spec


def test_ml_ranker_is_causal_and_trains_walk_forward(rmd, cfg_m):
    v = {**cfg_m["validation"], "oos_start": "2017-07-01", "train_years": 1}
    s = make_ml_ranker({"top_n": 3, "horizon": 5, "n_estimators": 30}, ["us_stock"], v)
    w = s.generate_signals(rmd)
    assert w.loc[:"2017-06-30"].abs().sum().sum() == 0  # no model before the first window
    assert w.loc["2017-07-10":].sum(axis=1).max() > 0
    res = check_no_lookahead(lambda m: s.generate_signals(m), rmd, n_probes=2, min_history=450)
    assert res["ok"], res


def test_overnight_counts_every_night_as_a_trade(rmd, cfg_m):
    s = FAMILIES["overnight"].make({"regime_filter": False}, ["SPY"])
    r = run_backtest(rmd, s.generate_signals(rmd), None, execution="close")
    held_nights = int((r.weights["SPY"] > 0).sum())
    assert r.n_trades >= held_nights - 1


# ---- generator ----------------------------------------------------------------------------------
def test_random_genomes_build_valid_causal_strategies(rmd):
    rng = random.Random(3)
    st = FeatureStore(rmd)
    for _ in range(12):
        g = random_genome(rng)
        rules, hyp = describe_genome(g)
        assert ("ENTER" in rules or "RANK" in rules) and "Why it might work" in hyp
        s = genome_to_strategy(g)
        w = s.generate_signals(rmd, st)
        assert (w.sum(axis=1) <= 1 + 1e-9).all() and (w >= -1e-12).all().all()
    for _ in range(3):
        s = genome_to_strategy(random_genome(rng))
        assert check_no_lookahead(lambda m, s=s: s.generate_signals(m), rmd, n_probes=2, min_history=320)["ok"]


def _shuffled(md: MarketData, seed: int) -> MarketData:
    cols = random.Random(seed).sample(md.symbols, len(md.symbols))
    return MarketData(md.open[cols], md.high[cols], md.low[cols], md.close[cols], md.volume[cols], md.close_raw[cols],
                      md.meta.loc[cols], md.aux, md.macro)


def _threshold_genome(p, **kw) -> Genome:
    """A rule genome led by ``p`` that is often in the market, with fewer slots than names."""
    th = {"flag": 0.5, "bounded": (p.lo + p.hi) / 2}.get(p.kind, 0.0)
    return Genome("rule", conds=[(p.key, ">", th)], max_pos=3, **kw)


def test_universe_order_never_changes_a_generated_strategys_weights(rmd):
    """D-060: every primitive as the lead signal (rule and rank), plus random genomes, on a shuffled universe."""
    genomes = [_threshold_genome(p, universe=u, sizing=s) for p in REGISTRY
               for u, s in (("us_sectors", "equal"), ("us_stock", "invvol"))]
    genomes += [Genome("rank", rank_key=p.key, max_pos=3, universe="us_sectors") for p in REGISTRY if not p.market_wide]
    rng = random.Random(5)
    genomes += [random_genome(rng) for _ in range(40)]
    mixed = _shuffled(rmd, 1)
    st, st2 = FeatureStore(rmd), FeatureStore(mixed)
    traded = 0
    for g in genomes:
        a, b = genome_to_strategy(g), genome_to_strategy(g)
        random.Random(2).shuffle(b.universe)  # named baskets take their order from here
        w, w2 = a.generate_signals(rmd, st), b.generate_signals(mixed, st2)[rmd.symbols]
        pd.testing.assert_frame_equal(w, w2, check_exact=False, rtol=0, atol=1e-9, obj=describe_genome(g)[0])
        traded += bool((w > 0).any().any())
    assert traded > len(genomes) * 0.7  # the comparison is about real positions, not empty books


def test_market_wide_list_matches_the_data(rmd):
    for p in REGISTRY:
        x = p.fn(rmd, **p.params)
        same = bool((x.nunique(axis=1) <= 1).all())
        assert same == p.market_wide, f"{p.key}: update MARKET_WIDE in quant/features/primitives.py"


@pytest.mark.parametrize("sizing", ["equal", "invvol"])
def test_market_wide_signal_holds_every_name_with_the_same_exposure(rmd, sizing):
    g = Genome("rule", conds=[("vix", ">", 0.0)], universe="us_sectors", sizing=sizing, max_pos=3)
    s = genome_to_strategy(g)
    w = s.generate_signals(rmd).iloc[-1]
    names = s.symbols(rmd)
    assert (w[names] > 0).all() and w.sum() == pytest.approx(1.0)
    assert "all are held" in s.rules_text
    if sizing == "equal":
        assert np.allclose(w[names], 1 / len(names))


def test_size_positions_shares_only_ties_at_the_cutoff(market):
    held = pd.DataFrame(True, index=market.dates, columns=market.symbols)
    score = pd.DataFrame([[5, 4, 4, 4, 1, 1, 1]] * len(held), index=held.index, columns=held.columns, dtype=float)
    w = size_positions(held, market, "equal", 3, score=score, share_ties=True).iloc[-1]
    assert w.tolist() == [0.25] * 4 + [0.0] * 3
    # no ties: the same as before; and the default (library strategies, the live one included) hasn't moved
    pd.testing.assert_frame_equal(size_positions(held, market, "invvol", 3, score=market.close, share_ties=True),
                                  size_positions(held, market, "invvol", 3, score=market.close))
    assert size_positions(held, market, "equal", 3, score=score).iloc[-1].tolist() == [1 / 3] * 3 + [0.0] * 4


def test_market_wide_primitive_never_ranks():
    rng = random.Random(9)
    ranks = [g for g in (random_genome(rng) for _ in range(600)) if g.kind == "rank"]
    mw = {p.key for p in REGISTRY if p.market_wide}
    assert ranks and not {g.rank_key for g in ranks} & mw
    with pytest.raises(RejectedGenome):
        genome_to_strategy(Genome("rank", rank_key="vix"))


def test_new_tie_rule_gives_new_ids_only_where_it_applies():
    import hashlib
    import json

    def old_hash(g):
        return hashlib.md5(json.dumps(g.__dict__, sort_keys=True, default=str).encode()).hexdigest()

    changed = Genome("rule", conds=[("vix", ">", 15.0)], universe="us_sectors", max_pos=3)
    fits = Genome("rule", conds=[("vix", ">", 15.0)], universe="ca_banks", max_pos=5)  # five banks, five slots
    own = Genome("rule", conds=[("rsi(n=2)", ">", 50.0)], universe="us_sectors", max_pos=3)
    assert genome_hash(changed) != old_hash(changed)  # the lab may test it again, as a new trial
    assert genome_hash(fits) == old_hash(fits) and genome_hash(own) == old_hash(own)
    assert "all are held" not in describe_genome(fits)[0] + describe_genome(own)[0]


def test_genetic_search_counts_every_trial(rmd, cfg_m):
    cfg = {**cfg_m, "generator": {**cfg_m["generator"], "population": 6, "generations": 3},
           "validation": {**cfg_m["validation"], "search_end": "2017-06-30"}}
    cm = build_cost_model(cfg, rmd.meta)
    log = TrialLog(start_count=100)
    genetic_search(rmd, cm, cfg, log, budget=10)
    assert log.total == 110 and len(log.trials) == 10
    assert all(t.trial_no > 100 for t in log.trials)


# ---- intraday -----------------------------------------------------------------------------------
def _session(n=26, seed=0):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    o = np.r_[100, c[:-1]]
    h = np.maximum(o, c) * 1.001
    lo = np.minimum(o, c) * 0.999
    v = np.full(n, 1e5)
    return o, h, lo, c, v, (h + lo + c) / 3


@pytest.mark.parametrize("kind,p", [("orb", {"or_bars": 1}), ("orb", {"or_bars": 2}),
                                    ("vwap", {"band_bps": 0, "start_bar": 1})])
def test_intraday_decisions_use_completed_bars_only(kind, p):
    for seed in range(20):
        o, h, lo, c, v, vw = _session(seed=seed)
        full = session_positions(o, h, lo, c, v, vw, kind, p)
        assert full[0] == 0
        for k in (3, 10, 20):
            cut = [np.r_[x[: k + 1], np.full(len(x) - k - 1, np.nan)] for x in (o, h, lo, c, v, vw)]
            part = session_positions(*cut, kind, p)
            # the position for bar k+1 is decided at the close of bar k: same with or without the future
            assert part[k + 1] == full[k + 1] and (part[: k + 1] == full[: k + 1]).all()


def test_orb_enters_after_breakout_and_flat_at_close():
    n = 26
    c = np.r_[100, 100.2, 101.5, 102, np.full(n - 4, 102.5)]
    o = np.r_[100, c[:-1]]
    h, lo = np.maximum(o, c) + 0.05, np.minimum(o, c) - 0.05
    pos = session_positions(o, h, lo, c, np.ones(n), c, "orb", {"or_bars": 1})
    # opening range = bar 0 (high 100.05); bar 1 closes at 100.2 → decided at its close → long from bar 2's open
    assert pos[0] == 0 and pos[1] == 0 and pos[2] == 1
    bars = pd.DataFrame({"symbol": "SPY", "ts": pd.date_range("2024-03-01 14:30", periods=n, freq="15min", tz="UTC"),
                         "open": o, "high": h, "low": lo, "close": c, "volume": 1e5, "vwap": c})
    bars["session"] = pd.Timestamp("2024-03-01")
    s = make_orb({"or_bars": 1, "trend_n": 0}, ["SPY"])
    assert isinstance(s, IntradayStrategy)
    res = s.backtest(bars, None, None)
    assert res.n_trades == 1 and res.trades.iloc[0]["exit_px"] == c[-1]  # liquidated at the close


@pytest.mark.parametrize("kind,p", [("gap", {"gap_min": 0.0, "flat_bar": 25}),
                                    ("gap", {"gap_min": 0.0, "confirm": True, "flat_bar": 13}),
                                    ("imom", {"thr": -1.0, "sig_bar": 1, "entry_bar": 20, "flat_bar": 25}),
                                    ("imom", {"thr": -1.0, "sig_bar": 3, "entry_bar": 22, "flat_bar": 25})])
def test_gap_and_imom_use_completed_bars_only(kind, p):
    for seed in range(20):
        o, h, lo, c, v, vw = _session(seed=seed)
        full = session_positions(o, h, lo, c, v, vw, kind, p, True, 100.5)
        assert full[0] == 0 and (full[p["flat_bar"]:] == 0).all()  # flat from the flat bar (15:45 ET)
        for k in (0, 1, 3, 10, 21, 23):
            cut = [np.r_[x[: k + 1], np.full(len(x) - k - 1, np.nan)] for x in (o, h, lo, c, v, vw)]
            part = session_positions(*cut, kind, p, True, 100.5)
            assert part[k + 1] == full[k + 1] and (part[: k + 1] == full[: k + 1]).all()


def test_gap_fade_and_intraday_momentum_rules():
    n = 26
    c = np.r_[98.6, np.linspace(98.7, 99.5, n - 1)]
    o = np.r_[98.5, c[:-1]]
    h, lo, v = np.maximum(o, c) + 0.05, np.minimum(o, c) - 0.05, np.ones(n)
    # opened 1.5% below yesterday's 100 close: long from bar 1 to bar 24, flat at bar 25 (15:45 ET)
    pos = session_positions(o, h, lo, c, v, c, "gap", {"gap_min": 0.01, "flat_bar": 25}, True, 100.0)
    assert pos[0] == 0 and (pos[1:25] == 1).all() and (pos[25:] == 0).all()
    assert not session_positions(o, h, lo, c, v, c, "gap", {"gap_min": 0.02, "flat_bar": 25}, True, 100.0).any()
    assert not session_positions(o, h, lo, c, v, c, "gap", {"gap_min": 0.01}, True, float("nan")).any()
    # momentum: up 1% from yesterday's close at bar 1 → long from bar 22 to bar 24
    up = session_positions(o, h, lo, c, v, c, "imom", {"thr": 0.005, "sig_bar": 1, "entry_bar": 22, "flat_bar": 25},
                           True, 97.0)
    assert (up[22:25] == 1).all() and up[:22].sum() == 0 and up[25] == 0
    assert not session_positions(o, h, lo, c, v, c, "imom", {"thr": 0.005, "sig_bar": 1, "entry_bar": 22},
                                 True, 100.0).any()  # down from yesterday: no trade
    # backtest uses the previous session's last bar as the previous close, and exits at 15:45
    ts0 = pd.date_range("2024-03-01 14:30", periods=n, freq="15min", tz="UTC")
    day1 = pd.DataFrame({"symbol": "SPY", "ts": ts0, "open": 100.0, "high": 100.1, "low": 99.9, "close": 100.0,
                         "volume": 1e5, "vwap": 100.0, "session": pd.Timestamp("2024-03-01")})
    day2 = pd.DataFrame({"symbol": "SPY", "ts": ts0 + pd.Timedelta(days=3), "open": o, "high": h, "low": lo, "close": c,
                         "volume": 1e5, "vwap": c, "session": pd.Timestamp("2024-03-04")})
    res = make_gap({"gap_min": 0.01, "flat_bar": 25}, ["SPY"]).backtest(pd.concat([day1, day2]), None, None)
    assert res.n_trades == 1 and res.trades.iloc[0]["entry_px"] == o[1] and res.trades.iloc[0]["exit_px"] == o[25]
    assert {"intraday_gap", "intraday_imom"} <= set(INTRADAY_FAMILIES)


# ---- evaluation & selection ---------------------------------------------------------------------
def _cand(name: str, r: pd.Series, stressed: pd.Series, n_trades: int, family: str = "fam"):
    s = FAMILIES["calendar"].make({"kind": "tom"}, ["SPY"])
    s.name = name
    s.params = {"kind": "tom", "tag": name}  # distinct ids
    trades = pd.DataFrame({"entry": r.index[:: max(len(r) // max(n_trades, 1), 1)][:n_trades], "ret": 0.01})
    return Candidate(s, "base", r, stressed, trades, None, None, None, family)


def test_promotion_rules_and_reasons(cfg_m):
    idx = pd.bdate_range("2018-01-01", "2024-12-31")
    rng = np.random.default_rng(0)
    good = pd.Series(rng.normal(0.003, 0.006, len(idx)), index=idx)  # Sharpe ≈ 8: passes everything
    noise = pd.Series(rng.normal(0.0, 0.01, len(idx)), index=idx)
    fragile = pd.Series(rng.normal(0.003, 0.006, len(idx)), index=idx)
    cands = [_cand("good", good, good - 0.0005, 300), _cand("noise", noise, noise, 300),
             _cand("fragile", fragile, fragile - 0.01, 300), _cand("few", good * 1.01, good, 5)]
    fam = pd.DataFrame({f"t{i}": rng.normal(0, 0.01, len(idx)) for i in range(8)}, index=idx)
    fam["best"] = good
    windows = make_windows(idx, 3, 6, "2018-01-01")
    evaluate(cands, [0.1, -0.1, 0.2, 0.0], {"fam": fam}, fam, 10, cfg_m, windows)
    res = {c.strategy.name: c.result for c in cands}
    assert res["good"]["passed"], res["good"]["reasons"]
    assert not res["noise"]["passed"] and any("OOS Sharpe" in x for x in res["noise"]["reasons"])
    assert res["fragile"]["fragile"] and any("FRAGILE" in x for x in res["fragile"]["reasons"])
    assert any("OOS trades" in x for x in res["few"]["reasons"])
    # correlation with a live strategy blocks promotion
    evaluate(cands[:1], [0.1, -0.1], {"fam": fam}, fam, 10, cfg_m, windows, live_returns={"other": good * 0.9})
    assert any("correlation" in x for x in cands[0].result["reasons"])


def test_select_live_respects_k_correlation_and_baseline(cfg_m):
    idx = pd.bdate_range("2018-01-01", "2020-12-31")
    rng = np.random.default_rng(1)
    base = pd.Series(rng.normal(0.002, 0.006, len(idx)), index=idx)
    cands = []
    for i in range(cfg_m["allocator"]["max_live"] + 4):
        r = base if i < 2 else pd.Series(rng.normal(0.002, 0.006, len(idx)), index=idx)
        c = _cand(f"c{i}", r, r, 100)
        c.result = {"passed": True, "dsr": 0.99 - i * 0.001, "oos_sharpe": 2.0, "pbo": 0.1, "oos_max_dd": 0.05}
        cands.append(c)
    live, notes = select_live(cands, cfg_m)
    assert len(live) == cfg_m["allocator"]["max_live"]
    assert cands[1] not in live and any("correlated" in n for n in notes)
    for c in cands:
        c.result["passed"] = False
    bl = _cand("baseline", base, base, 0)
    live, notes = select_live(cands, cfg_m, baseline=bl)
    assert live == [bl] and "baseline" in notes[-1]


# ---- D-038 additions ------------------------------------------------------------------------------
def _named_market():
    """Synthetic market carrying the real tickers the new families look up (sector ETFs, pairs)."""
    from tests.conftest import make_market
    syms = ["KO", "PEP", "XLP", "JPM", "BAC", "XLF", "SPY", "EFA", "EEM", "IEF", "SHY", "QQQ", "IWM", "TLT", "XIU.TO", "RY.TO", "TD.TO", "XFN.TO"]
    md = make_market(n_days=900, symbols=syms, seed=11)
    sector = {"KO": "Consumer Staples", "PEP": "Consumer Staples", "XLP": "Consumer Staples", "JPM": "Financials",
              "BAC": "Financials", "XLF": "Financials", "RY.TO": "Financials", "TD.TO": "Financials", "XFN.TO": "Financials"}
    etfs = {"XLP", "XLF", "SPY", "EFA", "EEM", "IEF", "SHY", "QQQ", "IWM", "TLT", "XIU.TO", "XFN.TO"}
    for c in syms:
        md.meta.at[c, "sector"] = sector.get(c, "Broad")
        ca = c.endswith(".TO")
        md.meta.at[c, "group"] = ("ca_" if ca else "us_") + ("etf" if c in etfs else "stock")
        md.meta.at[c, "asset_type"] = "etf" if c in etfs else "stock"
    # make KO/PEP genuinely cointegrated so the pair can trade
    noise = np.random.default_rng(3).normal(0, 0.01, len(md.dates))
    md.close["PEP"] = md.close["KO"] * np.exp(0.05 + noise)
    return md


def test_new_families_run_causal_long_only_and_trade():
    md = _named_market()
    built = [FAMILIES["pair"].make({"pair": "KO/PEP", "entry_z": 1.5, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10}, ["KO", "PEP"]),
             FAMILIES["pairs"].make({"basket": "us_staples", "entry_z": 1.5, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10},
                                    ["KO", "PEP", "PG", "CL"]),
             FAMILIES["sector_rel"].make({"lookback": 5, "entry_z": 1.5, "exit_z": 0.5, "max_hold": 10, "max_pos": 4}, ["us_stock", "ca_stock"]),
             FAMILIES["dual_momentum"].make({"risky": ["SPY", "EFA", "EEM"], "safe": "IEF", "cash": "SHY", "lookback": 126},
                                            ["SPY", "EFA", "EEM", "IEF", "SHY"]),
             FAMILIES["vol_target"].make({"target": 0.12, "lookback": 20}, ["SPY"]),
             FAMILIES["high52"].make({"n": 2, "min_ratio": 0.85}, ["us_stock"])]
    for s in built:
        w = s.generate_signals(md)
        assert len(s.hypothesis) > 80, s.name
        assert (w >= -1e-12).all().all(), s.name
        assert (w.sum(axis=1) <= 1 + 1e-9).all(), s.name
        assert (w.abs().sum(axis=1) > 0).sum() > 20, f"{s.name} never trades"
        assert set(w.columns[(w.abs() > 0).any()]) <= set(s.symbols(md)), s.name
        res = check_no_lookahead(lambda m, s=s: s.generate_signals(m), md, n_probes=2, min_history=320)
        assert res["ok"], f"{s.name}: {res}"


def test_pair_family_ids_and_shadow_flags():
    from quant.strategies.library import ALL_PAIRS, PAIR_BASKETS
    assert ("KO", "PEP") in ALL_PAIRS and len(ALL_PAIRS) == len(set(ALL_PAIRS)) >= 40
    singles = [s for s in base_strategies() if s.family in ("pair", "pair_ls")]
    assert len(singles) == 2 * len(ALL_PAIRS)
    assert all(s.shadow_only for s in singles if s.family == "pair_ls")
    assert not any(s.shadow_only for s in singles if s.family == "pair")
    assert len({s.id for s in singles}) == len(singles)
    universe = {i["symbol"] for i in load_universe()}
    missing = {x for pr in ALL_PAIRS for x in pr} - universe
    assert not missing, f"pair legs not in universe.yaml: {missing}"
    for b, prs in PAIR_BASKETS.items():  # same currency within every pair
        assert all(a.endswith(".TO") == c.endswith(".TO") for a, c in prs), b


def test_vol_target_scales_down_in_high_vol():
    md = _named_market()
    s = FAMILIES["vol_target"].make({"target": 0.10, "lookback": 20}, ["SPY"])
    w = s.generate_signals(md)["SPY"]
    assert w.max() <= 1.0 + 1e-12 and w.iloc[300:].min() < 1.0


def test_a_rankings_own_reason_comes_first_and_never_contradicts_its_side():
    """D-072: the daily report shows only the first reason, so it must be the ranking's, for the side it holds."""
    from quant.features.primitives import MOM, VOL
    from quant.generator.generator import AGAINST_USUAL
    from quant.reports.daily import tldr

    def why(key, side, **kw):
        g = Genome(kind="rank", universe="us_etf", rank_key=key, rank_dir=side, max_pos=8, **kw)
        return describe_genome(g)[1]

    low = why("rvol(n=63)", -1, conds=[("ma_ratio(n=200)", ">", -1)])
    assert tldr(low)[1] == VOL and MOM in low
    high = why("atr_pct(n=14)", 1, conds=[("ret(n=252)", ">", 0.5)])
    assert tldr(high)[1] == AGAINST_USUAL and VOL not in high and MOM in high
    assert tldr(why("mom_blend", 1))[1] == MOM
