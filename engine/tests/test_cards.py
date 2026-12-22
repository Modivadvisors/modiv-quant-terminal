"""Picture cards of new strategies (D-054): every family has a plain-English walkthrough, a card is made only for a
new strategy, and a failure never breaks the research run. No network."""

from __future__ import annotations

import random
from types import SimpleNamespace

import pandas as pd
import pytest
from test_jobs import _baseline
from test_strategies import real_meta_market

from jobs.common import make_ctx
from quant.backtest.costs import build_cost_model
from quant.config import load_config
from quant.data.panel import estimate_spreads_bps
from quant.db.client import MemoryDB
from quant.features.primitives import REGISTRY
from quant.generator.generator import genome_to_strategy, random_genome
from quant.generator.pipeline import run_strategy
from quant.reports import cards
from quant.reports.explain import CLUES, EXPLAIN, steps, title
from quant.strategies.intraday import INTRADAY_FAMILIES
from quant.strategies.library import FAMILIES, base_strategies

METRICS = {"oos_cagr": 0.05, "oos_max_dd": 0.1, "oos_sharpe": 0.7, "passed": False}


@pytest.fixture(scope="module")
def md():
    return real_meta_market(n_days=600, seed=5)


def _cand(s, md):
    cfg = load_config()
    net, stressed, trades, turn, gross = run_strategy(s, md, build_cost_model(cfg, md.meta, estimate_spreads_bps(md)), 100_000)
    return SimpleNamespace(strategy=s, returns=net, trades=trades, result=dict(METRICS), oos_start=str(md.dates[300].date()))


def test_every_strategy_has_a_plain_walkthrough():
    assert {*FAMILIES, *INTRADAY_FAMILIES, "ml_ranker", "generated"} <= set(EXPLAIN)  # a new family needs an entry
    assert {p.name for p in REGISTRY} <= set(CLUES)
    r = random.Random(1)
    intraday = [mk(dict(p), list(u)) for mk, ds, _ in INTRADAY_FAMILIES.values() for p, u in ds]
    for s in base_strategies(load_config()) + intraday + [genome_to_strategy(random_genome(r)) for _ in range(300)]:
        x = steps(s)
        assert len(x) == 5 and all(v.strip() and v[0] != " " and "{" not in v and " nan" not in v for v in x.values()), s.name
        assert title(s)


def test_only_new_strategies_are_due():
    state = {"seen": ["base"], "families": ["inverse_vol", "generated"]}
    fam = {"base": "inverse_vol", "g1": "generated", "g2": "generated", "n1": "own_edge", "n2": "own_edge"}
    sh = {"n1": 0.8, "n2": 1.1}
    assert cards.due({"base": "live", "g1": "shadow", "n1": "retired"}, fam, sh, state, 3) == []
    assert cards.due({"base": "live", "g1": "shadow", "g2": "probation"}, fam, sh, state, 3) == ["g2"]  # first money
    assert cards.due({"n1": "shadow", "n2": "shadow"}, fam, sh, state, 3) == ["n2"]  # a new design: its best variant
    assert cards.due({"n1": "live", "n2": "shadow"}, fam, sh, state, 3) == ["n1"]


def test_card_is_drawn_once_and_queued_for_the_email(md, tmp_path):
    db, s = MemoryDB(), _baseline()
    ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp("2026-12-22 22:13", tz="UTC"), db=db)
    cand = {s.id: _cand(s, md)}
    saved = []

    def put(ctx, path, name):
        saved.append(path.read_bytes())
        return "https://example.invalid/" + name

    assert cards.make_cards(ctx, md, cand, put=put) == []  # first run: only notes what exists
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "probation"}, "strategy_id")
    assert cards.make_cards(ctx, md, cand, put=put) == [s.id]
    assert saved[0][:8] == b"\x89PNG\r\n\x1a\n"
    p = db.get_setting("strategy_cards")["pending"]
    assert len(p) == 1 and p[0]["url"] and len(p[0]["steps"]) == 5
    assert cards.make_cards(ctx, md, cand, put=put) == []  # never twice


def test_a_failed_card_is_retried_and_never_raises(md):
    db, s = MemoryDB(), _baseline()
    ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp("2026-12-22 22:13", tz="UTC"), db=db)
    cards.make_cards(ctx, md, {}, put=None)
    db.upsert("strategy_status", {"strategy_id": s.id, "status": "live"}, "strategy_id")

    def broken(*a):
        raise RuntimeError("storage down")

    assert cards.make_cards(ctx, md, {s.id: _cand(s, md)}, put=broken) == []
    assert db.get_setting("strategy_cards")["seen"] == []


@pytest.mark.parametrize("fam", ["high52", "trend_ma", "rsi2", "pairs", "pairs_ls", "tsmom", "vol_target"])
def test_cards_draw_for_different_kinds_of_strategy(fam, md, tmp_path):
    s = next(x for x in base_strategies(load_config()) if x.family == fam)
    c = _cand(s, md)
    out = cards.render(s, md, "shadow", (1 + c.returns.dropna()).cumprod(), c.trades, METRICS, tmp_path / "c.png",
                       weights=s.generate_signals(md))
    assert (tmp_path / "c.png").stat().st_size > 50_000 and out["title"]
