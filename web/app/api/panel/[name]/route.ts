import { NextRequest, NextResponse } from "next/server";
import { PANELS } from "@/lib/panels";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest, ctx: { params: Promise<{ name: string }> }) {
  const { name } = await ctx.params;
  const fn = PANELS[name];
  if (!fn) return NextResponse.json({ error: `unknown panel ${name}` }, { status: 404 });
  try {
    const data = await fn(req.nextUrl.searchParams);
    return NextResponse.json(data, { headers: { "Cache-Control": "no-store" } });
  } catch (e: any) {
    // never echo env or stack traces to the browser
    console.error(`panel ${name}:`, e?.message || e);
    return NextResponse.json({ error: `panel ${name} failed: ${String(e?.message || e).slice(0, 200)}` }, { status: 500 });
  }
}
