"use client";
import { usePanel, useLiveRefresh } from "../data";
import { Panel, Loading, Table, Empty, Kv, Bar } from "../ui";
import { cls, etStamp, n, pct, sgnUsd, usd } from "@/lib/fmt";
import type { Screen } from "../Terminal";

export default function PortPanel({ go }: { go: (s: Screen) => void }) {
  const { data: d, error } = usePanel<any>("port", undefined, { refresh: useLiveRefresh() });
  if (!d) return <Loading error={error} />;
  const Exp = ({ rows }: { rows: any[] }) => (rows.length ? <>{rows.map((r) => <Bar key={r.name} label={String(r.name).toUpperCase()} value={r.w} limit={1} fmt={(x) => pct(x, 1)} />)}</> : <Empty>FLAT</Empty>);
  return (
    <div className="grid-main">
      <Panel title="POSITIONS BLOTTER" right={d.ts ? `POSITIONS AS OF ${etStamp(d.ts)} ET · MARKED ${d.liveMarked ? "LIVE" : "AT LAST RUN"} ${etStamp(d.liveAsOf)} ET` : ""} style={{ gridColumn: "span 12" }}>
        {d.blotter.length ? (
          <Table rows={d.blotter} keyOf={(r: any) => `${r.sleeve}${r.symbol}`} initialSort={["w", -1]} onRow={(r: any) => go({ code: "TICKER", arg: r.symbol.replace(".TO", ""), mkt: r.sleeve === "CA" ? "CN" : "US" })} cols={[
            { k: "s", h: "SYMBOL", l: true, r: (r: any) => <span className="amb">{r.symbol}</span>, v: (r: any) => r.symbol },
            { k: "sl", h: "SLEEVE", l: true, r: (r: any) => r.sleeve, v: (r: any) => r.sleeve },
            { k: "q", h: "QTY", r: (r: any) => n(r.qty, 0), v: (r: any) => r.qty },
            { k: "a", h: "AVG COST", r: (r: any) => n(r.avg, 2) },
            { k: "l", h: "LAST", r: (r: any) => <span title={r.live ? "live quote" : "price at the last engine run"}>{n(r.last, 2)}{r.live ? "" : <span className="mut"> R</span>}</span>, v: (r: any) => r.last },
            { k: "c", h: "CCY", l: true, hideSm: true, r: (r: any) => r.ccy },
            { k: "p", h: "P&L", r: (r: any) => <span className={cls(r.pnl)}>{sgnUsd(r.pnl, 2)}</span>, v: (r: any) => r.pnl },
            { k: "pp", h: "P&L %", r: (r: any) => <span className={cls(r.pnlPct)}>{pct(r.pnlPct, 2, true)}</span>, v: (r: any) => r.pnlPct },
            { k: "w", h: "WEIGHT", r: (r: any) => pct(r.weight, 1), v: (r: any) => r.weight },
            { k: "o", h: "STRATEGY", l: true, r: (r: any) => <span className="mut">{r.owners.join(", ") || "—"}</span> },
            { k: "d", h: "DAYS", r: (r: any) => r.daysHeld ?? "—", v: (r: any) => r.daysHeld },
            { k: "sec", h: "SECTOR", l: true, hideSm: true, r: (r: any) => r.sector },
          ]} />
        ) : <Empty>NO POSITIONS</Empty>}
        <div className="mut pt-1">P&L IN POSITION CURRENCY (CA LINES IN CAD). WEIGHT = USD MARKET VALUE ÷ CONSOLIDATED EQUITY {usd(d.total)} (LIVE MARK; LAST RUN {usd(d.runTotal)}). R = PRICE FROM THE LAST RUN (NO LIVE QUOTE).</div>
      </Panel>
      <Panel title="EXPOSURE BY SLEEVE" style={{ gridColumn: "span 4" }}><Exp rows={d.exposure.sleeve} /></Panel>
      <Panel title="EXPOSURE BY SECTOR" style={{ gridColumn: "span 4" }}><Exp rows={d.exposure.sector} /></Panel>
      <Panel title="EXPOSURE BY ASSET TYPE" style={{ gridColumn: "span 4" }}><Exp rows={d.exposure.assetType} /></Panel>
      <Panel title="CASH" style={{ gridColumn: "span 4" }}>
        <Kv k="US CASH (EX-RESERVED)" v={usd(d.cash.usUsd, 2)} />
        <Kv k="RESERVED USD (CA SLEEVE)" v={usd(d.cash.reservedUsd, 2)} />
        <Kv k="CA CASH" v={d.cash.caCad === null ? "—" : `C$${n(d.cash.caCad, 2)}`} />
        <Kv k="TOTAL CASH (USD)" v={usd(d.cash.total, 2)} />
        <Kv k="USDCAD" v={n(d.usdcad, 4)} />
        <div className="mut pt-1">RESERVED USD STAYS IN ALPACA BUT IS NEVER SPENT ON US ORDERS: IT BACKS THE TSX SLEEVE.</div>
      </Panel>
      <Panel title="FX TRANSFERS BETWEEN SLEEVES" style={{ gridColumn: "span 8" }}>
        {d.transfers.length ? (
          <Table rows={d.transfers} keyOf={(r: any, i) => `${r.ts}${i}`} cols={[
            { k: "t", h: "TIME ET", l: true, r: (r: any) => etStamp(r.ts) },
            { k: "d", h: "DIR", l: true, r: (r: any) => r.direction },
            { k: "u", h: "USD", r: (r: any) => usd(r.usd, 2) },
            { k: "fx", h: "USDCAD", r: (r: any) => n(r.fx, 4) },
            { k: "c", h: "FX COST", r: (r: any) => usd(r.fxCost, 2) },
            { k: "cad", h: "CAD", r: (r: any) => `C$${n(r.cad, 2)}` },
            { k: "nb", h: "NORBERT ALT", r: (r: any) => usd(r.norbert, 2) },
            { k: "s", h: "RATE SRC", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.source}</span> },
          ]} />
        ) : <Empty>NO TRANSFERS YET (DAY 0 MOVES THE CA ALLOCATION)</Empty>}
      </Panel>
    </div>
  );
}
