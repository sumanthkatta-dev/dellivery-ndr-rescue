// Server side only. Passes an eval call on to FastAPI, so the eval endpoints also work on this
// address. The body holds a TMS key: never log it, and never log an error that may carry it.
import { BACKEND } from "./backend";

// Just under the routes' maxDuration (60), so our own answer is sent before Vercel gives up.
const WAIT_MS = 55_000;

function answer(status: number, detail: string) {
  return Response.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

export const notFound = () => answer(404, "conversation not found");

export async function passEval(request: Request, path: string) {
  try {
    // Not parsed and not retried: the backend judges the body, and may already have acted on it.
    const reply = await fetch(`${BACKEND}${path}`, {
      method: "POST",
      headers: { "Content-Type": request.headers.get("content-type") ?? "application/json" },
      body: await request.arrayBuffer(),
      cache: "no-store",
      signal: AbortSignal.timeout(WAIT_MS),
    });
    // 502 and 504 come from the host's front door when the backend itself is not there.
    if (reply.status !== 502 && reply.status !== 504) {
      return new Response(await reply.arrayBuffer(), {
        status: reply.status,
        headers: {
          "Content-Type": reply.headers.get("content-type") ?? "application/json",
          "Cache-Control": "no-store",
        },
      });
    }
  } catch {
    // Unreachable or too slow. Answered below.
  }
  return answer(503, "the server is not answering, try again");
}
