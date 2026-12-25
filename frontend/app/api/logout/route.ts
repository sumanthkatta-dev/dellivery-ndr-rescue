import { NextResponse } from "next/server";
import { COOKIE } from "../../../lib/backend";

export async function POST() {
  const response = NextResponse.json({});
  response.cookies.delete(COOKIE);
  return response;
}
