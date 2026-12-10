// Live market quotes for the dashboard, fetched server-side on request (not from the engine's 15-minute
// snapshots). Two sources, both checked against their live responses on 2026-12-10 (research/NOTES.md):
//   * US stocks and ETFs: Alpaca market data, GET data.alpaca.markets/v2/stocks/snapshots?feed=iex
//     (latestTrade.p/.t, prevDailyBar.c). Real-time IEX: the free plan's real-time feed, a slice of US volume.
//   * Everything else (indices ^…, futures …=F, FX …=X, TSX ….TO): Yahoo's spark endpoint
//     (query1.finance.yahoo.com/v8/finance/spark, up to 20 symbols a call: previousClose, close[], timestamp[]).
//     Yahoo itself serves CME futures ~10 min and CBOE indices (VIX, yields, RUT) ~15 min late.
//     So every quote carries its own age and is labelled
//     DELAYED when it is older than 5 minutes while its market is open.
// This module only ever calls the market-data host. It never calls Alpaca's trading API: the dashboard
// cannot place, change or cancel orders. Keys stay on the server.
import "server-only";
import { marketStatus } from "./calendar";

export type LiveQuote = {
  last: number | null;
  change_pct: number | null; // fraction, vs the previous close
  prev: number | null;
  ts: string | null; // time of the price (trade time, or the bar time for Yahoo)
  ageSec: number | null;
  source: "alpaca-iex" | "yahoo";
  delayed: boolean;
};

const ALPACA_DATA = "https://data.alpaca.markets"; // market data only
const TTL_MS = 4000;
const DELAYED_AFTER_S = 300;
const cache = new Map<string, { at: number; q: LiveQuote }>();

const SYMBOL_RE = /^[A-Z0-9^=.\-]{1,15}$/;
export const isUsListed = (s: string) => /^[A-Z][A-Z.]{0,6}$/.test(s) && !s.endsWith(".TO");

function marketOpenFor(sym: string, now: Date): boolean {
  const m = sym.endsWith(".TO") ? "CA" : "US";
  const st = marketStatus(m, now).status;
  return st === "OPEN" || st === "EARLY CLOSE";
}

function finish(sym: string, last: number | null, prev: number | null, tsMs: number | null, source: LiveQuote["source"], now: Date): LiveQuote {
  const ageSec = tsMs ? Math.max(0, Math.round((now.getTime() - tsMs) / 1000)) : null;
  return {
    last, prev, source, ageSec,
    change_pct: last !== null && prev ? last / prev - 1 : null,
    ts: tsMs ? new Date(tsMs).toISOString() : null,
    delayed: source === "yahoo" ? (ageSec === null || (ageSec > DELAYED_AFTER_S && marketOpenFor(sym, now))) : false,
  };
}

async function alpaca(symbols: string[], now: Date): Promise<Record<string, LiveQuote>> {
  const key = process.env.ALPACA_KEY, secret = process.env.ALPACA_SECRET;
  if (!key || !secret || !symbols.length) return {};
  const out: Record<string, LiveQuote> = {};
  for (let i = 0; i < symbols.length; i += 100) {
    const chunk = symbols.slice(i, i + 100);
    const url = `${ALPACA_DATA}/v2/stocks/snapshots?symbols=${chunk.map(encodeURIComponent).join(",")}&feed=iex`;
    const res = await fetch(url, { headers: { "APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret }, cache: "no-store" });
    if (!res.ok) throw new Error(`alpaca snapshots: HTTP ${res.status}`);
    const j = await res.json();
    for (const s of chunk) {
      const r = j?.[s];
      if (!r) continue;
      const last = typeof r.latestTrade?.p === "number" ? r.latestTrade.p : null;
      const prev = typeof r.prevDailyBar?.c === "number" ? r.prevDailyBar.c : null;
      out[s] = finish(s, last, prev, r.latestTrade?.t ? Date.parse(r.latestTrade.t) : null, "alpaca-iex", now);
    }
  }
  return out;
}

async function yahoo(symbols: string[], now: Date): Promise<Record<string, LiveQuote>> {
  const out: Record<string, LiveQuote> = {};
  const chunks: string[][] = [];
  for (let i = 0; i < symbols.length; i += 20) chunks.push(symbols.slice(i, i + 20));
  await Promise.all(chunks.map(async (chunk) => {
    const url = `https://query1.finance.yahoo.com/v8/finance/spark?symbols=${chunk.map(encodeURIComponent).join(",")}&range=1d&interval=1m`; // 1-minute bars: a quote's age is right to within a minute
    const res = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (dashboard)" }, cache: "no-store" });
    if (!res.ok) return;
    const j = await res.json();
    for (const s of chunk) {
      const r = j?.[s];
      if (!r) continue;
      const closes: (number | null)[] = r.close || [];
      const times: number[] = r.timestamp || [];
      let k = closes.length - 1;
      while (k >= 0 && typeof closes[k] !== "number") k--;
      const last = k >= 0 ? (closes[k] as number) : null;
      const prev = typeof r.previousClose === "number" ? r.previousClose : typeof r.chartPreviousClose === "number" ? r.chartPreviousClose : null;
      out[s] = finish(s, last, prev, k >= 0 && times[k] ? times[k] * 1000 : null, "yahoo", now);
    }
  }));
  return out;
}

/** Live quotes for up to 120 symbols; symbols a source cannot price are left out (callers fall back to the
 *  engine's last snapshot). Never throws: a source that fails is simply skipped. */
export async function liveQuotes(symbols: string[]): Promise<Record<string, LiveQuote>> {
  const now = new Date();
  const want = [...new Set(symbols.map((s) => s.toUpperCase()).filter((s) => SYMBOL_RE.test(s)))].slice(0, 120);
  const out: Record<string, LiveQuote> = {};
  const miss: string[] = [];
  for (const s of want) {
    const c = cache.get(s);
    if (c && now.getTime() - c.at < TTL_MS) out[s] = c.q;
    else miss.push(s);
  }
  const us = miss.filter(isUsListed), other = miss.filter((s) => !isUsListed(s));
  const [a, y] = await Promise.all([alpaca(us, now).catch(() => ({})), yahoo(other, now).catch(() => ({}))]);
  // anything Alpaca could not price (e.g. no IEX print yet) gets a second chance from Yahoo
  const fresh: Record<string, LiveQuote> = { ...y, ...a };
  const retry = us.filter((s) => !fresh[s] || fresh[s].last === null);
  const y2: Record<string, LiveQuote> = retry.length ? await yahoo(retry, now).catch(() => ({})) : {};
  for (const [s, qt] of Object.entries(y2)) if (qt.last !== null) fresh[s] = qt;
  for (const [s, qt] of Object.entries(fresh)) {
    out[s] = qt;
    cache.set(s, { at: now.getTime(), q: qt });
  }
  return out;
}
