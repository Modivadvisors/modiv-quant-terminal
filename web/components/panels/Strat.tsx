"use client";
import { usePanel } from "../data";
import { Panel, Loading, Table, Empty, Kv } from "../ui";
import Chart from "../Chart";
import { cls, etStamp, n, pct, sgnUsd } from "@/lib/fmt";
import type { Screen } from "../Terminal";

const stCls = (s: string) => (s === "live" ? "up" : s === "probation" || s === "shadow" ? "amb" : s === "retired" ? "mut" : "dn");

function Detail({ id, go }: { id: string; go: (s: Screen) => void }) {
  const { data: d, error } = usePanel<any>("strat-detail", { id });
  if (!d) return <Loading error={error} />;
  if (d.error) return <div className="dn p-2">{d.error}</div>;
  const s = d.strategy, b = d.backtest || {};
  // live overlay: continue the backtest curve from its last point by the live return on allocated capital
  const btLast = d.btCurve.length ? d.btCurve[d.btCurve.length - 1].v : 1;
  const alloc0 = d.live.curve.find((p: any) => p.alloc)?.alloc;
  const liveLine = alloc0 ? d.live.curve.map((p: any) => ({ t: p.t, v: btLast * (1 + p.v / alloc0) })) : [];
  const m = s.metrics || {};
  const bm = b.metrics || {};
  return (
    <div className="grid-main">
      <Panel title={`${s.name || s.strategy_id}`} right={<span className={stCls(d.status?.status)}>{String(d.status?.status || "candidate").toUpperCase()}</span>} style={{ gridColumn: "span 5" }}>
        <Kv k="ID" v={s.strategy_id} />
        <Kv k="FAMILY / ORIGIN" v={`${s.family} / ${s.origin}`} />
        <Kv k="TIMEFRAME / EXECUTION" v={`${s.timeframe} / ${s.execution}`} />
        {s.shadow_only && <Kv k="SHADOW ONLY" v="YES (NEEDS SHORTING)" className="amb" />}
        <Kv k="STATUS SINCE" v={d.status?.since ? etStamp(d.status.since) : "—"} />
        <div className="py-1"><span className="lbl">STATUS REASON</span> {d.status?.reason || "—"}</div>
        <div className="py-1"><span className="lbl">HYPOTHESIS</span> {s.hypothesis}</div>
        <div className="py-1"><span className="lbl">RULES</span> <span className="whitespace-pre-wrap">{s.rules || "—"}</span></div>
        <div className="py-1"><span className="lbl">PARAMS</span> <span className="mut">{JSON.stringify(s.params)}</span></div>
        <div className="py-1"><span className="lbl">UNIVERSE</span> <span className="mut">{(s.universe || []).join(" ")}</span></div>
        <div className="py-1">
          <span className="lbl">LINEAGE</span>{" "}
          {d.lineage.length ? [...d.lineage].reverse().map((x: any) => <span key={x.strategy_id}><a className="amb cursor-pointer underline" onClick={() => go({ code: "STRAT", arg: x.strategy_id })}>{x.strategy_id}</a> → </span>) : <span className="mut">BASE STRATEGY → </span>}
          <b>{s.strategy_id}</b>
          {d.children.length > 0 && <> → {d.children.map((c: any) => <a key={c.strategy_id} className="amb cursor-pointer underline mr-2" onClick={() => go({ code: "STRAT", arg: c.strategy_id })}>{c.strategy_id}</a>)}</>}
        </div>
      </Panel>
      <Panel title="OOS BACKTEST EQUITY (1 = START) + LIVE" right={<span><span className="amb">■</span> NET <span className="mut">■</span> 2× COSTS <span className="up">■</span> LIVE</span>} style={{ gridColumn: "span 7" }}>
        {d.btCurve.length ? (
          <Chart height={260} intraday={false} lines={[
            { name: "NET", color: "#ff9f1c", width: 2, data: d.btCurve.map((p: any) => ({ t: p.t, v: p.v })) },
            { name: "2X COSTS", color: "#8a8a8a", dashed: true, data: d.btCurve.map((p: any) => ({ t: p.t, v: p.stress })) },
            ...(liveLine.length ? [{ name: "LIVE", color: "#00d26a", width: 2, data: liveLine }] : []),
          ]} />
        ) : <Empty>NO BACKTEST CURVE STORED</Empty>}
      </Panel>
      <Panel title="VALIDATION" style={{ gridColumn: "span 6" }}>
        <div className="grid grid-cols-2 gap-x-4">
          <Kv k="OOS SHARPE" v={n(b.oos_sharpe, 2)} />
          <Kv k="DEFLATED SHARPE (DSR)" v={n(b.dsr, 3)} />
          <Kv k="PBO (CSCV S=16)" v={n(b.pbo, 3)} />
          <Kv k="OOS MAX DD" v={pct(b.max_dd, 1)} />
          <Kv k="OOS TRADES" v={n(b.trades, 0)} />
          <Kv k="FRAGILE @ 2× COSTS" v={b.fragile ? "YES" : "NO"} className={b.fragile ? "dn" : "up"} />
          <Kv k="OOS CAGR" v={pct(m.oos_cagr ?? m.cagr, 1)} />
          <Kv k="DAILY VOL (OOS)" v={pct(m.oos_vol_daily, 2)} />
          <Kv k="PASSED" v={b.passed ? "YES" : "NO"} className={b.passed ? "up" : "dn"} />
          <Kv k="TRIAL #" v={n(b.trial_no, 0)} />
        </div>
        {bm.record === "stitched" && (
          <div className="pt-1 mt-1 border-t border-[#2a2a2a]">
            <div className="lbl">SAME DATES, TODAY&apos;S PARAMETERS ALONE (WHAT THE BOOK TRADES)</div>
            <div className="grid grid-cols-2 gap-x-4">
              <Kv k="SHARPE" v={n(bm.fixed_sharpe, 2)} />
              <Kv k="MAX DD" v={pct(bm.fixed_max_dd, 1)} />
              <Kv k="CAGR" v={pct(bm.fixed_cagr, 1)} />
              <Kv k="TIED WINDOWS (DECIDED BY A TIE)" v={`${n(bm.wf_tied, 0)} OF ${n(bm.wf_windows, 0)} (${n(bm.wf_tied_differ, 0)})`} />
            </div>
            <div className="mut">THE NUMBERS ABOVE THE LINE ARE STITCHED: PARAMETERS RE-CHOSEN EVERY 6 MONTHS, EACH SCORED ONLY ON THE NEXT 6. THE GATES USE THOSE. TODAY&apos;S PARAMETERS WERE PICKED WITH MOST OF THIS HISTORY IN VIEW, SO THEIR SHARPE FLATTERS; READ THEIR MAX DD AS A LOSS THE RULE HAS ALREADY HAD.</div>
          </div>
        )}
        {bm.record === "fixed" && s.params?._wf && (
          <div className="amb pt-1">THIS TEST RAN TODAY&apos;S PARAMETERS ALONE, NOT THE STITCHED WALK-FORWARD PATH, SO IT CAN DIFFER FROM EARLIER RECORDS.</div>
        )}
        {b.rejection_reason && <div className="dn pt-1">REJECTED: {b.rejection_reason}</div>}
      </Panel>
      <Panel title="LIVE" style={{ gridColumn: "span 6" }}>
        <Kv k="LIVE P&L (VIRTUAL BOOK)" v={<span className={cls(d.live.pnl)}>{sgnUsd(d.live.pnl, 2)}</span>} />
        <Kv k="LIVE SHARPE (ANN.)" v={n(d.live.sharpe, 2)} />
        <Kv k="LIVE VS BACKTEST Z" v={<span className={d.live.z !== null && d.live.z < -2 ? "dn" : ""}>{n(d.live.z, 2)}</span>} />
        <Kv k="LIVE DAYS" v={d.live.days} />
        <div className="mut pt-1">Z = (Σ DAILY LIVE RETURN − N·μ) ÷ (σ·√N) WITH μ, σ FROM THE OOS BACKTEST. BELOW −2 THE NIGHTLY REVIEW DEMOTES. WITH 5 DAYS, TREAT IT AS A SANITY CHECK, NOT PROOF.</div>
      </Panel>
    </div>
  );
}

export default function StratPanel({ id, go }: { id?: string; go: (s: Screen) => void }) {
  const { data: d, error } = usePanel<any>("strat");
  if (id) return (
    <div>
      <button className="btn mb-1 no-print" onClick={() => go({ code: "STRAT" })}>&lt; LEADERBOARD</button>
      <Detail id={id} go={go} />
    </div>
  );
  if (!d) return <Loading error={error} />;
  return (
    <div className="flex flex-col gap-2">
      <Panel title="PIPELINE: LAB → SHADOW → PROBATION → LIVE" right={`LAB TRIALS 24H: ${d.trials24h?.n ?? 0} (${d.trials24h?.accepted ?? 0} PASSED SCREEN)`}>
        <div className="flex flex-wrap gap-x-6 gap-y-1 py-1">
          {(["shadow", "probation", "live", "cut", "retired"] as const).map((k) => (
            <span key={k}><span className="lbl">{k.toUpperCase()}</span> <span className={stCls(k)}>{d.counts?.[k] ?? 0}</span></span>
          ))}
        </div>
        <div className="mut">SHADOW = SIMULATED, $0 · PROBATION = 25% WEIGHT · LIVE = FULL WEIGHT · CUT = RISK OFFICER STOP · RETIRED = LEFT SHADOW UNPROMOTED</div>
      </Panel>
      <Panel title="STRATEGY LEADERBOARD" right={`${d.counts?.live ?? 0} LIVE / ${d.counts?.probation ?? 0} PROBATION / ${d.counts?.shadow ?? 0} SHADOW`}>
        {d.rows.length ? (
          <Table rows={d.rows} keyOf={(r: any) => r.id} onRow={(r: any) => go({ code: "STRAT", arg: r.id })} cols={[
            { k: "st", h: "STATUS", l: true, r: (r: any) => <span className={stCls(r.status)} title={r.reason}>{r.status.toUpperCase()}</span>, v: (r: any) => r.status },
            { k: "id", h: "STRATEGY", l: true, r: (r: any) => <span className="amb">{r.name || r.id}</span>, v: (r: any) => r.name },
            { k: "f", h: "FAMILY", l: true, hideSm: true, r: (r: any) => r.family, v: (r: any) => r.family },
            { k: "o", h: "ORIGIN", l: true, hideSm: true, r: (r: any) => <span className="mut">{r.origin}</span> },
            { k: "s", h: "OOS SR", r: (r: any) => n(r.oosSharpe, 2), v: (r: any) => r.oosSharpe },
            { k: "d", h: "DSR", r: (r: any) => n(r.dsr, 2), v: (r: any) => r.dsr },
            { k: "p", h: "PBO", r: (r: any) => n(r.pbo, 2), v: (r: any) => r.pbo },
            { k: "dd", h: "MAX DD", hideSm: true, r: (r: any) => pct(r.maxDd, 1), v: (r: any) => r.maxDd },
            { k: "ls", h: "FWD SR", r: (r: any) => n(r.liveSharpe, 2), v: (r: any) => r.liveSharpe },
            { k: "lp", h: "FWD P&L", r: (r: any) => <span className={cls(r.livePnl)}>{sgnUsd(r.livePnl, 0)}</span>, v: (r: any) => r.livePnl },
            { k: "z", h: "BT-FWD Z", r: (r: any) => <span className={r.z !== null && r.z < -2 ? "dn" : ""}>{n(r.z, 2)}</span>, v: (r: any) => r.z },
            { k: "fr", h: "FLAG", l: true, r: (r: any) => (r.fragile ? <span className="dn">FRAGILE</span> : "") },
          ]} />
        ) : <Empty>NO STRATEGIES IN THE PIPELINE YET</Empty>}
      </Panel>
      <Panel title="GENERATOR FEEDBACK SCOREBOARD" right="HIGHER SCORE → MORE LAB BUDGET (THOMPSON SAMPLING, 5% FLOOR)">
        {d.scoreboard?.length ? (
          <Table rows={d.scoreboard} keyOf={(r: any) => r.group} cols={[
            { k: "g", h: "GROUP", l: true, r: (r: any) => <span className="amb">{r.group}</span>, v: (r: any) => r.group },
            { k: "s", h: "SCORE", r: (r: any) => n(r.score, 3), v: (r: any) => r.score },
            { k: "a", h: "α", hideSm: true, r: (r: any) => n(r.alpha, 1), v: (r: any) => r.alpha },
            { k: "b", h: "β", hideSm: true, r: (r: any) => n(r.beta, 1), v: (r: any) => r.beta },
            { k: "sp", h: "SCREEN +/−", r: (r: any) => `${r.n.screen_pass ?? 0}/${r.n.screen_fail ?? 0}` },
            { k: "pr", h: "PROB", r: (r: any) => r.n.probation ?? 0 },
            { k: "gr", h: "GRAD", r: (r: any) => r.n.graduated ?? 0 },
            { k: "c", h: "CUT/RET", r: (r: any) => `${r.n.cut ?? 0}/${r.n.retired ?? 0}` },
          ]} />
        ) : <Empty>NO FEEDBACK YET. THE FIRST LAB OR RESEARCH RUN SEEDS IT.</Empty>}
      </Panel>
    </div>
  );
}
