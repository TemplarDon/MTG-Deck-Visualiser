import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/**
 * The app has no login of its own and listens on this computer only. PUBLIC_HOSTNAME (optional, read at start) is the
 * one outside name it answers to, behind Cloudflare's login. Refusing other Host names stops another website from
 * reaching it through DNS rebinding. The internal API is for the other services, never for the browser.
 * The API itself (hub-api-server) checks the Origin and Content-Type of every change.
 */
const ALLOWED_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);
const publicHostname = (process.env.PUBLIC_HOSTNAME ?? "").trim().toLowerCase();
if (publicHostname) ALLOWED_HOSTS.add(publicHostname);

export function proxy(request: NextRequest) {
  const host = (request.headers.get("host") ?? "").replace(/:\d+$/, "").toLowerCase();
  if (!ALLOWED_HOSTS.has(host)) return refuse(403, "forbidden", "Unknown host.");
  if (decodeURIComponent(request.nextUrl.pathname).toLowerCase().startsWith("/api/v1/internal"))
    return refuse(404, "not_found", "Not found.");
  return NextResponse.next();
}

function refuse(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}
