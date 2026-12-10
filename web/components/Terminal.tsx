"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import { fetcher, MarketOpenCtx, RefreshCtx, usePanel } from "./data";
import { clock, etStamp, etTime, n, pct } from "@/lib/fmt";
import MainPanel from "./panels/Main";
import MktPanel from "./panels/Mkt";
import TickerPanel from "./panels/Ticker";
import PortPanel from "./panels/Port";
import TrdPanel from "./panels/Trd";
import StratPanel from "./panels/Strat";
import BtPanel from "./panels/Bt";
import RiskPanel from "./panels/Risk";
import LogPanel from "./panels/Log";
import RptPanel from "./panels/Rpt";
import CfgPanel from "./panels/Cfg";
import HelpPanel from "./panels/Help";

export const FKEYS: [string, string][] = [["F1", "HELP"], ["F2", "MAIN"], ["F3", "MKT"], ["F4", "PORT"], ["F5", "TRD"], ["F6", "STRAT"], ["F7", "BT"], ["F8", "RISK"], ["F9", "LOG"], ["F10", "RPT"]];
export const CODES: Record<string, string> = {
  MAIN: "LAUNCHPAD", MKT: "MARKET MONITOR", PORT: "PORTFOLIO", TRD: "ORDERS & FILLS", STRAT: "STRATEGIES", BT: "BACKTEST LAB",
  RISK: "RISK", LOG: "RUNS & EVENTS", RPT: "REPORTS", CFG: "CONFIG", HELP: "HELP & METHODOLOGY",
};

export type Screen = { code: string; arg?: string; mkt?: "US" | "CN" };

export function parseCommand(raw: string): Screen | null {
  const s = raw.trim().toUpperCase().replace(/\s*<?GO>?$/, "").trim();
  if (!s) return null;
  if (CODES[s]) return { code: s };
  const parts = s.split(/\s+/);
  if (parts[0] === "STRAT" && parts[1]) return { code: "STRAT", arg: raw.trim().split(/\s+/)[1] };
  const m = s.match(/^([A-Z0-9.\-]+)\s+(US|CN|CA)(\s+EQUITY)?$/);
  if (m) return { code: "TICKER", arg: m[1].replace(/\.TO$/, ""), mkt: m[2] === "US" ? "US" : "CN" };
  if (/^[A-Z0-9.\-]+\.TO$/.test(s)) return { code: "TICKER", arg: s.replace(/\.TO$/, ""), mkt: "CN" };
  return null;
}

const screenToHash = (s: Screen) => (s.code === "TICKER" ? `${s.arg} ${s.mkt}` : s.arg ? `${s.code} ${s.arg}` : s.code);

function Badge({ name, st }: { name: string; st?: { status: string; detail: string } }) {
  const c = !st ? "#2a2a2a" : st.status === "OPEN" ? "#00d26a" : st.status === "EARLY CLOSE" ? "#ff9f1c" : st.status === "PRE-OPEN" ? "#0b2e6b" : "#ff3b30";
  return (
    <span className="badge" title={st?.detail} style={{ background: c, color: st?.status === "PRE-OPEN" ? "#fff" : "#000" }}>
      {name} {st?.status ?? "…"}
    </span>
  );
}

function Tape({ items }: { items: any[] }) {
  const seq = items.map((t) => (
    <span key={t.symbol} className="px-3 whitespace-nowrap">
      <span className="amb">{t.symbol.replace("^", "").replace("=F", "").replace("=X", "")}</span>{" "}
      <span>{n(t.last, t.last > 1000 ? 0 : 2)}</span>{" "}
      <span className={t.chg > 0 ? "up" : t.chg < 0 ? "dn" : "mut"}>{pct(t.chg, 2, true)}</span>
      {t.delayed && <span className="mut"> D</span>}
    </span>
  ));
  return (
    <div className="overflow-hidden flex-1 min-w-0 border-x border-[#2a2a2a]">
      <div className="tape-run">{seq}{seq.map((s, i) => <span key={`b${i}`}>{s}</span>)}</div>
    </div>
  );
}

export default function Terminal() {
  const [screen, setScreen] = useState<Screen>({ code: "MAIN" });
  const [cmd, setCmd] = useState("");
  const [hist, setHist] = useState<string[]>([]);
  const [hIdx, setHIdx] = useState(-1);
  const [sugIdx, setSugIdx] = useState(0);
  const [err, setErr] = useState("");
  const [now, setNow] = useState<Date | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const { data: st } = useSWR("/api/panel/status", fetcher, { refreshInterval: (d: any) => (d?.marketOpen ? 30_000 : 300_000), revalidateOnFocus: true });
  const refresh = st?.marketOpen ? 30_000 : 300_000;
  // the ticker tape re-prices every 5 s while a market is open (live quotes; status itself stays at 30 s)
  const tapeSyms = (st?.tape || []).map((t: any) => t.symbol).join(",");
  const { data: tq } = useSWR(tapeSyms ? `/api/panel/quotes?s=${encodeURIComponent(tapeSyms)}` : null, fetcher,
    { refreshInterval: st?.marketOpen ? 5_000 : 60_000, revalidateOnFocus: true, keepPreviousData: true });
  const tape = (st?.tape || []).map((t: any) => {
    const l = tq?.quotes?.[t.symbol];
    return l ? { ...t, last: l.last, chg: l.change_pct, delayed: !!l.delayed, live: !!l.live } : t;
  });
  const { data: cfg } = useSWR("/api/panel/cfg", fetcher, { revalidateOnFocus: false });

  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 1000);
    try { setHist(JSON.parse(localStorage.getItem("mqt_hist") || "[]")); } catch {}
    const fromHash = () => {
      const h = decodeURIComponent(window.location.hash.slice(1));
      const s = h ? parseCommand(h) : null;
      if (s) setScreen(s);
    };
    fromHash();
    window.addEventListener("hashchange", fromHash);
    return () => { clearInterval(t); window.removeEventListener("hashchange", fromHash); };
  }, []);

  const go = useCallback((s: Screen, typed?: string) => {
    setScreen(s);
    setErr("");
    const h = screenToHash(s);
    if (decodeURIComponent(window.location.hash.slice(1)) !== h) window.history.pushState(null, "", `#${encodeURIComponent(h)}`);
    if (typed) {
      setHist((old) => {
        const next = [typed.toUpperCase(), ...old.filter((x) => x !== typed.toUpperCase())].slice(0, 50);
        try { localStorage.setItem("mqt_hist", JSON.stringify(next)); } catch {}
        return next;
      });
    }
    window.scrollTo(0, 0);
  }, []);

  // F-keys work anywhere (F1..F10)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = FKEYS.find(([f]) => f === e.key);
      if (k) { e.preventDefault(); go({ code: k[1] }); }
      if (e.key === "/" && document.activeElement !== input.current) { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  const symbols: { s: string; m: string; name: string }[] = useMemo(
    () => (cfg?.universe || []).map((u: any) => ({ s: String(u.symbol).replace(/\.TO$/, ""), m: u.market === "CA" ? "CN" : "US", name: u.name || "" })),
    [cfg],
  );
  const sugg = useMemo(() => {
    const t = cmd.trim().toUpperCase();
    if (!t) return [];
    const codes = Object.entries(CODES).filter(([c, d]) => c.startsWith(t) || d.startsWith(t)).map(([c, d]) => ({ v: c, d }));
    const syms = symbols.filter((x) => x.s.startsWith(t.split(" ")[0]) || x.name.toUpperCase().includes(t)).slice(0, 8).map((x) => ({ v: `${x.s} ${x.m}`, d: x.name }));
    return [...codes, ...syms].slice(0, 10);
  }, [cmd, symbols]);

  function submit(text: string) {
    const s = parseCommand(text);
    if (s) { go(s, text.trim()); setCmd(""); setHIdx(-1); input.current?.blur(); }
    else setErr(`UNKNOWN COMMAND: ${text.toUpperCase()}. TRY HELP <GO>`);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      const pick = sugg.length && sugIdx >= 0 && sugIdx < sugg.length && !parseCommand(cmd) ? sugg[sugIdx].v : cmd;
      submit(pick);
    } else if (e.key === "Tab" && sugg.length) {
      e.preventDefault();
      setCmd(sugg[sugIdx]?.v || sugg[0].v);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (sugg.length && cmd) setSugIdx((i) => Math.max(0, i - 1));
      else if (hist.length) { const i = Math.min(hist.length - 1, hIdx + 1); setHIdx(i); setCmd(hist[i]); }
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (sugg.length && hIdx < 0) setSugIdx((i) => Math.min(sugg.length - 1, i + 1));
      else if (hIdx > 0) { setHIdx(hIdx - 1); setCmd(hist[hIdx - 1]); } else { setHIdx(-1); setCmd(""); }
    } else if (e.key === "Escape") { setCmd(""); input.current?.blur(); }
  }

  const title = screen.code === "TICKER" ? `${screen.arg} ${screen.mkt} EQUITY` : screen.arg ? `${screen.code} ${screen.arg}` : `${screen.code} — ${CODES[screen.code]}`;
  const engineCls = st?.engine === "OK" ? "up" : st?.engine === "IDLE" ? "amb" : "dn alert";

  return (
    <MarketOpenCtx.Provider value={!!st?.marketOpen}>
    <RefreshCtx.Provider value={refresh}>
      <div className="min-h-screen flex flex-col">
        {/* top bar */}
        <header className="no-print flex items-stretch border-b border-[#2a2a2a] bg-black sticky top-0 z-20">
          <div className="px-2 py-0.5 font-bold amb whitespace-nowrap">MODIV QUANT TERMINAL</div>
          <Tape items={tape} />
          <div className="flex items-center gap-1 px-1">
            <Badge name="NYSE" st={st?.markets?.NYSE} />
            <Badge name="TSX" st={st?.markets?.TSX} />
          </div>
        </header>
        {/* command line + F-keys */}
        <div className="no-print sticky top-[21px] z-10 bg-black border-b border-[#2a2a2a]">
          <div className="flex items-center gap-2 px-2 py-1 relative">
            <span className="amb hidden sm:inline">CMD&gt;</span>
            <input ref={input} className="cmd flex-1 min-w-0" value={cmd} placeholder="TYPE A CODE (MAIN, MKT, RY CN, SPY US …) AND PRESS ENTER"
              onChange={(e) => { setCmd(e.target.value); setSugIdx(0); setHIdx(-1); setErr(""); }} onKeyDown={onKeyDown} spellCheck={false} autoCapitalize="characters" autoComplete="off" />
            <button className="fkey" onClick={() => submit(cmd)}>&lt;GO&gt;</button>
            {sugg.length > 0 && (
              <div className="absolute left-2 sm:left-14 top-full z-30 bg-[#0a0a0a] border border-[#ff9f1c] min-w-64 max-w-full">
                {sugg.map((s, i) => (
                  <div key={s.v} className={`px-2 cursor-pointer flex justify-between gap-4 ${i === sugIdx ? "bg-[#1a1405]" : ""}`} onMouseDown={(e) => { e.preventDefault(); submit(s.v); }}>
                    <span className="amb">{s.v}</span><span className="mut truncate">{s.d}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="flex gap-px px-2 pb-1 overflow-x-auto">
            {FKEYS.map(([f, c]) => (
              <button key={f} className={`fkey ${screen.code === c ? "on" : ""}`} onClick={() => go({ code: c })}>{f} {c}</button>
            ))}
            <button className={`fkey ${screen.code === "CFG" ? "on" : ""}`} onClick={() => go({ code: "CFG" })}>CFG</button>
          </div>
          {err && <div className="dn px-2 pb-1">{err}</div>}
        </div>
        {/* screen */}
        <main className="flex-1 p-0.5">
          <div className="lbl px-1 py-0.5 flex justify-between"><span>{title}</span><span className="mut hide-sm">{st ? `UPDATED ${etTime(st.now)} ET` : ""}</span></div>
          {screen.code === "MAIN" && <MainPanel go={go} />}
          {screen.code === "MKT" && <MktPanel />}
          {screen.code === "TICKER" && <TickerPanel sym={screen.arg!} mkt={screen.mkt!} />}
          {screen.code === "PORT" && <PortPanel go={go} />}
          {screen.code === "TRD" && <TrdPanel />}
          {screen.code === "STRAT" && <StratPanel id={screen.arg} go={go} />}
          {screen.code === "BT" && <BtPanel go={go} />}
          {screen.code === "RISK" && <RiskPanel />}
          {screen.code === "LOG" && <LogPanel />}
          {screen.code === "RPT" && <RptPanel />}
          {screen.code === "CFG" && <CfgPanel />}
          {screen.code === "HELP" && <HelpPanel />}
        </main>
        {/* status bar */}
        <footer className="no-print sticky bottom-0 bg-black border-t border-[#2a2a2a] flex flex-wrap gap-x-4 gap-y-0 px-2 py-0.5 text-[11px]">
          <span>ENGINE <span className={engineCls}>{st?.engine ?? "…"}</span>{st?.heartbeatAgeMin !== null && st?.heartbeatAgeMin !== undefined && <span className="mut"> {Math.round(st.heartbeatAgeMin)}M AGO</span>}</span>
          <span className="hide-sm">LAST <span className="mut">{st?.lastRun ? `${st.lastRun.type.toUpperCase()} ${etStamp(st.lastRun.at)} ${String(st.lastRun.status).toUpperCase()}` : "—"}</span></span>
          <span className="hide-sm">NEXT <span className="mut">{st ? etStamp(st.nextRun) : "—"}</span></span>
          <span>ALPACA <span className={st?.alpaca?.ok ? "up" : "dn"}>{st?.alpaca?.ok ? "PAPER OK" : "NO READ"}</span></span>
          <span>ERR <span className={st?.errorsToday ? "dn" : "up"}>{st?.errorsToday ?? "—"}</span></span>
          <span className={st?.tradingEnabled === false ? "dn alert" : "up"}>{st ? (st.tradingEnabled ? "TRADING ENABLED" : "TRADING HALTED") : "…"}</span>
          <span className="hide-sm">ACTIONS <span className="mut">{st?.actions ? `${Math.round(st.actions.used)}/2000 MIN (PROJ ${Math.round(st.actions.projected)})` : "—"}</span></span>
          <span className="ml-auto">{now ? <>ET <span className="amb">{clock(now, "America/New_York")}</span> UTC <span className="amb">{clock(now, "UTC")}</span></> : null}</span>
          <button className="btn" onClick={async () => { await fetch("/api/logout", { method: "POST" }); window.location.href = "/login"; }}>LOGOUT</button>
        </footer>
      </div>
    </RefreshCtx.Provider>
    </MarketOpenCtx.Provider>
  );
}

export { usePanel };
