// Password gate for every route, API routes included (SPEC §11.1). Next.js 16 renamed the
// `middleware` file convention to `proxy`; it runs on the Node.js runtime.
import { NextRequest, NextResponse } from "next/server";
import { COOKIE, verifyToken } from "@/lib/auth";

const OPEN = ["/login", "/api/login"];

export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (OPEN.includes(pathname)) return NextResponse.next();
  if (verifyToken(req.cookies.get(COOKIE)?.value)) return NextResponse.next();
  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  const url = req.nextUrl.clone();
  url.pathname = "/login";
  url.search = "";
  return NextResponse.redirect(url);
}

export const config = {
  // everything except Next's own static assets
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
