"""Shared job plumbing: context, run rows, events sink, heartbeat, Actions-minutes logging."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field

import pandas as pd

from quant.config import Secrets, load_config, load_universe
from quant.db.client import BaseDB, MemoryDB, connect
from quant.log import StructuredLogger, get_logger


@dataclass
class Ctx:
    cfg: dict
    secrets: Secrets
    db: BaseDB
    log: StructuredLogger
    run_id: str
    run_type: str
    now: pd.Timestamp
    dry: bool
    started: float = field(default_factory=time.time)
    universe: list[dict] = field(default_factory=list)

    @property
    def meta(self) -> pd.DataFrame:
        return pd.DataFrame(self.universe).set_index("symbol")


def git_sha() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:12]
    try:
        return subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def slot_run_id(prefix: str, now: pd.Timestamp, minutes: int = 15) -> str:
    """Deterministic per schedule slot, so a GitHub re-run of the same slot reuses the run id and
    therefore the same client order ids: Alpaca then refuses to double-order."""
    t = pd.Timestamp(now).tz_convert("UTC").floor(f"{minutes}min")
    return f"{prefix}{t.strftime('%Y%m%d%H%M')}"


def make_ctx(run_type: str, prefix: str, dry: bool = False, now: pd.Timestamp | None = None,
             db: BaseDB | None = None, run_id: str | None = None) -> Ctx:
    cfg = load_config()
    sec = Secrets.from_env()
    log = get_logger()
    log.set_secrets(sec.secret_values())
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    db = db or connect(sec, dry=dry)
    rid = run_id or slot_run_id(prefix, now)
    if os.environ.get("GITHUB_RUN_ATTEMPT", "1") != "1" and run_type != "trade":
        rid = f"{rid}-a{os.environ['GITHUB_RUN_ATTEMPT']}"
    log.run_id = rid

    def sink(rec: dict) -> None:
        db.insert("events_log", {"ts": rec["ts"], "run_id": rec["run_id"], "level": rec["level"],
                                 "category": rec["category"], "message": rec["message"], "payload": rec["payload"]})

    log.sink = sink
    ctx = Ctx(cfg, sec, db, log, rid, run_type, now, dry, universe=load_universe())
    db.upsert("runs", {"run_id": rid, "type": run_type, "started_at": now, "status": "running", "git_sha": git_sha(),
                       "dry": dry, "github_run_id": os.environ.get("GITHUB_RUN_ID")}, "run_id")
    return ctx


def finish(ctx: Ctx, status: str, error: str | None = None, summary: dict | None = None) -> None:
    minutes = (time.time() - ctx.started) / 60.0
    ctx.db.upsert("runs", {"run_id": ctx.run_id, "type": ctx.run_type, "finished_at": pd.Timestamp.now(tz="UTC"),
                           "status": status, "minutes_used": round(minutes, 3), "error": error,
                           "summary": summary or {}}, "run_id")
    heartbeat(ctx, ctx.run_type)
    log_actions_minutes(ctx, minutes)


def heartbeat(ctx: Ctx, component: str) -> None:
    ctx.db.insert("heartbeats", {"ts": pd.Timestamp.now(tz="UTC"), "component": component, "run_id": ctx.run_id})


def log_actions_minutes(ctx: Ctx, minutes: float) -> None:
    """GitHub bills each job rounded up to the whole minute; track that per month and project it."""
    if ctx.dry or isinstance(ctx.db, MemoryDB) and not os.environ.get("GITHUB_ACTIONS"):
        return
    billed = float(max(1, int(minutes) + (minutes % 1 > 0)))
    month = pd.Timestamp.now(tz="UTC").strftime("%Y-%m")
    rows = ctx.db.select("actions_usage", eq={"month": month}, limit=1)
    used = float(rows[0]["minutes_used"]) if rows else 0.0
    used += billed
    now = pd.Timestamp.now(tz="UTC")
    days_in_month = now.days_in_month
    elapsed = (now.day - 1) + now.hour / 24 + now.minute / 1440
    projected = used / max(elapsed, 0.5) * days_in_month
    ctx.db.upsert("actions_usage", {"month": month, "minutes_used": used, "projected": round(projected, 1),
                                    "updated_at": now}, "month")


def research_depth(ctx: Ctx) -> float:
    """Fraction of normal research depth allowed by the Actions-minutes budget (SPEC §9.3)."""
    a = ctx.cfg["actions"]
    month = pd.Timestamp.now(tz="UTC").strftime("%Y-%m")
    rows = ctx.db.select("actions_usage", eq={"month": month}, limit=1)
    if not rows:
        return 1.0
    proj = float(rows[0].get("projected") or 0.0)
    if proj <= a["target_minutes"]:
        return 1.0
    return max(a["research_depth_floor"], a["target_minutes"] / proj)


def settings(ctx: Ctx) -> dict:
    rows = ctx.db.select("settings")
    out = {r["key"]: r["value"] for r in rows}
    out.setdefault("TRADING_ENABLED", True)
    return out


def live_usdcad(ctx: Ctx, md=None) -> tuple[float, str]:
    """USDCAD for conversions: BoC Valet (official, daily) first, then yfinance CAD=X."""
    from quant.data.macro import boc_usdcad_latest

    for src in ctx.cfg["fx"]["source_priority"]:
        try:
            if src == "boc":
                v, d = boc_usdcad_latest()
                return float(v), f"boc:{d.date()}"
            if src == "yfinance":
                from quant.data import yahoo

                q = yahoo.latest_quotes(["CAD=X"])
                if "CAD=X" in q.index:
                    return float(q.loc["CAD=X", "last"]), "yfinance:CAD=X"
        except Exception as exc:
            ctx.log.warn("fx", f"USDCAD source {src} failed", error=str(exc))
    if md is not None and "CAD=X" in md.aux:
        return float(md.aux["CAD=X"].dropna().iloc[-1]), "panel:CAD=X"
    raise RuntimeError("no USDCAD rate available")
