"""Manual kill switch (``kill.yml``, SPEC §9.3): flatten both sleeves and set TRADING_ENABLED=false.

US: Alpaca ``DELETE /v2/positions?cancel_orders=true`` (cancel open orders, liquidate at market).
CA: cancel open sim orders and submit a sell for every TSX position. The sim fills those at the
next observed quote, which the following trade runs process (they keep running for bookkeeping
while trading is disabled). Turning trading back on is deliberately manual: set the ``settings``
row ``TRADING_ENABLED`` to true.
"""

from __future__ import annotations

import argparse
import sys

from jobs.common import finish, make_ctx, settings
from quant.backtest.costs import build_cost_model
from quant.execution.tsx_sim_broker import SimOrder, TSXSimBroker


def run(ctx, alpaca) -> dict:
    db, log = ctx.db, ctx.log
    db.set_setting("TRADING_ENABLED", False)
    log.event("CRITICAL", "kill_switch", "Manual kill: TRADING_ENABLED=false, flattening both sleeves")
    us = 0
    try:
        before = alpaca.positions()
        alpaca.close_all()
        us = len(before)
    except Exception as exc:
        log.error("kill_switch", "Alpaca close_all failed; retry the kill workflow", error=str(exc))
    st = settings(ctx)
    sim = TSXSimBroker(build_cost_model(ctx.cfg, ctx.meta), [SimOrder.from_row(r["state"]) for r in db.select("sim_orders")])
    canceled = sim.cancel_all()
    ca = 0
    for sym, p in (st.get("ca_positions") or {}).items():
        q = int(p["qty"])
        if q <= 0:
            continue
        cid = f"{ctx.run_id}-KILL-{sym}-sell"
        sim.submit(sym, q, "sell", "day", cid, None, ctx.now)
        parts = {}
        for r in db.select("virtual_books", eq={"sleeve": "CA"}):
            bq = int((r["state"].get("qty") or {}).get(sym, 0))
            if bq and not r["state"].get("shadow"):
                parts[r["strategy_id"]] = -bq
        db.upsert("orders", {"client_order_id": cid, "run_id": ctx.run_id, "broker": "tsx_sim", "symbol": sym,
                             "side": "sell", "qty": q, "type": "market", "tif": "day", "status": "new",
                             "submitted_at": ctx.now, "parts": parts, "strategy_tag": "KILL"}, "client_order_id")
        ca += 1
    db.upsert("sim_orders", [{"client_order_id": o.client_order_id, "state": o.row(), "status": o.status,
                              "updated_at": ctx.now} for o in sim.orders.values()], "client_order_id")
    return {"us_positions_closed": us, "ca_sells_submitted": ca, "sim_orders_canceled": canceled}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    from quant.config import Secrets

    sec = Secrets.from_env()
    if not a.dry and not (sec.has_db and sec.has_alpaca):
        print("Kill needs ALPACA_KEY/ALPACA_SECRET and SUPABASE_URL/SUPABASE_SERVICE_KEY (GitHub secrets).")
        return 1
    ctx = make_ctx("kill", "K", dry=a.dry)
    try:
        if a.dry:
            from jobs.fakes import FakeAlpaca

            alpaca = FakeAlpaca()
        else:
            from quant.execution.alpaca_broker import AlpacaBroker

            s = ctx.secrets
            alpaca = AlpacaBroker(s.alpaca_key, s.alpaca_secret, s.alpaca_base_url)
        summary = run(ctx, alpaca)
        finish(ctx, "ok", summary=summary)
        return 0
    except Exception as exc:
        ctx.log.error("kill_switch", f"Kill run failed: {exc}")
        finish(ctx, "error", error=str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
