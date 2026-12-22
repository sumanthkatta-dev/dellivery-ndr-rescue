"""One live check of the TMS client against the real sandbox.

Books a re-attempt on a fresh test NDR, sends the same call again with the same key, and
checks that only one booking was added. Prints no key and no customer data.

    backend/.venv/Scripts/python scripts/smoke_client.py
"""

import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.tms.client import TMSClient  # noqa: E402
from app.tms.models import Outcome  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))


def sandbox_key() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "TMS_API_KEY" and value.strip():
            return value.strip()
    sys.exit("TMS_API_KEY is missing from .env")


def next_delivery_day() -> str:
    day = datetime.now(IST).date() + timedelta(days=1)
    if day.weekday() == 6:  # no Sunday deliveries
        day += timedelta(days=1)
    return day.isoformat()


def bookings(shipment) -> int:
    return sum(event.event == "REATTEMPT_SCHEDULED" for event in shipment.timeline)


async def main() -> bool:
    client = TMSClient(sandbox_key())
    try:
        ndr = await client.create_sandbox_ndr(
            reason_code="CUSTOMER_NOT_REACHABLE", language="en", customer_name="Test Customer",
            idempotency_key=str(uuid.uuid4()))
        before = bookings(await client.get_shipment(ndr.awb))

        key, date = str(uuid.uuid4()), next_delivery_day()
        results = []
        for number in (1, 2):
            result = await client.reattempt(ndr.awb, date=date, slot="morning",
                                            idempotency_key=key)
            results.append(result)
            print(f"call {number}: outcome={result.outcome} replayed={result.replayed} "
                  f"attempts={result.attempts}")

        added = bookings(await client.get_shipment(ndr.awb)) - before
        print(f"new bookings in the timeline: {added}")
    finally:
        await client.aclose()

    first, second = results
    return (first.outcome == second.outcome == Outcome.CONFIRMED
            and not first.replayed and second.replayed and added == 1)


if __name__ == "__main__":
    passed = asyncio.run(main())
    print("PASS" if passed else "FAIL")
    sys.exit(0 if passed else 1)
