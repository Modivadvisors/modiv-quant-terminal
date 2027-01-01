"""Variant generator (SPEC §8.2): grammar + genetic search + Optuna, every trial counted.

Grammar
    STRATEGY := ENTRY EXIT UNIVERSE SIZING [FILTER]
    ENTRY    := COND [AND COND]                         (rule genomes)
              | RANK(primitive, direction) top-N, REBAL  (rank genomes)
    COND     := primitive (> | <) threshold              (z-scored, bounded or flag primitives)
    EXIT     := [opposite of the first COND] + any of {time stop, ATR stop, trailing stop}
               After any exit the entry must switch off before the name can be bought again (D-064).
    UNIVERSE := one group (us_etf, us_stock, ca_etf, ca_stock) or a named basket
    SIZING   := equal | inverse-vol, max positions
    FILTER   := none | not RISK-OFF | benchmark above its 200-day average

A market-wide primitive (VIX, yield curve, calendar: one value for all symbols) decides when to hold, never
which symbols (D-060): it can't be a RANK key, and when more names qualify than there are slots, names with
the same score are all held in smaller slices instead of the first ones in the list.

Fitness (search) uses **only data up to ``validation.search_end``** (2017-12-31). The
out-of-sample walk-forward evaluation starts on ``validation.oos_start`` (2018-01-01), so variant
selection never sees an OOS day. Fitness = in-sample Sharpe at normal costs − diversity_penalty ×
max |correlation| with variants already accepted this run, and −∞ with fewer than ``min_is_trades``.

Every evaluated genome is a trial (accepted or not) and is recorded via ``TrialLog`` so the
Deflated Sharpe Ratio uses the true number of attempts.
"""

from __future__ import annotations

import copy
import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.backtest.costs import CostModel
from quant.backtest.engine import run_backtest
from quant.data.panel import MarketData
from quant.features.primitives import BRK, MOM, REGISTRY, REV, VOL, FeatureStore, Primitive, by_key
from quant.features.regime import regime_labels
from quant.strategies.base import (
    Strategy,
    hold_between_rebalances,
    hold_from_rules,
    rebalance_mask,
    size_positions,
)
from quant.strategies.library import CA_BANKS, CA_ENERGY, CA_EXPORTERS, US_SECTORS
from quant.validation.metrics import sharpe

UNIVERSES: dict[str, list[str]] = {
    "us_etf": ["us_etf"], "us_stock": ["us_stock"], "ca_etf": ["ca_etf"], "ca_stock": ["ca_stock"],
    "us_sectors": US_SECTORS, "ca_banks": CA_BANKS, "ca_energy": CA_ENERGY, "ca_exporters": CA_EXPORTERS,
}
Z_THRESH = [-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5]
TIME_STOPS = [None, 3, 5, 10, 20, 40]
ATR_KS = [None, 2.0, 3.0]
TRAILS = [None, 0.05, 0.10]
FILTERS = ["none", "not_risk_off", "bench_up"]


# ---- genome ----------------------------------------------------------------------------------
@dataclass
class Genome:
    kind: str  # rule | rank
    conds: list[tuple[str, str, float]] = field(default_factory=list)  # (primitive key, op, threshold)
    rank_key: str = ""
    rank_dir: int = 1  # +1 = hold highest, -1 = hold lowest
    rebalance: str = "weekly"
    exit_opposite: bool = True
    time_stop: int | None = None
    atr_k: float | None = None
    trail: float | None = None
    universe: str = "us_etf"
    sizing: str = "equal"
    max_pos: int = 5
    filt: str = "none"

    def key(self) -> str:
        return json.dumps(self.__dict__, sort_keys=True, default=str)


def _thresholds(p: Primitive) -> list[float]:
    if p.kind == "flag":
        return [0.5]
    if p.kind == "bounded":
        return [float(x) for x in np.linspace(p.lo, p.hi, 5)]
    return Z_THRESH


# Economic groups of the primitives: the feedback scoreboard (D-033) learns which groups produce
# strategies that survive, and steers the lab's search toward them.
PRIMITIVE_GROUPS = {
    **dict.fromkeys(["mom_12_1", "mom_blend", "rel_strength", "sector_rs", "xs_rank", "ma_cross", "ma_ratio",
                     "breakout_high", "dist_52w_high"], "momentum"),
    **dict.fromkeys(["rsi", "boll_z", "ibs", "gap", "dist_52w_low", "breakout_low", "drawdown", "ret"], "meanrev"),
    **dict.fromkeys(["atr_pct", "rvol", "vol_ratio", "vix", "vix_term", "volume_surge"], "volatility"),
    **dict.fromkeys(["credit_spread", "credit_trend", "goc_slope", "gold_trend", "us10y_chg", "us_slope",
                     "usdcad_trend", "wti_trend", "regime", "spy_trend", "tsx_trend", "xiu_trend"], "macro"),
    **dict.fromkeys(["december", "monday", "pre_holiday", "tom", "event_soon"], "calendar"),
}
GEN_GROUPS = sorted({f"gen:{g}" for g in PRIMITIVE_GROUPS.values()} | {"gen:other"})


def primitive_group(key: str) -> str:
    return PRIMITIVE_GROUPS.get(str(key).split("(")[0], "other")


def genome_group(g: Genome | dict) -> str:
    d = g if isinstance(g, dict) else g.__dict__
    conds = d.get("conds") or []
    lead = d.get("rank_key") if d.get("kind") == "rank" else (conds[0][0] if conds else "")
    return f"gen:{primitive_group(lead)}"


def shares_ties(g: Genome | dict) -> bool:
    """True when equal scores are the rule, not a coincidence (a market-wide or 0/1 lead signal), and more names
    can qualify than there are slots. The rules text then says so, which gives the strategy a new id and the
    genome a new hash: results from before D-060 describe other rules, so it may be tested again (a new trial)."""
    d = g if isinstance(g, dict) else g.__dict__
    if d["kind"] != "rule" or not d["conds"]:
        return False
    lead = by_key(d["conds"][0][0])
    basket = UNIVERSES.get(d["universe"], [])
    fits = d["universe"] not in basket and len(basket) <= d["max_pos"]  # a group's size isn't fixed; a basket's is
    return (lead.market_wide or lead.kind == "flag") and not fits


def has_stop(g: Genome | dict) -> bool:
    """True for a rule that can be sold while its entry signal is still on. Its text says that it then waits for a
    fresh signal, which gives it a new id and hash: results from before D-064 describe other rules."""
    d = g if isinstance(g, dict) else g.__dict__
    return d["kind"] == "rule" and bool(d["time_stop"] or d["atr_k"] or d["trail"])


def genome_hash(g: Genome | dict) -> str:
    d = g if isinstance(g, dict) else g.__dict__
    if shares_ties(d):
        d = {**d, "ties": "shared"}
    if has_stop(d):
        d = {**d, "stops": "fresh signal"}
    import hashlib

    return hashlib.md5(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()


def strategy_group(family: str, params: dict | None) -> str:
    """Scoreboard group of a strategy: its family, or gen:<group> for a generated genome."""
    if family == "generated" and params and "genome" in params:
        return genome_group(params["genome"])
    return family


def _pick_lead(rng: random.Random, pool: list[Primitive], group_weights: dict[str, float] | None) -> Primitive:
    if not group_weights:
        return rng.choice(pool)
    by = {}
    for p in pool:
        by.setdefault(f"gen:{primitive_group(p.key)}", []).append(p)
    groups = [g for g in by if group_weights.get(g, 0) > 0] or list(by)
    g = rng.choices(groups, weights=[group_weights.get(x, 1.0) for x in groups])[0]
    return rng.choice(by[g])


def random_genome(rng: random.Random, group_weights: dict[str, float] | None = None) -> Genome:
    kind = "rank" if rng.random() < 0.3 else "rule"
    g = Genome(kind=kind, universe=rng.choice(list(UNIVERSES)), sizing=rng.choice(["equal", "invvol"]),
               max_pos=rng.choice([3, 5, 8]), filt=rng.choice(FILTERS))
    if kind == "rule":
        for i in range(rng.choice([1, 1, 2])):
            p = _pick_lead(rng, REGISTRY, group_weights) if i == 0 else rng.choice(REGISTRY)
            g.conds.append((p.key, rng.choice([">", "<"]) if p.kind != "flag" else ">", rng.choice(_thresholds(p))))
        g.exit_opposite = rng.random() < 0.6
        g.time_stop = rng.choice(TIME_STOPS)
        g.atr_k = rng.choice(ATR_KS)
        g.trail = rng.choice(TRAILS)
        if not (g.exit_opposite or g.time_stop or g.atr_k or g.trail):
            g.time_stop = 10
    else:
        p = _pick_lead(rng, [q for q in REGISTRY if q.kind != "flag" and not q.market_wide], group_weights)
        g.rank_key, g.rank_dir = p.key, rng.choice([1, -1])
        g.rebalance = rng.choice(["weekly", "monthly"])
        if rng.random() < 0.4:
            q = rng.choice(REGISTRY)
            g.conds.append((q.key, ">" if q.kind == "flag" else rng.choice([">", "<"]), rng.choice(_thresholds(q))))
    return g


def mutate(g: Genome, rng: random.Random) -> Genome:
    m = copy.deepcopy(g)
    what = rng.choice(["cond", "thresh", "exit", "universe", "sizing", "filter"])
    if what in ("cond", "thresh") and m.conds:
        i = rng.randrange(len(m.conds))
        k, op, th = m.conds[i]
        if what == "cond":
            p = rng.choice(REGISTRY)
            m.conds[i] = (p.key, ">" if p.kind == "flag" else op, rng.choice(_thresholds(p)))
        else:
            m.conds[i] = (k, op, rng.choice(_thresholds(by_key(k))))
    elif what == "exit" and m.kind == "rule":
        m.time_stop, m.atr_k, m.trail = rng.choice(TIME_STOPS), rng.choice(ATR_KS), rng.choice(TRAILS)
        if not (m.exit_opposite or m.time_stop or m.atr_k or m.trail):
            m.time_stop = 10
    elif what == "universe":
        m.universe = rng.choice(list(UNIVERSES))
    elif what == "sizing":
        m.sizing, m.max_pos = rng.choice(["equal", "invvol"]), rng.choice([3, 5, 8])
    else:
        m.filt = rng.choice(FILTERS)
        if m.kind == "rank":
            m.rebalance = rng.choice(["weekly", "monthly"])
    return m


def crossover(a: Genome, b: Genome, rng: random.Random) -> Genome:
    c = copy.deepcopy(a)
    if a.kind == b.kind == "rule" and a.conds and b.conds:
        c.conds = [a.conds[0]] + ([b.conds[-1]] if rng.random() < 0.5 and b.conds[-1][0] != a.conds[0][0] else [])
    for attr in ("universe", "sizing", "max_pos", "filt", "time_stop", "atr_k", "trail"):
        if rng.random() < 0.5:
            setattr(c, attr, getattr(b, attr))
    if c.kind == "rule" and not (c.exit_opposite or c.time_stop or c.atr_k or c.trail):
        c.time_stop = 10
    return c


# ---- genome → strategy -----------------------------------------------------------------------
def _cond_frame(st: FeatureStore, key: str, op: str, th: float) -> pd.DataFrame:
    p = by_key(key)
    x = st.scaled(p) if p.kind == "z" else st.raw(p)
    return (x > th) if op == ">" else (x < th)


def _filter_series(md: MarketData, filt: str) -> pd.Series | None:
    if filt == "not_risk_off":
        return (regime_labels(md) != "RISK-OFF").astype(float)
    if filt == "bench_up":
        c = md.px("close")
        if "SPY" not in c:
            return None
        s = c["SPY"]
        return (s > s.rolling(200, min_periods=200).mean()).astype(float)
    return None


def _op_text(op: str) -> str:
    return "is above" if op == ">" else "is below"


# The side of a ranking each economic story supports: +1 the highest values, -1 the lowest (D-072).
RANK_SIDE = {MOM: 1, BRK: 1, VOL: -1, REV: -1}
AGAINST_USUAL = ("No established reason: it holds the opposite side from the one the usual research on this measure favours, "
                 "so treat it as a statistical pattern only.")


def describe_genome(g: Genome) -> tuple[str, str]:
    """(rules_text, hypothesis): auto-written, template-based (no LLM)."""
    def cond_txt(c):
        p = by_key(c[0])
        if p.kind == "flag":
            return f"{p.desc}" if c[1] == ">" else f"not {p.desc}"
        unit = " (z-score vs its last year)" if p.kind == "z" else ""
        return f"{p.desc}{unit} {_op_text(c[1])} {c[2]:g}"
    parts = []
    if g.kind == "rule":
        parts.append("ENTER when " + " AND ".join(cond_txt(c) for c in g.conds))
        ex = []
        if g.exit_opposite:
            ex.append("the first entry condition stops holding")
        if g.time_stop:
            ex.append(f"after {g.time_stop} days")
        if g.atr_k:
            ex.append(f"on a {g.atr_k:g}×ATR stop")
        if g.trail:
            ex.append(f"on a {int(g.trail * 100)}% trailing stop")
        parts.append("EXIT " + ", or ".join(ex) + ("; then wait for a fresh signal" if has_stop(g) else ""))
    else:
        p = by_key(g.rank_key)
        side = "highest" if g.rank_dir > 0 else "lowest"
        parts.append(f"RANK by {p.desc}; hold the {g.max_pos} {side}, rebalanced {g.rebalance}")
        if g.conds:
            parts.append("only if " + " AND ".join(cond_txt(c) for c in g.conds))
    ties = ", split further when more names qualify (all are held)" if shares_ties(g) else ""
    parts.append(f"UNIVERSE {g.universe}; SIZING {g.sizing}, {g.max_pos} slots{ties}")
    if g.filt != "none":
        parts.append({"not_risk_off": "FILTER stand aside in RISK-OFF regimes",
                      "bench_up": "FILTER only while SPY is above its 200-day average"}[g.filt])
    rules = "; ".join(parts) + "."
    why = []
    if g.kind == "rank":  # the ranking picks the names, so its reason comes first (the daily report shows only the first)
        lead = by_key(g.rank_key).intuition
        usual = RANK_SIDE.get(lead)
        why.append(AGAINST_USUAL if usual and g.rank_dir * usual < 0 else lead)
    for k in dict.fromkeys(c[0] for c in g.conds):
        why.append(by_key(k).intuition)
    if g.filt == "not_risk_off":
        why.append("Stepping aside in stressed regimes avoids the momentum crashes and correlation spikes that dominate drawdowns.")
    hyp = "Generated variant. " + rules + " Why it might work: " + " ".join(dict.fromkeys(why))
    return rules, hyp


class RejectedGenome(ValueError):
    """The genome's rules are not allowed (any more)."""


def genome_to_strategy(g: Genome, origin: str = "genetic", parent_id: str | None = None) -> Strategy:
    if g.kind == "rank" and by_key(g.rank_key).market_wide:
        raise RejectedGenome(f"{g.rank_key} is the same for every symbol, so it can't rank them (D-060)")
    rules, hyp = describe_genome(g)

    def fn(md: MarketData, st: FeatureStore, s: Strategy) -> pd.DataFrame:
        cols = s.symbols(md)
        if not cols:
            return pd.DataFrame(0.0, index=md.dates, columns=md.symbols)
        if g.kind == "rule":
            entry = None
            for c in g.conds:
                m = _cond_frame(st, *c)[cols]
                entry = m if entry is None else (entry & m)
            exit_ = ~_cond_frame(st, *g.conds[0])[cols] if g.exit_opposite else None
            held = hold_from_rules(md, cols, entry, exit_, time_stop=g.time_stop, atr_k=g.atr_k, trail_pct=g.trail)
            score = st.raw(by_key(g.conds[0][0]))[cols] * (1 if g.conds[0][1] == ">" else -1)
            w = size_positions(held, md, g.sizing, g.max_pos, score=score, share_ties=True)
        else:
            p = by_key(g.rank_key)
            sc = st.raw(p)[cols] * g.rank_dir
            held = sc.rank(axis=1, ascending=False, method="min") <= g.max_pos
            held &= sc.notna()
            for c in g.conds:
                held &= _cond_frame(st, *c)[cols].fillna(False)
            w = size_positions(held, md, g.sizing, g.max_pos, score=sc, share_ties=True)
            w = hold_between_rebalances(w, rebalance_mask(md.dates, g.rebalance))
        f = _filter_series(md, g.filt)
        if f is not None:
            w = w.mul(f.reindex(md.dates).fillna(0.0), axis=0)
        return w

    single = g.universe in ("us_stock", "ca_stock") and (g.kind == "rule" and (g.time_stop or 99) <= 10)
    return Strategy("generated", f"GEN {g.kind} {g.universe}", {"genome": g.__dict__}, list(UNIVERSES[g.universe]), fn,
                    hypothesis=hyp, exit_rules={"opposite": g.exit_opposite, "time_stop": g.time_stop, "atr_k": g.atr_k,
                                                "trail": g.trail}, origin=origin, parent_id=parent_id,
                    single_stock_short_horizon=single, rules_text=rules,
                    expected_hold_days=int(g.time_stop or (5 if g.rebalance == "weekly" else 21)))


# ---- trial log & evaluation ------------------------------------------------------------------
@dataclass
class Trial:
    trial_no: int
    strategy: Strategy
    origin: str
    is_sharpe: float
    is_trades: int
    fitness: float
    returns: pd.Series  # full-history net returns (OOS part used later)
    accepted: bool = False
    reject_reason: str = ""


class TrialLog:
    """Counts every backtest run during research (SPEC: count all trials for DSR)."""

    def __init__(self, start_count: int = 0) -> None:
        self.start = start_count
        self.trials: list[Trial] = []

    @property
    def total(self) -> int:
        return self.start + len(self.trials)

    def add(self, t: Trial) -> Trial:
        self.trials.append(t)
        return t


def evaluate_in_sample(s: Strategy, md: MarketData, st: FeatureStore, cm: CostModel, search_end: str,
                       capital: float) -> tuple[float, int, pd.Series]:
    w = s.generate_signals(md, st)
    res = run_backtest(md, w, cm, execution=s.execution, capital=capital)
    is_r = res.returns.loc[:search_end]
    tr = res.trades
    n_is = int((tr["entry"] <= pd.Timestamp(search_end)).sum()) if len(tr) else 0
    return sharpe(is_r), n_is, res.returns


def _max_abs_corr(r: pd.Series, others: list[pd.Series], end: str) -> float:
    if not others:
        return 0.0
    a = r.loc[:end]
    best = 0.0
    for o in others:
        c = a.corr(o.loc[:end])
        if np.isfinite(c):
            best = max(best, abs(c))
    return best


def genetic_search(md: MarketData, cm: CostModel, cfg: dict, log: TrialLog, budget: int | None = None,
                   store: FeatureStore | None = None, progress: Callable[[str], None] | None = None,
                   seed: int | None = None, seen_keys: set[str] | None = None,
                   group_weights: dict[str, float] | None = None) -> list[Trial]:
    """Evolve rule/rank genomes; returns the accepted (diverse, positive-fitness) elite.

    ``seen_keys``: genome hashes tested by earlier runs, skipped (not re-tested, not re-counted).
    ``group_weights``: scoreboard share per generator group, biasing which primitive leads new genomes."""
    gcfg, vcfg = cfg["generator"], cfg["validation"]
    budget = min(budget or gcfg["max_variants_per_night"], gcfg["max_variants_per_night"])
    rng = random.Random(gcfg["seed"] if seed is None else seed)
    st = store or FeatureStore(md)
    capital = cfg["capital"]["starting_usd"]
    seen: dict[str, Trial] = {}
    accepted: list[Trial] = []
    min_trades = gcfg.get("min_is_trades", 30)
    old = seen_keys or set()
    pop = [random_genome(rng, group_weights) for _ in range(gcfg["population"])]
    used = 0
    for gen in range(gcfg["generations"]):
        scored: list[tuple[float, Genome]] = []
        for g in pop:
            k = g.key()
            if k in seen:
                scored.append((seen[k].fitness, g))
                continue
            if old and genome_hash(g) in old:
                continue  # tested by an earlier run
            if used >= budget:
                break
            used += 1
            s = genome_to_strategy(g)
            try:
                sr, n_is, r = evaluate_in_sample(s, md, st, cm, vcfg["search_end"], capital)
            except Exception as exc:  # a broken genome is still a trial
                t = log.add(Trial(log.total + 1, s, "genetic", float("nan"), 0, -np.inf, pd.Series(dtype=float),
                                  reject_reason=f"error: {exc}"))
                seen[k] = t
                continue
            penalty = gcfg["diversity_penalty"] * _max_abs_corr(r, [a.returns for a in accepted], vcfg["search_end"])
            fit = (sr - penalty) if (n_is >= min_trades and np.isfinite(sr)) else -np.inf
            t = log.add(Trial(log.total + 1, s, "genetic", sr, n_is, fit, r))
            if not n_is >= min_trades:
                t.reject_reason = f"only {n_is} in-sample trades (< {min_trades})"
            seen[k] = t
            scored.append((fit, g))
        if progress:
            progress(f"generation {gen + 1}: evaluated {used}/{budget}")
        scored.sort(key=lambda x: x[0], reverse=True)
        # accept the best few of this generation if they add diversity
        for fit, g in scored[: max(3, len(scored) // 10)]:
            t = seen[g.key()]
            if fit > gcfg.get("min_is_fitness", 0.3) and not t.accepted:
                if _max_abs_corr(t.returns, [a.returns for a in accepted], vcfg["search_end"]) < cfg["validation"]["promotion"]["max_corr_with_live"]:
                    t.accepted = True
                    accepted.append(t)
        if used >= budget:
            break
        elite = [g for f, g in scored[: max(2, len(scored) // 4)] if np.isfinite(f)] or [random_genome(rng, group_weights)]
        nxt = list(elite)
        while len(nxt) < gcfg["population"]:
            r = rng.random()
            if r < gcfg["crossover_rate"] and len(elite) > 1:
                child = crossover(rng.choice(elite), rng.choice(elite), rng)
            else:
                child = copy.deepcopy(rng.choice(elite))
            if rng.random() < gcfg["mutation_rate"] or child.key() in seen:
                child = mutate(child, rng)
            if rng.random() < 0.1 or (old and genome_hash(child) in old):
                child = random_genome(rng, group_weights)
            nxt.append(child)
        pop = nxt
    for t in seen.values():
        if not t.accepted and not t.reject_reason:
            t.reject_reason = "not selected by the genetic search (lower in-sample fitness or redundant)"
    return accepted


# ---- Optuna over base families ---------------------------------------------------------------
def optuna_family(fam, universe: list[str], md: MarketData, cm: CostModel, cfg: dict, log: TrialLog,
                  store: FeatureStore | None = None, n_trials: int | None = None,
                  make: Callable[[dict, list[str]], Strategy] | None = None,
                  defaults: dict | None = None) -> list[Trial]:
    """TPE search over a family's categorical space, fitness = in-sample Sharpe (≤ search_end).

    Returns every trial of the family (for walk-forward re-optimisation and PBO).
    """
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    space = fam.space
    if not space:
        return []
    vcfg = cfg["validation"]
    st = store or FeatureStore(md)
    capital = cfg["capital"]["starting_usd"]
    n_trials = n_trials or cfg["generator"]["optuna_trials_per_family"]
    make = make or fam.make
    sampler = optuna.samplers.TPESampler(seed=cfg["generator"]["seed"])
    study = optuna.create_study(direction="maximize", sampler=sampler)
    out: list[Trial] = []
    cache: dict[str, Trial] = {}

    def objective(trial):
        p = dict(defaults or {})
        for k, choices in space.items():
            p[k] = trial.suggest_categorical(k, choices)
        if "fast" in p and "slow" in p and p["fast"] >= p["slow"]:
            raise optuna.TrialPruned()
        key = json.dumps(p, sort_keys=True)
        if key in cache:  # TPE repeats points in small spaces; don't double count
            return cache[key].is_sharpe
        s = make(p, list(universe))
        s.origin = "optuna"
        sr, n_is, r = evaluate_in_sample(s, md, st, cm, vcfg["search_end"], capital)
        t = log.add(Trial(log.total + 1, s, "optuna", sr, n_is, sr, r))
        cache[key] = t
        out.append(t)
        return sr if np.isfinite(sr) else -10.0

    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)
    return out
