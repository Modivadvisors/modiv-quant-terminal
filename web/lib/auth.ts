// Password gate: an httpOnly cookie holding "<expiry>.<HMAC-SHA256(expiry)>" signed with SESSION_SECRET.
// Verified in proxy.ts on every request (pages and API routes alike).
import { createHmac, timingSafeEqual } from "node:crypto";

export const COOKIE = "mqt_session";
export const MAX_AGE_S = 60 * 60 * 24 * 14; // 14 days

// SESSION_SECRET is optional (D-031): without it, the signing key is derived from the server-only
// Supabase key, so there is one secret fewer to manage. Rotating that key logs everyone out.
function secret(): string {
  const s = process.env.SESSION_SECRET || "";
  if (s.length >= 16) return s;
  const k = process.env.SUPABASE_SERVICE_KEY || "";
  if (k.length >= 16) return createHmac("sha256", k).update("mqt-session-v1").digest("base64url");
  throw new Error("SESSION_SECRET (16+ characters) or SUPABASE_SERVICE_KEY must be set");
}

function sign(payload: string): string {
  return createHmac("sha256", secret()).update(payload).digest("base64url");
}

export function makeToken(now = Date.now()): string {
  const exp = String(Math.floor(now / 1000) + MAX_AGE_S);
  return `${exp}.${sign(exp)}`;
}

export function verifyToken(token: string | undefined, now = Date.now()): boolean {
  if (!token) return false;
  const [exp, sig] = token.split(".");
  if (!exp || !sig || !/^\d+$/.test(exp)) return false;
  if (Number(exp) * 1000 < now) return false;
  let good: string;
  try {
    good = sign(exp);
  } catch {
    return false;
  }
  const a = Buffer.from(sig);
  const b = Buffer.from(good);
  return a.length === b.length && timingSafeEqual(a, b);
}

export function passwordOk(given: string): boolean {
  const want = process.env.DASHBOARD_PASSWORD || "";
  if (!want) return false;
  const a = createHmac("sha256", "pw").update(given).digest();
  const b = createHmac("sha256", "pw").update(want).digest();
  return timingSafeEqual(a, b);
}
