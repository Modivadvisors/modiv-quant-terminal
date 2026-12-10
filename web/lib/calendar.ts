// NYSE / TSX sessions (open, close in UTC) generated from exchange_calendars by the engine, so the
// dashboard and the engine agree on holidays and early closes.
import cal from "./calendar.json";

type Sess = Record<string, [string, string]>;
const CAL = cal as unknown as { US: Sess; CA: Sess };

export type MarketStatus = "OPEN" | "CLOSED" | "EARLY CLOSE" | "PRE-OPEN";

export function etDate(d: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

export function session(market: "US" | "CA", day: string): { open: Date; close: Date } | null {
  const s = CAL[market][day];
  return s ? { open: new Date(s[0]), close: new Date(s[1]) } : null;
}

export function isEarlyClose(market: "US" | "CA", day: string): boolean {
  const s = session(market, day);
  if (!s) return false;
  const h = Number(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", hour12: false }).format(s.close));
  return h < 16;
}

export function marketStatus(market: "US" | "CA", now = new Date()): { status: MarketStatus; detail: string } {
  const day = etDate(now);
  const s = session(market, day);
  if (!s) return { status: "CLOSED", detail: "no session today" };
  const early = isEarlyClose(market, day);
  if (now < s.open) return { status: "PRE-OPEN", detail: `opens ${fmtEt(s.open)} ET` };
  if (now < s.close) return { status: early ? "EARLY CLOSE" : "OPEN", detail: `closes ${fmtEt(s.close)} ET` };
  return { status: "CLOSED", detail: `closed ${fmtEt(s.close)} ET` };
}

export function anyOpen(now = new Date()): boolean {
  return (["US", "CA"] as const).some((m) => {
    const st = marketStatus(m, now).status;
    return st === "OPEN" || st === "EARLY CLOSE";
  });
}

export function fmtEt(d: Date): string {
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
}

/** US sessions from `start` (YYYY-MM-DD), `n` of them: a fixed-length test window. */
export function testSessions(start: string, n: number): string[] {
  return Object.keys(CAL.US).filter((d) => d >= start).sort().slice(0, n);
}

export type TestWindow = {
  mode: "fixed" | "continuous";
  sessions: string[]; // every session in the window (continuous: up to the end of the bundled calendar)
  checkpoints: string[];
  pauses: [string, string][];
};

/** The Monday of a date's week (YYYY-MM-DD): sessions in the same week share it. */
const isoWeek = (d: string): string => {
  const t = new Date(`${d}T12:00:00Z`);
  t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7));
  return t.toISOString().slice(0, 10);
};

/** The same window the engine uses (engine/jobs/window.py, D-033): continuous mode runs every session
 *  from `start` to `end` (open-ended if null) minus the pauses; checkpoints are every week's last session and
 *  the last session before a break, once N sessions have been traded. */
export function testWindow(o: { start: string; n: number; mode?: string; end?: string | null; pauses?: [string, string][] }): TestWindow {
  const pauses = o.pauses || [];
  if (o.mode !== "continuous") {
    const s = testSessions(o.start, o.n);
    return { mode: "fixed", sessions: s, checkpoints: s.length ? [s[s.length - 1]] : [], pauses };
  }
  const all = Object.keys(CAL.US).sort();
  const sess = all.filter((d) => d >= o.start && (!o.end || d <= o.end) && !pauses.some(([a, b]) => d >= a && d <= b));
  const inSess = new Set(sess);
  const cps = new Set<string>();
  sess.forEach((d, i) => {
    if (i < o.n - 1) return; // no verdict on fewer than N sessions
    const nextCal = all[all.indexOf(d) + 1];
    const lastOfWeek = i + 1 === sess.length ? !!o.end : isoWeek(sess[i + 1]) !== isoWeek(d);
    if (lastOfWeek || (nextCal && !inSess.has(nextCal) && i + 1 < sess.length)) cps.add(d);
  });
  return { mode: "continuous", sessions: sess, checkpoints: [...cps].sort(), pauses };
}

/** Next scheduled trade run (cron 7,22,37,52 14-20 + 7 21, Mon–Fri, UTC). */
export function nextTradeRun(now = new Date()): Date {
  const t = new Date(now.getTime());
  t.setUTCSeconds(0, 0);
  for (let i = 0; i < 60 * 24 * 8; i++) {
    t.setUTCMinutes(t.getUTCMinutes() + 1);
    const dow = t.getUTCDay();
    const h = t.getUTCHours();
    const m = t.getUTCMinutes();
    if (dow === 0 || dow === 6) continue;
    if ((h >= 14 && h <= 20 && [7, 22, 37, 52].includes(m)) || (h === 21 && m === 7)) return t;
  }
  return t;
}
