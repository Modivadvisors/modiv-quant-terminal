"""Keep the local trial ledger (trials/*.jsonl) and the permanent one in Supabase in step.

    python research/lab/ledger.py pull   # before testing: earlier trials count too
    python research/lab/ledger.py push   # after testing
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys

import requests
from lab import TRIALS


def _rest(method: str, path: str, **kw):
    key = os.environ["SUPABASE_SERVICE_KEY"]
    h = {"apikey": key, "Content-Type": "application/json", **kw.pop("headers", {})}
    if key.startswith("eyJ"):  # legacy JWT keys also go in the Authorization header
        h["Authorization"] = f"Bearer {key}"
    r = requests.request(method, f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/{path}", headers=h, timeout=60, **kw)
    if not r.ok:
        raise RuntimeError(f"{method} {path.split('?')[0]}: {r.status_code} {r.text[:300]}")
    return r.json() if r.text else None


def clean(x):
    """JSON has no NaN or infinity."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return None if isinstance(x, float) and not math.isfinite(x) else x


def uid(row: dict) -> str:
    if "uid" in row:
        return row["uid"]
    keep = {k: v for k, v in clean(row).items() if k != "n"}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:32]


def local() -> list[dict]:
    return [json.loads(x) for f in sorted(TRIALS.glob("*.jsonl")) for x in open(f)]


def push() -> int:
    rows = [{"uid": uid(r), "at": r["at"], "who": r["who"], "name": r["name"], "hypothesis": r.get("hypothesis"),
             "result": clean({k: v for k, v in r.items() if k not in ("n", "at", "who", "name", "hypothesis")})}
            for r in local() if "uid" not in r]
    for i in range(0, len(rows), 200):
        _rest("POST", "research_trials?on_conflict=uid", json=rows[i:i + 200],
              headers={"Prefer": "resolution=ignore-duplicates,return=minimal"})
    return len(rows)


def pull() -> int:
    have, new, off = {uid(r) for r in local()}, [], 0
    while True:
        page = _rest("GET", f"research_trials?select=uid,at,who,name,hypothesis,result&order=id&limit=1000&offset={off}")
        new += [p for p in page if p["uid"] not in have]
        off += len(page)
        if len(page) < 1000:
            break
    TRIALS.mkdir(exist_ok=True)
    # one file for everything that came from the database; rewritten whole, so uids stay stable
    known = {}
    f = TRIALS / "_remote.jsonl"
    if f.exists():
        known = {json.loads(x)["uid"]: x.rstrip("\n") for x in open(f)}
    for p in new:
        known.setdefault(p["uid"], json.dumps({"uid": p["uid"], "at": p["at"], "who": p["who"], "name": p["name"],
                                               "hypothesis": p["hypothesis"], **p["result"]}))
    f.write_text("".join(x + "\n" for x in known.values()))
    return off


if __name__ == "__main__":
    print(sys.argv[1], {"push": push, "pull": pull}[sys.argv[1]](), "trials")
