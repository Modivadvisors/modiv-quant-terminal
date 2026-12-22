"""Keep the local trial ledger (trials/*.jsonl) and the permanent one in Supabase in step.

    python research/lab/ledger.py pull   # before testing: earlier trials count too
    python research/lab/ledger.py push   # after testing
    python research/lab/ledger.py show   # the latest trials and every exam
    python research/lab/ledger.py note "original research: ..."   # one line for the nightly report
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from datetime import UTC, datetime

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


def show(n: int = 60) -> None:
    def f(x, spec=".2f"):
        return format(x, spec) if isinstance(x, int | float) else "-"

    for r in reversed(_rest("GET", f"research_trials?select=id,at,who,name,result&order=id.desc&limit={n}")):
        v = r["result"]
        print(f"#{r['id']} {r['at'][:10]} {r['who']}/{r['name']}: Sharpe {f(v.get('sharpe'))}, 2x cost {f(v.get('sharpe_2x_cost'))}, "
              f"alpha t {f(v.get('alpha_t'))}, halves {v.get('sharpe_halves')}")
    for e in _rest("GET", "research_exams?select=name,at,result&order=at"):
        v = e["result"]
        print(f"EXAM {e['at'][:10]} {e['name']}: Sharpe {f(v.get('sharpe'))}, 2x cost {f(v.get('sharpe_2x_cost'))}, "
              f"max drawdown {f(v.get('max_dd'), '.1%')}, DSR {f(v.get('dsr_exam'))}")


def note(msg: str) -> None:
    if not msg.startswith("original research:"):
        raise SystemExit("the note starts with 'original research:'")
    _rest("POST", "events_log", headers={"Prefer": "return=minimal"},
          json={"ts": datetime.now(UTC).isoformat(), "level": "INFO", "category": "research", "message": msg[:1000]})


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "show":
        show()
    elif cmd == "note":
        note(os.environ.get("LAB_NOTE") or sys.argv[2])
    else:
        print(cmd, {"push": push, "pull": pull}[cmd](), "trials")
