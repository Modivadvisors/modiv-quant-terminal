"""Market snapshot (MKT panel, ticker tape): latest price, change and source for the monitor list.

Called at the end of every trade run with the quotes it already fetched, and runnable on its own:
``python -m jobs.market_snapshot``. Each row records its source and quote timestamp, and is labelled
DELAYED when the quote is older than the live staleness threshold (typical for yfinance TSX quotes).
"""

from __future__ import annotations

import sys

import pandas as pd

from jobs.common import Ctx, finish, make_ctx


def write_snapshot(ctx: Ctx, quotes: pd.DataFrame, meta: pd.DataFrame, now: pd.Timestamp,
                   prev_close: dict[str, float] | None = None, source: str | None = None) -> int:
    """``source`` names the feed when the caller knows it; otherwise it is inferred from the symbol."""
    if quotes is None or quotes.empty:
        return 0
    rows = []
    lim_us, lim_ca = ctx.cfg["data"]["staleness_minutes_live"], ctx.cfg["data"]["staleness_minutes_live_ca"]
    for sym, q in quotes.iterrows():
        last = q.get("last")
        if last is None or pd.isna(last):
            continue
        qts = q.get("quote_ts")
        age = (now - pd.Timestamp(qts)).total_seconds() / 60 if qts is not None and pd.notna(qts) else None
        ca = sym.endswith(".TO") or sym.startswith("^GSPTSE")
        pc = q.get("prev_close") if "prev_close" in q and pd.notna(q.get("prev_close")) else (prev_close or {}).get(sym)
        rows.append({"ts": now, "symbol": sym, "last": float(last),
                     "change_pct": (float(last) / float(pc) - 1) if pc and pd.notna(pc) and float(pc) > 0 else None,
                     "volume": float(q["volume"]) if "volume" in q and pd.notna(q["volume"]) else None,
                     "source": source or ("yfinance" if ca or sym.startswith("^") or "=" in sym else "alpaca:iex"),
                     "quote_ts": qts if qts is not None and pd.notna(qts) else None,
                     "delayed": bool(age is None or age > (lim_ca if ca else lim_us))})
    if rows:
        ctx.db.insert("market_snapshots", rows)
    return len(rows)


def monitor_snapshot(ctx: Ctx) -> int:
    """Indices, futures, rates, FX and commodities from the config monitor list (yfinance)."""
    from quant.data import yahoo

    mon = ctx.cfg.get("monitor", {})
    syms = sorted({s for k, v in mon.items() if k != "ticker_tape" for s in v} | set(mon.get("ticker_tape", [])))
    if not syms:
        return 0
    q = yahoo.latest_quotes(syms)
    prev = {}
    try:
        start = (pd.Timestamp.now() - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
        d = yahoo.download_daily(syms, start=start)["close_raw"]
        today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
        before = d[d.index < today]
        prev = {s: float(before[s].dropna().iloc[-1]) for s in before.columns if before[s].notna().any()}
    except Exception as exc:
        ctx.log.warn("snapshot", "previous closes unavailable", error=str(exc))
    return write_snapshot(ctx, q, ctx.meta, ctx.now, prev_close=prev, source="yfinance")


def main() -> int:
    ctx = make_ctx("snapshot", "S")
    try:
        n = monitor_snapshot(ctx)
        finish(ctx, "ok", summary={"rows": n})
        return 0
    except Exception as exc:
        ctx.log.error("snapshot", str(exc))
        finish(ctx, "error", error=str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
