"use client";
import { createContext, useContext } from "react";
import useSWR from "swr";

export const RefreshCtx = createContext<number>(300_000);
/** True while NYSE or TSX is open (from the status bar's clock). */
export const MarketOpenCtx = createContext<boolean>(false);

/** Refresh interval for anything showing market prices: 5 s while a market is open, 60 s otherwise
 *  (futures and FX still move overnight). DB-backed panels keep the slower RefreshCtx pace. */
export const LIVE_MS = 5_000;
export function useLiveRefresh(): number {
  return useContext(MarketOpenCtx) ? LIVE_MS : 60_000;
}

const fetcher = async (url: string) => {
  const r = await fetch(url, { cache: "no-store" });
  if (r.status === 401) {
    window.location.href = "/login";
    throw new Error("signed out");
  }
  const j = await r.json();
  if (!r.ok) throw new Error(j?.error || `HTTP ${r.status}`);
  return j;
};

/** Panel data via SWR: 30 s while a market is open, 5 min otherwise (from the status bar's clock). */
export function usePanel<T = any>(name: string, params?: Record<string, string>, opts?: { refresh?: number }) {
  const ctxRefresh = useContext(RefreshCtx);
  const qs = params ? `?${new URLSearchParams(params)}` : "";
  return useSWR<T>(`/api/panel/${name}${qs}`, fetcher, { refreshInterval: opts?.refresh ?? ctxRefresh, revalidateOnFocus: false, keepPreviousData: true });
}
export { fetcher };
