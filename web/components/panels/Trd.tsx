"use client";
import { Fragment, useMemo, useState } from "react";
import { usePanel } from "../data";
import { Panel, Loading, Empty } from "../ui";
import { etStamp, n } from "@/lib/fmt";

export default function TrdPanel() {
  const { data: d, error } = usePanel<any>("trd");
  const [f, setF] = useState({ strategy: "", symbol: "", sleeve: "" });
  const [open, setOpen] = useState<string | null>(null);
  const rows = useMemo(() => (d?.rows || []).filter((r: any) =>
    (!f.symbol || r.symbol.toUpperCase().includes(f.symbol.toUpperCase())) &&
    (!f.sleeve || r.sleeve === f.sleeve) &&
    (!f.strategy || String(r.strategy || "").toUpperCase().includes(f.strategy.toUpperCase()) || Object.keys(r.parts || {}).some((k) => k.toUpperCase().includes(f.strategy.toUpperCase())))), [d, f]);
  if (!d) return <Loading error={error} />;
  return (
    <Panel title="ORDERS & FILLS" right={`${rows.length} ORDERS`}>
      <div className="flex flex-wrap gap-2 pb-1 items-center">
        <span className="lbl">FILTER</span>
        <input className="fld w-40" placeholder="strategy" value={f.strategy} onChange={(e) => setF({ ...f, strategy: e.target.value })} />
        <input className="fld w-28" placeholder="symbol" value={f.symbol} onChange={(e) => setF({ ...f, symbol: e.target.value })} />
        {["", "US", "CA"].map((s) => <button key={s} className={`btn ${f.sleeve === s ? "on" : ""}`} onClick={() => setF({ ...f, sleeve: s })}>{s || "ALL"}</button>)}
        <span className="mut">CLICK A ROW FOR THE FULL EXPLANATION</span>
      </div>
      {rows.length ? (
        <div className="overflow-x-auto">
          <table className="t">
            <thead>
              <tr>
                <th className="l">TIME ET</th><th className="l">BROKER</th><th className="l">STRATEGY</th><th className="l">SYMBOL</th><th className="l">SIDE</th>
                <th>QTY</th><th>INTENDED</th><th>FILL</th><th>FILLED</th><th>SLIP BPS</th><th className="l">TYPE/TIF</th><th className="l">STATUS</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r: any) => (
                <Fragment key={r.id}>
                  <tr className={`cursor-pointer ${open === r.id ? "sel" : ""}`} onClick={() => setOpen(open === r.id ? null : r.id)}>
                    <td className="l">{etStamp(r.ts)}</td>
                    <td className="l">{r.broker === "alpaca" ? "ALPACA" : "TSX SIM"}{r.delayed ? <span className="mut"> D</span> : ""}</td>
                    <td className="l amb">{r.strategy}</td>
                    <td className="l">{r.symbol}</td>
                    <td className={`l ${r.side === "buy" ? "up" : "dn"}`}>{r.side.toUpperCase()}</td>
                    <td>{n(r.qty, 0)}</td>
                    <td>{n(r.intended, 2)}</td>
                    <td>{n(r.fill, 2)}</td>
                    <td>{n(r.filled, 0)}</td>
                    <td className={r.slipBps > 0 ? "dn" : r.slipBps < 0 ? "up" : ""}>{n(r.slipBps, 1)}</td>
                    <td className="l mut">{String(r.type || "").toUpperCase()}/{String(r.tif || "").toUpperCase()}</td>
                    <td className={`l ${r.status === "filled" ? "up" : ["rejected", "canceled", "expired", "error"].includes(r.status) ? "dn" : "amb"}`}>{String(r.status).toUpperCase()}</td>
                  </tr>
                  {open === r.id && (
                    <tr>
                      <td colSpan={12} className="l" style={{ whiteSpace: "normal", background: "#050505" }}>
                        <div className="py-1 flex flex-col gap-1">
                          <div><span className="lbl">ORDER ID</span> <span className="mut">{r.id}</span>{r.error && <span className="dn"> ERROR: {r.error}</span>}</div>
                          {r.parts && <div><span className="lbl">NETTED FROM</span> {Object.entries(r.parts).map(([k, v]: any) => `${k}: ${v > 0 ? "+" : ""}${v}`).join("  ·  ")}</div>}
                          {r.explanations.map((e: any, i: number) => (
                            <div key={i} className="border-l-2 border-[#ff9f1c] pl-2">
                              <div><span className="lbl">STRATEGY</span> <span className="amb">{e.strategy}</span> <span className="lbl">REGIME</span> {e.regime} <span className="lbl">TARGET WT</span> {n((e.weight || 0) * 100, 1)}% <span className="lbl">EXPECTED HOLD</span> {n(e.hold, 0)}D</div>
                              <div><span className="lbl">HYPOTHESIS</span> {e.hypothesis}</div>
                              <div><span className="lbl">RATIONALE</span> {e.rationale}</div>
                              <div className="mut"><span className="lbl">SIGNAL SNAPSHOT</span> {JSON.stringify(e.signal)}</div>
                            </div>
                          ))}
                          {r.fills.length > 0 && (
                            <div><span className="lbl">FILLS</span> {r.fills.map((x: any, i: number) => <span key={i} className="mr-3">{etStamp(x.ts)} {n(x.qty, 0)} @ {n(x.price, 4)} ({x.source}{x.quoteTs ? `, QUOTE ${etStamp(x.quoteTs)}` : ""}, SLIP {n(x.slip, 1)}BPS, FEES {n(x.fees, 2)})</span>)}</div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty>NO ORDERS</Empty>}
    </Panel>
  );
}
