// Technical overlays for the security page, computed from the bars the server fetched.
export type B = { t: number; c: number };
export function sma(b: B[], n: number) {
  const out: { t: number; v: number | null }[] = [];
  let s = 0;
  b.forEach((x, i) => {
    s += x.c;
    if (i >= n) s -= b[i - n].c;
    out.push({ t: x.t, v: i >= n - 1 ? s / n : null });
  });
  return out;
}
/** Bollinger bands: SMA(n) ± k·population std over the same window. */
export function bollinger(b: B[], n = 20, k = 2) {
  const up: { t: number; v: number | null }[] = [], lo: { t: number; v: number | null }[] = [];
  b.forEach((x, i) => {
    if (i < n - 1) { up.push({ t: x.t, v: null }); lo.push({ t: x.t, v: null }); return; }
    const w = b.slice(i - n + 1, i + 1).map((y) => y.c);
    const m = w.reduce((a, c) => a + c, 0) / n;
    const sd = Math.sqrt(w.reduce((a, c) => a + (c - m) ** 2, 0) / n);
    up.push({ t: x.t, v: m + k * sd });
    lo.push({ t: x.t, v: m - k * sd });
  });
  return { up, lo };
}
/** Wilder RSI(n). */
export function rsi(b: B[], n = 14) {
  const out: { t: number; v: number | null }[] = [];
  let g = 0, l = 0;
  b.forEach((x, i) => {
    if (i === 0) return out.push({ t: x.t, v: null });
    const d = x.c - b[i - 1].c;
    const up = Math.max(d, 0), dn = Math.max(-d, 0);
    if (i <= n) { g += up / n; l += dn / n; } else { g = (g * (n - 1) + up) / n; l = (l * (n - 1) + dn) / n; }
    out.push({ t: x.t, v: i < n ? null : l === 0 ? 100 : 100 - 100 / (1 + g / l) });
  });
  return out;
}
