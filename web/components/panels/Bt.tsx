"use client";
import { useMemo, useState } from "react";
import { usePanel } from "../data";
import { Panel, Loading, Table, Empty } from "../ui";
import { n, pct, etDay } from "@/lib/fmt";
import type { Screen } from "../Terminal";

function Segments({ segs }: { segs: any[] }) {
  if (!segs?.length) return <Empty>NO WALK-FORWARD SEGMENTS STORED FOR THIS VARIANT</Empty>;
  const vals = segs.map((s) => Number(s.sharpe ?? 0));
  const m = Math.max(1, ...vals.map(Math.abs));
  return (
    <div>
      <div className="flex items-end gap-px h-32 border-b border-[#2a2a2a] relative">
        <div className="absolute left-0 right-0 border-t border-dashed border-[#2a2a2a]" style={{ top: "50%" }} />
        {segs.map((s, i) => {
          const v = Number(s.sharpe ?? 0);
          return (
            <div key={i} className="flex-1 h-full relative" title={`${s.test_start}..${s.test_end}  SR ${n(v, 2)}  RET ${pct(s.return, 1)}`}>
              <div className="absolute left-0 right-0" style={{ background: v >= 0 ? "#00d26a" : "#ff3b30", ...(v >= 0 ? { bottom: "50%", height: `${(50 * v) / m}%` } : { top: "50%", height: `${(50 * -v) / m}%` }) }} />
            </div>
          );
        })}
      </div>
      <div className="flex gap-px text-[9px] mut">
        {segs.map((s, i) => <div key={i} className="flex-1 text-center truncate">{String(s.test_start).slice(2, 7)}</div>)}
      </div>
      <div className="mut">OUT-OF-SAMPLE SHARPE PER 6-MONTH TEST WINDOW (TRAIN 3Y → TEST 6M, ROLLING). ±{n(m, 1)} FULL SCALE.</div>
    </div>
  );
}

export default function BtPanel({ go }: { go: (s: Screen) => void }) {
  const { data: d, error } = usePanel<any>("bt");
  const [qs, setQs] = useState("");
  const [only, setOnly] = useState<"" | "pass" | "fail">("");
  const [sel, setSel] = useState<string | null>(null);
  const [allNights, setAllNights] = useState(false);
  const rows = useMemo(() => {
    // rows arrive newest first; by default keep each strategy's latest test only
    const seen = new Set<string>();
    const base = allNights ? d?.rows || [] : (d?.rows || []).filter((r: any) => (seen.has(r.strategy) ? false : (seen.add(r.strategy), true)));
    return base.filter((r: any) =>
    (!only || (only === "pass" ? r.passed : !r.passed)) &&
    (!qs || `${r.strategy} ${r.name} ${r.family} ${r.reason} ${r.origin}`.toUpperCase().includes(qs.toUpperCase())));
  }, [d, qs, only, allNights]);
  if (!d) return <Loading error={error} />;
  const cur = d.rows.find((r: any) => r.id === sel) || rows[0];
  const passed = d.rows.filter((r: any) => r.passed).length;
  return (
    <div className="grid-main">
      <Panel title="TRIALS COUNTER" style={{ gridColumn: "span 4" }}>
        <div className="amb font-bold" style={{ fontSize: 30 }}>{n(d.nTrials, 0)}</div>
        <div>STRATEGIES TESTED (EVERY TRIAL, REJECTED ONES TOO). {d.rows.length} BACKTESTS STORED, {passed} PASSED.</div>
        <div className="mut pt-1">
          WHY IT MATTERS: TEST ENOUGH RANDOM STRATEGIES AND THE BEST ONE WILL LOOK GREAT BY LUCK. THE DEFLATED SHARPE RATIO (BAILEY &amp; LÓPEZ DE PRADO)
          RAISES THE BAR WITH THE NUMBER OF TRIALS: IT ASKS HOW LIKELY THIS SHARPE IS TO BEAT THE BEST SHARPE YOU WOULD EXPECT FROM {n(d.nTrials, 0)} SKILL-LESS
          TRIES. A DSR ABOVE 0.95 IS REQUIRED FOR PROMOTION.
        </div>
      </Panel>
      <Panel title="WALK-FORWARD OOS SEGMENTS" right={cur ? cur.strategy : ""} style={{ gridColumn: "span 8" }}>
        {cur ? <Segments segs={cur.segments} /> : <Empty>SELECT A VARIANT</Empty>}
      </Panel>
      <Panel title="EVERY VARIANT TESTED" right={`${rows.length} SHOWN`} style={{ gridColumn: "span 12" }} bodyClass="max-h-[65vh]">
        <div className="flex flex-wrap gap-2 pb-1 items-center">
          <input className="fld w-64" placeholder="search id, family, reason…" value={qs} onChange={(e) => setQs(e.target.value)} />
          {(["", "pass", "fail"] as const).map((o) => <button key={o} className={`btn ${only === o ? "on" : ""}`} onClick={() => setOnly(o)}>{o ? o.toUpperCase() : "ALL"}</button>)}
          <button className={`btn ${allNights ? "on" : ""}`} onClick={() => setAllNights(!allNights)}>{allNights ? "EVERY NIGHT'S TEST" : "LATEST TEST PER STRATEGY"}</button>
          <span className="mut">CLICK A ROW TO CHART ITS SEGMENTS; DOUBLE-CLICK OPENS STRAT</span>
        </div>
        <div onDoubleClick={() => cur && go({ code: "STRAT", arg: cur.strategy })}>
          <Table rows={rows} keyOf={(r: any) => r.id} selected={cur?.id} onRow={(r: any) => setSel(r.id)} initialSort={["s", -1]} max={1000} cols={[
            { k: "t", h: "TRIAL", r: (r: any) => n(r.trial, 0), v: (r: any) => r.trial },
            { k: "id", h: "STRATEGY", l: true, r: (r: any) => <span className="amb">{r.strategy}</span>, v: (r: any) => r.strategy },
            { k: "f", h: "FAMILY", l: true, hideSm: true, r: (r: any) => r.family, v: (r: any) => r.family },
            { k: "o", h: "ORIGIN", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.origin}</span>, v: (r: any) => r.origin },
            { k: "s", h: "OOS SR", r: (r: any) => n(r.oosSharpe, 2), v: (r: any) => r.oosSharpe },
            { k: "d", h: "DSR", r: (r: any) => n(r.dsr, 2), v: (r: any) => r.dsr },
            { k: "p", h: "PBO", r: (r: any) => n(r.pbo, 2), v: (r: any) => r.pbo },
            { k: "dd", h: "MAX DD", r: (r: any) => pct(r.maxDd, 1), v: (r: any) => r.maxDd },
            { k: "n", h: "TRADES", r: (r: any) => n(r.trades, 0), v: (r: any) => r.trades },
            { k: "fr", h: "2X", l: true, r: (r: any) => (r.fragile ? <span className="dn">FRAGILE</span> : <span className="mut">OK</span>), v: (r: any) => (r.fragile ? 1 : 0) },
            { k: "ok", h: "RESULT", l: true, r: (r: any) => (r.passed ? <span className="up">PASS</span> : <span className="dn">FAIL</span>), v: (r: any) => (r.passed ? 1 : 0) },
            { k: "why", h: "REJECTION REASON", l: true, r: (r: any) => <span className="mut" title={r.reason || ""}>{(r.reason || "").slice(0, 90)}</span> },
            { k: "c", h: "TESTED", hideSm: true, r: (r: any) => etDay(r.created), v: (r: any) => r.created },
          ]} />
        </div>
      </Panel>
      <div className="mut px-1" style={{ gridColumn: "span 12" }}>
        SURVIVORSHIP BIAS: THE UNIVERSE IS TODAY&apos;S LIST OF LIQUID US/CANADIAN NAMES AND ETFS. STOCKS THAT WERE DELISTED, ACQUIRED OR WENT BANKRUPT SINCE 2015 ARE MISSING,
        SO BACKTESTS OF SINGLE-STOCK STRATEGIES ARE BIASED UPWARD (THE LOSERS WERE REMOVED BEFORE WE LOOKED). ETF-ONLY STRATEGIES ARE MUCH LESS AFFECTED. READ EVERY NUMBER HERE AS AN UPPER BOUND.
      </div>
    </div>
  );
}
