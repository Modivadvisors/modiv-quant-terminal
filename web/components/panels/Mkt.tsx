"use client";
import { usePanel, useLiveRefresh } from "../data";
import { Panel, Loading, Table, heat, Empty } from "../ui";
import { CurveChart } from "../Chart";
import { cls, n, pct, etStamp } from "@/lib/fmt";

const qcols = (dec = 2) => [
  { k: "n", h: "NAME", l: true, r: (r: any) => <span className="amb">{r.name}</span> },
  { k: "l", h: "LAST", r: (r: any) => n(r.last, r.last > 1000 ? 1 : dec), v: (r: any) => r.last },
  { k: "c", h: "CHG%", r: (r: any) => <span className={cls(r.chg)}>{pct(r.chg, 2, true)}</span>, v: (r: any) => r.chg },
  { k: "d", h: "", r: (r: any) => (r.delayed ? <span className="mut">DELAYED</span> : r.live ? <span className="up">LIVE</span> : <span className="mut">LAST RUN</span>) },
];

function Heat({ rows }: { rows: any[] }) {
  if (!rows.length) return <Empty>NO DATA</Empty>;
  return (
    <div className="grid gap-px" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(92px, 1fr))" }}>
      {rows.map((r) => (
        <div key={r.symbol} style={{ background: heat(r.chg) }} className="p-1 text-center">
          <div className="font-semibold text-white truncate">{r.name}</div>
          <div className="text-[10px] text-white/80">{r.symbol}</div>
          <div className="text-white">{pct(r.chg, 2, true)}</div>
        </div>
      ))}
    </div>
  );
}

export default function MktPanel() {
  const { data: d, error } = usePanel<any>("mkt", undefined, { refresh: useLiveRefresh() });
  if (!d) return <Loading error={error} />;
  const usd = d.fx.find((r: any) => r.symbol === "CAD=X");
  const oil = d.commodities.find((r: any) => r.symbol === "CL=F");
  const gold = d.commodities.find((r: any) => r.symbol === "GC=F");
  const Big = ({ label, r, dec = 2 }: { label: string; r: any; dec?: number }) => (
    <div className="flex-1 min-w-28 border border-[#2a2a2a] p-1">
      <div className="lbl">{label}</div>
      <div className="text-[20px] font-bold">{n(r?.last, dec)}</div>
      <div className={cls(r?.chg)}>{pct(r?.chg, 2, true)}{r?.delayed && <span className="mut"> DELAYED</span>}</div>
    </div>
  );
  return (
    <div className="grid-main">
      <Panel title="KEY CANADA DRIVERS" style={{ gridColumn: "span 12" }}>
        <div className="flex flex-wrap gap-1">
          <Big label="USDCAD" r={usd} dec={4} />
          <Big label="WTI CRUDE" r={oil} />
          <Big label="GOLD" r={gold} dec={1} />
          <Big label="S&P/TSX" r={d.caIndices[0]} dec={1} />
          <Big label="S&P 500" r={d.usIndices[0]} dec={1} />
        </div>
      </Panel>
      <Panel title="US INDICES" style={{ gridColumn: "span 4" }}><Table rows={d.usIndices} keyOf={(r: any) => r.symbol} cols={qcols()} /></Panel>
      <Panel title="CANADA INDICES" style={{ gridColumn: "span 4" }}><Table rows={d.caIndices} keyOf={(r: any) => r.symbol} cols={qcols()} /></Panel>
      <Panel title="FUTURES" style={{ gridColumn: "span 4" }}><Table rows={d.futures} keyOf={(r: any) => r.symbol} cols={qcols()} /></Panel>
      <Panel title="US SECTORS (SPDR)" style={{ gridColumn: "span 6" }}><Heat rows={d.sectorsUs} /></Panel>
      <Panel title="TSX SECTORS (ISHARES CAPPED)" style={{ gridColumn: "span 6" }}><Heat rows={d.sectorsCa} /></Panel>
      <Panel title="VIX TERM STRUCTURE" style={{ gridColumn: "span 4" }}>
        <CurveChart unit="" series={[{ name: "VIX", color: "#ff9f1c", pts: d.vol.map((r: any) => ({ x: r.name.replace("VIX ", "") || "1M", y: r.last })) }]} />
        <div className="mut">{d.vol.length >= 3 && d.vol[1].last && d.vol[2].last ? `VIX/VIX3M ${n(d.vol[1].last / d.vol[2].last, 3)} ${d.vol[1].last / d.vol[2].last > 1 ? "BACKWARDATION (STRESS)" : "CONTANGO (CALM)"}` : ""}</div>
      </Panel>
      <Panel title="US TREASURY CURVE" style={{ gridColumn: "span 4" }}>
        <CurveChart series={[{ name: "UST", color: "#4ea1ff", pts: d.usCurve.map((r: any) => ({ x: r.tenor, y: r.y })) }]} />
        <div className="mut">^IRX/^FVX/^TNX/^TYX (YAHOO) + 2Y FROM FRED DGS2</div>
      </Panel>
      <Panel title="GOVERNMENT OF CANADA CURVE" style={{ gridColumn: "span 4" }}>
        <CurveChart series={[{ name: "GOC", color: "#c77dff", pts: d.caCurve.map((r: any) => ({ x: r.tenor, y: r.y })) }]} />
        <div className="mut">BANK OF CANADA VALET BENCHMARK YIELDS (DAILY)</div>
      </Panel>
      <Panel title="FX" style={{ gridColumn: "span 4" }}><Table rows={d.fx} keyOf={(r: any) => r.symbol} cols={qcols(4)} /></Panel>
      <Panel title="COMMODITIES" style={{ gridColumn: "span 4" }}><Table rows={d.commodities} keyOf={(r: any) => r.symbol} cols={qcols()} /></Panel>
      <Panel title="RATES (%)" style={{ gridColumn: "span 4" }}><Table rows={d.rates} keyOf={(r: any) => r.symbol} cols={qcols(3)} /></Panel>
      <Panel title="MACRO PRINTS (FRED / BANK OF CANADA)" style={{ gridColumn: "span 6" }}>
        {d.macro.length ? (
          <Table rows={d.macro} keyOf={(r: any) => r.id} cols={[
            { k: "n", h: "SERIES", l: true, r: (r: any) => <span className="amb">{r.name}</span> },
            { k: "id", h: "ID", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.id}</span> },
            { k: "d", h: "DATE", r: (r: any) => r.date },
            { k: "v", h: "VALUE", r: (r: any) => n(r.value, 3) },
            { k: "p", h: "PREV", r: (r: any) => n(r.prev, 3) },
            { k: "c", h: "CHG", r: (r: any) => <span className={cls(r.value !== null && r.prev !== null ? r.value - r.prev : null)}>{r.value !== null && r.prev !== null ? n(r.value - r.prev, 3) : "—"}</span> },
          ]} />
        ) : <Empty>NO MACRO DATA YET (RESEARCH RUN SYNCS IT)</Empty>}
      </Panel>
      <Panel title="UPCOMING EVENTS (EVENTS.YAML)" style={{ gridColumn: "span 6" }}>
        {d.events.length ? (
          <Table rows={d.events} keyOf={(r: any, i) => `${r.date}${i}`} cols={[
            { k: "d", h: "DATE", l: true, r: (r: any) => <span className="amb">{r.date}</span> },
            { k: "t", h: "TIME", l: true, r: (r: any) => r.time || "" },
            { k: "c", h: "CTRY", l: true, r: (r: any) => r.country || r.market || "" },
            { k: "e", h: "EVENT", l: true, r: (r: any) => r.name || r.event || r.title || "" },
            { k: "i", h: "TYPE", l: true, hideSm: true, r: (r: any) => <span className="mut">{String(r.category || "").toUpperCase()}{r.verified === false ? <span className="dn"> UNVERIFIED</span> : ""}</span> },
          ]} />
        ) : <Empty>NO UPCOMING EVENTS</Empty>}
      </Panel>
      <div className="mut px-1" style={{ gridColumn: "span 12" }}>
        QUOTES REFRESH EVERY 5 S WHILE A MARKET IS OPEN{d.asOf ? `, LAST ${etStamp(d.asOf)} ET` : ""}. US-LISTED: ALPACA IEX, LIVE. TSX, INDICES, FUTURES, FX, RATES: YAHOO, LABELLED DELAYED WHEN THE QUOTE IS OVER 5 MIN OLD (FUTURES ~10 MIN, CBOE INDICES ~15 MIN). LAST RUN = ENGINE SNAPSHOT, LIVE SOURCE UNAVAILABLE.
        {d.usIndices[0]?.source === "mock" ? " MOCK DATA." : ""}
      </div>
    </div>
  );
}
