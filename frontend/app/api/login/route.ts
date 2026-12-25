import { NextRequest, NextResponse } from "next/server";
import { BACKEND, COOKIE } from "../../../lib/backend";

export async function POST(request: NextRequest) {
  const { name, password } = await request.json().catch(() => ({}));
  let reply: Response;
  try {
    reply = await fetch(`${BACKEND}/api/ops/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, password }),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "The server is not answering. Try again." }, { status: 502 });
  }
  if (!reply.ok) {
    const error = reply.status === 401 ? "Wrong password." : "Could not log in.";
    return NextResponse.json({ error }, { status: reply.status });
  }
  const { token, expires_in, role } = await reply.json();
  const response = NextResponse.json({ role });
  // HttpOnly: page scripts cannot read the token.
  response.cookies.set(COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: request.nextUrl.protocol === "https:",
    maxAge: expires_in,
    path: "/",
  });
  return response;
}
