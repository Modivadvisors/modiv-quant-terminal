"use client";
import { useState } from "react";
import { usePanel } from "../data";
import { Panel, Loading, Markdown, Empty } from "../ui";

export default function RptPanel() {
  const { data: d, error } = usePanel<any>("rpt");
  const [sel, setSel] = useState<string>("verdict");
  if (!d) return <Loading error={error} />;
  const cur = sel === "verdict" ? d.verdict : d.daily.find((r: any) => r.date === sel);
  const def = !d.verdict && sel === "verdict" ? d.daily[0] : cur;
  return (
    <div className="grid-main">
      <Panel title="REPORTS" className="no-print" style={{ gridColumn: "span 3" }}>
        <div className={`cursor-pointer py-px ${sel === "verdict" ? "amb" : ""}`} onClick={() => setSel("verdict")}>
          ► FINAL VERDICT {d.verdict ? <span className="up">{d.verdict.date}</span> : <span className="mut">(AFTER DAY 5)</span>}
        </div>
        <div className="lbl pt-2">DAILY REPORTS</div>
        {d.daily.length ? d.daily.map((r: any) => (
          <div key={r.date} className={`cursor-pointer py-px ${sel === r.date ? "amb" : ""}`} onClick={() => setSel(r.date)}>► {r.date}</div>
        )) : <Empty>NONE YET</Empty>}
      </Panel>
      <Panel title={sel === "verdict" ? (d.verdict ? `FINAL VERDICT ${d.verdict.date}` : def ? `LATEST DAILY REPORT ${def.date} (VERDICT NOT WRITTEN YET)` : "REPORT") : `DAILY REPORT ${sel}`}
        right={<button className="fkey no-print" onClick={() => window.print()}>EXPORT PDF</button>} style={{ gridColumn: "span 9" }}>
        <div className="print-only" style={{ fontWeight: 700 }}>MODIV QUANT TERMINAL: PAPER TRADING REPORT</div>
        {def ? <Markdown text={def.markdown} /> : <Empty>NO REPORT YET. THE NIGHTLY RESEARCH RUN WRITES ONE PER DAY; THE VERDICT IS WRITTEN AFTER THE LAST TEST SESSION CLOSES.</Empty>}
      </Panel>
    </div>
  );
}
