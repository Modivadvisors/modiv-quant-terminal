"""Serialise strategies to a JSON spec (stored in the ``strategies`` table) and rebuild them.

Trade runs never re-run research: they rebuild each live/shadow strategy from its stored spec, so
the exact rules that were validated are the ones that trade. A strategy's id is a hash of its
rules, so a rebuilt strategy has the same id as the one research stored.
"""

from __future__ import annotations

import copy

from quant.strategies.base import Strategy, apply_short_policy
from quant.strategies.intraday import INTRADAY_FAMILIES, IntradayStrategy
from quant.strategies.library import FAMILIES


def to_spec(s) -> dict:
    if isinstance(s, IntradayStrategy):
        return {"kind": "intraday", "family": s.family, "params": s.params, "universe": s.universe,
                "origin": s.origin, "parent_id": s.parent_id}
    if s.family == "generated":
        return {"kind": "genome", "genome": s.params["genome"], "origin": s.origin, "parent_id": s.parent_id}
    p = {k: v for k, v in s.params.items() if k != "_wf"}
    return {"kind": "family", "family": s.family, "params": p, "universe": s.universe, "origin": s.origin,
            "parent_id": s.parent_id, "walk_forward": bool(s.params.get("_wf")),
            "wf_meta": {"name": s.name, "hypothesis": s.hypothesis, "exit_rules": s.exit_rules} if s.params.get("_wf") else None}


def from_spec(spec: dict, cfg: dict):
    kind = spec["kind"]
    if kind == "intraday":
        mk = INTRADAY_FAMILIES[spec["family"]][0]
        s = mk(dict(spec["params"]), list(spec["universe"]))
    elif kind == "genome":
        from quant.generator.generator import Genome, genome_to_strategy

        g = Genome(**spec["genome"])
        g.conds = [tuple(c) for c in g.conds]
        s = genome_to_strategy(g, origin=spec.get("origin", "genetic"), parent_id=spec.get("parent_id"))
    elif spec["family"] == "ml_ranker":
        from quant.strategies.ml_ranker import make_ml_ranker

        s = make_ml_ranker(dict(spec["params"]), list(spec["universe"]), cfg["validation"])
    else:
        fam = FAMILIES[spec["family"]]
        s = fam.make(dict(spec["params"]), list(spec["universe"]))
        apply_short_policy(s, cfg, fam.shadow_only)
    s.origin = spec.get("origin", s.origin)
    s.parent_id = spec.get("parent_id", s.parent_id)
    if spec.get("walk_forward") and isinstance(s, Strategy):
        meta = spec.get("wf_meta") or {}
        s = copy.copy(s)
        s.params = {**s.params, "_wf": True}
        s.name = meta.get("name", s.name)
        s.hypothesis = meta.get("hypothesis", s.hypothesis)
        s.exit_rules = meta.get("exit_rules", s.exit_rules)
    return s
