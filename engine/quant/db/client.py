"""Database access (SPEC §10): Supabase PostgREST over plain ``requests``, plus an in-memory twin.

Only server-side code uses this, authenticated with the service-role key (never shipped to a
browser). Both backends share one small interface so jobs can run against ``MemoryDB`` in tests and
in ``make trade-dry`` without touching the real database:

    insert(table, rows)                       upsert(table, rows, on_conflict)
    select(table, eq={...}, order=, limit=)   update(table, values, eq={...})
    get_setting(key, default)                 set_setting(key, value)

PostgREST details checked against the Supabase docs (research/NOTES.md): filters are
``col=eq.value``, upserts use ``Prefer: resolution=merge-duplicates`` with ``?on_conflict=cols``,
and ``Prefer: return=minimal`` skips echoing rows back.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import time
from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd
import requests


def _jsonable(x: Any) -> Any:
    """Make numpy/pandas values JSON-safe (NaN/inf → null, timestamps → ISO 8601 UTC)."""
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (pd.Timestamp, dt.datetime)):
        t = pd.Timestamp(x)
        if t.tzinfo is None:
            t = t.tz_localize("UTC")
        return t.isoformat()
    if isinstance(x, dt.date):
        return x.isoformat()
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        f = float(x)
        return f if math.isfinite(f) else None
    if x is pd.NaT:
        return None
    return x


class DBError(RuntimeError):
    pass


class BaseDB:
    def insert(self, table: str, rows: list[dict] | dict) -> None:
        raise NotImplementedError

    def upsert(self, table: str, rows: list[dict] | dict, on_conflict: str) -> None:
        raise NotImplementedError

    def select(self, table: str, eq: dict | None = None, order: str | None = None, limit: int | None = None,
               columns: str = "*", gte: dict | None = None) -> list[dict]:
        raise NotImplementedError

    def update(self, table: str, values: dict, eq: dict) -> None:
        raise NotImplementedError

    def delete(self, table: str, eq: dict) -> None:
        raise NotImplementedError

    # settings helpers ---------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        rows = self.select("settings", eq={"key": key}, limit=1)
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: Any) -> None:
        self.upsert("settings", {"key": key, "value": value, "updated_at": pd.Timestamp.now(tz="UTC")}, "key")


class PostgrestDB(BaseDB):
    def __init__(self, url: str, service_key: str, timeout: float = 30.0, retries: int = 3) -> None:
        if not url or not service_key:
            raise DBError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required")
        self.base = url.rstrip("/") + "/rest/v1"
        self.s = requests.Session()
        self.s.headers.update({"apikey": service_key, "Authorization": f"Bearer {service_key}",
                               "Content-Type": "application/json"})
        self.timeout, self.retries = timeout, retries

    def _req(self, method: str, table: str, params: dict | None = None, body: Any = None,
             prefer: str | None = None) -> Any:
        headers = {"Prefer": prefer} if prefer else {}
        data = json.dumps(_jsonable(body)) if body is not None else None
        last = None
        for attempt in range(self.retries):
            try:
                r = self.s.request(method, f"{self.base}/{table}", params=params, data=data, headers=headers,
                                   timeout=self.timeout)
            except requests.RequestException as exc:
                last = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 500 or r.status_code == 429:
                last = DBError(f"{method} {table}: HTTP {r.status_code}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                # PostgREST error bodies carry the SQL error message, never secrets
                raise DBError(f"{method} {table}: HTTP {r.status_code} {r.text[:300]}")
            return r.json() if r.content and method == "GET" else None
        raise DBError(f"{method} {table} failed after {self.retries} attempts: {last}")

    @staticmethod
    def _filters(eq: dict | None, gte: dict | None = None) -> dict:
        p = {}
        for k, v in (eq or {}).items():
            if isinstance(v, (list, tuple, set)):  # membership: PostgREST in.(…), values double-quoted
                vals = ",".join('"' + str(_jsonable(x)).replace('"', '\\"') + '"' for x in sorted(v, key=str))
                p[k] = f"in.({vals})"
                continue
            v = _jsonable(v)
            p[k] = "is.null" if v is None else f"eq.{str(v).lower() if isinstance(v, bool) else v}"
        for k, v in (gte or {}).items():
            p[k] = f"gte.{_jsonable(v)}"
        return p

    @staticmethod
    def _batches(rows, size: int = 500):
        """PostgREST rejects a bulk body whose objects don't all have the same keys (PGRST102), so
        rows are grouped by key set (order kept within a group), then chunked."""
        rows = rows if isinstance(rows, list) else [rows]
        groups: dict[tuple, list] = {}
        for r in rows:
            groups.setdefault(tuple(sorted(r)), []).append(r)
        for g in groups.values():
            for i in range(0, len(g), size):
                yield g[i:i + size]

    def insert(self, table, rows):
        for b in self._batches(rows):
            self._req("POST", table, body=b, prefer="return=minimal")

    def upsert(self, table, rows, on_conflict):
        for b in self._batches(rows):
            self._req("POST", table, params={"on_conflict": on_conflict}, body=b,
                      prefer="resolution=merge-duplicates,return=minimal")

    PAGE = 1000  # Supabase's default PostgREST max-rows: larger results are cut off silently, so page

    def select(self, table, eq=None, order=None, limit=None, columns="*", gte=None):
        p = {"select": columns, **self._filters(eq, gte)}
        if order:
            p["order"] = order
        if limit and limit <= self.PAGE:
            p["limit"] = str(limit)
            return self._req("GET", table, params=p) or []
        out: list[dict] = []
        while True:
            want = self.PAGE if not limit else min(self.PAGE, limit - len(out))
            rows = self._req("GET", table, params={**p, "limit": str(want), "offset": str(len(out))}) or []
            out.extend(rows)
            if len(rows) < want or (limit and len(out) >= limit):
                return out

    def update(self, table, values, eq):
        self._req("PATCH", table, params=self._filters(eq), body=values, prefer="return=minimal")

    def delete(self, table, eq):
        self._req("DELETE", table, params=self._filters(eq), prefer="return=minimal")


class MemoryDB(BaseDB):
    """Dict-of-lists twin of the schema for tests and dry runs (no constraints beyond upsert keys)."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = defaultdict(list)

    def insert(self, table, rows):
        rows = rows if isinstance(rows, list) else [rows]
        self.tables[table].extend(_jsonable(r) for r in rows)

    def upsert(self, table, rows, on_conflict):
        keys = [k.strip() for k in on_conflict.split(",")]
        rows = rows if isinstance(rows, list) else [rows]
        for r in rows:
            r = _jsonable(r)
            for existing in self.tables[table]:
                if all(existing.get(k) == r.get(k) for k in keys):
                    existing.update(r)
                    break
            else:
                self.tables[table].append(r)

    def select(self, table, eq=None, order=None, limit=None, columns="*", gte=None):
        eq = eq or {}
        sets = {k: {_jsonable(x) for x in v} for k, v in eq.items() if isinstance(v, (list, tuple, set))}
        eq = _jsonable({k: v for k, v in eq.items() if k not in sets})
        out = [r for r in self.tables[table] if all(r.get(k) == v for k, v in eq.items())
               and all(r.get(k) in v for k, v in sets.items())]
        for k, v in _jsonable(gte or {}).items():
            out = [r for r in out if r.get(k) is not None and r[k] >= v]
        if order:
            for part in reversed(order.split(",")):
                col, _, direction = part.partition(".")
                out.sort(key=lambda r, c=col: (r.get(c) is None, r.get(c)), reverse=direction.startswith("desc"))
        return [dict(r) for r in (out[:limit] if limit else out)]

    def update(self, table, values, eq):
        for r in self.tables[table]:
            if all(r.get(k) == v for k, v in _jsonable(eq).items()):
                r.update(_jsonable(values))

    def delete(self, table, eq):
        self.tables[table] = [r for r in self.tables[table] if not all(r.get(k) == v for k, v in _jsonable(eq).items())]


def connect(secrets, dry: bool = False) -> BaseDB:
    if dry or not secrets.has_db:
        return MemoryDB()
    return PostgrestDB(secrets.supabase_url, secrets.supabase_service_key)
