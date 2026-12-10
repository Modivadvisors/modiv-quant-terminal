// Server-side OHLC for the security page from Yahoo Finance's public chart endpoint
// (query1.finance.yahoo.com/v8/finance/chart/{symbol}); the same source yfinance wraps. Delayed data.
import "server-only";

export type Bar = { t: number; o: number; h: number; l: number; c: number; v: number };

export async function yahooChart(symbol: string, range: string, interval: string): Promise<{ bars: Bar[]; currency: string | null; delayed: boolean; tz: string | null }> {
  const url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}?range=${range}&interval=${interval}&includePrePost=false`;
  const res = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (dashboard)" }, next: { revalidate: interval === "1d" ? 900 : 120 } });
  if (!res.ok) throw new Error(`chart ${symbol}: HTTP ${res.status}`);
  const j = await res.json();
  const r = j?.chart?.result?.[0];
  if (!r) throw new Error(j?.chart?.error?.description || `no data for ${symbol}`);
  const ts: number[] = r.timestamp || [];
  const qd = r.indicators?.quote?.[0] || {};
  const bars: Bar[] = [];
  ts.forEach((t, i) => {
    const o = qd.open?.[i], h = qd.high?.[i], l = qd.low?.[i], c = qd.close?.[i];
    if ([o, h, l, c].every((x) => typeof x === "number")) bars.push({ t, o, h, l, c, v: qd.volume?.[i] ?? 0 });
  });
  return { bars, currency: r.meta?.currency ?? null, delayed: true, tz: r.meta?.exchangeTimezoneName ?? null };
}
