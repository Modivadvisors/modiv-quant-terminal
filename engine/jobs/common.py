"""Shared job plumbing: context, run rows, events sink, heartbeat, Actions-minutes logging."""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant.allocator.lifecycle import CAPITAL, first_capital_mark
from quant.config import Secrets, load_config, load_universe
from quant.db.client import BaseDB, connect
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


def heartbeat(ctx: Ctx, component: str) -> None:
    ctx.db.insert("heartbeats", {"ts": pd.Timestamp.now(tz="UTC"), "component": component, "run_id": ctx.run_id})


def log_actions_minutes(db: BaseDB, minutes: float, now: pd.Timestamp | None = None) -> dict:
    """GitHub bills each job rounded up to the whole minute; add one job to this month's total and
    project the month linearly. Called once per workflow job by ``python -m jobs.log_minutes``."""
    billed = float(max(1, int(minutes) + (minutes % 1 > 0)))
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    month = now.strftime("%Y-%m")
    rows = db.select("actions_usage", eq={"month": month}, limit=1)
    used = (float(rows[0]["minutes_used"]) if rows else 0.0) + billed
    elapsed = (now.day - 1) + now.hour / 24 + now.minute / 1440
    projected = used / max(elapsed, 0.5) * now.days_in_month
    row = {"month": month, "minutes_used": used, "projected": round(projected, 1), "updated_at": now}
    db.upsert("actions_usage", row, "month")
    return row


def repo_is_public() -> bool:
    """True when the workflow told us the repository is public (REPO_PRIVATE=false). Standard
    GitHub-hosted runner minutes are free for public repositories, so no budget applies there."""
    return os.environ.get("REPO_PRIVATE", "").strip().lower() == "false"


def research_depth(ctx: Ctx) -> float:
    """Fraction of normal research depth allowed by the Actions-minutes budget (SPEC §9.3).
    Unknown visibility is treated as private (the cautious case)."""
    if repo_is_public():
        return 1.0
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


def forward_returns(db: BaseDB, cfg: dict, sid: str) -> pd.Series:
    """A strategy's daily returns on live prices (shadow or capital), from its virtual-book equity rows:
    daily P&L change ÷ the capital it traded on (its allocation; shadow books trade a notional of
    starting capital × max weight per strategy). P&L from a trading pause is left out (D-051). Indexed by
    New York session date."""
    df = _strategy_marks(db, cfg, sid)
    if df.empty:
        return pd.Series(dtype=float)
    daily, base = _daily_marks(df, cfg)
    return (pd.to_numeric(daily["equity_usd"]).diff() / base.shift(1).fillna(base)).dropna()


def capital_returns(db: BaseDB, cfg: dict, sid: str, status_row: dict) -> pd.Series | None:
    """``forward_returns`` of a capital holder without its earlier simulated shadow P&L (D-068): counted from its
    first mark with capital. On the day it got capital only the moves after that mark count; with no later mark
    that day, the record starts the next session. None if it didn't come from shadow (nothing to leave out)."""
    if status_row.get("status") not in CAPITAL or status_row.get("previous") in CAPITAL or not status_row.get("since"):
        return None
    df = _strategy_marks(db, cfg, sid)
    if df.empty or "alloc_usd" not in df:
        return None
    k = first_capital_mark(df["ts"], df["alloc_usd"], status_row["since"])
    if k == 0:
        return None
    df = df.iloc[k:]
    if df.empty:
        return pd.Series(dtype=float)
    daily, base = _daily_marks(df, cfg)
    eq = pd.to_numeric(daily["equity_usd"])
    r = eq.diff() / base.shift(1).fillna(base)
    r.iloc[0] = (eq.iloc[0] - float(df["equity_usd"].iloc[0])) / base.iloc[0]
    return r.iloc[1:] if int((df["d"] == daily.index[0]).sum()) == 1 else r


def _strategy_marks(db: BaseDB, cfg: dict, sid: str) -> pd.DataFrame:
    rows = db.select("equity_curve", eq={"scope": f"strategy:{sid}"}, order="ts.asc",
                     columns="ts,equity_usd,alloc_usd")
    if not rows:
        return pd.DataFrame()
    from jobs.window import exclude_pause_pnl, excluded_pauses

    df = exclude_pause_pnl(pd.DataFrame(rows), excluded_pauses(cfg, db))
    df["d"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    return df


def _daily_marks(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.Series]:
    """(last mark of each session, the capital it traded on)."""
    daily = df.groupby("d").last()
    notional = cfg["capital"]["starting_usd"] * cfg["allocator"]["max_weight_per_strategy"]
    base = pd.to_numeric(daily.get("alloc_usd"), errors="coerce").replace(0, np.nan).fillna(notional) \
        if "alloc_usd" in daily else pd.Series(notional, index=daily.index)
    return daily, base
