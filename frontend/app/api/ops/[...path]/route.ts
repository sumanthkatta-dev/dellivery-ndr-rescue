import { NextRequest, NextResponse } from "next/server";
import { BACKEND, COOKIE } from "../../../../lib/backend";

// Passes requests through with the token from the cookie. Only the paths the console uses.
const READS = /^(numbers|chats(\/[0-9a-f-]{36})?)$/;
const ACTIONS = /^(test-chats|chats\/[0-9a-f-]{36}\/(takeover|reply|return|done|customer))$/;

type Context = { params: Promise<{ path: string[] }> };

export const GET = (request: NextRequest, context: Context) => pass(request, context, READS);
export const POST = (request: NextRequest, context: Context) => pass(request, context, ACTIONS);

async function pass(request: NextRequest, context: Context, allowed: RegExp) {
  const path = (await context.params).path.join("/");
  const token = request.cookies.get(COOKIE)?.value;
  if (!allowed.test(path)) return NextResponse.json({ error: "Not found." }, { status: 404 });
  if (!token) return NextResponse.json({ error: "Log in first." }, { status: 401 });
  try {
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    let body: string | undefined;
    if (request.method === "POST") {
      headers["Content-Type"] = "application/json";
      body = (await request.text()) || undefined;
    }
    const reply = await fetch(`${BACKEND}/api/ops/${path}${request.nextUrl.search}`, {
      method: request.method, headers, body, cache: "no-store",
    });
    return new NextResponse(await reply.text(), {
      status: reply.status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ error: "The server is not answering." }, { status: 502 });
  }
}
