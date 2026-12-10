"use client";
// lightweight-charts v5 wrapper. Times are UTC unix seconds; points are de-duplicated and sorted.
import { useEffect, useRef } from "react";
import { createChart, LineSeries, CandlestickSeries, HistogramSeries, ColorType, CrosshairMode, UTCTimestamp, IChartApi } from "lightweight-charts";

export type Pt = { t: number; v: number | null };
export type Line = { name: string; color: string; data: Pt[]; width?: number; dashed?: boolean; pane?: number; scale?: "left" | "right" };
export type Candle = { t: number; o: number; h: number; l: number; c: number; v?: number };

function clean(data: Pt[]) {
  const m = new Map<number, number>();
  for (const p of data) if (p.v !== null && p.v !== undefined && isFinite(p.v)) m.set(Math.floor(p.t), p.v);
  return [...m.entries()].sort((a, b) => a[0] - b[0]).map(([t, v]) => ({ time: t as UTCTimestamp, value: v }));
}

export default function Chart({ lines = [], candles, volume, height = 220, intraday = true, pct = false, panes = 1, paneHeights }:
  { lines?: Line[]; candles?: Candle[]; volume?: boolean; height?: number; intraday?: boolean; pct?: boolean; panes?: number; paneHeights?: number[] }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  useEffect(() => {
    if (!el.current) return;
    const c = createChart(el.current, {
      height,
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#0a0a0a" }, textColor: "#8a8a8a", fontFamily: "var(--font-plex), monospace", fontSize: 10, attributionLogo: false },
      grid: { vertLines: { color: "#161616" }, horzLines: { color: "#161616" } },
      rightPriceScale: { borderColor: "#2a2a2a" },
      timeScale: { borderColor: "#2a2a2a", timeVisible: intraday, secondsVisible: false },
      crosshair: { mode: CrosshairMode.Normal },
      localization: pct ? { priceFormatter: (x: number) => `${(x * 100).toFixed(2)}%` } : undefined,
    });
    chart.current = c;
    for (let i = 1; i < panes; i++) c.addPane();
    if (candles?.length) {
      const s = c.addSeries(CandlestickSeries, { upColor: "#00d26a", downColor: "#ff3b30", borderVisible: false, wickUpColor: "#00d26a", wickDownColor: "#ff3b30" });
      const seen = new Set<number>();
      s.setData(candles.filter((k) => (seen.has(k.t) ? false : (seen.add(k.t), true))).sort((a, b) => a.t - b.t)
        .map((k) => ({ time: k.t as UTCTimestamp, open: k.o, high: k.h, low: k.l, close: k.c })));
      if (volume) {
        const v = c.addSeries(HistogramSeries, { priceScaleId: "vol", color: "#2a2a2a", priceFormat: { type: "volume" } });
        c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
        v.setData(candles.map((k) => ({ time: k.t as UTCTimestamp, value: k.v || 0, color: k.c >= k.o ? "#0f3d26" : "#4a1512" })));
      }
    }
    for (const ln of lines) {
      const s = c.addSeries(LineSeries, { color: ln.color, lineWidth: (ln.width || 1) as any, lineStyle: ln.dashed ? 2 : 0, title: ln.name,
        priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false }, ln.pane || 0);
      s.setData(clean(ln.data));
    }
    if (paneHeights) c.panes().forEach((p, i) => paneHeights[i] && p.setStretchFactor(paneHeights[i]));
    c.timeScale().fitContent();
    return () => { c.remove(); chart.current = null; };
  }, [JSON.stringify(lines.map((l) => [l.name, l.data.length, l.data[l.data.length - 1]])), candles?.length, candles?.[candles.length - 1]?.c, height, intraday, pct, panes]);
  return <div ref={el} style={{ height, width: "100%" }} />;
}

/** Tiny SVG line over categorical x (yield curves, VIX term structure). */
export function CurveChart({ series, height = 130, unit = "%" }: { series: { name: string; color: string; pts: { x: string; y: number | null }[] }[]; height?: number; unit?: string }) {
  const xs = series[0]?.pts.map((p) => p.x) || [];
  const ys = series.flatMap((s) => s.pts.map((p) => p.y)).filter((y): y is number => y !== null && isFinite(y));
  if (!ys.length) return <div className="mut">NO DATA</div>;
  const lo = Math.min(...ys), hi = Math.max(...ys), pad = (hi - lo) * 0.15 || 0.1;
  const W = 300, H = height, L = 34, B = 16, T = 6;
  const x = (i: number) => L + (i * (W - L - 8)) / Math.max(1, xs.length - 1);
  const y = (v: number) => T + ((hi + pad - v) * (H - T - B)) / (hi - lo + 2 * pad);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height }}>
      {[lo, (lo + hi) / 2, hi].map((g, i) => (
        <g key={i}>
          <line x1={L} x2={W - 4} y1={y(g)} y2={y(g)} stroke="#1a1a1a" />
          <text x={2} y={y(g) + 3} fill="#8a8a8a" fontSize="9">{g.toFixed(2)}{unit}</text>
        </g>
      ))}
      {xs.map((t, i) => <text key={t} x={x(i)} y={H - 3} fill="#8a8a8a" fontSize="9" textAnchor="middle">{t}</text>)}
      {series.map((s) => {
        const pts = s.pts.map((p, i) => (p.y === null ? null : [x(i), y(p.y)])).filter(Boolean) as number[][];
        return (
          <g key={s.name}>
            <polyline fill="none" stroke={s.color} strokeWidth="1.5" points={pts.map((p) => p.join(",")).join(" ")} />
            {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="2" fill={s.color} />)}
          </g>
        );
      })}
    </svg>
  );
}
