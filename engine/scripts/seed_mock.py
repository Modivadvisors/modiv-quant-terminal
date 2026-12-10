"""Seed the dashboard's mock database (web/lib/mock-data.json) by running the real engine offline.

Uses the same pieces as the job tests: MemoryDB, FakeAlpaca, the TSX simulator and a synthetic price
panel, so every mock row has exactly the shape a real run writes. One small research run (Day 0), then
three simulated live days of 15-minute trade slots with random-walk prices, nightly research/reports,
and synthetic monitor snapshots (index/futures/rates/FX levels are made up and labelled source=mock).

    python scripts/seed_mock.py            # writes ../web/lib/mock-data.json

No network, no broker, no secrets.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from test_strategies import real_meta_market  # noqa: E402

import jobs.market_snapshot as snap  # noqa: E402
from jobs import research_run, trade_run  # noqa: E402
from jobs.common import log_actions_minutes, make_ctx  # noqa: E402
from jobs.fakes import FakeAlpaca  # noqa: E402
from jobs.trade_run import Deps  # noqa: E402
from quant.db.client import MemoryDB  # noqa: E402

OUT = ROOT.parent / "web" / "lib" / "mock-data.json"
DAYS = ["2026-12-14", "2026-12-15", "2026-12-16"]
SLOTS = [f"{h:02d}:{m:02d}" for h in range(14, 21) for m in (7, 22, 37, 52)] + ["21:07"]

LEVELS = {"^GSPC": 6850, "^IXIC": 23400, "^DJI": 48100, "^RUT": 2480, "^GSPTSE": 30900, "^VIX9D": 14.2,
          "^VIX": 15.6, "^VIX3M": 17.4, "^VIX6M": 18.6, "ES=F": 6875, "NQ=F": 25600, "YM=F": 48300,
          "RTY=F": 2490, "CL=F": 61.5, "BZ=F": 65.2, "NG=F": 4.1, "GC=F": 4210, "SI=F": 58.3, "HG=F": 5.2,
          "^IRX": 3.62, "^FVX": 3.71, "^TNX": 4.12, "^TYX": 4.71, "CAD=X": 1.385, "DX-Y.NYB": 98.9,
          "EURUSD=X": 1.165, "JPY=X": 155.2}


class World:
    def __init__(self, md, rng):
        self.md, self.rng = md, rng
        self.last = {s: float(md.close[s].dropna().iloc[-1]) for s in md.symbols}
        self.alpaca = FakeAlpaca(100_000.0, {s: p for s, p in self.last.items() if not s.endswith(".TO")})
        self.now = None
        mon = {s: LEVELS.get(s, 100.0) for s in LEVELS}
        for s in ("XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "XLRE", "XLC",
                  "XFN.TO", "XEG.TO", "XMA.TO", "XGD.TO", "XIT.TO", "XRE.TO", "XUT.TO", "XST.TO"):
            mon[s] = float(rng.uniform(25, 250))
        self.mon, self.mon_prev = mon, dict(mon)

    def step(self):
        common = self.rng.normal(0.0002, 0.0012)
        for s in self.last:
            self.last[s] *= math.exp(common + self.rng.normal(0, 0.0015))
        for s in self.mon:
            vol = 0.004 if s.startswith("^VIX") else 0.0012
            self.mon[s] *= math.exp(self.rng.normal(0, vol) + (common if not s.startswith("^VIX") else -3 * common))
        self.alpaca.prices.update({s: p for s, p in self.last.items() if not s.endswith(".TO")})

    def quotes(self, symbols, lag):
        rows = {s: {"last": self.last[s], "quote_ts": self.now - pd.Timedelta(minutes=lag)} for s in symbols if s in self.last}
        return pd.DataFrame.from_dict(rows, orient="index", columns=["last", "quote_ts"])

    def deps(self):
        return Deps(self.alpaca, lambda: self.md, lambda s: self.quotes(s, 1), lambda s: self.quotes(s, 16),
                    lambda s, n: pd.DataFrame(), lambda: (1.385, "mock"), lambda s: {}, self.official)

    def official(self, symbols):
        """Official TSX open/close for today's session: the current simulated price (stands in for Yahoo's daily bar)."""
        day = self.now.tz_convert("America/Toronto").tz_localize(None).normalize()
        return pd.DataFrame([{"date": day, "symbol": s, "open": self.last[s], "close": self.last[s]}
                             for s in symbols if s in self.last])

    def monitor(self, ctx):
        rows = [{"ts": ctx.now, "symbol": s, "last": round(v, 4), "change_pct": v / self.mon_prev[s] - 1, "volume": None,
                 "source": "mock", "quote_ts": ctx.now - pd.Timedelta(minutes=15 if s.endswith(".TO") or "GSPTSE" in s else 1),
                 "delayed": s.endswith(".TO") or "GSPTSE" in s} for s, v in self.mon.items()]
        ctx.db.insert("market_snapshots", rows)
        return len(rows)


def panel():
    md = real_meta_market(n_days=700, seed=21)
    idx = pd.bdate_range(end="2026-12-11", periods=len(md.dates))
    for f in ("open", "high", "low", "close", "volume", "close_raw", "aux", "macro"):
        getattr(md, f).index = idx
    md._px_cache.clear()
    return md


def fix_times(db: MemoryDB) -> None:
    """Jobs stamp heartbeats/log lines with the wall clock; move them onto each run's simulated time."""
    runs = {r["run_id"]: r for r in db.tables["runs"]}
    rng = np.random.default_rng(3)
    for r in runs.values():
        start = pd.Timestamp(r["started_at"])
        mins = float(rng.uniform(1.2, 2.6) if r["type"] == "trade" else rng.uniform(14, 30))
        r["minutes_used"] = round(mins, 3)
        r["finished_at"] = (start + pd.Timedelta(minutes=mins)).isoformat()
    for t in ("heartbeats", "events_log"):
        for row in db.tables[t]:
            if row.get("run_id") in runs:
                row["ts"] = runs[row["run_id"]]["finished_at"] if t == "heartbeats" else runs[row["run_id"]]["started_at"]


def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, pd.Timestamp):
        return v.isoformat()
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def main() -> int:
    rng = np.random.default_rng(7)
    md = panel()
    db = MemoryDB()
    for k, v in {"TRADING_ENABLED": True, "test_start_date": "2026-12-14", "test_trading_days": 5,
                 "sleeve_targets": {"US": 0.7, "CA": 0.3}}.items():
        db.set_setting(k, v)
    w = World(md, rng)
    snap.monitor_snapshot = w.monitor  # trade_run imports it lazily from this module
    import jobs.trade_run as tr_mod

    if hasattr(tr_mod, "monitor_snapshot"):
        tr_mod.monitor_snapshot = w.monitor

    def research(at: str, budget: int):
        ctx = make_ctx("research", "R", dry=True, now=pd.Timestamp(at, tz="UTC"), db=db)
        out = research_run.run(ctx, budget=budget, optuna_trials=2, md=md, bars15=None)
        log_actions_minutes(db, float(rng.uniform(14, 30)), ctx.now)
        print("research", at, {k: out.get(k) for k in ("candidates", "n_trials_total")}, flush=True)

    def lab(at: str, budget: int):
        ctx = make_ctx("lab", "L", dry=True, now=pd.Timestamp(at, tz="UTC"), db=db)
        out = research_run.run(ctx, budget=budget, md=md, bars15=None, lab=True)
        log_actions_minutes(db, float(rng.uniform(4, 9)), ctx.now)
        print("lab", at, {k: out.get(k) for k in ("candidates", "screened", "n_trials_total")}, flush=True)

    research("2026-12-12 15:13", 24)
    lab("2026-12-13 16:43", 16)
    for day in DAYS:
        for slot in SLOTS:
            now = pd.Timestamp(f"{day} {slot}", tz="UTC")
            w.now = now
            w.step()
            if slot in ("14:37", "21:07"):  # opening / closing auction for opg / cls orders
                w.alpaca.auction(dict(w.alpaca.prices))
            ctx = make_ctx("trade", "T", dry=True, now=now, db=db)
            try:
                out = trade_run.run(ctx, w.deps())
            except Exception as exc:  # keep seeding; the LOG panel shows it
                ctx.log.error("trade", f"seed run failed: {exc}")
                out = {"status": "error"}
            db.upsert("runs", {"run_id": ctx.run_id, "status": out.get("status", "ok"), "summary": clean(out)}, "run_id")
            log_actions_minutes(db, float(rng.uniform(1.2, 2.6)), now)
        w.mon_prev = dict(w.mon)
        if day != DAYS[-1]:
            research(f"{day} 22:13", 10)
            lab(f"{day} 19:43", 12)
        print("day", day, "orders", len(db.tables["orders"]), flush=True)
    fix_times(db)
    tables = {t: clean(rows) for t, rows in db.tables.items()}
    # keep the file small: positions only for the last 6 snapshots, backtest equity weekly for non-live
    pts = sorted({r["ts"] for r in tables.get("positions", [])})[-6:]
    tables["positions"] = [r for r in tables.get("positions", []) if r["ts"] in pts]
    live = {r["strategy_id"] for r in tables.get("strategy_status", []) if r["status"] in ("live", "probation", "shadow")}
    sts = sorted({r["ts"] for r in tables.get("signals", [])})[-3:]
    tables["signals"] = [r for r in tables.get("signals", []) if r["ts"] in sts]
    tables["backtest_trades"] = [r for r in tables.get("backtest_trades", []) if r["strategy_id"] in live]
    be = pd.DataFrame(tables.get("backtest_equity", []))
    if len(be):
        be["ts"] = pd.to_datetime(be["ts"])
        keep = be[be["strategy_id"].isin(live) | (be["ts"].dt.day_of_week == 4)]
        tables["backtest_equity"] = clean(keep.assign(ts=keep["ts"].map(lambda x: x.isoformat())).to_dict("records"))
    OUT.write_text(json.dumps(tables, separators=(",", ":"), default=str))
    print({t: len(r) for t, r in tables.items()}, f"{OUT.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
