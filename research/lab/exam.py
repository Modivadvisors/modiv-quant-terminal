"""The sealed exam: each finalist gets one run on 2024-2026, data no researcher has looked at.

    python research/lab/exam.py check <name>    # look-ahead audit on dev data (repeatable)
    python research/lab/exam.py sit <name>      # the one exam attempt, recorded in the database (research_exams) and exam_log.jsonl

A finalist is ``finalists/<name>.py`` with ``HYPOTHESIS``, ``EXECUTION`` and ``weights(d) -> DataFrame``. All
parameters are frozen in the file. Changing the file after the exam does not buy a second attempt.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import time

import numpy as np
import pandas as pd
from lab import HERE, Data, load, simulate, summarize

LOG = HERE / "exam_log.jsonl"
EXAM_START = "2024-01-01"
FRAMES = ("open", "high", "low", "close", "volume", "vwap", "trades", "adv", "rank", "member")


def _load(name: str):
    p = HERE / "finalists" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, hashlib.sha256(p.read_bytes()).hexdigest()[:16]


class Truncated(Data):
    """The same data, ending at ``end``: what the strategy could really have seen that evening."""

    def __init__(self, base: Data, end: pd.Timestamp) -> None:
        super().__init__(base.split)
        for f in FRAMES:
            self.__dict__[f] = getattr(base, f).loc[:end]
        self.__dict__["meta"] = base.meta


def check(m, d: Data, n: int = 6, seed: int = 7) -> float:
    """Largest weight difference between the full run and runs that stop at random dates. Should be ~0.

    Half the dates come from days when the full run holds something, so a calendar strategy that is flat most
    of the month can't pass without being tested; the rest are drawn from all days (a leak can also hide a trade)."""
    full = m.weights(d).reindex(d.close.index).fillna(0.0)
    rng, days = np.random.default_rng(seed), np.arange(min(600, len(d.close) // 2), len(d.close) - 5)
    active = days[full.abs().sum(axis=1).to_numpy()[days] > 0]
    if len(active) < n:
        raise SystemExit("FAILED: the strategy holds almost nothing, so it can't be audited")
    pick = {*rng.choice(active, n // 2, replace=False), *rng.choice(days, n - n // 2, replace=False)}
    worst = 0.0
    for i in sorted(pick):
        t = d.close.index[i]
        cut = m.weights(Truncated(d, t)).reindex(columns=full.columns).fillna(0.0)
        if t not in cut.index:
            raise SystemExit(f"FAILED: no weights on {t.date()} when the data ends there")
        worst = max(worst, float((cut.loc[t] - full.loc[t]).abs().max()))
    return worst


def main() -> None:
    cmd, name = sys.argv[1], sys.argv[2]
    m, sha = _load(name)
    leak = check(m, load())
    print(f"look-ahead audit: largest weight change when the future is removed = {leak:.2e}")
    if leak > 1e-6:
        raise SystemExit("FAILED: the weights use future data")
    if cmd != "sit":
        return
    import ledger

    past = ledger._rest("GET", "research_exams?select=name,sha,at,result&order=at")
    seen = [p for p in past if name == p["name"] or sha == p["sha"]]
    if seen:
        raise SystemExit(f"{name} already sat the exam: {seen[0]['result']}")
    ledger.pull()
    from quant.validation.dsr import deflated_sharpe
    from quant.validation.metrics import skew_kurt

    trials = ledger.local()
    d = Data("exam")
    s = simulate(m.weights(d), d, m.EXECUTION)
    dev, ex = s.loc[:"2023-12-31"], s.loc[EXAM_START:]
    r = summarize(ex, d)
    sk, ku = skew_kurt(ex["net"])
    full = [t["sharpe"] for t in trials if t.get("sharpe") and t.get("days", 0) > 250]  # not the diagnostic rows
    v = float(np.nanvar(full)) if len(full) > 2 else 0.25
    n_trials = sum(int(t.get("looks") or 1) for t in trials)  # one row can cover many comparisons
    # the exam itself is untouched, so its multiple-testing penalty is the number of finalists who sat it
    r["dsr_exam"] = deflated_sharpe(r["sharpe"], len(ex), len(past) + 1, v, sk, ku)["dsr"]
    r["dsr_dev_all_trials"] = deflated_sharpe(summarize(dev, d)["sharpe"], len(dev), n_trials, v, *skew_kurt(dev["net"]))["dsr"]
    row = {"name": name, "sha": sha, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "hypothesis": m.HYPOTHESIS,
           "trials_so_far": n_trials, "result": r}
    # the database accepts one row per name, so this is the moment the attempt is used up
    ledger._rest("POST", "research_exams", headers={"Prefer": "return=minimal"},
                 json={"name": name, "sha": sha, "hypothesis": m.HYPOTHESIS,
                       "result": ledger.clean(json.loads(json.dumps({**r, "trials_so_far": n_trials}, default=float)))})
    with open(LOG, "a") as f:
        f.write(json.dumps(row, default=float) + "\n")
    print(json.dumps(r, indent=1, default=float))


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1] / "engine"))
    main()
