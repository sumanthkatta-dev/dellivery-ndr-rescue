// One customer message in an eval chat.
import { notFound, passEval } from "../../../../../../lib/passEval";

export const maxDuration = 60;

// Only a UUID goes on to the backend, so nothing typed here can reach another of its paths.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Context = { params: Promise<{ id: string }> };

export async function POST(request: Request, { params }: Context) {
  const { id } = await params;
  return UUID.test(id) ? passEval(request, `/api/eval/conversations/${id}/messages`) : notFound();
}
