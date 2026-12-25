// Server side only. Both ways of logging in (the form and "Try the demo") end here.
import { NextRequest, NextResponse } from "next/server";
import { BACKEND, COOKIE } from "./backend";

export async function logIn(request: NextRequest, name: unknown, password: unknown,
  onlyRole?: "demo") {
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
    const error = onlyRole ? "The demo is not available right now."
      : reply.status === 401 ? "Wrong password." : "Could not log in.";
    return NextResponse.json({ error }, { status: reply.status });
  }
  const { token, expires_in, role } = await reply.json();
  // If the ops password were put in DEMO_PASSWORD by mistake, one click would show every chat.
  if (onlyRole && role !== onlyRole) {
    return NextResponse.json({ error: "The demo is not available right now." }, { status: 403 });
  }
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
