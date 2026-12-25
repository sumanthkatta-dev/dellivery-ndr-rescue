import { NextRequest } from "next/server";
import { logIn } from "../../../lib/login";

export async function POST(request: NextRequest) {
  const { name, password } = await request.json().catch(() => ({}));
  return logIn(request, name, password);
}
