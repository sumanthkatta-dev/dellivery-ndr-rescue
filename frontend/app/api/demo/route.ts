import { NextRequest, NextResponse } from "next/server";
import { logIn } from "../../../lib/login";

// "Try the demo". The browser sends nothing: the password stays in this server's environment.
export async function POST(request: NextRequest) {
  const password = process.env.DEMO_PASSWORD;
  if (!password) return NextResponse.json({ error: "There is no demo here." }, { status: 404 });
  return logIn(request, "Guest", password, "demo");
}
