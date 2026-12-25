"""Ten chats at once through the live eval endpoints, on a new sandbox key.

    backend/.venv/Scripts/python scripts/load_check.py

It asks the sandbox for a new key of its own (it does not read TMS_API_KEY) and keeps it only
in memory. Every order is a "Test Customer". Each chat names a day and slot, then says yes.
Afterwards each shipment is read back: booked once, twice or not at all. Prints no key, name,
phone or address.

The TMS allows 30 calls a minute per key. The setup and the checks here take at most 14, and
wait a minute around the chats, so the server's own limiter is the only one counting then.
"""

import asyncio
import os
import sys
import time
import uuid
from collections import Counter
from datetime import timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.dates import now_ist  # noqa: E402
from app.tms.client import TMSClient  # noqa: E402
from app.tms.errors import TmsError  # noqa: E402
from app.tms.limiter import RateLimiter  # noqa: E402

APP_URL = os.getenv("APP_URL", "https://dellivery-ndr-rescue-production-48e11197.up.railway.app")
CHATS = 10


async def post(app, path, body):
    """(reply or None, seconds, what went wrong). Never retried: it may have been handled."""
    started = time.perf_counter()
    try:
        response = await app.post(path, json=body)
    except httpx.HTTPError as error:
        return None, time.perf_counter() - started, type(error).__name__
    seconds = time.perf_counter() - started
    if response.status_code != 200:
        return None, seconds, f"HTTP {response.status_code}"
    return response.json(), seconds, None


async def one_chat(app, awb, key, asked, times, errors, replies):
    reply, seconds, error = await post(app, "/api/eval/conversations",
                                       {"awb": awb, "tms_api_key": key})
    times.append(("start", seconds))
    if error:
        return errors.append(f"start: {error}")
    path = f"/api/eval/conversations/{reply['conversation_id']}/messages"
    for text in (asked, "yes"):
        reply, seconds, error = await post(app, path, {"text": text})
        times.append((text, seconds))
        if error:
            return errors.append(f"{text}: {error}")
    replies.append(" ".join(m["text"] for m in reply["messages"]))


async def main():
    nobody = TMSClient(None, limiter=RateLimiter(limit=14))
    tenant = await nobody.create_sandbox_tenant("load-check")
    await nobody.aclose()
    key = tenant.api_key.get_secret_value()
    tms = TMSClient(key, limiter=RateLimiter(limit=14))

    day = now_ist().date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    asked = f"{day:%A} evening".lower()

    print(f"Creating {CHATS} test orders on a new sandbox key...")
    awbs = []
    for _ in range(CHATS):
        made = await tms.create_sandbox_ndr(
            reason_code="CUSTOMER_NOT_REACHABLE", language="en", customer_name="Test Customer",
            idempotency_key=str(uuid.uuid4()), timeout=70)
        awbs.append(made.awb)
    print("Waiting a minute, so those calls no longer count against the key.")
    await asyncio.sleep(61)

    times, errors, replies = [], [], []
    print(f"Starting {CHATS} chats at once, each asking for {asked}.")
    began = time.perf_counter()
    async with httpx.AsyncClient(base_url=APP_URL, timeout=180) as app:
        await asyncio.gather(*(one_chat(app, awb, key, asked, times, errors, replies)
                               for awb in awbs))
    took = time.perf_counter() - began

    print("Waiting two minutes for anything left unfinished, then reading the shipments.")
    await asyncio.sleep(120)
    outcome, events = Counter(), Counter()
    for awb in awbs:
        try:
            shipment = await tms.get_shipment(awb, timeout=70)
        except TmsError as error:
            outcome[f"could not read ({type(error).__name__})"] += 1
            continue
        booked = shipment.next_attempt
        saved = sum(1 for e in shipment.timeline if "REATTEMPT" in e.event)
        events.update(e.event for e in shipment.timeline)
        if not booked:
            outcome["missing booking"] += 1
        elif (booked.date, booked.slot) != (day.isoformat(), "evening"):
            outcome["wrong booking"] += 1
        else:
            outcome["booked twice" if saved > 1 else "booked once"] += 1
    await tms.aclose()

    seconds = sorted(s for _, s in times)
    print(f"\nAll chats finished in {took:.1f}s. {len(seconds)} requests.")
    print(f"Slowest reply: {seconds[-1]:.1f}s. Median: {seconds[len(seconds) // 2]:.1f}s.")
    for name in ("start", asked, "yes"):
        print(f"  slowest '{name}': {max((s for n, s in times if n == name), default=0):.1f}s")
    print(f"Errors: {len(errors)} {dict(Counter(errors))}")
    print(f"Replies to 'yes' that said booked: {sum('booked for' in r for r in replies)}"
          f" of {len(replies)}")
    print(f"Shipments: {dict(outcome)}")
    print(f"Timeline events seen: {dict(events)}")


if __name__ == "__main__":
    asyncio.run(main())
