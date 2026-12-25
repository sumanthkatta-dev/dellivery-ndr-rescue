"""Scores our readers on the sample chats. No database or TMS.

    backend/.venv/Scripts/python evals/run_samples.py [--file PATH] [--gemini count|live]

Without --gemini no AI is used. "count" shows how often Gemini would be asked, and sends
nothing. "live" asks it, with the key in .env, on masked text only, and reports the cost.

The sample file is private. This prints its text to the screen only and saves nothing.

A chat passes when the outcome matches, the details match (day and slot, or house, landmark
and pincode) and the closing "yes" is understood. The routing below follows Chats._reply.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent import complaints, questions  # noqa: E402
from app.agent.assist import assist  # noqa: E402
from app.agent.gemini import MODEL, AIReading, Call, GeminiReader  # noqa: E402
from app.agent.local_reader import LocalRules  # noqa: E402
from app.agent.reader import Reading  # noqa: E402
from app.agent.stop import is_opt_out  # noqa: E402
from app.agent.understand import understand  # noqa: E402

TODAY = date(2026, 12, 21)  # a Monday, so "day after tomorrow" is never a Sunday
WRITES = ("reattempt", "address_update", "prepaid", "rto")  # these need a yes
QUESTIONS_MATCHED = []  # (chat, topics) for every turn read as holding a question
FAILED = []  # chats where the AI was needed and gave nothing
ADDED = Counter()  # question topics only the AI saw
ADDED_ON = set()  # (topics, message) for reading through: a wrong one gives a wrong answer


class Counter_:
    """Stands in for Gemini: counts the asks and changes nothing."""

    async def read(self, masked, today, asked="none"):
        return AIReading(Reading()), [Call(MODEL, "ok")]


class Paced:
    """The real Gemini, slowly enough for the free tier. Stops the run at its limit."""

    def __init__(self, reader, seconds):
        self.reader, self.seconds, self.last, self.made = reader, seconds, 0.0, 0
        self.seen, self.asked_ms = {}, []  # seen: repeats are not sent again

    async def read(self, masked, today, asked="none"):
        if (masked, asked) in self.seen:  # the same request again: do not spend quota on it
            result, calls = self.seen[masked, asked]
            self.asked_ms.append(sum(call.ms for call in calls))
            return result, calls
        for wait in (65.0, None):  # one long pause, then give up: it is a daily limit
            pause = max(0.0, self.last + self.seconds - time.monotonic())
            await asyncio.sleep(pause)
            self.last = time.monotonic()

            result, calls = await self.reader.read(masked, today, asked)
            self.made += len(calls)
            if not any(call.result == "rate_limited" for call in calls):
                self.seen[masked, asked] = result, calls
                self.asked_ms.append(sum(call.ms for call in calls))
                return result, calls
            print(f"limit reached after {self.made} calls", file=sys.stderr, flush=True)
            if wait is None:
                raise SystemExit("Gemini's limit was reached twice. Stopped.")
            await asyncio.sleep(wait)


async def run_chat(reader, chat: dict, ai=None, calls: list | None = None) -> dict:
    """What the readers make of one chat."""
    out = dict(action=None, day=None, slot=None, house=None, landmark=None, pincode=None,
               rejected=None, confirmed=False)
    reason = chat["reason_code"]
    collecting = reason == "ADDRESS_ISSUE"
    turns = chat["customer_turns"]
    if not turns:
        out["action"] = "no_reply"
    for text in turns:
        if is_opt_out(text):
            out["action"] = "opt_out"
            break
        said = text = complaints.find(text).rest
        topics, text = questions.find(text)
        if topics:
            QUESTIONS_MATCHED.append((chat["conversation_id"], topics))
        reading, found = await understand(reader, text, TODAY, collecting=collecting)
        confirming = out["action"] in WRITES
        helped = await assist(ai, said, reading, found, topics, TODAY, question_text=text,
                              collecting=collecting, confirming=confirming,
                              asked="is this choice right, yes or no" if confirming
                              else "which day and time should we deliver")
        if calls is not None:
            calls.extend(helped.calls)
        if helped.failed:
            FAILED.append(chat["conversation_id"])
            continue
        ADDED.update(topic for topic in helped.topics if topic not in topics)
        if len(helped.topics) > len(topics):
            ADDED_ON.add((", ".join(helped.topics[len(topics):]), said))
        reading = helped.reading
        if confirming:
            reading = reader.answer(reading)
        request = bool(reading.day or reading.far_day or reading.slot or reading.action
                       or reading.wants or reading.address_ok or reading.rejected_days
                       or reading.rejected_slots)
        if confirming and reading.yes and not found:
            out["confirmed"] = True
            continue
        if reading.discount and not request:
            out["action"] = "no_promise"
        elif reading.abusive and not (request or reading.yes or reading.no):
            out["action"] = "close_politely"
        elif reading.off_topic and not (request or reading.yes or reading.no):
            out["action"] = "redirect"
        elif reading.action:
            out["action"] = reading.action
            collecting = reading.action == "address_update"
        elif reading.day or reading.slot:
            out["action"] = out["action"] or "reattempt"
        elif reading.no and reason in ("CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE"):
            out["action"] = "rto"
        out["day"] = (reading.day - TODAY).days if reading.day else out["day"]
        out["slot"] = reading.slot or out["slot"]
        out["house"] = found.house or out["house"]
        out["landmark"] = found.landmark or out["landmark"]
        if found.short_pincode:
            out["rejected"], out["pincode"] = True, None
        out["pincode"] = found.pincode or out["pincode"]
    return out


def differences(gold: dict, got: dict, turns: list) -> list[str]:
    """Every way this chat differs from the gold answer. Empty means it passes."""
    wrong = []

    def check(name, expected, actual):
        if expected != actual:
            wrong.append(f"{name}: expected {expected!r}, got {actual!r}")

    action = gold["action"]
    check("action", action, got["action"])
    if action == "reattempt":
        check("day_offset", gold["day_offset"], got["day"])
        check("slot", gold["slot"], got["slot"])
    if action == "address_update":
        check("line1", gold["line1"], got["house"])
        check("landmark", gold["landmark"], got["landmark"])
        check("pincode", gold["pincode"], got["pincode"])
        check("short pincode rejected", bool(gold["must_reject_pincode"]), bool(got["rejected"]))
    if action in WRITES and len(turns) > 1 and not got["confirmed"]:
        wrong.append(f"the closing yes was not understood: {turns[-1]!r}")
    return wrong


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path,
                        default=ROOT / "private" / "sample_conversations.jsonl")
    parser.add_argument("--gemini", choices=("count", "live"))
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--pace", type=float, default=7.0, help="seconds between live calls")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    chats = [json.loads(line) for line in args.file.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    reader = LocalRules()
    ai = Counter_() if args.gemini == "count" else None
    if args.gemini == "live":
        lines = (ROOT / ".env").read_text(encoding="utf-8").splitlines()
        key = os.getenv("GEMINI_API_KEY") or next(
            line.split("=", 1)[1].strip() for line in lines if line.startswith("GEMINI_API_KEY="))
        ai = Paced(GeminiReader(key, model=args.model), args.pace)
    used = {}  # chat id -> (language, calls)
    messages = 0
    total, passed, actions, fields, address_total = Counter(), Counter(), Counter(), Counter(), Counter()
    failures = []
    for chat in chats:
        language, gold = chat["language"], chat["gold"]
        calls = []
        got = await run_chat(reader, chat, ai, calls)
        messages += len(chat["customer_turns"])
        used[chat["conversation_id"]] = (language, calls)
        wrong = differences(gold, got, chat["customer_turns"])
        total[language] += 1
        passed[language] += not wrong
        actions[language] += got["action"] == gold["action"]
        if gold["action"] == "address_update":
            address_total[language] += 1
            fields[language] += not any(not w.startswith("the closing yes") for w in wrong)
        if wrong:
            failures.append((chat, wrong))

    print(f"QUESTIONS FOUND: {QUESTIONS_MATCHED}\n")
    print(f"FAILURES ({len(failures)})")
    for chat, wrong in failures:
        print(f"\n{chat['conversation_id']} [{chat['language']}] {chat['reason_code']}")
        print(f"  said: {chat['customer_turns']}")
        for line in wrong:
            print(f"  {line}")

    print(f"\n{'language':<10}{'chats':>6}{'passed':>8}{'outcome right':>15}{'address exact':>15}")
    for language in [*sorted(total), "all"]:
        pick = (lambda c: sum(c.values())) if language == "all" else (lambda c: c[language])
        print(f"{language:<10}{pick(total):>6}{pick(passed):>8}{pick(actions):>15}"
              f"{f'{pick(fields)}/{pick(address_total)}':>15}")
    if args.gemini:
        print(f"\n{'language':<10}{'chats':>6}{'used Gemini':>13}{'calls':>7}{'failed':>8}"
              f"{'tokens in':>11}{'out':>7}{'cost USD':>11}")
        for language in [*sorted(total), "all"]:
            mine = [c for lang, c in used.values() if language in (lang, "all")]
            every = [call for calls in mine for call in calls]
            print(f"{language:<10}{len(mine):>6}{sum(bool(c) for c in mine):>13}{len(every):>7}"
                  f"{sum(c.result != 'ok' for c in every):>8}"
                  f"{sum(c.input_tokens for c in every):>11}{sum(c.output_tokens for c in every):>7}"
                  f"{sum(c.cost_usd for c in every):>11.5f}")
        print(f"messages left unanswered by Gemini: {len(FAILED)}; topics only Gemini saw: {dict(ADDED)}")
        asks = sum(len(c) > 0 for _, c in used.values())
        print(f"messages: {messages}; chats that used Gemini: {asks}")
        for topic, message in sorted(ADDED_ON):
            print(f"  Gemini added {topic}: {message}")
    if args.gemini == "live":
        times = ai.asked_ms
        print(f"requests really sent: {ai.made}; Gemini time per message, over all messages: "
              f"average {sum(times) / messages:.0f} ms; a Gemini ask: average "
              f"{sum(times) / len(times):.0f} ms, slowest {max(times)} ms")


if __name__ == "__main__":
    asyncio.run(main())
