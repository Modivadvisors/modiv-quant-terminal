"use client";
import { useState } from "react";
import { usePanel, useLiveRefresh } from "../data";
import { Panel, Loading, Table, Empty, Kv, Pill } from "../ui";
import Chart from "../Chart";
import { bollinger, rsi, sma } from "@/lib/indicators";
import { cls, etStamp, n, pct, sgnUsd } from "@/lib/fmt";

export default function TickerPanel({ sym, mkt }: { sym: string; mkt: "US" | "CN" }) {
  const { data: d, error } = usePanel<any>("ticker", { s: sym, m: mkt }, { refresh: 120_000 });
  const full = mkt === "CN" && !sym.toUpperCase().endsWith(".TO") ? `${sym.toUpperCase()}.TO` : sym.toUpperCase();
  const { data: lq } = usePanel<any>("quotes", { s: full }, { refresh: useLiveRefresh() });
  const [tf, setTf] = useState<"1D" | "15M">("1D");
  const [ov, setOv] = useState({ ma: true, bb: true, rsi: true });
  if (!d) return <Loading error={error} />;
  const live = lq?.quotes?.[full] ?? d.quote;
  const src = tf === "1D" ? d.daily : d.intraday;
  const bars = src?.bars || [];
  const closes = bars.map((b: any) => ({ t: b.t, c: b.c }));
  const last = bars[bars.length - 1], prev = d.daily?.bars?.[d.daily.bars.length - 2];
  const chg = last && prev ? d.daily.bars[d.daily.bars.length - 1].c / prev.c - 1 : null;
  const lines: any[] = [];
  if (ov.ma) {
    lines.push({ name: tf === "1D" ? "MA50" : "MA20", color: "#ffd400", data: sma(closes, tf === "1D" ? 50 : 20) });
    if (tf === "1D") lines.push({ name: "MA200", color: "#4ea1ff", data: sma(closes, 200) });
  }
  if (ov.bb) {
    const bb = bollinger(closes, 20, 2);
    lines.push({ name: "BB+", color: "#8a8a8a", dashed: true, data: bb.up }, { name: "BB-", color: "#8a8a8a", dashed: true, data: bb.lo });
  }
  if (ov.rsi) lines.push({ name: "RSI14", color: "#c77dff", pane: 1, data: rsi(closes, 14) });
  return (
    <div className="grid-main">
      <Panel title={`${d.symbol} ${d.meta?.name ? "— " + d.meta.name : ""}`} right={<span>{src?.currency || ""} {src?.delayed ? "DELAYED (YAHOO)" : ""}</span>} style={{ gridColumn: "span 9" }}>
        <div className="flex flex-wrap gap-2 items-center pb-1">
          <span className="text-[18px] font-bold">{n(live?.last ?? d.daily?.bars?.at(-1)?.c, 2)}</span>
          <span className={cls(live?.change_pct ?? chg)}>{pct(live?.change_pct ?? chg, 2, true)}</span>
          {live && <span className={live.delayed ? "mut" : live.live ? "up" : "mut"}>
            {live.delayed ? "DELAYED" : live.live ? "LIVE" : "LAST RUN"} {live.ts ? etStamp(live.ts) : ""}{live.source ? ` · ${String(live.source).toUpperCase()}` : ""}
          </span>}
          <span className="ml-auto flex gap-1">
            <Pill on={tf === "1D"} onClick={() => setTf("1D")}>1D</Pill>
            <Pill on={tf === "15M"} onClick={() => setTf("15M")}>15M</Pill>
            <Pill on={ov.ma} onClick={() => setOv({ ...ov, ma: !ov.ma })}>MA</Pill>
            <Pill on={ov.bb} onClick={() => setOv({ ...ov, bb: !ov.bb })}>BOLL</Pill>
            <Pill on={ov.rsi} onClick={() => setOv({ ...ov, rsi: !ov.rsi })}>RSI</Pill>
          </span>
        </div>
        {src?.error ? <div className="dn">CHART DATA UNAVAILABLE: {src.error}</div> : bars.length ? (
          <Chart key={`${d.symbol}${tf}${JSON.stringify(ov)}`} height={380} candles={bars} volume intraday={tf === "15M"} lines={lines} panes={ov.rsi ? 2 : 1} paneHeights={ov.rsi ? [3, 1] : undefined} />
        ) : <Empty>NO BARS</Empty>}
      </Panel>
      <Panel title="SECURITY" style={{ gridColumn: "span 3" }}>
        {d.meta ? (
          <>
            <Kv k="EXCHANGE" v={d.meta.exchange} />
            <Kv k="CURRENCY" v={d.meta.currency} />
            <Kv k="TYPE" v={String(d.meta.asset_type).toUpperCase()} />
            <Kv k="SECTOR" v={d.meta.sector} />
            <Kv k="GROUP" v={d.meta.group} />
            {d.meta.interlisted_pair && <Kv k="INTERLISTED" v={d.meta.interlisted_pair} />}
          </>
        ) : <Empty>NOT IN THE TRADING UNIVERSE (CHART ONLY)</Empty>}
      </Panel>
      <Panel title="STRATEGY SIGNALS ON THIS NAME" style={{ gridColumn: "span 6" }}>
        {d.signals.length ? (
          <Table rows={d.signals} keyOf={(r: any) => r.strategy} cols={[
            { k: "s", h: "STRATEGY", l: true, r: (r: any) => <span className="amb">{r.strategy}</span> },
            { k: "st", h: "STATUS", l: true, r: (r: any) => String(r.status || "").toUpperCase() },
            { k: "v", h: "SIGNAL", r: (r: any) => n(r.value, 3), v: (r: any) => r.value },
            { k: "w", h: "TGT WT", r: (r: any) => pct(r.weight, 1), v: (r: any) => r.weight },
            { k: "t", h: "AS OF ET", r: (r: any) => etStamp(r.ts) },
          ]} />
        ) : <Empty>NO STRATEGY HAS A SIGNAL ON {d.symbol}</Empty>}
      </Panel>
      <Panel title="OUR POSITION" style={{ gridColumn: "span 6" }}>
        {d.positions.length ? (
          <Table rows={d.positions} keyOf={(r: any, i) => `${r.strategy}${i}`} cols={[
            { k: "s", h: "BOOK", l: true, r: (r: any) => (r.strategy ? <span className="amb">{r.strategy}{r.shadow ? " (SHADOW)" : ""}</span> : <b>BROKER</b>) },
            { k: "q", h: "QTY", r: (r: any) => n(r.qty, 0) },
            { k: "a", h: "AVG", r: (r: any) => n(r.avg, 2) },
            { k: "l", h: "LAST", r: (r: any) => n(r.last, 2) },
            { k: "u", h: "UNRL P&L", r: (r: any) => <span className={cls(r.upnl)}>{sgnUsd(r.upnl, 2)}</span> },
          ]} />
        ) : <Empty>NO POSITION</Empty>}
      </Panel>
      <Panel title="OUR ORDERS IN THIS NAME" style={{ gridColumn: d.interlisted ? "span 6" : "span 12" }}>
        {d.orders.length ? (
          <Table rows={d.orders} keyOf={(r: any, i) => `${r.ts}${i}`} cols={[
            { k: "t", h: "TIME ET", l: true, r: (r: any) => etStamp(r.ts) },
            { k: "s", h: "SIDE", l: true, r: (r: any) => <span className={r.side === "buy" ? "up" : "dn"}>{r.side.toUpperCase()}</span> },
            { k: "q", h: "QTY", r: (r: any) => n(r.qty, 0) },
            { k: "f", h: "FILL", r: (r: any) => n(r.fill, 2) },
            { k: "st", h: "STATUS", l: true, r: (r: any) => String(r.status).toUpperCase() },
            { k: "g", h: "STRATEGY", l: true, r: (r: any) => <span className="mut">{r.strategy}</span> },
          ]} />
        ) : <Empty>NO ORDERS</Empty>}
      </Panel>
      {d.interlisted && (
        <Panel title={`INTERLISTED CHECK: ${d.symbol} VS ${d.interlisted.pair} × USDCAD`} right={`LAST ${n(d.interlisted.last, 0)} BPS`} style={{ gridColumn: "span 6" }}>
          <Chart height={160} intraday={false} lines={[{ name: "PREMIUM BPS", color: "#ff9f1c", data: d.interlisted.series }]} />
          <div className="mut">CA PRICE ÷ (US PRICE × USDCAD) − 1, DAILY CLOSES. A DATA-QUALITY CHECK, NOT A STRATEGY: CLOSE TIMES AND FX FIXES DIFFER, SO SMALL GAPS ARE NORMAL.</div>
        </Panel>
      )}
    </div>
  );
}
