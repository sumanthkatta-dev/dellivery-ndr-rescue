import { NextRequest, NextResponse } from "next/server";
import { BACKEND, COOKIE } from "../../../../lib/backend";

// Passes reads through with the token from the cookie. Only the two paths the console uses.
const ALLOWED = /^chats(\/[0-9a-f-]{36})?$/;

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const path = (await context.params).path.join("/");
  const token = request.cookies.get(COOKIE)?.value;
  if (!ALLOWED.test(path)) return NextResponse.json({ error: "Not found." }, { status: 404 });
  if (!token) return NextResponse.json({ error: "Log in first." }, { status: 401 });
  try {
    const reply = await fetch(`${BACKEND}/api/ops/${path}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    return new NextResponse(await reply.text(), {
      status: reply.status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ error: "The server is not answering." }, { status: 502 });
  }
}
