"use client";
import { useState } from "react";

export default function Login() {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: pw }) });
    setBusy(false);
    if (r.ok) window.location.href = "/";
    else setErr((await r.json().catch(() => ({})))?.error || "LOGIN FAILED");
  }
  return (
    <main className="min-h-screen flex items-center justify-center p-4">
      <form onSubmit={go} className="panel w-full max-w-sm">
        <div className="panel-h"><span>MODIV QUANT TERMINAL</span><span>SIGN ON</span></div>
        <div className="panel-b flex flex-col gap-2 p-3">
          <label className="lbl" htmlFor="pw">PASSWORD</label>
          <input id="pw" type="password" autoFocus autoComplete="current-password" className="fld" value={pw} onChange={(e) => setPw(e.target.value)} />
          <button className="fkey self-start" disabled={busy} type="submit">{busy ? "..." : "SIGN ON <GO>"}</button>
          {err && <div className="dn">{err}</div>}
          <div className="mut">PAPER TRADING ONLY. NO REAL MONEY.</div>
        </div>
      </form>
    </main>
  );
}
