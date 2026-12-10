"use client";
import { ReactNode, useMemo, useState } from "react";
import { marked } from "marked";
import { cls } from "@/lib/fmt";

export function Panel({ title, right, children, className = "", style, bodyClass = "" }:
  { title: ReactNode; right?: ReactNode; children: ReactNode; className?: string; style?: React.CSSProperties; bodyClass?: string }) {
  return (
    <section className={`panel ${className}`} style={style}>
      <div className="panel-h"><span className="truncate">{title}</span>{right !== undefined && <span className="truncate">{right}</span>}</div>
      <div className={`panel-b ${bodyClass}`}>{children}</div>
    </section>
  );
}

export function Num({ v, children, className = "" }: { v: number | null | undefined; children: ReactNode; className?: string }) {
  return <span className={`${cls(v)} ${className}`}>{children}</span>;
}

export function Loading({ error }: { error?: any }) {
  if (error) return <div className="dn p-2">ERROR: {String(error?.message || error)}</div>;
  return <div className="mut p-2">LOADING…</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="mut p-1">{children}</div>;
}

export type Col<T> = { k: string; h: ReactNode; r: (row: T) => ReactNode; v?: (row: T) => number | string | null | undefined; l?: boolean; hideSm?: boolean };

/** Sortable dense table; wraps in a horizontal scroller for phones. */
export function Table<T>({ cols, rows, keyOf, onRow, selected, initialSort, max }:
  { cols: Col<T>[]; rows: T[]; keyOf: (r: T, i: number) => string; onRow?: (r: T) => void; selected?: string | null; initialSort?: [string, 1 | -1]; max?: number }) {
  const [sort, setSort] = useState<[string, 1 | -1] | null>(initialSort || null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const c = cols.find((x) => x.k === sort[0]);
    if (!c?.v) return rows;
    return [...rows].sort((a, b) => {
      const x = c.v!(a), y = c.v!(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;
      if (y === null || y === undefined) return -1;
      return (x < y ? -1 : 1) * sort[1];
    });
  }, [rows, sort, cols]);
  const shown = max ? sorted.slice(0, max) : sorted;
  return (
    <div className="overflow-x-auto">
      <table className="t">
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c.k} className={`${c.l ? "l" : ""} ${c.v ? "sort" : ""} ${c.hideSm ? "hide-sm" : ""}`}
                onClick={() => c.v && setSort(sort && sort[0] === c.k ? [c.k, (sort[1] * -1) as 1 | -1] : [c.k, -1])}>
                {c.h}{sort?.[0] === c.k ? (sort[1] > 0 ? " ▲" : " ▼") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((r, i) => {
            const k = keyOf(r, i);
            return (
              <tr key={k} className={`${selected === k ? "sel" : ""} ${onRow ? "cursor-pointer" : ""}`} onClick={() => onRow?.(r)}>
                {cols.map((c) => <td key={c.k} className={`${c.l ? "l" : ""} ${c.hideSm ? "hide-sm" : ""}`}>{c.r(r)}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Markdown({ text }: { text: string }) {
  const html = useMemo(() => marked.parse(text || "", { async: false, gfm: true }) as string, [text]);
  // the markdown comes from our own report templates in the DB, never from user input
  return <div className="md" dangerouslySetInnerHTML={{ __html: html }} />;
}

/** Horizontal utilization bar: value / limit, red at ≥ 90%. */
export function Bar({ label, value, limit, fmt }: { label: string; value: number | null; limit: number; fmt: (x: number) => string }) {
  const u = value === null || !limit ? 0 : Math.abs(value) / Math.abs(limit);
  const color = u >= 0.9 ? "#ff3b30" : u >= 0.7 ? "#ff9f1c" : "#00d26a";
  return (
    <div className="flex items-center gap-2 py-0.5">
      <span className="lbl w-40 shrink-0 truncate">{label}</span>
      <div className="flex-1 h-2.5 border border-[#2a2a2a] relative">
        <div style={{ width: `${Math.min(100, u * 100)}%`, background: color }} className="h-full" />
      </div>
      <span className="w-32 text-right shrink-0">{value === null ? "—" : fmt(value)} / {fmt(limit)}</span>
    </div>
  );
}

/** Heat cell colour for a % change (green up, red down, saturating at ±2%). */
export function heat(x: number | null | undefined): string {
  if (x === null || x === undefined || !isFinite(x)) return "#1a1a1a";
  const a = Math.min(1, Math.abs(x) / 0.02);
  return x >= 0 ? `rgba(0,210,106,${0.15 + 0.6 * a})` : `rgba(255,59,48,${0.15 + 0.6 * a})`;
}

export function Kv({ k, v, className = "" }: { k: ReactNode; v: ReactNode; className?: string }) {
  return (
    <div className="flex justify-between gap-3 py-px">
      <span className="lbl">{k}</span>
      <span className={className}>{v}</span>
    </div>
  );
}

export function Pill({ on, children, onClick }: { on?: boolean; children: ReactNode; onClick?: () => void }) {
  return <button className={`btn ${on ? "on" : ""}`} onClick={onClick}>{children}</button>;
}

export { cls };
