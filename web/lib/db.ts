// Server-only database access: Supabase PostgREST with the service-role key (never sent to a
// browser), or a seeded snapshot of the same tables when MOCK_DATA=1 (`make dev`).
import "server-only";
import { readFileSync } from "node:fs";
import path from "node:path";

export type Row = Record<string, any>;
export type Query = {
  eq?: Record<string, string | number | boolean | null>;
  inList?: Record<string, (string | number)[]>;
  gte?: Record<string, string | number>;
  lt?: Record<string, string | number>;
  order?: string; // "ts.desc" or "scope.asc,ts.asc"
  limit?: number;
  select?: string;
};

export const MOCK = process.env.MOCK_DATA === "1";

let mockTables: Record<string, Row[]> | null = null;
function mock(): Record<string, Row[]> {
  if (!mockTables) {
    const p = path.join(process.cwd(), "lib", "mock-data.json");
    mockTables = JSON.parse(readFileSync(p, "utf8"));
  }
  return mockTables!;
}

function cmp(a: any, b: any): number {
  if (a === b) return 0;
  if (a === null || a === undefined) return 1;
  if (b === null || b === undefined) return -1;
  return a < b ? -1 : 1;
}

function mockQuery(table: string, q: Query): Row[] {
  let rows = (mock()[table] || []).slice();
  for (const [k, v] of Object.entries(q.eq || {})) rows = rows.filter((r) => (r[k] ?? null) === v);
  for (const [k, v] of Object.entries(q.inList || {})) rows = rows.filter((r) => v.includes(r[k]));
  for (const [k, v] of Object.entries(q.gte || {})) rows = rows.filter((r) => r[k] !== null && r[k] >= v);
  for (const [k, v] of Object.entries(q.lt || {})) rows = rows.filter((r) => r[k] !== null && r[k] < v);
  if (q.order) {
    const parts = q.order.split(",").map((p) => p.split("."));
    rows.sort((a, b) => {
      for (const [col, dir] of parts) {
        const c = cmp(a[col], b[col]);
        if (c) return dir === "desc" ? -c : c;
      }
      return 0;
    });
  }
  if (q.limit) rows = rows.slice(0, q.limit);
  return rows;
}

const PAGE = 1000;

function enc(v: string | number | boolean | null): string {
  if (v === null) return "is.null";
  return `eq.${typeof v === "boolean" ? String(v) : encodeURIComponent(String(v))}`;
}

async function restQuery(table: string, q: Query): Promise<Row[]> {
  const base = (process.env.SUPABASE_URL || "").replace(/\/$/, "");
  const key = process.env.SUPABASE_SERVICE_KEY || "";
  if (!base || !key) throw new Error("SUPABASE_URL / SUPABASE_SERVICE_KEY are not configured");
  const p: string[] = [`select=${encodeURIComponent(q.select || "*")}`];
  for (const [k, v] of Object.entries(q.eq || {})) p.push(`${k}=${enc(v)}`);
  for (const [k, v] of Object.entries(q.inList || {}))
    p.push(`${k}=in.(${v.map((x) => `"${String(x).replace(/"/g, "")}"`).map(encodeURIComponent).join(",")})`);
  for (const [k, v] of Object.entries(q.gte || {})) p.push(`${k}=gte.${encodeURIComponent(String(v))}`);
  for (const [k, v] of Object.entries(q.lt || {})) p.push(`${k}=lt.${encodeURIComponent(String(v))}`);
  if (q.order) p.push(`order=${q.order}`);
  // PostgREST caps a response at its max-rows setting (1000 on Supabase by default), so read in pages.
  const want = q.limit ?? Infinity;
  const out: Row[] = [];
  while (out.length < want) {
    const size = Math.min(PAGE, want - out.length);
    const res = await fetch(`${base}/rest/v1/${table}?${[...p, `limit=${size}`, `offset=${out.length}`].join("&")}`, {
      headers: { apikey: key, Authorization: `Bearer ${key}` },
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`${table}: HTTP ${res.status}`);
    const page = (await res.json()) as Row[];
    out.push(...page);
    if (page.length < size) break;
  }
  return out;
}

export async function q(table: string, query: Query = {}): Promise<Row[]> {
  return MOCK ? mockQuery(table, query) : restQuery(table, query);
}

export async function settings(): Promise<Record<string, any>> {
  const rows = await q("settings");
  return Object.fromEntries(rows.map((r) => [r.key, r.value]));
}

export const num = (x: any): number | null => (x === null || x === undefined || x === "" ? null : Number(x));
