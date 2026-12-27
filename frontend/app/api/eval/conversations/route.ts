// Starts an eval chat. No login: the caller brings their own TMS key.
import { passEval } from "../../../../lib/passEval";

export const maxDuration = 60;

export const POST = (request: Request) => passEval(request, "/api/eval/conversations");
