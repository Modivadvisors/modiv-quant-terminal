"use client";
import { useMemo, useState } from "react";
import { usePanel } from "../data";
import { Panel, Loading, Table, Empty } from "../ui";
import { etStamp, n } from "@/lib/fmt";

const LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "CRITICAL"];
const lvCls = (l: string) => (l === "ERROR" || l === "CRITICAL" ? "dn" : l === "WARN" ? "amb" : l === "DEBUG" ? "mut" : "");

export default function LogPanel() {
  const { data: d, error } = usePanel<any>("log");
  const [lv, setLv] = useState<Set<string>>(new Set(["INFO", "WARN", "ERROR", "CRITICAL"]));
  const [type, setType] = useState("");
  const [run, setRun] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const events = useMemo(() => (d?.events || []).filter((e: any) => lv.has(e.level) && (!run || e.run === run)), [d, lv, run]);
  if (!d) return <Loading error={error} />;
  const runs = d.runs.filter((r: any) => !type || r.type === type);
  return (
    <div className="grid-main">
      <Panel title="RUN HISTORY" right={`${runs.length} RUNS`} style={{ gridColumn: "span 6" }} bodyClass="max-h-[70vh]">
        <div className="flex gap-1 pb-1">{["", "trade", "research", "kill", "snapshot"].map((t) => <button key={t} className={`btn ${type === t ? "on" : ""}`} onClick={() => setType(t)}>{t ? t.toUpperCase() : "ALL"}</button>)}</div>
        {runs.length ? (
          <Table rows={runs} keyOf={(r: any) => r.id} selected={run} onRow={(r: any) => setRun(run === r.id ? null : r.id)} cols={[
            { k: "s", h: "STARTED ET", l: true, r: (r: any) => etStamp(r.started), v: (r: any) => r.started },
            { k: "t", h: "TYPE", l: true, r: (r: any) => r.type.toUpperCase() },
            { k: "id", h: "RUN", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.id}</span> },
            { k: "st", h: "STATUS", l: true, r: (r: any) => <span className={r.status === "ok" ? "up" : r.status === "skipped" ? "mut" : r.status === "running" ? "amb" : "dn"}>{String(r.status).toUpperCase()}</span> },
            { k: "d", h: "DURATION", r: (r: any) => (r.durationS === null ? "—" : `${n(r.durationS / 60, 1)}M`), v: (r: any) => r.durationS },
            { k: "m", h: "MIN", r: (r: any) => n(r.minutes, 2), v: (r: any) => r.minutes },
            { k: "e", h: "NOTE", l: true, r: (r: any) => <span className={r.error ? "dn" : "mut"}>{(r.error || r.summary?.reason || (r.summary?.orders !== undefined ? `${r.summary.orders} orders` : "")).toString().slice(0, 60)}</span> },
          ]} />
        ) : <Empty>NO RUNS</Empty>}
        <div className="mut pt-1">CLICK A RUN TO FILTER ITS EVENTS. MIN = RUNTIME MEASURED BY THE ENGINE (GITHUB BILLS EACH JOB ROUNDED UP TO A WHOLE MINUTE).</div>
      </Panel>
      <Panel title="EVENT LOG" right={run ? `RUN ${run}` : `${events.length} EVENTS`} style={{ gridColumn: "span 6" }} bodyClass="max-h-[70vh]">
        <div className="flex gap-1 pb-1 flex-wrap">
          {LEVELS.map((l) => <button key={l} className={`btn ${lv.has(l) ? "on" : ""}`} onClick={() => { const s = new Set(lv); s.has(l) ? s.delete(l) : s.add(l); setLv(s); }}>{l}</button>)}
          {run && <button className="btn" onClick={() => setRun(null)}>CLEAR RUN</button>}
        </div>
        {events.length ? events.map((e: any, i: number) => (
          <div key={e.id ?? `i${i}`} className="py-px border-b border-[#141414] cursor-pointer" onClick={() => setOpen(open === (e.id ?? -i - 1) ? null : (e.id ?? -i - 1))}>
            <span className="mut">{etStamp(e.ts)}</span> <span className={lvCls(e.level)}>{e.level.padEnd(5)}</span> <span className="amb">{e.category}</span> {e.message}
            {open === (e.id ?? -i - 1) && e.payload && <pre className="mut whitespace-pre-wrap text-[11px]">{JSON.stringify(e.payload, null, 1)}</pre>}
          </div>
        )) : <Empty>NO EVENTS AT THESE LEVELS</Empty>}
      </Panel>
    </div>
  );
}
