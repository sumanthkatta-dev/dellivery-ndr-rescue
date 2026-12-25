"""Scores our readers on the sample chats. No database, TMS or AI.

    backend/.venv/Scripts/python evals/run_samples.py [--file PATH]

The sample file is private. This prints its text to the screen only and saves nothing.

A chat passes when the outcome matches, the details match (day and slot, or house, landmark
and pincode) and the closing "yes" is understood. The routing below follows Chats._reply.
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent import questions  # noqa: E402
from app.agent.local_reader import LocalRules  # noqa: E402
from app.agent.stop import is_opt_out  # noqa: E402
from app.agent.understand import understand  # noqa: E402

TODAY = date(2026, 12, 21)  # a Monday, so "day after tomorrow" is never a Sunday
WRITES = ("reattempt", "address_update", "prepaid", "rto")  # these need a yes
QUESTIONS_MATCHED = []  # (chat, topics) for every turn read as holding a question


async def run_chat(reader, chat: dict) -> dict:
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
        topics, text = questions.find(text)
        if topics:
            QUESTIONS_MATCHED.append((chat["conversation_id"], topics))
        reading, found = await understand(reader, text, TODAY, collecting=collecting)
        confirming = out["action"] in WRITES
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
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    chats = [json.loads(line) for line in args.file.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    reader = LocalRules()
    total, passed, actions, fields, address_total = Counter(), Counter(), Counter(), Counter(), Counter()
    failures = []
    for chat in chats:
        language, gold = chat["language"], chat["gold"]
        got = await run_chat(reader, chat)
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


if __name__ == "__main__":
    asyncio.run(main())
