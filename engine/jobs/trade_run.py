"""Trade run (SPEC §9.4): every ~15 minutes during market hours, from GitHub Actions.

    python -m jobs.trade_run            # real: Alpaca paper + Supabase
    python -m jobs.trade_run --dry      # real data, in-memory DB, simulated Alpaca (make trade-dry)

Lifecycle: run row → market phase / kill state → account + first-run checks → quotes and pending
fills → reconcile → completed-bar data → regime → signals (live + shadow) → allocator → risk →
orders → fills → books, positions, equity, risk metrics, explanations → snapshot, heartbeat.
Decisions use completed bars only, so a run delayed by up to 15 minutes makes the same decision.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from jobs.common import Ctx, finish, heartbeat, live_usdcad, make_ctx, settings
from jobs.window import exclude_pause_pnl, excluded_pauses
from quant.allocator.allocator import book_targets, strategy_weights
from quant.allocator.lifecycle import CAPITAL, StrategyState, risk_check, stage_returns
from quant.backtest.costs import build_cost_model
from quant.board import apply as board_apply
from quant.calendars import get_calendar, last_completed_session
from quant.council import COUNCIL_ID
from quant.council import plan as council_plan
from quant.data.panel import MarketData
from quant.execution.alpaca_broker import make_client_order_id
from quant.execution.orders import (
    Phase,
    build_orders,
    closing_out,
    desired_now,
    enforce_buying_power,
    market_phase,
)
from quant.execution.tsx_sim_broker import SimOrder, TSXSimBroker
from quant.features.regime import regime_components, regime_labels, regime_margins
from quant.ledger.ledger import SleeveLedger, VirtualBook, allocate_fill, net_targets
from quant.pm import adjust_target, apply_to_signals
from quant.pm import plan as pm_plan
from quant.risk.limits import evaluate_kill, in_earnings_blackout, stale_symbols, trading_allowed
from quant.strategies.intraday import INTRADAY_SYMBOLS, IntradayStrategy
from quant.strategies.registry import from_spec
from quant.validation.metrics import max_drawdown, var_cvar_hist, vol_ann

OPEN_STATUSES = {"new", "accepted", "pending_new", "partially_filled", "accepted_for_bidding", "held", "calculated"}


class SafetyStop(RuntimeError):
    """A hard safety condition: stop the run and tell Kai."""


# ---- dependencies (real or fake) ---------------------------------------------------------------
@dataclass
class Deps:
    alpaca: Any
    panel: Any  # () -> MarketData
    us_quotes: Any  # (symbols) -> DataFrame[last, quote_ts]
    ca_quotes: Any  # (symbols) -> DataFrame[last, quote_ts]
    bars15_today: Any  # (symbols, now) -> long DataFrame (regular-session 15m bars)
    usdcad: Any  # () -> (rate, source)
    earnings: Any = None  # (symbols) -> {symbol: [dates]}
    ca_daily_official: Any = None  # (symbols) -> long DataFrame(date, symbol, open, close)


def real_deps(ctx: Ctx, dry: bool) -> Deps:
    from quant.data import yahoo
    from quant.data.alpaca_data import AlpacaData
    from quant.data.panel import build_daily_panel
    from quant.strategies.intraday import _regular_session

    sec = ctx.secrets
    data = AlpacaData(sec.alpaca_key, sec.alpaca_secret)
    if dry:
        from jobs.fakes import FakeAlpaca

        alpaca = FakeAlpaca(ctx.cfg["capital"]["starting_usd"])
    else:
        from quant.execution.alpaca_broker import AlpacaBroker

        alpaca = AlpacaBroker(sec.alpaca_key, sec.alpaca_secret, sec.alpaca_base_url, log=ctx.log)

    def panel():
        return build_daily_panel(ctx.universe, ctx.cfg, fred_key=sec.fred_api_key or None, log=ctx.log)

    def us_quotes(symbols):
        q = _us_quotes(symbols)
        if dry:  # the simulated broker fills day orders at the real last price
            alpaca.prices.update({k: float(v) for k, v in q["last"].items() if pd.notna(v)})
        return q

    def _us_quotes(symbols):
        s = data.snapshots(sorted(set(symbols)), feed=ctx.cfg["alpaca"]["live_feed"])
        if s.empty:
            return pd.DataFrame(columns=["last", "quote_ts"])
        s["quote_ts"] = s["trade_ts"].fillna(s["quote_ts"])
        return s[["last", "quote_ts", "prev_close", "day_volume"]].rename(columns={"day_volume": "volume"})

    def ca_quotes(symbols):
        q = yahoo.latest_quotes(sorted(set(symbols)))
        return q

    def bars15_today(symbols, now):
        start = pd.Timestamp(now).tz_convert("America/New_York").normalize().tz_convert("UTC")
        b = data.bars(symbols, "15Min", start, end=pd.Timestamp(now), feed=ctx.cfg["alpaca"]["live_feed"])
        b = _regular_session(b)
        # completed bars only: a bar starting at T is complete at T+15min
        return b[b["ts"] + pd.Timedelta(minutes=15) <= pd.Timestamp(now)]

    def usdcad():
        return live_usdcad(ctx)

    def earnings(symbols):
        out = {}
        for s in symbols:
            out[s] = yahoo.earnings_dates(s)
        return out

    def ca_daily_official(symbols):
        rows = []
        try:
            raw = yahoo.download_daily(sorted(set(symbols)), start=(pd.Timestamp.now() - pd.Timedelta(days=10)).strftime("%Y-%m-%d"))
            o, c = raw["open"], raw["close_raw"]
            # official open/close: unadjusted; open is adjusted by the same factor as close → undo it
            fac = raw["close_raw"] / raw["close"]
            for sym in o.columns:
                for d in o.index:
                    if pd.notna(c.at[d, sym]):
                        rows.append({"date": d, "symbol": sym, "open": float(o.at[d, sym] * fac.at[d, sym]),
                                     "close": float(c.at[d, sym])})
        except Exception as exc:
            ctx.log.warn("data", "TSX official daily prices unavailable", error=str(exc))
        return pd.DataFrame(rows)

    return Deps(alpaca, panel, us_quotes, ca_quotes, bars15_today, usdcad, earnings, ca_daily_official)


# ---- helpers ----------------------------------------------------------------------------------------
def tsx_enabled(cfg: dict) -> bool:
    """D-045 (Kai): trade only what Alpaca can trade. The TSX simulator and the CA sleeve stay off
    unless ``sleeves.tsx_sim`` turns them back on; Canada is held through its NYSE listings."""
    return bool(cfg["sleeves"].get("tsx_sim", False))


def active_markets(cfg: dict) -> tuple[str, ...]:
    return ("US", "CA") if tsx_enabled(cfg) else ("US",)


NO_SESSION = Phase(None, False, False, False, False, False, False, True)


def completed_panel(md: MarketData, now: pd.Timestamp, markets: tuple[str, ...] = ("US", "CA")) -> MarketData:
    """Drop bars that aren't complete yet: each market keeps rows up to its last completed session."""
    last_by = {mkt: last_completed_session(mkt, now) for mkt in markets}
    cut = max(last_by.values())
    m = md.until(cut)
    for mkt, last in last_by.items():
        cols = [s for s in m.market(mkt)]
        late = m.dates > last
        if late.any() and cols:
            for f in ("open", "high", "low", "close", "volume", "close_raw"):
                df = getattr(m, f)
                df.loc[late, cols] = np.nan
    m._px_cache.clear()
    return m


def load_status(db) -> dict[str, dict]:
    return {r["strategy_id"]: r for r in db.select("strategy_status")}


def load_books(db) -> dict[tuple[str, str], VirtualBook]:
    out = {}
    for r in db.select("virtual_books"):
        b = VirtualBook.from_state(r["state"])
        out[(b.strategy_id, b.sleeve)] = b
    return out


def save_books(db, books: dict[tuple[str, str], VirtualBook], now: pd.Timestamp) -> None:
    db.upsert("virtual_books", [{"strategy_id": k[0], "sleeve": k[1], "state": b.state(), "updated_at": now}
                                for k, b in books.items()], "strategy_id,sleeve")


def pending_orders(db, broker: str) -> tuple[dict[str, dict[str, int]], float]:
    """Open orders from earlier runs: strategy → {symbol: signed shares not yet filled/allocated},
    plus the notional of pending buys (it is already committed, so it reduces buying power)."""
    out: dict[str, dict[str, int]] = {}
    buys = 0.0
    for r in db.select("orders", eq={"broker": broker}):
        if r.get("status") not in OPEN_STATUSES:
            continue
        done = {k: int(v) for k, v in (r.get("allocated") or {}).items()}
        for sid, q in (r.get("parts") or {}).items():
            left = int(q) - done.get(sid, 0)
            if left:
                out.setdefault(sid, {})[r["symbol"]] = out.get(sid, {}).get(r["symbol"], 0) + left
        if r["side"] == "buy":
            unfilled = int(r["qty"]) - int(float(r.get("filled_qty") or 0))
            buys += max(unfilled, 0) * float(r.get("limit_price") or r.get("last_price") or 0) * (1.0 if r.get("limit_price") else 1.002)
    return out, buys


def _market_of(meta: pd.DataFrame, s: str) -> str:
    return meta.at[s, "market"] if s in meta.index else ("CA" if s.endswith(".TO") else "US")


@dataclass
class RunState:
    ledger: SleeveLedger
    ca_pos: dict[str, dict]  # symbol → {qty, avg_cost}
    books: dict[tuple[str, str], VirtualBook]
    sim: TSXSimBroker
    notes: list[str] = field(default_factory=list)


def apply_ca_fill(state: RunState, o: SimOrder) -> None:
    q = o.filled_qty if o.side == "buy" else -o.filled_qty
    p = state.ca_pos.setdefault(o.symbol, {"qty": 0.0, "avg_cost": 0.0})
    if q > 0:
        p["avg_cost"] = (p["qty"] * p["avg_cost"] + q * o.filled_avg_price) / (p["qty"] + q)
    p["qty"] += q
    if abs(p["qty"]) < 1e-9:
        state.ca_pos.pop(o.symbol)
    state.ledger.ca_cash_cad -= q * o.filled_avg_price + o.fees


def record_fill(ctx: Ctx, state: RunState, order_row: dict, filled_total: float, price: float, quote_ts, source: str,
                slip_bps: float | None, fees: float = 0.0) -> None:
    """Write the incremental fill and push it into the strategies' virtual books."""
    prev = float(order_row.get("filled_qty") or 0.0)
    inc = filled_total - prev
    if inc <= 0:
        return
    sign = 1 if order_row["side"] == "buy" else -1
    ctx.db.insert("fills", {"client_order_id": order_row["client_order_id"], "ts": ctx.now,
                            "qty": inc * sign, "price": price, "fees": fees, "slippage_bps": slip_bps,
                            "quote_ts": quote_ts, "source": source, "broker": order_row["broker"],
                            "symbol": order_row["symbol"], "run_id": ctx.run_id})
    parts = {k: int(v) for k, v in (order_row.get("parts") or {}).items()}
    total_alloc = allocate_fill(parts, int(filled_total) * sign)
    done = {k: int(v) for k, v in (order_row.get("allocated") or {}).items()}
    sleeve = "CA" if order_row["broker"] == "tsx_sim" else "US"
    for sid, q in total_alloc.items():
        d = q - done.get(sid, 0)
        if d:
            b = state.books.setdefault((sid, sleeve), VirtualBook(sid, sleeve, 0.0))
            b.fill(order_row["symbol"], d, price, fee=fees * abs(d) / max(abs(inc), 1))
    order_row["allocated"] = total_alloc
    order_row["filled_qty"] = filled_total
    ctx.db.update("orders", {"filled_qty": filled_total, "filled_avg_price": price, "allocated": total_alloc},
                  {"client_order_id": order_row["client_order_id"]})


# ---- main ---------------------------------------------------------------------------------------
def run(ctx: Ctx, deps: Deps, enforce_window: bool | None = None) -> dict:
    """One trade cycle. ``enforce_window`` (default: on unless dry) restricts trading to the live test
    sessions in ``settings``; dry runs and tests may run on any session."""
    cfg, db, log, now = ctx.cfg, ctx.db, ctx.log, ctx.now
    meta = ctx.meta
    markets = active_markets(cfg)
    ph = {"US": market_phase("US", now, cfg), "CA": market_phase("CA", now, cfg) if "CA" in markets else NO_SESSION}
    lead = cfg["schedule"]["preopen_window_minutes"]
    window = any(p.is_session and (p.open_ or (p.pre_open and _minutes_to_open(m, now) <= lead)
                                   or (p.closed and _minutes_since_close(m, now) <= lead))  # final bookkeeping
                 for m, p in ph.items())
    if not window:
        log.info("run", "Both markets closed; exiting", us=_phase_txt(ph["US"]), ca=_phase_txt(ph["CA"]))
        return {"status": "skipped", "reason": "markets closed"}
    st = settings(ctx)
    from jobs.window import in_window, is_last_session, test_sessions

    if (not ctx.dry if enforce_window is None else enforce_window) and not in_window(cfg, st, now):
        sess = test_sessions(cfg, st)
        log.info("run", f"Outside the live test window ({sess[0].date()} to {sess[-1].date()}); "
                        "market monitor only, no trading")
        try:  # keep the dashboard's market monitor fresh while markets are open
            from jobs.market_snapshot import monitor_snapshot

            monitor_snapshot(ctx)
            heartbeat(ctx, "monitor")
        except Exception as exc:
            log.warn("snapshot", "monitor snapshot failed", error=str(exc))
        try:  # D-049: positions can be held over a pause, so keep a read-only record of the account's equity
            acct = deps.alpaca.account()
            log.info("account", "Alpaca account read (paused, read-only)", equity=float(acct["equity"]),
                     cash=float(acct["cash"]))
        except Exception as exc:
            log.warn("account", "paused account read failed", error=str(exc))
        return {"status": "skipped", "reason": "outside test window"}
    last_day = is_last_session(cfg, st, now)

    # 1. account + first-run safety check ---------------------------------------------------------
    acct = deps.alpaca.account()
    equity, cash = float(acct["equity"]), float(acct["cash"])
    log.info("account", "Alpaca account read", equity=equity, cash=cash, buying_power=acct.get("buying_power"),
             pattern_day_trader=acct.get("pattern_day_trader"), daytrade_count=acct.get("daytrade_count"),
             trading_blocked=acct.get("trading_blocked"), status=acct.get("status"))
    if acct.get("trading_blocked") or acct.get("account_blocked"):
        raise SafetyStop("Alpaca reports the account as blocked")
    if not st.get("first_run_checked"):
        start = cfg["capital"]["starting_usd"]
        if abs(equity / start - 1) > cfg["capital"]["equity_check_tolerance"]:
            db.set_setting("TRADING_ENABLED", False)
            raise SafetyStop(f"First-run check failed: Alpaca equity ${equity:,.2f} is not within "
                             f"±{cfg['capital']['equity_check_tolerance']:.0%} of ${start:,.0f}. Trading disabled; tell Kai.")
        db.set_setting("first_run_checked", {"ts": str(now), "equity": equity})
        log.info("safety", f"First-run equity check passed (${equity:,.2f})")

    usdcad, fx_src = deps.usdcad()
    state = RunState(SleeveLedger.from_state(st.get("ledger")), {k: dict(v) for k, v in (st.get("ca_positions") or {}).items()},
                     load_books(db), TSXSimBroker(build_cost_model(cfg, meta),
                                                  [SimOrder.from_row(r["state"]) for r in db.select("sim_orders")]))

    if "CA" not in markets and (state.ledger.reserved_usd or state.ledger.ca_cash_cad or state.ca_pos
                                or state.sim.open_orders()
                                or any(b.qty or b.cash for (_, sl), b in state.books.items() if sl == "CA")):
        # D-045: the simulated TSX sleeve is retired; the book is exactly the Alpaca paper account
        log.event("WARN", "ledger", "TSX sleeve retired (D-045): reserve, CA cash, CA positions and CA books cleared; "
                                    "the book is now the Alpaca account",
                  {"reserved_usd": state.ledger.reserved_usd, "ca_cash_cad": state.ledger.ca_cash_cad,
                   "ca_positions": state.ca_pos})
        state.ledger.reserved_usd, state.ledger.ca_cash_cad = 0.0, 0.0
        state.ca_pos.clear()
        state.sim.cancel_all()
        for k, b in list(state.books.items()):
            if k[1] == "CA":
                state.books[k] = VirtualBook(k[0], "CA", 0.0, shadow=b.shadow)

    # 2. Day-0 sleeve transfer ----------------------------------------------------------------------
    if not st.get("ledger_initialized") and "CA" not in markets:
        db.set_setting("ledger_initialized", True)
        log.info("ledger", "No sleeve transfer: the whole book is the Alpaca paper account (D-045)")
    elif not st.get("ledger_initialized"):
        usd = round(cfg["sleeves"]["ca_target"] * equity, 2)
        t = state.ledger.to_ca(usd, usdcad, cfg["fx"], ts=now)
        db.insert("sleeve_transfers", {**t.row(), "fx_source": fx_src, "run_id": ctx.run_id})
        db.set_setting("ledger_initialized", True)
        log.info("ledger", f"Day-0 transfer: ${usd:,.2f} → CAD {t.cad:,.2f} at {usdcad:.4f} "
                           f"(FX cost ${t.fx_cost_usd:,.2f}; Norbert's Gambit would cost ${t.norbert_cost_usd:,.2f})")

    # 3. strategies ---------------------------------------------------------------------------------
    status = load_status(db)
    for v in status.values():
        if v["status"] == "demoted":  # pre-D-033 name for a cut
            v["status"] = "cut"
    apply_board_decisions(ctx, status)
    # books holding real shares for a strategy that no longer holds capital: sold off (wind-down)
    winding = sorted({sid for (sid, _), b in state.books.items()
                      if not b.shadow and any(abs(q) > 1e-9 for q in b.qty.values())
                      and status.get(sid, {}).get("status") not in CAPITAL and sid != COUNCIL_ID})
    want_ids = sorted({k for k, v in status.items() if v["status"] in (*CAPITAL, "shadow")} | set(winding))
    specs = {r["strategy_id"]: r for r in db.select("strategies", eq={"strategy_id": want_ids})} if want_ids else {}
    live_ids = [k for k, v in status.items() if v["status"] in CAPITAL and k in specs]
    shadow_ids = [k for k, v in status.items() if v["status"] == "shadow" and k in specs]
    strategies = {}
    for sid in live_ids + shadow_ids + [w for w in winding if w in specs]:
        try:
            strategies[sid] = from_spec(specs[sid]["spec"], cfg)
        except Exception as exc:
            log.error("strategy", f"Could not rebuild {sid}", error=str(exc))

    # council book (D-042): pitches approved by the Claude council, executed here under the hard limits
    pm_acts = []
    if cfg.get("pm", {}).get("enabled"):
        try:
            pm_acts = db.select("pm_actions", eq={"status": "active"})
        except Exception as exc:  # noqa: BLE001
            log.error("pm", "Could not read PM actions", error=str(exc))
    pitches = []
    if cfg.get("council", {}).get("enabled"):
        try:
            pitches = db.select("council_pitches", eq={"status": ["approved", "open", "closing"]})
        except Exception as exc:  # noqa: BLE001  (the council must never stop the quant strategies)
            log.error("council", "Could not read council pitches", error=str(exc))

    # 4. data + quotes ------------------------------------------------------------------------------
    md_full = deps.panel()
    md = completed_panel(md_full, now, markets)
    need = set()
    for s in strategies.values():
        need |= set(s.symbols(md)) if hasattr(s, "symbols") else set(s.universe)
    need |= {s for (sid, sl), b in state.books.items() for s in b.qty}
    us_pos = deps.alpaca.positions()
    need |= set(us_pos) | set(state.ca_pos) | {"SPY", "EWC"}
    need |= {p["symbol"] for p in [*pitches, *pm_acts] if p.get("symbol") in meta.index}
    us_syms = sorted(s for s in need if _market_of(meta, s) == "US")
    ca_syms = sorted(s for s in need if _market_of(meta, s) == "CA")
    qus = deps.us_quotes(us_syms) if us_syms else pd.DataFrame(columns=["last", "quote_ts"])
    qca = deps.ca_quotes(ca_syms) if ca_syms else pd.DataFrame(columns=["last", "quote_ts"])
    quotes = pd.concat([qus, qca])
    prices = {s: float(v) for s, v in quotes["last"].items() if pd.notna(v) and v > 0}
    for s in need:  # fall back to the last completed close for pricing (never for trading: stale)
        if s not in prices and s in md.close and md.close[s].notna().any():
            prices[s] = float(md.close[s].dropna().iloc[-1])
    # Staleness is judged against the latest moment a fresh price could exist: now while the market
    # is open, otherwise the close of its last completed session (so pre-open opg orders can be sized
    # off yesterday's close, which is the freshest price there is).
    ref = {m: now if ph[m].open_ else get_calendar(m).session_close(last_completed_session(m, now))
           for m in ("US", "CA")}
    ages = {s: (ref[_market_of(meta, s)] - pd.Timestamp(quotes.at[s, "quote_ts"])).total_seconds() / 60
            if s in quotes.index and pd.notna(quotes.at[s, "quote_ts"]) else None for s in need}
    stale = stale_symbols(ages, meta, cfg["data"])
    if stale:
        log.info("data", f"{len(stale)} symbols have stale quotes and won't trade", symbols=sorted(stale)[:30])

    # 5. pending fills (orders from earlier runs: opg/cls, sim market orders) ------------------------
    process_pending(ctx, deps, state, qca, now)

    # 6. reconcile US books vs Alpaca --------------------------------------------------------------
    us_pos = deps.alpaca.positions()
    reconcile(ctx, state, us_pos, st)

    # 7. regime -------------------------------------------------------------------------------------
    labels = regime_labels(md)
    regime = str(labels.iloc[-1])
    comp = regime_components(md).iloc[-1].to_dict()
    db.upsert("regime", {"ts": md.dates[-1], "label": regime, "components": comp, "run_id": ctx.run_id}, "ts")
    # the row above is overwritten by the next run on the same bar, so keep every reading in the log too (D-067)
    log.info("regime", f"{regime}, {comp['votes']:.0f} of 6 stress votes", bar=str(md.dates[-1].date()), **comp,
             **regime_margins(md))

    # 8. equity + kill switch -----------------------------------------------------------------------
    acct = deps.alpaca.account()
    equity, cash = float(acct["equity"]), float(acct["cash"])
    ca_val = sum(p["qty"] * prices.get(s, p["avg_cost"]) for s, p in state.ca_pos.items())
    total = state.ledger.consolidated_usd(equity, ca_val, usdcad)
    allowed, why = trading_allowed(st, now)
    kill = _kill_check(ctx, total)
    if kill.action != "none":
        log.event("CRITICAL", "kill_switch", kill.reason, {"day": kill.day_return, "week": kill.week_return})
        flatten_all(ctx, deps, state, now)
        if kill.action == "halt_weekly":
            db.set_setting("TRADING_ENABLED", False)
        else:
            nxt = get_calendar("US").next_session(ph["US"].session_day or now.normalize().tz_localize(None))
            db.set_setting("halt_until", str(get_calendar("US").session_open(nxt)))
        allowed, why = False, kill.reason
    if not allowed:
        log.warn("run", f"No new orders: {why}")

    # 8b. risk officer: statistical stop per capital-holding strategy (D-033) ----------------------------
    cut_now = risk_officer(ctx, live_ids, specs, status)
    if cut_now:
        live_ids = [k for k in live_ids if k not in cut_now]
        winding = sorted(set(winding) | set(cut_now))
    probation = {k for k in live_ids if status[k]["status"] == "probation"}

    # 9. signals ------------------------------------------------------------------------------------
    today_bars = None
    if any(isinstance(s, IntradayStrategy) for s in strategies.values()) and ph["US"].open_:
        try:
            today_bars = deps.bars15_today(INTRADAY_SYMBOLS, now)
        except Exception as exc:
            log.warn("data", "Intraday bars unavailable", error=str(exc))
    sig: dict[str, dict[str, float]] = {}
    for sid, s in strategies.items():
        try:
            if isinstance(s, IntradayStrategy):
                sig[sid] = s.live_position(today_bars, md) if today_bars is not None and len(today_bars) else {}
            else:
                row = s.generate_signals(md).iloc[-1]
                sig[sid] = {k: float(v) for k, v in row.items() if abs(v) > 1e-9}
        except Exception as exc:
            log.error("strategy", f"Signal failed for {sid}", error=str(exc))
            sig[sid] = None
    dropped = sorted({sym for w_ in sig.values() if w_ for sym in w_ if _market_of(meta, sym) not in markets})
    if dropped:  # e.g. a TSX symbol in an old stored spec: Alpaca can't trade it (D-045)
        log.warn("strategy", f"{len(dropped)} signals dropped: market not traded", symbols=dropped[:30])
        sig = {sid: ({k: v for k, v in w_.items() if k not in dropped} if w_ is not None else None) for sid, w_ in sig.items()}
    db.insert("signals", [{"ts": now, "run_id": ctx.run_id, "strategy_id": sid, "symbol": sym, "value": w,
                           "target_weight": w, "status": status.get(sid, {}).get("status", "winding")}
                          for sid, w_ in sig.items() if w_ for sym, w in w_.items()])

    # 10. allocator + risk -------------------------------------------------------------------------
    live = [k for k in live_ids if k in strategies and sig.get(k) is not None]
    vols = {k: _strategy_returns(db, cfg, specs[k], k) for k in live}
    sw = strategy_weights(vols, cfg["allocator"], regime)
    pc = cfg["pipeline"]["probation_capital"]
    sw = {k: w * (pc if k in probation else 1.0) for k, w in sw.items()}
    pmp = None
    if pm_acts:
        try:
            unis = {k: set(strategies[k].symbols(md) if hasattr(strategies[k], "symbols") else strategies[k].universe)
                    for k in live}
            short_ok = {k for k in live if getattr(strategies[k], "long_short", False)
                        and not getattr(strategies[k], "shadow_only", False)} if cfg["risk"].get("allow_short_us") else set()
            pmp = pm_plan(pm_acts, set(live), unis, state.books, prices, stale, cfg, now, short_ok)
            apply_to_signals(pmp, sig, sw)
            for (sid, sym), note in pmp.notes.items():
                if sid in strategies:
                    strategies[sid].symbol_notes = {**(getattr(strategies[sid], "symbol_notes", None) or {}), sym: note}
        except Exception as exc:  # noqa: BLE001  (PM instructions must never stop the strategies)
            log.error("pm", "PM actions could not be applied this run", error=str(exc))
            pmp = None
    cplan = None
    if cfg.get("council", {}).get("enabled"):
        try:
            cplan = council_plan(pitches, state.books, cfg, meta, prices, stale, total, usdcad, now,
                                 {sym: why for (sid, sym), why in (pmp.exits.items() if pmp else []) if sid == COUNCIL_ID})
        except Exception as exc:  # noqa: BLE001
            log.error("council", "Council plan failed; council book unchanged this run", error=str(exc))
    if cplan is not None:
        strategies[COUNCIL_ID], sig[COUNCIL_ID] = cplan.strategy, cplan.sig
        live.append(COUNCIL_ID)
        sw[COUNCIL_ID] = cplan.weight
        for e in cplan.events:
            log.info("council", e)
        if cplan.targets:
            db.insert("signals", [{"ts": now, "run_id": ctx.run_id, "strategy_id": COUNCIL_ID, "symbol": sym,
                                   "value": w, "target_weight": w, "status": "council"} for sym, w in cplan.targets.items()])
    for sid in live:  # a strategy that just left shadow: its simulated shares are closed on paper first
        for sleeve in ("US", "CA"):
            b = state.books.get((sid, sleeve))
            if b is not None and b.shadow:
                b.mark_out(prices)
                b.shadow = False
    sleeve_eq = {"US": state.ledger.us_equity(equity), "CA": state.ledger.ca_equity_cad(ca_val) / usdcad}
    shortable: set[str] = set()
    if cfg["risk"].get("allow_short_us"):  # D-044: shorts only in names Alpaca says are easy to borrow now
        want_short = sorted({sym for k in live for sym, v in (sig.get(k) or {}).items()
                             if v < 0 and _market_of(meta, sym) == "US"})
        if want_short:
            try:
                shortable = set(deps.alpaca.shortable(want_short))
            except Exception as exc:  # noqa: BLE001  (unknown borrow status → no shorts this run)
                log.warn("risk", "Could not check which symbols are shortable; no shorts this run", error=str(exc))
            for sym in want_short:
                if sym not in shortable:
                    log.info("risk", f"{sym}: not easy to borrow at Alpaca, no short")
    bt = book_targets(sw, {k: sig[k] for k in live}, meta, cfg["risk"], sleeve_eq, total, shortable)
    for iv in bt.interventions:
        log.info("risk", f"{iv.rule}: {iv.symbol} {iv.before:.2%} → {iv.after:.2%}", **iv.row())

    # 11. targets → orders --------------------------------------------------------------------------
    submitted = []
    if allowed:
        earn = {}
        short_h = [k for k in live if getattr(strategies[k], "single_stock_short_horizon", False)]
        if short_h and cfg["risk"]["earnings_blackout"] and deps.earnings:
            syms = sorted({s for k in short_h for s in bt.per_strategy.get(k, {}) if meta.at[s, "asset_type"] == "stock"}
                          if short_h else set())
            try:
                earn = deps.earnings(syms) if syms else {}
            except Exception as exc:
                log.warn("data", "Earnings dates unavailable; blackout can't be checked", error=str(exc))
        exits = {w: f"winding down: the strategy no longer holds capital ({status.get(w, {}).get('reason') or 'status changed'})"
                 for w in winding}
        if last_day and any(closing_out(ph[m]) for m in ph):
            exits.update({k: "a break in trading follows today's close (a pause or the end of the test), so every "
                             "position is closed before today's close" for k in live if k not in exits})
        submitted = make_and_submit(ctx, deps, state, strategies, live, bt, sw, prices, stale, usdcad, total, cash,
                                    ph, earn, regime, sig, last_day, winding, exits, pmp)

    for u in (pmp.updates if pmp else []):
        try:
            db.update("pm_actions", {k: v for k, v in u.items() if k != "id"}, {"id": u["id"]})
        except Exception as exc:  # noqa: BLE001
            log.error("pm", f"Could not update PM action {u['id']}", error=str(exc))
    if cplan is not None:
        for u in cplan.updates:  # status changes (open, closing, closed, expired, invalid)
            try:
                db.update("council_pitches", {k: v for k, v in u.items() if k != "id"}, {"id": u["id"]})
                if "status" in u:
                    log.event("INFO", "council", f"pitch {u['id']} → {u['status']}: {u.get('status_reason', '')}",
                              {"pitch_id": u["id"]})
            except Exception as exc:  # noqa: BLE001
                log.error("council", f"Could not update pitch {u['id']}", error=str(exc))

    # 12. shadow books -----------------------------------------------------------------------------
    update_shadows(ctx, state, strategies, shadow_ids, sig, prices, stale, usdcad, total, ph, last_day)

    # 13. bookkeeping ------------------------------------------------------------------------------
    acct = deps.alpaca.account()
    us_pos = deps.alpaca.positions()
    equity, cash = float(acct["equity"]), float(acct["cash"])
    ca_val = sum(p["qty"] * prices.get(s, p["avg_cost"]) for s, p in state.ca_pos.items())
    total = state.ledger.consolidated_usd(equity, ca_val, usdcad)
    write_positions_equity(ctx, state, us_pos, equity, cash, ca_val, usdcad, prices, total, md, sw)
    from jobs.market_snapshot import monitor_snapshot, write_snapshot

    write_snapshot(ctx, quotes, meta, now)
    try:
        monitor_snapshot(ctx)
    except Exception as exc:
        log.warn("snapshot", "monitor snapshot failed", error=str(exc))
    db.set_setting("ledger", state.ledger.state())
    db.set_setting("ca_positions", state.ca_pos)
    db.upsert("sim_orders", [{"client_order_id": o.client_order_id, "state": o.row(), "status": o.status,
                              "updated_at": now} for o in state.sim.orders.values()], "client_order_id")
    save_books(db, state.books, now)
    heartbeat(ctx, "trade")
    if ph["US"].closed and ph["CA"].closed:  # the post-close bookkeeping run writes tonight's report (D-040)
        try:
            from quant.reports.daily import write_daily_report

            write_daily_report(ctx)
        except Exception as exc:  # noqa: BLE001  (research rewrites it later; never fail the trade run)
            log.warn("report", "Daily report failed", error=str(exc))
    return {"status": "ok", "orders": len(submitted), "live": len(live), "probation": len(probation),
            "shadow": len(shadow_ids), "cut": cut_now, "winding_down": winding, "regime": regime,
            "equity_usd": round(total, 2), "usdcad": usdcad, "stale": len(stale)}


def _minutes_to_open(market: str, now: pd.Timestamp) -> float:
    cal = get_calendar(market)
    day = now.tz_convert("America/New_York").tz_localize(None).normalize()
    if not cal.is_session(day):
        return 1e9
    return (cal.session_open(day) - now).total_seconds() / 60


def _minutes_since_close(market: str, now: pd.Timestamp) -> float:
    cal = get_calendar(market)
    day = now.tz_convert("America/New_York").tz_localize(None).normalize()
    if not cal.is_session(day):
        return 1e9
    return (now - cal.session_close(day)).total_seconds() / 60


def _phase_txt(p: Phase) -> str:
    return "open" if p.open_ else ("pre-open" if p.pre_open else ("closed" if p.closed else "n/a"))


def apply_board_decisions(ctx: Ctx, status: dict) -> None:
    """Board approvals/revocations (D-043) applied at the start of a run, within compliance."""
    cfg, db, log, now = ctx.cfg, ctx.db, ctx.log, ctx.now
    if not cfg.get("board", {}).get("enabled"):
        return
    try:
        decs = db.select("board_decisions", eq={"status": "approved"})
        if not decs:
            return
        lim = cfg["validation"]["promotion"]["max_corr_with_live"]
        st_rows, upd = board_apply(decs, status, cfg, now, lambda sid, holders: _bt_corr_ok(db, sid, holders, lim),
                                   lambda sid: _can_hold_capital(db, cfg, sid))
    except Exception as exc:  # noqa: BLE001  (board bookkeeping must never stop trading)
        log.error("board", "Board decisions could not be applied", error=str(exc))
        return
    for r in st_rows:
        db.upsert("strategy_status", r, "strategy_id")
        log.event("INFO", "board", f"{r['strategy_id']}: {r['previous']} → {r['status']}. {r['reason']}",
                  {"strategy_id": r["strategy_id"]})
    for u in upd:
        db.update("board_decisions", {k: v for k, v in u.items() if k != "id"}, {"id": u["id"]})


def _can_hold_capital(db, cfg: dict, sid: str) -> bool:
    """False for a shadow-only design under today's config (e.g. long/short with shorting off)."""
    rows = db.select("strategies", eq={"strategy_id": sid}, columns="spec", limit=1)
    if not rows or not rows[0].get("spec"):
        return True  # unknown spec: the later stages still refuse anything they can't build
    try:
        return not getattr(from_spec(rows[0]["spec"], cfg), "shadow_only", False)
    except Exception:  # noqa: BLE001
        return True


def _bt_corr_ok(db, sid: str, holders: list[str], lim: float) -> bool:
    """Backtest returns of ``sid`` vs each capital holder: below the correlation limit (missing data passes)."""
    def rets(k: str) -> pd.Series:
        rows = db.select("backtest_equity", eq={"strategy_id": k}, columns="ts,equity")
        if not rows:
            return pd.Series(dtype=float)
        e = pd.DataFrame(rows).assign(ts=lambda d: pd.to_datetime(d["ts"], utc=True)).set_index("ts")["equity"]
        return pd.to_numeric(e).sort_index().pct_change().dropna()

    r = rets(sid)
    if len(r) < 20:
        return True
    for h in holders:
        o = rets(h)
        j = pd.concat([r, o], axis=1, join="inner").dropna()
        if len(j) >= 20 and abs(j.iloc[:, 0].corr(j.iloc[:, 1])) >= lim:
            return False
    return True


def _strategy_returns(db, cfg: dict, spec_row: dict, sid: str) -> pd.Series:
    """Daily returns for inverse-vol weighting: live P&L once there are ≥10 days, else OOS backtest vol."""
    rows = db.select("equity_curve", eq={"scope": f"strategy:{sid}"}, order="ts.asc")
    if len(rows) >= 10:
        df = exclude_pause_pnl(pd.DataFrame(rows), excluded_pauses(cfg, db))
        df["d"] = pd.to_datetime(df["ts"]).dt.date
        daily = df.groupby("d").last()
        alloc = daily["alloc_usd"].replace(0, np.nan)
        r = (daily["equity_usd"].diff() / alloc.shift(1)).dropna()
        if len(r) >= 10:
            return r
    vol = float((spec_row.get("metrics") or {}).get("oos_vol_daily") or 0.01)
    return pd.Series([vol, -vol] * 32)  # a stand-in series whose std is the backtest's daily vol


def risk_officer(ctx: Ctx, ids: list[str], specs: dict, status: dict) -> list[str]:
    """Cut (to status ``cut``) any capital-holding strategy whose forward results breach its statistical
    stop; its shares are then sold by the wind-down in this same run."""
    from jobs.common import capital_returns, forward_returns

    cut = []
    for sid in ids:
        m = specs[sid].get("metrics") or {}
        st = StrategyState(status=status[sid]["status"], since=status[sid].get("since"),
                           forward=forward_returns(ctx.db, ctx.cfg, sid),
                           capital=capital_returns(ctx.db, ctx.cfg, sid, status[sid]))
        why = risk_check(stage_returns(st), (float(m.get("oos_mean_daily") or 0.0), float(m.get("oos_vol_daily") or 0.0)),
                         float(m["oos_max_dd"]) if m.get("oos_max_dd") is not None else float("nan"), ctx.cfg)
        if why:
            ctx.db.upsert("strategy_status", {"strategy_id": sid, "status": "cut", "since": ctx.now,
                                              "reason": f"risk officer: {why}", "previous": status[sid]["status"]},
                          "strategy_id")
            ctx.log.event("WARN", "risk_officer", f"{sid} cut ({status[sid]['status']} → cut): {why}",
                          {"strategy_id": sid})
            cut.append(sid)
    return cut


def _kill_check(ctx: Ctx, total: float):
    """Loss limits. These read the real account value, pauses included: they are a safety brake, not a
    test result, so D-051 doesn't touch them."""
    rows = ctx.db.select("equity_curve", eq={"scope": "total"}, order="ts.asc")
    now = ctx.now
    if not rows:
        return evaluate_kill(total, total, total, ctx.cfg["risk"])
    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    cal = get_calendar("US")
    today = now.tz_convert("America/New_York").tz_localize(None).normalize()
    prev = df[df["ts"] < (cal.session_open(today) if cal.is_session(today) else now)]
    prev_close = float(prev["equity_usd"].iloc[-1]) if len(prev) else float(df["equity_usd"].iloc[0])
    week_start = today - pd.Timedelta(days=today.dayofweek)
    wk = df[df["ts"] < pd.Timestamp(week_start).tz_localize("America/New_York").tz_convert("UTC") + pd.Timedelta(hours=9)]
    week_eq = float(wk["equity_usd"].iloc[-1]) if len(wk) else float(df["equity_usd"].iloc[0])
    return evaluate_kill(total, prev_close, week_eq, ctx.cfg["risk"])


def process_pending(ctx: Ctx, deps: Deps, state: RunState, qca: pd.DataFrame, now: pd.Timestamp) -> None:
    db = ctx.db
    for r in db.select("orders", eq={"broker": "alpaca"}):
        if r.get("status") not in OPEN_STATUSES:
            continue
        try:
            res = deps.alpaca.poll([r["client_order_id"]], seconds=0)
        except Exception as exc:
            ctx.log.warn("orders", f"Could not poll {r['client_order_id']}", error=str(exc))
            continue
        o = res.get(r["client_order_id"])
        if o is None:
            continue
        if o.filled_qty > float(r.get("filled_qty") or 0):
            record_fill(ctx, state, r, o.filled_qty, o.filled_avg_price, None, "alpaca", _slip(r, o.filled_avg_price))
        db.update("orders", {"status": o.status}, {"client_order_id": r["client_order_id"]})
    # sim orders: try to fill with the quotes just observed
    daily = None
    if any(o.tif in ("opg", "cls") for o in state.sim.open_orders()) and deps.ca_daily_official:
        daily = deps.ca_daily_official(sorted({o.symbol for o in state.sim.open_orders()}))
    filled = state.sim.process(qca, daily, now, delayed_after_min=ctx.cfg["data"]["staleness_minutes_live_ca"] - 15)
    for o in filled:
        apply_ca_fill(state, o)
        rows = db.select("orders", eq={"client_order_id": o.client_order_id}, limit=1)
        row = rows[0] if rows else {"client_order_id": o.client_order_id, "side": o.side, "broker": "tsx_sim",
                                    "symbol": o.symbol, "parts": {}}
        record_fill(ctx, state, row, o.filled_qty, o.filled_avg_price, o.source_ts, "tsx_sim:yfinance",
                    o.slippage_bps, o.fees)
        db.update("orders", {"status": "filled", "delayed": o.delayed}, {"client_order_id": o.client_order_id})
    for o in state.sim.orders.values():
        if o.status in ("expired", "canceled"):
            db.update("orders", {"status": o.status}, {"client_order_id": o.client_order_id})


def _slip(row: dict, px: float | None) -> float | None:
    last = row.get("last_price")
    if not px or not last:
        return None
    s = (px / float(last) - 1) * 1e4
    return round(s if row["side"] == "buy" else -s, 2)


def reconcile(ctx: Ctx, state: RunState, us_pos: dict[str, dict], st: dict) -> None:
    """Alpaca is the truth for the US sleeve: make the live books sum to its positions."""
    books_us = {k: b for k, b in state.books.items() if k[1] == "US" and not b.shadow}
    book_sum: dict[str, float] = {}
    for b in books_us.values():
        for s, q in b.qty.items():
            book_sum[s] = book_sum.get(s, 0.0) + q
    real = {s: float(p["qty"]) for s, p in us_pos.items()}
    mism = []
    for s in set(real) | set(book_sum):
        d = real.get(s, 0.0) - book_sum.get(s, 0.0)
        if abs(d) > 1e-6:
            mism.append((s, d))
            holders = [b for b in books_us.values() if b.qty.get(s)]
            target = max(holders, key=lambda b: abs(b.qty[s])) if holders else \
                state.books.setdefault(("UNATTRIBUTED", "US"), VirtualBook("UNATTRIBUTED", "US", 0.0))
            px = float(us_pos[s]["avg_entry_price"]) if s in us_pos else target.avg_cost.get(s, 0.0)
            target.fill(s, d, px)
    n = int(st.get("reconcile_mismatch_runs", 0) or 0)
    if mism:
        n += 1
        lvl = "ERROR" if n >= 3 else "WARN"
        ctx.log.event(lvl, "reconcile", f"US books differed from Alpaca on {len(mism)} symbols; corrected to Alpaca"
                      + (" (repeated mismatches: check the engine)" if n >= 3 else ""), {"diffs": dict(mism)})
    else:
        n = 0
    ctx.db.set_setting("reconcile_mismatch_runs", n)


def flatten_all(ctx: Ctx, deps: Deps, state: RunState, now: pd.Timestamp) -> None:
    try:
        deps.alpaca.close_all()
    except Exception as exc:
        ctx.log.error("kill_switch", "Alpaca close_all failed", error=str(exc))
    state.sim.cancel_all()
    for s, p in list(state.ca_pos.items()):
        if p["qty"] > 0:
            cid = make_client_order_id(ctx.run_id, "KILL", s, "sell")
            state.sim.submit(s, int(p["qty"]), "sell", "day", cid, None, now)
            parts = {b.strategy_id: -int(b.qty.get(s, 0)) for (sid, sl), b in state.books.items()
                     if sl == "CA" and not b.shadow and b.qty.get(s)}
            ctx.db.upsert("orders", {"client_order_id": cid, "run_id": ctx.run_id, "broker": "tsx_sim", "symbol": s,
                                     "side": "sell", "qty": int(p["qty"]), "type": "market", "tif": "day",
                                     "status": "new", "submitted_at": now, "parts": parts, "strategy_tag": "KILL"},
                          "client_order_id")


def make_and_submit(ctx, deps, state, strategies, live, bt, sw, prices, stale, usdcad, total, cash, ph, earn,
                    regime, sig, last_day: bool = False, winding: list[str] | None = None,
                    exits: dict[str, str] | None = None, pmp=None) -> list:
    cfg, db, log, now, meta = ctx.cfg, ctx.db, ctx.log, ctx.now, ctx.meta
    band = cfg["risk"]["rebalance_band"]
    pend, pend_buys = {}, {}
    for sleeve, broker_name in (("US", "alpaca"), ("CA", "tsx_sim")):
        pend[sleeve], pend_buys[sleeve] = pending_orders(db, broker_name)
    targets: dict[str, dict[str, dict[str, int]]] = {"US": {}, "CA": {}}
    for sid in live:
        s = strategies[sid]
        per = bt.per_strategy.get(sid, {})
        alloc = sw.get(sid, 0.0) * total
        for sleeve in ("US", "CA"):
            book = state.books.setdefault((sid, sleeve), VirtualBook(sid, sleeve, 0.0))
            cur = {k: int(round(v)) for k, v in book.qty.items()}
            for k, v in pend[sleeve].get(sid, {}).items():  # open orders count as already held
                cur[k] = cur.get(k, 0) + v
            fx = usdcad if sleeve == "CA" else 1.0
            sig_t = {}
            for sym, frac in per.items():
                if _market_of(meta, sym) != sleeve or sym not in prices:
                    continue
                sig_t[sym] = int(frac * total * fx / prices[sym])
            ex = s.execution
            if last_day and closing_out(ph[sleeve]):
                sig_t, ex = {}, "close"  # a break in trading follows today's close: exit, and stay out, before it
            want = {} if last_day and closing_out(ph[sleeve]) else desired_now(ex, ph[sleeve], sig_t, cur)
            if want is None:
                want = cur
            final = {}
            for sym in set(want) | set(cur):
                t, c = int(want.get(sym, 0)), cur.get(sym, 0)
                if pmp is not None:
                    t = adjust_target(pmp, sid, sym, t, c)
                if sym in stale and t != c:
                    log.info("risk", f"{sid}: {sym} stale, holding {c}", strategy=sid)
                    t = c
                if _opens(t, c) and getattr(s, "single_stock_short_horizon", False) and cfg["risk"]["earnings_blackout"] \
                        and in_earnings_blackout(sym, now.tz_convert("America/New_York").tz_localize(None), earn,
                                                 cfg["risk"]["earnings_blackout_days"], sleeve):
                    log.info("risk", f"{sid}: {sym} in earnings blackout, no new positions", strategy=sid)
                    t = c
                if t and c and abs(t - c) * prices.get(sym, 0) / fx < band * max(alloc, 1.0):
                    t = c  # inside the rebalance band
                if t:
                    final[sym] = t
            targets[sleeve][sid] = final
    winding = [w for w in (winding or []) if w not in live]
    for sid in winding:  # no longer holds capital: sell its shares while the market is open (stale symbols wait)
        for sleeve in ("US", "CA"):
            book = state.books.get((sid, sleeve))
            if book is None or not book.qty:
                continue
            cur = {k: int(round(v)) for k, v in book.qty.items()}
            for k, v in pend[sleeve].get(sid, {}).items():
                cur[k] = cur.get(k, 0) + v
            want = {} if last_day and closing_out(ph[sleeve]) else desired_now("intraday", ph[sleeve], {}, cur)
            targets[sleeve][sid] = cur if want is None else {k: c for k, c in cur.items() if k in stale and c}
    submitted = []
    for sleeve, broker_name in (("US", "alpaca"), ("CA", "tsx_sim")):
        books = [state.books[(sid, sleeve)] for sid in [*live, *winding] if (sid, sleeve) in state.books]
        netted = net_targets(books, targets[sleeve], pend[sleeve])
        closing = last_day and closing_out(ph[sleeve])
        execution_of = {sid: ("close" if closing else strategies[sid].execution) for sid in live}
        execution_of.update({sid: ("close" if closing else "intraday") for sid in winding})
        held: dict[str, int] = {}  # what the broker holds per symbol, open orders included (short rules)
        for (_sid, sl), b in state.books.items():
            if sl == sleeve and not b.shadow:
                for k, q in b.qty.items():
                    held[k] = held.get(k, 0) + int(round(q))
        for p_ in pend[sleeve].values():
            for k, q in p_.items():
                held[k] = held.get(k, 0) + int(q)
        orders, notes = build_orders(netted, prices, execution_of, ph[sleeve], broker_name, ctx.run_id, cfg, stale, held)
        if sleeve == "US":
            orders, n2 = enforce_buying_power(orders, state.ledger.us_buying_power(cash) - pend_buys["US"])
        else:
            orders, n2 = enforce_buying_power(orders, max(state.ledger.ca_cash_cad, 0.0) - pend_buys["CA"])
        for n in notes + n2:
            log.info("orders", n)
        for o in orders:
            submitted.append(submit_one(ctx, deps, state, o, strategies, sig, regime, bt, sleeve, usdcad, total, exits))
    # poll US day orders for fills (opg/cls fill at the auction, picked up by a later run)
    day_ids = [o.client_order_id for o, r in submitted if o.broker == "alpaca" and o.tif == "day" and r.status != "rejected"]
    if day_ids:
        res = deps.alpaca.poll(day_ids, seconds=cfg["alpaca"]["fill_poll_seconds"])
        for cid, r in res.items():
            row = db.select("orders", eq={"client_order_id": cid}, limit=1)[0]
            if r.filled_qty > float(row.get("filled_qty") or 0):
                record_fill(ctx, state, row, r.filled_qty, r.filled_avg_price, None, "alpaca", _slip(row, r.filled_avg_price))
            db.update("orders", {"status": r.status}, {"client_order_id": cid})
    return submitted


def _opens(t: int, c: int) -> bool:
    """True if moving from ``c`` to ``t`` shares opens or enlarges a position (long or short)."""
    return (t > 0 and t > c) or (t < 0 and t < c)


def submit_one(ctx, deps, state, o, strategies, sig, regime, bt, sleeve, usdcad, total, exits=None):
    db, log, now = ctx.db, ctx.log, ctx.now
    if o.broker == "alpaca":
        r = deps.alpaca.submit(o.symbol, o.qty, o.side, o.tif, o.client_order_id, o.limit_price)
    else:
        r = state.sim.submit(o.symbol, o.qty, o.side, o.tif, o.client_order_id, o.limit_price, now)
    if r.duplicate:
        log.info("orders", f"{o.client_order_id} already exists (re-run); not resubmitted")
    row = {**o.row(ctx.run_id, now), "status": r.status, "broker_order_id": r.broker_order_id, "error": r.error,
           "filled_qty": 0, "notes": o.notes}
    if r.duplicate:
        existing = db.select("orders", eq={"client_order_id": o.client_order_id}, limit=1)
        if existing:
            return o, r
    db.upsert("orders", row, "client_order_id")
    if r.status == "rejected":
        log.warn("orders", f"{o.client_order_id} rejected", error=r.error)
    # one explanation per order: which strategies asked for it and why
    exits = exits or {}
    for sid, d in o.parts.items():
        s = strategies.get(sid)
        if s is None:  # spec unavailable (e.g. deleted): still explain the order
            db.insert("trade_explanations", {
                "client_order_id": o.client_order_id, "strategy_id": sid, "hypothesis": None,
                "signal_snapshot": {"shares_delta": d, "price": o.last}, "regime": regime, "target_weight": 0.0,
                "rationale_text": f"{sid} sells {abs(d)} {o.symbol}: {exits.get(sid, 'winding down a strategy without capital')}.",
                "expected_hold_days": None, "ts": now})
            continue
        w_target = bt.per_strategy.get(sid, {}).get(o.symbol, 0.0)
        db.insert("trade_explanations", {
            "client_order_id": o.client_order_id, "strategy_id": sid, "hypothesis": s.hypothesis,
            "signal_snapshot": {"strategy_weight": (sig.get(sid) or {}).get(o.symbol, 0.0), "book_weight": w_target,
                                "shares_delta": d, "price": o.last},
            "regime": regime,
            "rationale_text": _rationale(s, o, d, w_target, regime, sleeve, exits.get(sid)),
            "target_weight": w_target, "expected_hold_days": getattr(s, "expected_hold_days", None), "ts": now})
    return o, r


def _rationale(s, o, d: int, w: float, regime: str, sleeve: str, exit_why: str | None = None) -> str:
    verb = "buy" if d > 0 else "sell"
    if d > 0 and w < 0:
        verb = "buy back (cover)"
    elif d < 0 and w < 0:
        verb = "sell short"
    hold = getattr(s, "expected_hold_days", None)
    tif = {"opg": "at the opening auction", "cls": "at the closing auction", "day": f"with a limit at {o.limit_price}"}[o.tif]
    if exit_why and d < 0:
        return f"{s.name} ({s.id}) sells {abs(d)} {o.symbol} {tif} ({sleeve} sleeve): {exit_why}."
    note = (getattr(s, "symbol_notes", None) or {}).get(o.symbol)
    if note:  # council trades: the pitch's thesis or the exit rule that fired
        return f"{s.name} {verb}s {abs(d)} {o.symbol} {tif} ({sleeve} sleeve), regime {regime}: {note}."
    rules = getattr(s, "rules_text", "") or s.name
    return (f"{s.name} ({s.id}) wants to {verb} {abs(d)} {o.symbol} {tif}: target {w:.1%} of the total book "
            f"({sleeve} sleeve), regime {regime}. Rule: {rules}. Expected hold ~{hold} trading days. "
            f"Why: {s.hypothesis}")


def update_shadows(ctx, state, strategies, shadow_ids, sig, prices, stale, usdcad, total, ph, last_day=False) -> None:
    """Every non-live candidate trades a zero-capital book on live prices (with modelled slippage)."""
    cfg, meta = ctx.cfg, ctx.meta
    cm = build_cost_model(cfg, meta)
    notional = total * cfg["allocator"]["max_weight_per_strategy"]
    log_rows: list[dict] = []
    for sid in shadow_ids:
        s, w = strategies.get(sid), sig.get(sid)
        if s is None or w is None:
            continue
        if any(not b.shadow and b.qty for (k, _), b in state.books.items() if k == sid):
            continue  # still selling real shares from an earlier capital stage
        for sleeve in ("US", "CA"):
            book = state.books.setdefault((sid, sleeve), VirtualBook(sid, sleeve, 0.0, shadow=True))
            book.shadow = True
            fx = usdcad if sleeve == "CA" else 1.0
            t = {sym: int(v * notional * fx / prices[sym]) for sym, v in w.items()
                 if _market_of(meta, sym) == sleeve and sym in prices and sym not in stale}
            cur = {k: int(round(v)) for k, v in book.qty.items()}
            ex = s.execution
            if last_day and closing_out(ph[sleeve]):
                t, ex = {}, "close"
            want = {} if last_day and closing_out(ph[sleeve]) else desired_now(ex, ph[sleeve], t, cur)
            if want is None:
                continue
            band, min_usd = cfg["risk"]["rebalance_band"], cfg["risk"]["min_order_usd"]
            for sym in set(want) | set(cur):
                tq, cq = int(want.get(sym, 0)), cur.get(sym, 0)
                d = tq - cq
                if not d or sym in stale or sym not in prices:
                    continue
                # the same filters as the capital path (make_and_submit / build_orders), so a shadow record
                # doesn't churn single shares as prices move around a rounding boundary
                if tq and cq and abs(d) * prices[sym] / fx < band * notional:
                    continue  # inside the rebalance band
                if abs(d) * prices[sym] / fx < min_usd:
                    continue  # below the minimum order size
                slip = float(cm.slippage_bps().get(sym, 8.0)) / 1e4
                px = prices[sym] * (1 + slip if d > 0 else 1 - slip)
                book.fill(sym, d, px)
                log_rows.append({"ts": ctx.now, "run_id": ctx.run_id, "strategy_id": sid, "sleeve": sleeve,
                                 "symbol": sym, "qty": d, "price": round(px, 4),
                                 "currency": "CAD" if sleeve == "CA" else "USD"})
    if log_rows:
        try:  # the record is for the nightly report; a logging failure must never stop trading
            ctx.db.insert("shadow_trades", log_rows)
        except Exception as exc:  # noqa: BLE001
            ctx.log.warn("shadow", "could not record shadow trades", error=str(exc))


def write_positions_equity(ctx, state, us_pos, equity, cash, ca_val, usdcad, prices, total, md, sw) -> None:
    db, now = ctx.db, ctx.now
    rows = []
    for s, p in us_pos.items():
        rows.append({"ts": now, "sleeve": "US", "symbol": s, "qty": float(p["qty"]), "avg_cost": float(p["avg_entry_price"]),
                     "last": prices.get(s, float(p.get("current_price") or 0)), "market_value": float(p["market_value"]),
                     "unrealized_pnl": float(p["unrealized_pl"]), "strategy_id": None, "currency": "USD"})
    for s, p in state.ca_pos.items():
        last = prices.get(s, p["avg_cost"])
        rows.append({"ts": now, "sleeve": "CA", "symbol": s, "qty": p["qty"], "avg_cost": p["avg_cost"], "last": last,
                     "market_value": p["qty"] * last, "unrealized_pnl": p["qty"] * (last - p["avg_cost"]),
                     "strategy_id": None, "currency": "CAD"})
    for (sid, sleeve), b in state.books.items():
        for s, q in b.qty.items():
            last = prices.get(s, b.avg_cost.get(s, 0.0))
            rows.append({"ts": now, "sleeve": sleeve, "symbol": s, "qty": q, "avg_cost": b.avg_cost.get(s), "last": last,
                         "market_value": q * last, "unrealized_pnl": q * (last - b.avg_cost.get(s, last)),
                         "strategy_id": sid, "shadow": b.shadow, "currency": "CAD" if sleeve == "CA" else "USD"})
    if rows:
        db.insert("positions", rows)
    us_eq = state.ledger.us_equity(equity)
    ca_eq_cad = state.ledger.ca_equity_cad(ca_val)
    gross_us = sum(abs(float(p["market_value"])) for p in us_pos.values())  # longs + |shorts| (D-044)
    eq_rows = [
        {"ts": now, "scope": "total", "equity_usd": total, "equity_cad": total * usdcad, "cash": cash - state.ledger.reserved_usd
         + state.ledger.ca_cash_cad / usdcad, "exposure": (gross_us + ca_val / usdcad) / total if total else 0, "usdcad": usdcad},
        {"ts": now, "scope": "us", "equity_usd": us_eq, "equity_cad": us_eq * usdcad, "cash": cash - state.ledger.reserved_usd,
         "exposure": gross_us / us_eq if us_eq else 0, "usdcad": usdcad},
    ]
    if tsx_enabled(ctx.cfg):
        eq_rows.append({"ts": now, "scope": "ca", "equity_usd": ca_eq_cad / usdcad, "equity_cad": ca_eq_cad,
                        "cash": state.ledger.ca_cash_cad, "exposure": ca_val / ca_eq_cad if ca_eq_cad else 0, "usdcad": usdcad})
    by_sid: dict[str, float] = {}
    for (sid, sleeve), b in state.books.items():
        v = b.value(prices)
        by_sid[sid] = by_sid.get(sid, 0.0) + (v / usdcad if sleeve == "CA" else v)
    for sid, pnl in by_sid.items():
        eq_rows.append({"ts": now, "scope": f"strategy:{sid}", "equity_usd": pnl, "equity_cad": pnl * usdcad, "cash": None,
                        "exposure": None, "alloc_usd": sw.get(sid, 0.0) * total, "usdcad": usdcad})
    db.insert("equity_curve", eq_rows)
    write_risk(ctx, total, us_pos, state, prices, usdcad, md, us_eq)


def write_risk(ctx, total, us_pos, state, prices, usdcad, md, us_eq) -> None:
    db, cfg, meta = ctx.db, ctx.cfg, ctx.meta
    rows = db.select("equity_curve", eq={"scope": "total"}, order="ts.asc")
    df = pd.DataFrame(rows)
    r = pd.Series(dtype=float)
    if len(df):
        df = exclude_pause_pnl(df, excluded_pauses(cfg, db))
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        daily = df.set_index("ts")["equity_usd"].resample("1D").last().dropna()
        r = daily.pct_change().dropna()
    exp = {}
    for s, p in us_pos.items():
        exp[s] = float(p["market_value"]) / total
    for s, p in state.ca_pos.items():
        exp[s] = p["qty"] * prices.get(s, p["avg_cost"]) / usdcad / total
    sectors: dict[str, float] = {}
    for s, w in exp.items():
        sec = meta.at[s, "sector"] if s in meta.index else "Unknown"
        sectors[sec] = sectors.get(sec, 0.0) + w
    exempt = set(cfg["risk"]["sector_cap_exempt"])
    single = max([abs(w) / (cfg["risk"]["max_single_etf"] if meta.at[s, "asset_type"] == "etf" else cfg["risk"]["max_single_stock"])
                  for s, w in exp.items() if s in meta.index] or [0.0])
    sect = max([w / cfg["risk"]["max_sector"] for k, w in sectors.items() if k not in exempt] or [0.0])
    # betas from daily panel returns of the current holdings (portfolio-weighted)
    beta_spy = beta_xiu = None
    try:
        rets = md.px("close").pct_change(fill_method=None).tail(126)
        port = sum(rets[s].fillna(0) * w for s, w in exp.items() if s in rets)
        if isinstance(port, pd.Series):
            for name, b in (("SPY", "beta_spy"), ("EWC", "beta_xiu")):  # beta_xiu: Canada beta, vs EWC since D-045
                if name not in rets:
                    continue
                x = rets[name].fillna(0)
                val = float(port.cov(x) / x.var()) if x.var() > 0 else None
                if b == "beta_spy":
                    beta_spy = val
                else:
                    beta_xiu = val
    except Exception:
        pass
    var95, cvar95 = var_cvar_hist(r) if len(r) >= 5 else (None, None)
    db.insert("risk_metrics", {"ts": ctx.now, "var_95": var95, "cvar_95": cvar95, "vol_ann": vol_ann(r) if len(r) >= 5 else None,
                               "beta_spy": beta_spy, "beta_xiu": beta_xiu, "max_dd": max_drawdown(r) if len(r) else 0.0,
                               "gross_exposure": sum(abs(v) for v in exp.values()), "sector_exposure": sectors,
                               "limit_utilization": {"single_name": single, "sector": sect,
                                                     "gross_us": sum(abs(float(p["market_value"])) for p in us_pos.values())
                                                     / max(us_eq, 1),
                                                     "long_us": sum(max(float(p["market_value"]), 0.0) for p in us_pos.values())
                                                     / max(us_eq, 1),
                                                     "short_us": -sum(min(float(p["market_value"]), 0.0) for p in us_pos.values())
                                                     / max(us_eq, 1)}})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="in-memory DB + simulated Alpaca; real market data")
    ap.add_argument("--now", help="override the clock (ISO timestamp, UTC) for testing")
    a = ap.parse_args(argv)
    now = pd.Timestamp(a.now, tz="UTC") if a.now else None
    from quant.config import Secrets

    sec = Secrets.from_env()
    if not a.dry and not (sec.has_db and sec.has_alpaca):
        print("Trade run needs ALPACA_KEY/ALPACA_SECRET and SUPABASE_URL/SUPABASE_SERVICE_KEY (GitHub secrets); "
              "use --dry to run without them.")
        return 1
    ctx = make_ctx("trade", "T", dry=a.dry, now=now)
    try:
        summary = run(ctx, real_deps(ctx, a.dry))
        finish(ctx, summary.get("status", "ok"), summary=summary)
        ctx.log.info("run", "Trade run finished", **summary)
        return 0
    except SafetyStop as exc:
        ctx.log.event("CRITICAL", "safety", str(exc))
        finish(ctx, "halted", error=str(exc))
        return 2
    except Exception as exc:
        ctx.log.error("run", f"Trade run failed: {exc}")
        finish(ctx, "error", error=str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
