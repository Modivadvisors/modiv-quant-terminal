// Client-safe number/date formatting (fixed locale so server and browser agree).
export const n = (x: number | null | undefined, d = 2) =>
  x === null || x === undefined || !isFinite(x) ? "—" : x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const usd = (x: number | null | undefined, d = 0) => (x === null || x === undefined || !isFinite(x) ? "—" : `${x < 0 ? "-" : ""}$${n(Math.abs(x), d)}`);
export const sgnUsd = (x: number | null | undefined, d = 0) => (x === null || x === undefined || !isFinite(x) ? "—" : `${x >= 0 ? "+" : "-"}$${n(Math.abs(x), d)}`);
export const pct = (x: number | null | undefined, d = 2, sign = false) =>
  x === null || x === undefined || !isFinite(x) ? "—" : `${sign && x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;
export const cls = (x: number | null | undefined) => (x === null || x === undefined || !isFinite(x) || x === 0 ? "" : x > 0 ? "up" : "dn");

const tz = (z: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-US", { timeZone: z, hour12: false, ...o });
export const etTime = (s: string | number | Date | null | undefined) => (s ? tz("America/New_York", { hour: "2-digit", minute: "2-digit" }).format(new Date(s)) : "—");
export const etStamp = (s: string | number | Date | null | undefined) =>
  s ? tz("America/New_York", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(new Date(s)).replace(",", "") : "—";
export const etDay = (s: string | number | Date | null | undefined) => (s ? tz("America/New_York", { year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(s)) : "—");
export const clock = (d: Date, z: string) => tz(z, { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(d);
