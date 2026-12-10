"use client";
import { useMemo, useState } from "react";
import { usePanel } from "../data";
import { Panel, Loading, Table, Empty } from "../ui";
import { etStamp } from "@/lib/fmt";

function Tree({ v, depth = 0 }: { v: any; depth?: number }) {
  if (v === null || typeof v !== "object") return <span className={typeof v === "number" ? "" : typeof v === "boolean" ? "amb" : "mut"}>{JSON.stringify(v)}</span>;
  if (Array.isArray(v)) {
    if (v.every((x) => typeof x !== "object")) return <span className="mut">[{v.map((x) => JSON.stringify(x)).join(", ")}]</span>;
    return <div className="pl-3">{v.map((x, i) => <div key={i}><span className="mut">- </span><Tree v={x} depth={depth + 1} /></div>)}</div>;
  }
  return (
    <div className={depth ? "pl-3" : ""}>
      {Object.entries(v).map(([k, x]) => (
        <div key={k}><span className="lbl">{k}</span>: {x !== null && typeof x === "object" && !(Array.isArray(x) && x.every((y) => typeof y !== "object")) ? <Tree v={x} depth={depth + 1} /> : <Tree v={x} depth={depth + 1} />}</div>
      ))}
    </div>
  );
}

export default function CfgPanel() {
  const { data: d, error } = usePanel<any>("cfg", undefined, { refresh: 600_000 });
  const [qs, setQs] = useState("");
  const uni = useMemo(() => (d?.universe || []).filter((u: any) => !qs || JSON.stringify(u).toUpperCase().includes(qs.toUpperCase())), [d, qs]);
  if (!d) return <Loading error={error} />;
  const { risk, ...rest } = d.config || {};
  return (
    <div className="grid-main">
      <div className="mut px-1" style={{ gridColumn: "span 12" }}>READ-ONLY. SOURCE: ENGINE/CONFIG.YAML, UNIVERSE.YAML AND EVENTS.YAML AS SNAPSHOTTED BY THE LAST RESEARCH RUN{d.asOf ? ` (${etStamp(d.asOf)} ET)` : ""}. CHANGES GO THROUGH GIT.</div>
      <Panel title="RISK LIMITS" style={{ gridColumn: "span 4" }}>{risk ? <Tree v={risk} /> : <Empty>NO CONFIG SNAPSHOT YET</Empty>}</Panel>
      <Panel title="RUNTIME SETTINGS (DB)" style={{ gridColumn: "span 8" }}><Tree v={d.settings} /></Panel>
      <Panel title="CONFIG" style={{ gridColumn: "span 6" }} bodyClass="max-h-[70vh]"><Tree v={rest} /></Panel>
      <Panel title={`UNIVERSE (${d.universe.length})`} style={{ gridColumn: "span 6" }} bodyClass="max-h-[70vh]">
        <input className="fld w-64 mb-1" placeholder="filter" value={qs} onChange={(e) => setQs(e.target.value)} />
        <Table rows={uni} keyOf={(r: any) => r.symbol} cols={[
          { k: "s", h: "SYMBOL", l: true, r: (r: any) => <span className="amb">{r.symbol}</span>, v: (r: any) => r.symbol },
          { k: "n", h: "NAME", l: true, r: (r: any) => r.name, v: (r: any) => r.name },
          { k: "m", h: "MKT", l: true, r: (r: any) => r.market, v: (r: any) => r.market },
          { k: "t", h: "TYPE", l: true, r: (r: any) => r.asset_type, v: (r: any) => r.asset_type },
          { k: "sec", h: "SECTOR", l: true, r: (r: any) => r.sector, v: (r: any) => r.sector },
          { k: "g", h: "GROUP", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.group}</span>, v: (r: any) => r.group },
        ]} />
      </Panel>
      <Panel title={`EVENTS (${d.events.length})`} style={{ gridColumn: "span 12" }}>
        <Table rows={d.events} keyOf={(r: any, i) => `${r.date}${i}`} cols={[
          { k: "d", h: "DATE", l: true, r: (r: any) => <span className="amb">{r.date}</span>, v: (r: any) => r.date },
          { k: "t", h: "TIME ET", l: true, r: (r: any) => r.time || "" },
          { k: "c", h: "CTRY", l: true, r: (r: any) => r.country || "" },
          { k: "n", h: "EVENT", l: true, r: (r: any) => r.name },
          { k: "k", h: "CATEGORY", l: true, r: (r: any) => r.category || "" },
          { k: "v", h: "VERIFIED", l: true, r: (r: any) => (r.verified === false ? <span className="dn">NO</span> : "YES") },
          { k: "src", h: "SOURCE", l: true, hideSm: true, r: (r: any) => <span className="mut">{String(r.source || "").slice(0, 80)}</span> },
        ]} />
      </Panel>
    </div>
  );
}
