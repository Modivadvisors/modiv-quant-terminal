import { NextRequest, NextResponse } from "next/server";
import { COOKIE, MAX_AGE_S, makeToken, passwordOk } from "@/lib/auth";

export async function POST(req: NextRequest) {
  let pw = "";
  try {
    pw = String((await req.json())?.password ?? "");
  } catch {}
  if (!passwordOk(pw)) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    return NextResponse.json({ ok: false, error: "INVALID PASSWORD" }, { status: 401 });
  }
  const res = NextResponse.json({ ok: true });
  res.cookies.set(COOKIE, makeToken(), { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", maxAge: MAX_AGE_S });
  return res;
}
