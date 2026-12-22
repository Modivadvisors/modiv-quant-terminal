"use client";
import { usePanel, useLiveRefresh } from "../data";
import { Panel, Loading, Kv, Table, Empty } from "../ui";
import Chart from "../Chart";
import { cls, etStamp, n, pct, sgnUsd, usd } from "@/lib/fmt";
import type { Screen } from "../Terminal";

export default function MainPanel({ go }: { go: (s: Screen) => void }) {
  const { data: d, error } = usePanel<any>("main");
  // live re-mark of the book every 5 s while a market is open (the rest of MAIN refreshes at 30 s)
  const { data: lm } = usePanel<any>("live-mark", undefined, { refresh: useLiveRefresh() });
  if (!d) return <Loading error={error} />;
  const equity = d.equityRun === null || d.equityRun === undefined ? d.equity : d.equityRun + (lm?.delta ?? d.equity - d.equityRun);
  // P&L leaves trading pauses out (D-051): while one is running, the live move is pause P&L, not a result
  const tested = d.inPause ? d.equityRun : equity;
  const pauseUsd = (d.pauseUsd ?? 0) + (d.inPause && d.equityRun != null ? equity - d.equityRun : 0);
  const pnlOf = (ref: number | null) => (tested !== null && ref ? { usd: tested - ref, pct: tested / ref - 1 } : null);
  const pnl = d.refs ? { today: pnlOf(d.refs.today), week: pnlOf(d.refs.week), total: pnlOf(d.refs.total) } : d.pnl;
  const markAt = lm?.asOf ?? d.liveAsOf;
  const markedLive = (lm?.marked ?? d.liveMarked) > 0;
  const P = ({ k, p }: { k: string; p: any }) => (
    <div className="flex justify-between gap-2">
      <span className="lbl">{k}</span>
      <span className={cls(p?.usd)}>{p ? `${sgnUsd(p.usd)}  ${pct(p.pct, 2, true)}` : "—"}</span>
    </div>
  );
  const w = d.window || {};
  const cont = w.mode === "continuous";
  const day = cont ? d.day : Math.min(d.day, d.days);
  const big = d.day === 0 ? "DAY 0" : w.pause ? "PAUSED" : cont ? `SESSION ${d.day}` : `DAY ${day} OF ${d.days}`;
  const sub = d.day === 0 ? `LIVE TEST STARTS ${d.sessions[0] ?? "—"}`
    : w.pause ? `HOLIDAY PAUSE ${w.pause[0]} → ${w.pause[1]} · RESUMES ${w.resumes ?? "—"}`
    : cont ? `CONTINUOUS SINCE ${w.start} · NEXT CHECKPOINT ${w.nextCheckpoint ?? "—"}`
    : d.day > d.days ? "TEST COMPLETE — SEE RPT <GO>" : `SESSIONS ${d.sessions[0]} → ${d.sessions[d.sessions.length - 1]}`;
  return (
    <div className="grid-main">
      <Panel title="TEST WINDOW" style={{ gridColumn: "span 3" }}>
        <div className="text-center py-2">
          <div className="amb font-bold" style={{ fontSize: 34, lineHeight: 1.1 }}>{big}</div>
          <div className="mut">{sub}</div>
          {cont && !w.pause && w.nextPause && <div className="mut">NEXT PAUSE {w.nextPause[0]} → {w.nextPause[1]} (FLAT BEFORE)</div>}
        </div>
        <Kv k="EQUITY (USD)" v={usd(equity, 2)} className="text-[15px] font-semibold" />
        <div className="mut text-right">{markedLive ? `LIVE MARK ${etStamp(markAt)} ET` : d.livePositions ? "MARKED AT LAST RUN" : "NO POSITIONS"}</div>
        <Kv k="START" v={usd(d.startingUsd)} />
        <P k="P&L TODAY" p={pnl.today} />
        <P k="P&L WEEK" p={pnl.week} />
        <P k="P&L TOTAL" p={pnl.total} />
        {(d.inPause || !!pauseUsd) && <Kv k="PAUSE MOVE (NOT COUNTED)" v={<span className={cls(pauseUsd)}>{sgnUsd(pauseUsd)}</span>} />}
      </Panel>
      <Panel title="EQUITY (ALPACA PAPER ACCOUNT) VS 70/30 SPY/EWC" right={<span><span style={{ color: "#ff9f1c" }}>■</span> BOOK <span style={{ color: "#e8e8e8" }}>■</span> BLEND <span style={{ color: "#4ea1ff" }}>■</span> SPY <span style={{ color: "#c77dff" }}>■</span> EWC</span>} style={{ gridColumn: "span 9" }}>
        {d.curve.length ? (
          <Chart height={250} lines={[
            { name: "BOOK", color: "#ff9f1c", width: 2, data: d.curve.map((p: any) => ({ t: p.t, v: p.eq })) },
            { name: "BLEND", color: "#e8e8e8", data: d.curve.map((p: any) => ({ t: p.t, v: p.bench })) },
            { name: "SPY", color: "#4ea1ff", dashed: true, data: d.curve.map((p: any) => ({ t: p.t, v: p.spy })) },
            { name: "EWC", color: "#c77dff", dashed: true, data: d.curve.map((p: any) => ({ t: p.t, v: p.ewc })) },
          ]} />
        ) : <Empty>NO EQUITY HISTORY YET. THE FIRST TRADE RUN WRITES IT.</Empty>}
      </Panel>
      <Panel title="ACCOUNT" style={{ gridColumn: "span 3" }}>
        <Kv k="ALPACA PAPER (WHOLE BOOK)" v={usd(d.sleeves.us)} />
        <Kv k="CANADA" v="NYSE LISTINGS, USD" />
        <Kv k="USDCAD (INFO)" v={n(d.sleeves.usdcad, 4)} />
        <div className="mut pt-1">ONLY WHAT ALPACA CAN TRADE (D-045). THE DEC 11 TSX SIM SLEEVE WAS RETIRED DEC 12.</div>
      </Panel>
      <Panel title="REGIME" style={{ gridColumn: "span 3" }}>
        {d.regime ? (
          <>
            <div className={`text-[20px] font-bold ${d.regime.label === "RISK-ON" ? "up" : d.regime.label === "RISK-OFF" ? "dn" : "amb"}`}>{d.regime.label}</div>
            <div className="mut">AS OF {etStamp(d.regime.ts)} ET</div>
            {Object.entries(d.regime.components || {}).slice(0, 8).map(([k, v]: any) => <Kv key={k} k={k.replace(/_/g, " ")} v={typeof v === "number" ? n(v, 3) : String(v)} />)}
          </>
        ) : <Empty>NO REGIME YET</Empty>}
      </Panel>
      <Panel title="STRATEGIES WITH CAPITAL" right="LIVE + PROBATION · P&L TODAY / TOTAL" style={{ gridColumn: "span 6" }}>
        {d.live.length ? (
          <Table rows={d.live} keyOf={(r: any) => r.id} onRow={(r: any) => go({ code: "STRAT", arg: r.id })} cols={[
            { k: "id", h: "STRATEGY", l: true, r: (r: any) => <span className="amb">{r.name || r.id}</span> },
            { k: "st", h: "STAGE", l: true, r: (r: any) => <span className={r.status === "live" ? "up" : "amb"}>{String(r.status || "").toUpperCase()}</span> },
            { k: "f", h: "FAMILY", l: true, hideSm: true, r: (r: any) => r.family },
            { k: "a", h: "ALLOC", r: (r: any) => usd(r.alloc), v: (r: any) => r.alloc },
            { k: "t", h: "TODAY", r: (r: any) => <span className={cls(r.pnlToday)}>{sgnUsd(r.pnlToday)}</span>, v: (r: any) => r.pnlToday },
            { k: "p", h: "TOTAL", r: (r: any) => <span className={cls(r.pnlTotal)}>{sgnUsd(r.pnlTotal)}</span>, v: (r: any) => r.pnlTotal },
          ]} />
        ) : <Empty>NO STRATEGIES WITH CAPITAL. RESEARCH PROMOTES THEM FROM SHADOW.</Empty>}
      </Panel>
      <Panel title="LAST 10 TRADES" style={{ gridColumn: "span 8" }}>
        {d.trades.length ? (
          <Table rows={d.trades} keyOf={(r: any, i) => `${r.ts}${r.symbol}${i}`} cols={[
            { k: "ts", h: "TIME ET", l: true, r: (r: any) => etStamp(r.ts) },
            { k: "s", h: "SIDE", l: true, r: (r: any) => <span className={r.side === "BUY" ? "up" : "dn"}>{r.side}</span> },
            { k: "sym", h: "SYMBOL", l: true, r: (r: any) => <span className="amb">{r.symbol}</span> },
            { k: "q", h: "QTY", r: (r: any) => n(Math.abs(r.qty), 0) },
            { k: "px", h: "PRICE", r: (r: any) => n(r.price, 2) },
            { k: "why", h: "REASON", l: true, r: (r: any) => <span className="mut" title={r.reason}>{r.reason}</span> },
          ]} />
        ) : <Empty>NO FILLS YET</Empty>}
      </Panel>
      <Panel title="ALERTS" style={{ gridColumn: "span 4" }}>
        {d.alerts.length ? d.alerts.map((a: any, i: number) => (
          <div key={i} className="py-px">
            <span className={a.level === "WARN" ? "amb" : i === 0 && a.level !== "WARN" ? "alert" : "dn"}>{a.level}</span>{" "}
            <span className="mut">{etStamp(a.ts)}</span> {a.message}
          </div>
        )) : <Empty>NO WARNINGS IN THE LAST 3 DAYS</Empty>}
      </Panel>
    </div>
  );
}
