"use client";
import { usePanel } from "../data";
import { Panel, Loading, Empty, Kv, Bar } from "../ui";
import Chart from "../Chart";
import { n, pct, etStamp } from "@/lib/fmt";

function corrColor(x: number | null) {
  if (x === null) return "#111";
  const a = Math.min(1, Math.abs(x));
  return x >= 0 ? `rgba(255,59,48,${0.1 + 0.7 * a})` : `rgba(78,161,255,${0.1 + 0.7 * a})`;
}

export default function RiskPanel() {
  const { data: d, error } = usePanel<any>("risk");
  if (!d) return <Loading error={error} />;
  const L = d.limits;
  return (
    <div className="grid-main">
      <Panel title="DRAWDOWN (CONSOLIDATED, EVERY RUN)" style={{ gridColumn: "span 8" }}>
        {d.dd.length ? <Chart height={220} pct lines={[{ name: "DD", color: "#ff3b30", width: 2, data: d.dd }]} /> : <Empty>NO EQUITY HISTORY</Empty>}
      </Panel>
      <Panel title="KILL SWITCH" style={{ gridColumn: "span 4" }}>
        <div className={`text-[20px] font-bold ${d.kill.tradingEnabled ? "up" : "dn alert"}`}>{d.kill.tradingEnabled ? "TRADING ENABLED" : "TRADING HALTED"}</div>
        {d.kill.haltUntil && <Kv k="HALTED UNTIL" v={etStamp(d.kill.haltUntil)} className="dn" />}
        <Kv k="DAILY LOSS KILL" v={`${pct(L.dailyLoss, 0)} → FLATTEN, HALT TO NEXT SESSION`} />
        <Kv k="WEEKLY LOSS KILL" v={`${pct(L.weeklyLoss, 0)} → HALT UNTIL KAI RE-ENABLES`} />
        <div className="mut pt-1">MANUAL KILL: RUN THE "KILL" WORKFLOW IN GITHUB ACTIONS (TYPE KILL). RE-ENABLE BY SETTING TRADING_ENABLED=TRUE IN THE SETTINGS TABLE.</div>
        <div className="pt-2 lbl">ALPACA ACCOUNT (LAST READ)</div>
        {d.alpaca ? (
          <>
            <Kv k="DAY-TRADE COUNT (5D)" v={n(d.alpaca.daytrade_count, 0)} className={Number(d.alpaca.daytrade_count) >= 3 ? "dn" : ""} />
            <Kv k="PATTERN DAY TRADER" v={String(d.alpaca.pattern_day_trader).toUpperCase()} />
            <Kv k="BUYING POWER" v={n(Number(d.alpaca.buying_power), 0)} />
            <Kv k="STATUS" v={String(d.alpaca.status || "").toUpperCase()} />
          </>
        ) : <Empty>NOT READ YET</Empty>}
      </Panel>
      <Panel title="RISK METRICS" right={d.ts ? `AS OF ${etStamp(d.ts)} ET` : ""} style={{ gridColumn: "span 4" }}>
        <Kv k="1D VAR 95% (HISTORICAL)" v={pct(d.hist.var, 2)} />
        <Kv k="1D CVAR 95% (HISTORICAL)" v={pct(d.hist.cvar, 2)} />
        <Kv k="1D VAR 95% (PARAMETRIC)" v={pct(d.param?.var, 2)} />
        <Kv k="1D CVAR 95% (PARAMETRIC)" v={pct(d.param?.cvar, 2)} />
        <Kv k="ANNUALIZED VOL" v={pct(d.volAnn, 1)} />
        <Kv k="BETA TO SPY" v={n(d.betaSpy, 2)} />
        <Kv k="BETA TO CANADA (EWC)" v={n(d.betaXiu, 2)} />
        <Kv k="MAX DRAWDOWN" v={pct(d.maxDd, 2)} />
        <Kv k="GROSS EXPOSURE" v={pct(d.gross, 1)} />
        <div className="mut pt-1">VAR/VOL USE {d.nDays} DAILY RETURNS OF THE LIVE BOOK. UNDER ~20 DAYS THESE ARE NOISY; BETAS USE 126 DAYS OF PANEL RETURNS OF CURRENT HOLDINGS.</div>
      </Panel>
      <Panel title="LIMIT UTILIZATION" style={{ gridColumn: "span 4" }}>
        <Bar label="LARGEST SINGLE NAME" value={d.util.single_name ?? null} limit={1} fmt={(x) => pct(x, 0)} />
        <Bar label="LARGEST SECTOR" value={d.util.sector ?? null} limit={1} fmt={(x) => pct(x, 0)} />
        <Bar label="US GROSS / SLEEVE" value={d.util.gross_us ?? null} limit={1} fmt={(x) => pct(x, 0)} />
        <div className="mut pt-1">SHOWN AS A SHARE OF EACH LIMIT: STOCK {pct(L.maxSingleStock, 0)}, ETF {pct(L.maxSingleEtf, 0)}, SECTOR {pct(L.maxSector, 0)} OF BOOK, GROSS 100% PER SLEEVE. RED AT ≥90%.</div>
        <div className="pt-2 lbl">SECTOR EXPOSURE (% OF BOOK)</div>
        {Object.entries(d.sectors).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => <Kv key={k} k={k} v={pct(v, 1)} />)}
      </Panel>
      <Panel title="CORRELATION OF LIVE STRATEGIES" style={{ gridColumn: "span 4" }}>
        {d.corr.ids.length > 1 ? (
          <div className="overflow-x-auto">
            <table className="t">
              <thead><tr><th></th>{d.corr.ids.map((id: string, i: number) => <th key={id} title={id}>S{i + 1}</th>)}</tr></thead>
              <tbody>
                {d.corr.m.map((row: (number | null)[], i: number) => (
                  <tr key={i}>
                    <td className="l amb" title={d.corr.ids[i]}>S{i + 1}</td>
                    {row.map((x, j) => <td key={j} style={{ background: corrColor(i === j ? null : x) }}>{i === j ? "1.00" : n(x, 2)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
            {d.corr.ids.map((id: string, i: number) => <div key={id} className="mut">S{i + 1} = {id}</div>)}
          </div>
        ) : <Empty>NEEDS 2+ LIVE STRATEGIES</Empty>}
        <div className="mut pt-1">PEARSON CORRELATION OF DAILY OOS BACKTEST RETURNS ON OVERLAPPING DATES (5 LIVE DAYS ARE TOO FEW). PROMOTION REQUIRES &lt; 0.7 WITH EVERY LIVE STRATEGY.</div>
      </Panel>
    </div>
  );
}
