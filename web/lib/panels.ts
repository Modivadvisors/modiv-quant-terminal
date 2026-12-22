// Panel aggregators. Each returns plain JSON built from DB rows; every derived number has its formula
// next to it so a figure on screen traces back to a row and a line of code.
import "server-only";
import { q, settings, num, Row, MOCK } from "./db";
import { etDate, marketStatus, nextTradeRun, testWindow, anyOpen, session } from "./calendar";
import { yahooChart } from "./yahoo";
import { liveQuotes } from "./live";

const DAY = 86_400_000;

// ---------------------------------------------------------------------------------------------- helpers
function cfgOf(st: Record<string, any>): { config: any; universe: any[]; events: any[] } {
  const snap = st.config_snapshot || {};
  return { config: snap.config || {}, universe: snap.universe || [], events: snap.events || [] };
}

/** Latest row per symbol among recent snapshots (snapshots are written in batches with one ts). */
async function latestQuotes(symbols?: string[]): Promise<Record<string, Row>> {
  const head = await q("market_snapshots", { order: "ts.desc", limit: 1, select: "ts" });
  if (!head.length) return {};
  const since = new Date(new Date(head[0].ts).getTime() - 3 * DAY).toISOString();
  const rows = await q("market_snapshots", {
    gte: { ts: since },
    ...(symbols ? { inList: { symbol: symbols } } : {}),
    order: "ts.desc",
    limit: 5000,
  });
  // a trade run writes the traded quotes and the monitor quotes with the same ts; prefer the row that
  // carries a change % (the monitor's, which knows the previous close)
  const out: Record<string, Row> = {};
  for (const r of rows) {
    const o = out[r.symbol];
    if (!o || (o.change_pct === null && r.change_pct !== null && r.ts === o.ts)) out[r.symbol] = r;
  }
  return out;
}

/** Live quotes (lib/live.ts) with the engine's last snapshot as the fallback for anything the live
 *  sources cannot price. `source` says which: alpaca-iex / yahoo (live) or the snapshot's own source. */
async function quotes(symbols: string[]): Promise<Record<string, Row>> {
  const [snap, live] = await Promise.all([latestQuotes(symbols), MOCK ? Promise.resolve({}) : liveQuotes(symbols)]);
  const out: Record<string, Row> = {};
  for (const sym of symbols) {
    const l = (live as Record<string, any>)[sym];
    if (l && l.last !== null) out[sym] = { ...l, live: true };
    else if (snap[sym]) out[sym] = { ...snap[sym], live: false };
  }
  return out;
}

/** Re-mark the broker book (latest engine positions) at live prices: per-position live prices and the
 *  USD change in book value since the engine's last run. Cash doesn't move between runs, so
 *  live equity ≈ last run's equity + delta. */
async function liveMark() {
  const head = await q("positions", { order: "ts.desc", limit: 1, select: "ts" });
  const ts = head[0]?.ts;
  const rows = ts ? (await q("positions", { eq: { ts } })).filter((r) => !r.strategy_id && Number(r.qty)) : [];
  const syms = [...new Set(rows.map((r) => r.symbol as string))];
  const qs = await quotes([...syms, "CAD=X"]);
  const tot = await q("equity_curve", { eq: { scope: "total" }, order: "ts.desc", limit: 1 });
  const fxRun = num(tot[0]?.usdcad) || 1;
  const fxLive = qs["CAD=X"]?.live ? Number(qs["CAD=X"].last) : fxRun;
  let delta = 0, marked = 0;
  const px: Record<string, { last: number; live: boolean; ts: string | null }> = {};
  for (const r of rows) {
    const qt = qs[r.symbol];
    const lastLive = qt?.live ? Number(qt.last) : Number(r.last);
    px[r.symbol] = { last: lastLive, live: !!qt?.live, ts: qt?.ts ?? null };
    const ca = r.sleeve === "CA";
    const before = Number(r.market_value) / (ca ? fxRun : 1);
    const after = Number(r.qty) * lastLive / (ca ? fxLive : 1);
    delta += after - before;
    if (qt?.live) marked++;
  }
  return { runTs: ts ?? null, delta, px, positions: rows.length, marked, usdcad: fxLive, asOf: new Date().toISOString() };
}

function etMidnightUtc(d: Date): number {
  // 00:00 America/New_York on d's ET date, as a UTC instant
  const day = etDate(d);
  for (const off of [5, 4]) {
    const t = new Date(`${day}T0${off}:00:00Z`);
    if (etDate(new Date(t.getTime() - 1)) !== day && etDate(t) === day) return t.getTime();
  }
  return new Date(`${day}T05:00:00Z`).getTime();
}

function weekStartUtc(d: Date): number {
  const mid = etMidnightUtc(d);
  const dow = new Date(mid + 12 * 3600_000).getUTCDay(); // noon of the ET day
  return mid - ((dow + 6) % 7) * DAY;
}

/** Last value at or before t (rows sorted by ts asc). */
function asOf(rows: Row[], t: number, key: string): number | null {
  let v: number | null = null;
  for (const r of rows) {
    if (new Date(r.ts).getTime() > t) break;
    v = num(r[key]);
  }
  return v;
}

/** The pauses whose P&L is left out of test results (D-051); same rule as the engine's jobs/window.py. */
function excludedPauses(st: Record<string, any>): [string, string][] {
  const tw = cfgOf(st).config.test_window ?? {};
  return tw.exclude_pause_pnl === false ? [] : st.test_pauses ?? tw.pauses ?? [];
}

/** Take each pause's P&L (first mark after it − last mark before it) out of every later mark. Rows sorted by
 *  ts asc. Adds pause_usd, the running total taken out, so equity_usd + pause_usd is the recorded value. */
function excludePausePnl(rows: Row[], pauses: [string, string][]): Row[] {
  const out = rows.map((r) => ({ ...r, pause_usd: 0 })) as Row[];
  for (const [a, b] of pauses) {
    let before: number | null = null, gap: number | null = null;
    rows.forEach((r, i) => {
      const day = etDate(new Date(r.ts)), v = Number(r.equity_usd);
      if (day < a) before = v;
      else if (before === null) return; // nothing was held going into this pause
      else if (day <= b) out[i].pause_usd += v - before;
      else out[i].pause_usd += gap ??= v - before;
    });
  }
  return out.map((r) => ({ ...r, equity_usd: Number(r.equity_usd) - r.pause_usd }));
}

function dailyLast(rows: Row[], key: string): { day: string; v: number }[] {
  const m = new Map<string, number>();
  for (const r of rows) {
    const v = num(r[key]);
    if (v !== null) m.set(etDate(new Date(r.ts)), v);
  }
  return [...m.entries()].sort().map(([day, v]) => ({ day, v }));
}

const mean = (x: number[]) => (x.length ? x.reduce((a, b) => a + b, 0) / x.length : 0);
const std = (x: number[]) => {
  if (x.length < 2) return 0;
  const m = mean(x);
  return Math.sqrt(x.reduce((a, b) => a + (b - m) ** 2, 0) / (x.length - 1));
};

function firstLine(s: string | null | undefined, n = 140): string {
  if (!s) return "";
  const l = s.split(/\n|(?<=\.)\s/)[0];
  return l.length > n ? l.slice(0, n - 1) + "…" : l;
}

// ---------------------------------------------------------------------------------------------- status + tape
export async function status() {
  const now = new Date();
  const st = await settings();
  const { config } = cfgOf(st);
  const [hb, lastRun, errs, usage, acct] = await Promise.all([
    q("heartbeats", { order: "ts.desc", limit: 20 }),
    q("runs", { order: "started_at.desc", limit: 1 }),
    q("events_log", { gte: { ts: new Date(etMidnightUtc(now)).toISOString() }, inList: { level: ["ERROR", "CRITICAL"] }, select: "id", limit: 1000 }),
    q("actions_usage", { order: "month.desc", limit: 1 }),
    q("events_log", { eq: { category: "account" }, order: "ts.desc", limit: 1 }),
  ]);
  const beat = hb[0] ? new Date(hb[0].ts) : null;
  const ageMin = beat ? Math.max(0, (now.getTime() - beat.getTime()) / 60000) : null;
  const open = anyOpen(now);
  // green: heartbeat < 20 min old during market hours; outside hours the engine is idle by design
  const engine = ageMin === null ? "NO DATA" : open ? (ageMin < 20 ? "OK" : "STALE") : "IDLE";
  const tapeSyms: string[] = config.monitor?.ticker_tape || ["^GSPC", "^IXIC", "^GSPTSE", "ES=F", "CAD=X", "^VIX", "^TNX", "CL=F", "GC=F"];
  const quotes_ = await quotes(tapeSyms);
  const acctAge = acct[0] ? (now.getTime() - new Date(acct[0].ts).getTime()) / 60000 : null;
  return {
    now: now.toISOString(),
    marketOpen: open,
    markets: { NYSE: marketStatus("US", now), TSX: marketStatus("CA", now) },
    engine,
    heartbeat: beat?.toISOString() ?? null,
    heartbeatAgeMin: ageMin,
    lastRun: lastRun[0] ? { id: lastRun[0].run_id, type: lastRun[0].type, status: lastRun[0].status, at: lastRun[0].started_at } : null,
    nextRun: nextTradeRun(now).toISOString(),
    alpaca: acct[0] ? { ok: true, at: acct[0].ts, ageMin: acctAge, status: acct[0].payload?.status ?? null } : { ok: false },
    errorsToday: errs.length,
    tradingEnabled: st.TRADING_ENABLED !== false,
    haltUntil: st.halt_until ?? null,
    actions: usage[0] ? { month: usage[0].month, used: num(usage[0].minutes_used), projected: num(usage[0].projected) } : null,
    tape: tapeSyms.map((s) => ({ symbol: s, last: num(quotes_[s]?.last), chg: num(quotes_[s]?.change_pct), delayed: !!quotes_[s]?.delayed, live: !!quotes_[s]?.live })),
  };
}

// ---------------------------------------------------------------------------------------------- MAIN
export async function main() {
  const now = new Date();
  const st = await settings();
  const { config } = cfgOf(st);
  const start: string = st.test_start_date || config.test_window?.start_date || "2026-12-14";
  const nDays: number = Number(st.test_trading_days || config.test_window?.trading_days || 5);
  const tw = testWindow({
    start, n: nDays, mode: st.test_mode || config.test_window?.mode || "fixed",
    end: st.test_end_date ?? config.test_window?.end_date ?? null,
    pauses: st.test_pauses ?? config.test_window?.pauses ?? [],
  });
  const sess = tw.sessions;
  const today = etDate(now);
  const done = sess.filter((d) => d < today || (d === today && session("US", d)! && now >= session("US", d)!.open)).length;
  const nextCp = tw.checkpoints.find((d) => d >= today) ?? null;
  const pauseNow = tw.pauses.find(([a, b]) => today >= a && today <= b) ?? null;
  const pauseNext = tw.pauses.find(([a]) => a > today) ?? null;
  const window = {
    mode: tw.mode, start, nextCheckpoint: nextCp, checkpointsDone: tw.checkpoints.filter((d) => d < today).length,
    pause: pauseNow, nextPause: pauseNext, resumes: pauseNow ? sess.find((d) => d > pauseNow[1]) ?? null : null,
  };
  const startingUsd: number = config.capital?.starting_usd ?? 100_000;

  const since = new Date(new Date(`${start}T00:00:00Z`).getTime() - 7 * DAY).toISOString();
  const [eq, us, ca, regime, liveSt, alerts, fills] = await Promise.all([
    q("equity_curve", { eq: { scope: "total" }, gte: { ts: since }, order: "ts.asc", limit: 10000 }),
    q("equity_curve", { eq: { scope: "us" }, order: "ts.desc", limit: 1 }),
    q("equity_curve", { eq: { scope: "ca" }, order: "ts.desc", limit: 1 }),
    q("regime", { order: "ts.desc", limit: 1 }),
    q("strategy_status", { inList: { status: ["live", "probation"] } }),
    q("events_log", { inList: { level: ["WARN", "ERROR", "CRITICAL"] }, gte: { ts: new Date(now.getTime() - 3 * DAY).toISOString() }, order: "ts.desc", limit: 12 }),
    q("fills", { order: "ts.desc", limit: 10 }),
  ]);

  // benchmark: 70% SPY / 30% EWC (MSCI Canada on NYSE Arca, USD; XIU.TO before D-045), rebased to our first point
  const bm = await q("market_snapshots", { inList: { symbol: ["SPY", "EWC"] }, gte: { ts: since }, order: "ts.asc", limit: 20000 });
  const byTs = new Map<string, Record<string, number>>();
  for (const r of bm) {
    const k = new Date(r.ts).toISOString();
    byTs.set(k, { ...(byTs.get(k) || {}), [r.symbol]: Number(r.last) });
  }
  const gaps = excludedPauses(st);
  const eqTest = excludePausePnl(eq, gaps); // the book as a test result: pauses contribute nothing (D-051)
  const curve: { t: number; eq: number; bench: number | null; spy: number | null; ewc: number | null }[] = [];
  type Px = { spy: number; ewc: number };
  let base = null as (Px & { eq: number }) | null;
  let stretch = 0, prevPx = null as Px | null;
  for (const r of eqTest) {
    const k = new Date(r.ts).toISOString();
    const b = byTs.get(k);
    const s = gaps.filter(([, end]) => etDate(new Date(r.ts)) > end).length;
    const e = Number(r.equity_usd);
    let bench = null, spy = null, ewc = null;
    if (b?.SPY && b?.EWC) {
      if (!base) base = { eq: e, spy: b.SPY, ewc: b.EWC };
      else if (s !== stretch && prevPx) { // first price after a pause: carry on from where the benchmark stopped
        base = { eq: base.eq, spy: base.spy * (b.SPY / prevPx.spy), ewc: base.ewc * (b.EWC / prevPx.ewc) };
      }
      stretch = s;
      prevPx = { spy: b.SPY, ewc: b.EWC };
      spy = base.eq * (b.SPY / base.spy);
      ewc = base.eq * (b.EWC / base.ewc);
      bench = base.eq * (0.7 * (b.SPY / base.spy) + 0.3 * (b.EWC / base.ewc));
    }
    curve.push({ t: new Date(r.ts).getTime() / 1000, eq: e, bench, spy, ewc });
  }
  const lm = await liveMark();
  const runLast = eq.length ? Number(eq[eq.length - 1].equity_usd) : null;
  const last = runLast === null ? null : runLast + lm.delta; // live re-mark of the last run's book
  // P&L is a test result, so pauses are left out: each reference is lifted by the pause P&L booked since, and
  // while a pause is running the last run's mark is used instead of the live one (the live move is pause P&L)
  const pauseUsd = eqTest.length ? Number(eqTest[eqTest.length - 1].pause_usd) : 0;
  const inPause = gaps.some(([a, b]) => today >= a && today <= b);
  const lift = (v: number | null) => (v === null ? null : v + pauseUsd);
  const dayOpen = lift(asOf(eqTest, etMidnightUtc(now) - 1, "equity_usd"));
  const weekOpen = lift(asOf(eqTest, weekStartUtc(now) - 1, "equity_usd"));
  const totalRef = startingUsd + pauseUsd;
  const testLast = inPause ? runLast : last;
  const pnl = (ref: number | null) => (testLast !== null && ref ? { usd: testLast - ref, pct: testLast / ref - 1 } : null);

  // live strategies, today's P&L = change in the virtual book's value since the ET day start
  const live = await Promise.all(
    liveSt.map(async (s) => {
      const rows = excludePausePnl(await q("equity_curve", { eq: { scope: `strategy:${s.strategy_id}` }, gte: { ts: since }, order: "ts.asc", limit: 5000 }), gaps);
      const v = rows.length ? Number(rows[rows.length - 1].equity_usd) : null;
      const open = asOf(rows, etMidnightUtc(now) - 1, "equity_usd") ?? 0;
      const meta = (await q("strategies", { eq: { strategy_id: s.strategy_id }, select: "strategy_id,name,family" }))[0] || {};
      return { id: s.strategy_id, status: s.status, name: meta.name, family: meta.family, pnlToday: v === null ? null : v - open, pnlTotal: v,
               alloc: rows.length ? num(rows[rows.length - 1].alloc_usd) : null };
    }),
  );

  const coids = fills.map((f) => f.client_order_id);
  const [ords, expl] = coids.length
    ? await Promise.all([q("orders", { inList: { client_order_id: coids } }), q("trade_explanations", { inList: { client_order_id: coids } })])
    : [[], []];
  const om = Object.fromEntries(ords.map((o) => [o.client_order_id, o]));
  const em = Object.fromEntries(expl.map((e) => [e.client_order_id, e]));
  const trades = fills.map((f) => ({
    ts: f.ts, symbol: f.symbol, broker: f.broker, qty: num(f.qty), price: num(f.price),
    side: Number(f.qty) >= 0 ? "BUY" : "SELL", strategy: om[f.client_order_id]?.strategy_tag ?? null,
    reason: firstLine(em[f.client_order_id]?.rationale_text),
  }));

  return {
    day: done, days: tw.mode === "fixed" ? nDays : null, sessions: tw.mode === "fixed" ? sess : sess.slice(0, 1), window, startingUsd,
    equity: last, equityRun: runLast, liveAsOf: lm.asOf, liveMarked: lm.marked, livePositions: lm.positions,
    refs: { today: dayOpen, week: weekOpen, total: totalRef }, pnl: { today: pnl(dayOpen), week: pnl(weekOpen), total: pnl(totalRef) },
    pauseUsd, inPause,
    sleeves: { us: us[0] ? num(us[0].equity_usd) : null, ca: ca[0] ? num(ca[0].equity_usd) : null, caCad: ca[0] ? num(ca[0].equity_cad) : null, usdcad: us[0] ? num(us[0].usdcad) : null },
    regime: regime[0] ? { label: regime[0].label, ts: regime[0].ts, components: regime[0].components } : null,
    curve, live, alerts: alerts.map((a) => ({ ts: a.ts, level: a.level, category: a.category, message: a.message })), trades,
  };
}

// ---------------------------------------------------------------------------------------------- MKT
const SECTOR_NAMES: Record<string, string> = {
  XLK: "TECH", XLF: "FINANCIALS", XLE: "ENERGY", XLV: "HEALTH", XLY: "CONS DISC", XLP: "CONS STPL", XLI: "INDUSTRIALS",
  XLU: "UTILITIES", XLB: "MATERIALS", XLRE: "REAL ESTATE", XLC: "COMM SVCS", "XFN.TO": "FINANCIALS", "XEG.TO": "ENERGY",
  "XMA.TO": "MATERIALS", "XGD.TO": "GOLD", "XIT.TO": "TECH", "XRE.TO": "REITS", "XUT.TO": "UTILITIES", "XST.TO": "CONS STPL",
};
const LABELS: Record<string, string> = {
  "^GSPC": "S&P 500", "^IXIC": "NASDAQ COMP", "^DJI": "DOW JONES", "^RUT": "RUSSELL 2000", "^GSPTSE": "S&P/TSX COMP",
  "ES=F": "S&P 500 FUT", "NQ=F": "NASDAQ 100 FUT", "YM=F": "DOW FUT", "RTY=F": "RUSSELL FUT", "CL=F": "WTI CRUDE",
  "BZ=F": "BRENT CRUDE", "NG=F": "NAT GAS", "GC=F": "GOLD", "SI=F": "SILVER", "HG=F": "COPPER", "CAD=X": "USDCAD",
  "DX-Y.NYB": "DXY", "EURUSD=X": "EURUSD", "JPY=X": "USDJPY", "^IRX": "US 13W", "^FVX": "US 5Y", "^TNX": "US 10Y",
  "^TYX": "US 30Y", "^VIX9D": "VIX 9D", "^VIX": "VIX", "^VIX3M": "VIX 3M", "^VIX6M": "VIX 6M",
};
const MACRO_LABELS: Record<string, string> = {
  DGS10: "US 10Y CMT", DGS2: "US 2Y CMT", T10Y2Y: "US 10Y-2Y", DFF: "FED FUNDS EFF", CPIAUCSL: "US CPI INDEX",
  UNRATE: "US UNEMPLOYMENT", BAMLH0A0HYM2: "US HY OAS", BOC_USDCAD: "BOC USDCAD", BOC_POLICY_RATE: "BOC POLICY RATE",
  BOC_GOC_2Y: "GOC 2Y", BOC_GOC_5Y: "GOC 5Y", BOC_GOC_10Y: "GOC 10Y", BOC_GOC_LONG: "GOC LONG",
};

export async function mkt() {
  const st = await settings();
  const { config, events } = cfgOf(st);
  const mon: Record<string, string[]> = config.monitor || {};
  const all = [...new Set(Object.values(mon).flat())];
  const qs = await quotes(all);
  const row = (s: string) => ({ symbol: s, name: LABELS[s] || SECTOR_NAMES[s] || s, last: num(qs[s]?.last),
    chg: num(qs[s]?.change_pct), delayed: !!qs[s]?.delayed, ts: qs[s]?.ts ?? null, source: qs[s]?.source ?? null, live: !!qs[s]?.live });
  const group = (k: string) => (mon[k] || []).map(row);

  // macro: last two prints of each series (FRED ids, BoC series as BOC_*)
  const macroRows = await q("macro_series", { gte: { date: new Date(Date.now() - 120 * DAY).toISOString().slice(0, 10) }, order: "date.desc", limit: 5000 });
  const macro: Record<string, { date: string; value: number | null; prev: number | null }> = {};
  for (const r of macroRows) {
    const m = macro[r.series_id];
    if (!m) macro[r.series_id] = { date: r.date, value: num(r.value), prev: null };
    else if (m.prev === null && r.date !== m.date) m.prev = num(r.value);
  }
  const usCurve = [["3M", "^IRX"], ["5Y", "^FVX"], ["10Y", "^TNX"], ["30Y", "^TYX"]].map(([t, s]) => ({ tenor: t, y: num(qs[s]?.last) }));
  const dgs2 = macro.DGS2?.value ?? null;
  if (dgs2 !== null) usCurve.splice(1, 0, { tenor: "2Y", y: dgs2 });
  const caCurve = [["2Y", "BOC_GOC_2Y"], ["5Y", "BOC_GOC_5Y"], ["10Y", "BOC_GOC_10Y"], ["LONG", "BOC_GOC_LONG"]].map(([t, s]) => ({ tenor: t, y: macro[s]?.value ?? null }));
  const today = etDate(new Date());
  return {
    usIndices: group("us_indices"), caIndices: group("ca_indices"), futures: group("futures"), fx: group("fx"),
    commodities: group("commodities"), rates: group("rates"), vol: group("vol"),
    sectorsUs: group("sectors_us"), sectorsCa: group("sectors_ca"),
    usCurve, caCurve,
    macro: Object.entries(macro).map(([id, m]) => ({ id, name: MACRO_LABELS[id] || id, ...m })).sort((a, b) => a.id.localeCompare(b.id)),
    asOf: new Date().toISOString(),
    events: (events || []).filter((e: any) => String(e.date) >= today).sort((a: any, b: any) => String(a.date).localeCompare(String(b.date))).slice(0, 25),
  };
}

// ---------------------------------------------------------------------------------------------- <TICKER> US|CN
export async function ticker(raw: string, mkt: string) {
  const st = await settings();
  const { universe } = cfgOf(st);
  const sym = raw.toUpperCase();
  // D-045: Canada trades through its New York listings, so `RY CN` opens RY (NYSE), the line we can trade
  const symbol = sym.replace(/\.TO$/, "");
  const meta = universe.find((u: any) => u.symbol === symbol) || null;
  const [daily, intraday, sig, pos, ords, qt] = await Promise.all([
    yahooChart(symbol, "1y", "1d").catch((e) => ({ error: String(e.message || e) })),
    yahooChart(symbol, "5d", "15m").catch((e) => ({ error: String(e.message || e) })),
    q("signals", { eq: { symbol }, order: "ts.desc", limit: 300 }),
    q("positions", { eq: { symbol }, order: "ts.desc", limit: 50 }),
    q("orders", { eq: { symbol }, order: "submitted_at.desc", limit: 100 }),
    quotes([symbol]),
  ]);
  const latestSig: Record<string, Row> = {};
  for (const s of sig) if (!latestSig[s.strategy_id]) latestSig[s.strategy_id] = s;
  const lastPosTs = pos[0]?.ts;
  // interlisted: RY.TO vs RY × USDCAD (a data-quality check, not a strategy)
  let interlisted: any = null;
  const pair = meta?.interlisted_pair;
  if (pair) {
    const [a, b, fx] = await Promise.all([
      yahooChart(symbol, "6mo", "1d").catch(() => null), yahooChart(pair, "6mo", "1d").catch(() => null), yahooChart("CAD=X", "6mo", "1d").catch(() => null),
    ]);
    if (a && b && fx && !("error" in a) && !("error" in b) && !("error" in fx)) {
      const caSide = symbol.endsWith(".TO") ? a : b, usSide = symbol.endsWith(".TO") ? b : a;
      const m = (rows: any[]) => new Map(rows.map((r) => [new Date(r.t * 1000).toISOString().slice(0, 10), r.c]));
      const usM = m(usSide.bars), fxM = m(fx.bars);
      const series = caSide.bars.map((r: any) => {
        const d = new Date(r.t * 1000).toISOString().slice(0, 10);
        const u = usM.get(d), f = fxM.get(d);
        return u && f ? { t: r.t, v: (r.c / (u * f) - 1) * 1e4 } : null; // premium in bps: CA / (US × USDCAD) − 1
      }).filter((x: any): x is { t: number; v: number } => x !== null);
      interlisted = { pair, series, last: series.length ? series[series.length - 1].v : null };
    }
  }
  return {
    symbol, market: mkt, meta, daily, intraday, quote: qt[symbol] ?? null,
    signals: Object.values(latestSig).map((s) => ({ strategy: s.strategy_id, ts: s.ts, value: num(s.value), weight: num(s.target_weight), status: s.status })),
    positions: pos.filter((p) => p.ts === lastPosTs).map((p) => ({ strategy: p.strategy_id, sleeve: p.sleeve, qty: num(p.qty), avg: num(p.avg_cost), last: num(p.last), mv: num(p.market_value), upnl: num(p.unrealized_pnl), shadow: p.shadow })),
    orders: ords.map((o) => ({ ts: o.submitted_at, side: o.side, qty: num(o.qty), status: o.status, fill: num(o.filled_avg_price), strategy: o.strategy_tag, broker: o.broker })),
    interlisted,
  };
}

// ---------------------------------------------------------------------------------------------- PORT
export async function port() {
  const st = await settings();
  const { universe } = cfgOf(st);
  const uni = Object.fromEntries(universe.map((u: any) => [u.symbol, u]));
  const head = await q("positions", { order: "ts.desc", limit: 1, select: "ts" });
  const ts = head[0]?.ts;
  const rows = ts ? await q("positions", { eq: { ts } }) : [];
  const [tot, us, ca, transfers, fills] = await Promise.all([
    q("equity_curve", { eq: { scope: "total" }, order: "ts.desc", limit: 1 }),
    q("equity_curve", { eq: { scope: "us" }, order: "ts.desc", limit: 1 }),
    q("equity_curve", { eq: { scope: "ca" }, order: "ts.desc", limit: 1 }),
    q("sleeve_transfers", { order: "ts.desc", limit: 50 }),
    q("fills", { order: "ts.asc", limit: 5000, select: "symbol,ts,qty" }),
  ]);
  const lm = await liveMark();
  const runTotal = num(tot[0]?.equity_usd) || 0;
  const total = runTotal + lm.delta; // re-marked at live prices (cash only changes when the engine trades)
  const usdcad = lm.usdcad;
  const firstBuy: Record<string, string> = {};
  for (const f of fills) if (Number(f.qty) > 0 && !firstBuy[f.symbol]) firstBuy[f.symbol] = f.ts;
  const owners: Record<string, string[]> = {};
  for (const r of rows) if (r.strategy_id && !r.shadow && Number(r.qty)) (owners[`${r.sleeve}:${r.symbol}`] ||= []).push(r.strategy_id);
  const broker = rows.filter((r) => !r.strategy_id);
  const blotter = broker.map((r) => {
    const px = lm.px[r.symbol];
    const last = px ? px.last : Number(r.last);
    const mvUsd = Number(r.qty) * last / (r.sleeve === "CA" ? usdcad : 1);
    const cost = Number(r.avg_cost) * Number(r.qty);
    const pnl = (last - Number(r.avg_cost)) * Number(r.qty); // sleeve currency
    const fb = firstBuy[r.symbol];
    return {
      symbol: r.symbol, sleeve: r.sleeve, qty: num(r.qty), avg: num(r.avg_cost), last, live: !!px?.live, ccy: r.currency,
      pnl, pnlPct: cost ? pnl / cost : null, weight: total ? mvUsd / total : null, mvUsd,
      owners: owners[`${r.sleeve}:${r.symbol}`] || [], daysHeld: fb ? Math.floor((Date.now() - new Date(fb).getTime()) / DAY) : null,
      sector: uni[r.symbol]?.sector ?? "?", assetType: uni[r.symbol]?.asset_type ?? "?",
      country: String(uni[r.symbol]?.group ?? "").startsWith("ca_") ? "CANADA (NYSE-LISTED)" : "US",
    };
  });
  const agg = (k: "country" | "sector" | "assetType") => {
    const m: Record<string, number> = {};
    for (const b of blotter) m[(b as any)[k]] = (m[(b as any)[k]] || 0) + (b.weight || 0);
    return Object.entries(m).map(([name, w]) => ({ name, w })).sort((a, b) => b.w - a.w);
  };
  return {
    ts, total, runTotal, usdcad, blotter, liveAsOf: lm.asOf, liveMarked: lm.marked,
    exposure: { country: agg("country"), sector: agg("sector"), assetType: agg("assetType") },
    cash: { usUsd: num(us[0]?.cash), caCad: num(ca[0]?.cash), reservedUsd: num(st.ledger?.reserved_usd), total: num(tot[0]?.cash) },
    transfers: transfers.map((t) => ({ ts: t.ts, direction: t.direction, usd: num(t.usd), fx: num(t.fx_rate), fxCost: num(t.fx_cost), cad: num(t.cad), norbert: num(t.norbert_cost_usd), source: t.fx_source })),
  };
}

// ---------------------------------------------------------------------------------------------- TRD
export async function trd() {
  const [orders, fills, expl] = await Promise.all([
    q("orders", { order: "submitted_at.desc", limit: 500 }),
    q("fills", { order: "ts.desc", limit: 2000 }),
    q("trade_explanations", { order: "ts.desc", limit: 2000 }),
  ]);
  const fm: Record<string, Row[]> = {};
  for (const f of fills) (fm[f.client_order_id] ||= []).push(f);
  const em: Record<string, Row[]> = {};
  for (const e of expl) (em[e.client_order_id] ||= []).push(e);
  return {
    rows: orders.map((o) => {
      const fs = fm[o.client_order_id] || [];
      const intended = num(o.limit_price) ?? num(o.last_price);
      const slipW = fs.filter((f) => f.slippage_bps !== null);
      return {
        id: o.client_order_id, ts: o.submitted_at, broker: o.broker, sleeve: o.broker === "tsx_sim" ? "CA" : "US",
        strategy: o.strategy_tag, parts: o.parts, symbol: o.symbol, side: o.side, qty: num(o.qty), type: o.type, tif: o.tif,
        intended, last: num(o.last_price), fill: num(o.filled_avg_price), filled: num(o.filled_qty), status: o.status, error: o.error,
        delayed: !!o.delayed,
        // qty-weighted slippage of this order's fills, as recorded by the broker adapter
        slipBps: slipW.length ? slipW.reduce((a, f) => a + Number(f.slippage_bps) * Math.abs(Number(f.qty)), 0) / slipW.reduce((a, f) => a + Math.abs(Number(f.qty)), 0) : null,
        fills: fs.map((f) => ({ ts: f.ts, qty: num(f.qty), price: num(f.price), fees: num(f.fees), slip: num(f.slippage_bps), quoteTs: f.quote_ts, source: f.source })),
        explanations: (em[o.client_order_id] || []).map((e) => ({ strategy: e.strategy_id, hypothesis: e.hypothesis, signal: e.signal_snapshot, regime: e.regime, rationale: e.rationale_text, weight: num(e.target_weight), hold: num(e.expected_hold_days) })),
      };
    }),
  };
}

// ---------------------------------------------------------------------------------------------- STRAT
async function liveStats(sid: string, bt: Row | undefined, notional?: number) {
  const st = await settings();
  const rows = excludePausePnl(await q("equity_curve", { eq: { scope: `strategy:${sid}` }, order: "ts.asc", limit: 10000 }), excludedPauses(st));
  // daily forward return = Δ(virtual book value) / capital allocated at the previous day's last run; shadow
  // books (no allocation) use the notional they trade: starting capital × max weight (engine forward_returns)
  if (notional === undefined) {
    const { config } = cfgOf(st);
    notional = (config.capital?.starting_usd ?? 100_000) * (config.allocator?.max_weight_per_strategy ?? 0.3);
  }
  const d = dailyLast(rows, "equity_usd");
  const a = dailyLast(rows, "alloc_usd");
  const am = new Map(a.map((x) => [x.day, x.v]));
  const r: number[] = [];
  for (let i = 1; i < d.length; i++) {
    const a0 = am.get(d[i - 1].day);
    const cap = a0 && a0 > 0 ? a0 : notional;
    r.push((d[i].v - d[i - 1].v) / cap);
  }
  const pnl = rows.length ? Number(rows[rows.length - 1].equity_usd) : null;
  const sharpe = r.length >= 3 && std(r) > 0 ? (mean(r) / std(r)) * Math.sqrt(252) : null;
  // z = (Σ live r − n·μ_bt) / (σ_bt·√n), the same formula the nightly review demotes on (lifecycle risk_check / review)
  const mu = num(bt?.metrics?.oos_mean_daily), sd = num(bt?.metrics?.oos_vol_daily);
  const z = r.length && sd ? (r.reduce((x, y) => x + y, 0) - (mu || 0) * r.length) / (sd * Math.sqrt(r.length)) : null;
  return { pnl, sharpe, z, days: r.length, curve: rows.map((x) => ({ t: new Date(x.ts).getTime() / 1000, v: Number(x.equity_usd), alloc: num(x.alloc_usd) })) };
}

const STAGES = ["live", "probation", "shadow", "cut", "retired"] as const;

export async function strat() {
  const [statuses, st, trials] = await Promise.all([
    q("strategy_status"), settings(),
    q("trials", { gte: { created_at: new Date(Date.now() - 86400000).toISOString() }, select: "trial_no,accepted,grp", limit: 20000 }),
  ]);
  const norm = (s: string) => (s === "demoted" ? "cut" : s); // legacy name (D-033)
  const counts = Object.fromEntries(STAGES.map((k) => [k, statuses.filter((s) => norm(s.status) === k).length]));
  // seated strategies in full, plus the 15 most recent of each exit stage
  const recent = (k: string) => statuses.filter((s) => norm(s.status) === k)
    .sort((a, b) => String(b.since).localeCompare(String(a.since))).slice(0, 15);
  const shown = [...statuses.filter((s) => ["live", "probation", "shadow"].includes(s.status)), ...recent("cut"), ...recent("retired")];
  const ids = shown.map((s) => s.strategy_id);
  const [strategies, bts] = ids.length ? await Promise.all([
    q("strategies", { inList: { strategy_id: ids }, select: "strategy_id,name,family,origin,parent_id,timeframe,execution,shadow_only,metrics" }),
    q("backtests", { inList: { strategy_id: ids }, order: "created_at.desc", select: "backtest_id,strategy_id,oos_sharpe,dsr,pbo,max_dd,trades,fragile,passed,created_at,metrics" }),
  ]) : [[], []];
  const sm = Object.fromEntries(strategies.map((s) => [s.strategy_id, s]));
  const bm: Record<string, Row> = {};
  for (const b of bts) if (!bm[b.strategy_id]) bm[b.strategy_id] = b;
  const { config } = cfgOf(st);
  const notional = (config.capital?.starting_usd ?? 100_000) * (config.allocator?.max_weight_per_strategy ?? 0.3);
  const rows = await Promise.all(
    shown.map(async (s) => {
      const b = bm[s.strategy_id];
      const ls = await liveStats(s.strategy_id, b, notional);
      const m = sm[s.strategy_id] || {};
      return { id: s.strategy_id, status: norm(s.status), since: s.since, reason: s.reason, family: m.family, name: m.name, origin: m.origin,
        oosSharpe: num(b?.oos_sharpe), dsr: num(b?.dsr), pbo: num(b?.pbo), maxDd: num(b?.max_dd), trades: num(b?.trades), fragile: !!b?.fragile,
        liveSharpe: ls.sharpe, livePnl: ls.pnl, z: ls.z, liveDays: ls.days };
    }),
  );
  const order: Record<string, number> = Object.fromEntries(STAGES.map((k, i) => [k, i]));
  rows.sort((a, b) => order[a.status] - order[b.status] || (b.oosSharpe ?? -9) - (a.oosSharpe ?? -9));
  // feedback scoreboard (engine/quant/generator/scoreboard.py): posterior mean α/(α+β) per group
  const fs: Record<string, any> = st.family_scores || {};
  const scoreboard = Object.entries(fs).map(([group, v]) => ({ group, score: v.alpha / (v.alpha + v.beta), alpha: v.alpha, beta: v.beta, n: v.n || {} }))
    .sort((a, b) => b.score - a.score);
  return { rows, counts, scoreboard, trials24h: { n: trials.length, accepted: trials.filter((t) => t.accepted).length } };
}

export async function stratDetail(id: string) {
  const [s, status, bts, eq] = await Promise.all([
    q("strategies", { eq: { strategy_id: id } }), q("strategy_status", { eq: { strategy_id: id } }),
    q("backtests", { eq: { strategy_id: id }, order: "created_at.desc", limit: 1 }),
    q("backtest_equity", { eq: { strategy_id: id }, order: "ts.asc", limit: 10000, select: "ts,equity,equity_stress" }),
  ]);
  if (!s.length) return { error: `unknown strategy ${id}` };
  const st = s[0];
  const lineage: Row[] = [];
  let p = st.parent_id;
  for (let i = 0; p && i < 8; i++) {
    const r = (await q("strategies", { eq: { strategy_id: p }, select: "strategy_id,name,origin,parent_id" }))[0];
    if (!r) { lineage.push({ strategy_id: p, name: "(not stored)" }); break; }
    lineage.push(r);
    p = r.parent_id;
  }
  const children = await q("strategies", { eq: { parent_id: id }, select: "strategy_id,name,origin", limit: 50 });
  const live = await liveStats(id, bts[0]);
  return {
    strategy: st, status: status[0] || null, backtest: bts[0] || null, lineage, children,
    btCurve: eq.map((r) => ({ t: new Date(r.ts).getTime() / 1000, v: Number(r.equity), stress: num(r.equity_stress) })),
    live,
  };
}

// ---------------------------------------------------------------------------------------------- BT
export async function bt() {
  const st = await settings();
  const rows = await q("backtests", { order: "created_at.desc", limit: 5000,
    select: "backtest_id,strategy_id,trial_no,period,oos_sharpe,dsr,pbo,max_dd,trades,fragile,passed,rejection_reason,origin,created_at,metrics" });
  const strategies = await q("strategies", { select: "strategy_id,name,family" });
  const sm = Object.fromEntries(strategies.map((s) => [s.strategy_id, s]));
  return {
    nTrials: num(st.n_trials_total),
    rows: rows.map((b) => ({
      id: b.backtest_id, strategy: b.strategy_id, name: sm[b.strategy_id]?.name, family: sm[b.strategy_id]?.family, trial: num(b.trial_no),
      origin: b.origin, period: b.period, oosSharpe: num(b.oos_sharpe), dsr: num(b.dsr), pbo: num(b.pbo), maxDd: num(b.max_dd),
      trades: num(b.trades), fragile: !!b.fragile, passed: !!b.passed, reason: b.rejection_reason, created: b.created_at,
      segments: (b.metrics?.segments || []) as any[], cagr: num(b.metrics?.oos_cagr ?? b.metrics?.cagr),
    })),
  };
}

// ---------------------------------------------------------------------------------------------- RISK
export async function risk() {
  const st = await settings();
  const { config } = cfgOf(st);
  const [rm, eqRaw, liveSt, acct] = await Promise.all([
    q("risk_metrics", { order: "ts.desc", limit: 1 }),
    q("equity_curve", { eq: { scope: "total" }, order: "ts.asc", limit: 20000, select: "ts,equity_usd" }),
    q("strategy_status", { inList: { status: ["live", "probation"] } }),
    q("events_log", { eq: { category: "account" }, order: "ts.desc", limit: 1 }),
  ]);
  const eq = excludePausePnl(eqRaw, excludedPauses(st)); // risk of the book while it trades (D-051)
  // drawdown of the consolidated book (every run): equity / running peak − 1
  let peak = 0;
  const dd = eq.map((r) => {
    const v = Number(r.equity_usd);
    peak = Math.max(peak, v);
    return { t: new Date(r.ts).getTime() / 1000, v: peak ? v / peak - 1 : 0 };
  });
  const daily = dailyLast(eq, "equity_usd");
  const rets = daily.slice(1).map((d, i) => d.v / daily[i].v - 1);
  // parametric (normal) 1-day 95% VaR/CVaR on daily returns: VaR = −(μ − 1.645σ), CVaR = −(μ − σ·φ(1.645)/0.05)
  const mu = mean(rets), sd = std(rets);
  const param = rets.length >= 3 ? { var: -(mu - 1.645 * sd), cvar: -(mu - sd * 2.0627) } : null;
  // correlation of live strategies' OOS backtest daily returns (overlapping dates)
  const ids = liveSt.map((s) => s.strategy_id);
  const series = await Promise.all(ids.map((id) => q("backtest_equity", { eq: { strategy_id: id }, order: "ts.asc", limit: 10000, select: "ts,equity" })));
  const retMaps = series.map((rows) => {
    const m = new Map<string, number>();
    for (let i = 1; i < rows.length; i++) m.set(String(rows[i].ts).slice(0, 10), Number(rows[i].equity) / Number(rows[i - 1].equity) - 1);
    return m;
  });
  const corr = ids.map((_, i) => ids.map((__, j) => {
    const keys = [...retMaps[i].keys()].filter((k) => retMaps[j].has(k));
    if (keys.length < 20) return null;
    const x = keys.map((k) => retMaps[i].get(k)!), y = keys.map((k) => retMaps[j].get(k)!);
    const mx = mean(x), my = mean(y);
    const c = x.reduce((a, xi, n) => a + (xi - mx) * (y[n] - my), 0);
    const d = Math.sqrt(x.reduce((a, xi) => a + (xi - mx) ** 2, 0) * y.reduce((a, yi) => a + (yi - my) ** 2, 0));
    return d ? c / d : null;
  }));
  const r = rm[0] || {};
  const lim = config.risk || {};
  return {
    ts: r.ts ?? null, hist: { var: num(r.var_95), cvar: num(r.cvar_95) }, param, volAnn: num(r.vol_ann), betaSpy: num(r.beta_spy), betaXiu: num(r.beta_xiu),
    maxDd: num(r.max_dd), gross: num(r.gross_exposure), sectors: r.sector_exposure || {}, util: r.limit_utilization || {},
    limits: { maxSingleStock: lim.max_single_stock, maxSingleEtf: lim.max_single_etf, maxSector: lim.max_sector, dailyLoss: lim.daily_loss_kill, weeklyLoss: lim.weekly_loss_kill, raw: lim },
    dd, nDays: rets.length, corr: { ids, m: corr },
    kill: { tradingEnabled: st.TRADING_ENABLED !== false, haltUntil: st.halt_until ?? null, killed: st.kill_reason ?? null },
    alpaca: acct[0]?.payload || null,
  };
}

// ---------------------------------------------------------------------------------------------- LOG / RPT / CFG
export async function log() {
  const [runs, events] = await Promise.all([
    q("runs", { order: "started_at.desc", limit: 300 }),
    q("events_log", { order: "ts.desc", limit: 1000 }),
  ]);
  return {
    runs: runs.map((r) => ({ id: r.run_id, type: r.type, started: r.started_at, finished: r.finished_at, status: r.status, minutes: num(r.minutes_used),
      durationS: r.started_at && r.finished_at ? (new Date(r.finished_at).getTime() - new Date(r.started_at).getTime()) / 1000 : null, error: r.error, dry: r.dry, summary: r.summary })),
    events: events.map((e) => ({ id: e.id, ts: e.ts, run: e.run_id, level: e.level, category: e.category, message: e.message, payload: e.payload })),
  };
}

export async function rpt() {
  const [daily, fin] = await Promise.all([
    q("daily_reports", { order: "date.desc", limit: 60, select: "date,markdown,created_at" }),
    q("final_report", { order: "date.desc", limit: 1, select: "date,markdown,created_at" }),
  ]);
  return { verdict: fin[0] || null, daily };
}

export async function cfg() {
  const st = await settings();
  const { config, universe, events } = cfgOf(st);
  const rest = Object.fromEntries(Object.entries(st).filter(([k]) => !["config_snapshot", "ca_positions"].includes(k)));
  return { config, universe, events, settings: rest, asOf: st.config_snapshot?.as_of ?? null };
}

export const PANELS: Record<string, (p: URLSearchParams) => Promise<any>> = {
  status: () => status(), main: () => main(), mkt: () => mkt(), port: () => port(), trd: () => trd(), strat: () => strat(),
  "strat-detail": (p) => stratDetail(p.get("id") || ""), bt: () => bt(), risk: () => risk(), log: () => log(), rpt: () => rpt(), cfg: () => cfg(),
  ticker: (p) => ticker(p.get("s") || "SPY", p.get("m") === "CN" ? "CN" : "US"),
  quotes: async (p) => ({ asOf: new Date().toISOString(), quotes: await quotes((p.get("s") || "").split(",").filter(Boolean).slice(0, 60)) }),
  "live-mark": () => liveMark(),
};
