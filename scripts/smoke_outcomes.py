"""One live check of address, prepaid, return and opt-out through our own TMS client.

Each uses a fresh sandbox NDR. Prints outcomes and yes/no facts only: no key, name, phone or
address.

    backend/.venv/Scripts/python scripts/smoke_outcomes.py
"""

import asyncio
import sys
import uuid

from smoke_client import next_delivery_day, sandbox_key  # also puts backend/ on the path

from app.tms.client import TMSClient
from app.tms.errors import TmsError
from app.tms.models import Outcome

TEST_ADDRESS = {"line1": "12 Test Lane", "landmark": "Near Test Gate", "city": "Mumbai",
                "pincode": "400050"}  # made up


async def fresh(client: TMSClient, reason: str) -> str:
    ndr = await client.create_sandbox_ndr(
        reason_code=reason, language="en", customer_name="Test Customer",
        idempotency_key=str(uuid.uuid4()))
    return ndr.awb


def report(name: str, result, after, **facts) -> bool:
    shown = " ".join(f"{key}={value}" for key, value in facts.items())
    print(f"{name}: outcome={result.outcome} attempts={result.attempts} status={after.status} {shown}")
    return result.outcome == Outcome.CONFIRMED and all(v is not False for v in facts.values())


async def main() -> bool:
    client = TMSClient(sandbox_key())
    key = lambda: str(uuid.uuid4())
    passed = []
    try:
        awb = await fresh(client, "ADDRESS_ISSUE")
        result = await client.update_address(awb, **TEST_ADDRESS, idempotency_key=key())
        after = await client.get_shipment(awb)
        passed.append(report("address", result, after, saved=all(
            getattr(after.address, field) == value for field, value in TEST_ADDRESS.items())))

        awb = await fresh(client, "ADDRESS_ISSUE")
        date = next_delivery_day()
        await client.reattempt(awb, date=date, slot="evening", idempotency_key=key())
        result = await client.update_address(awb, **TEST_ADDRESS, idempotency_key=key())
        after = await client.get_shipment(awb)
        kept = bool(after.next_attempt) and after.next_attempt.date == date
        replied = bool(result.shipment and result.shipment.next_attempt)
        passed.append(report("address after booking", result, after, booking_kept=kept,
                             reply_shows_booking=replied))

        awb = await fresh(client, "COD_NOT_READY")
        result = await client.switch_to_prepaid(awb, idempotency_key=key())
        after = await client.get_shipment(awb)
        passed.append(report("prepaid", result, after, payment_mode=after.payment_mode,
                             has_link=bool(after.payment_link)))

        awb = await fresh(client, "CUSTOMER_REFUSED")
        result = await client.return_to_origin(awb, reason="smoke test", idempotency_key=key())
        after = await client.get_shipment(awb)
        passed.append(report("rto", result, after, returned=after.status == "RTO_CONFIRMED"))

        awb = await fresh(client, "CUSTOMER_NOT_REACHABLE")
        result = await client.opt_out(awb, idempotency_key=key())
        after = await client.get_shipment(awb)
        passed.append(report("opt-out", result, after, opted_out=after.opted_out))
    except TmsError as error:
        print(f"stopped: {type(error).__name__}")
        return False
    finally:
        await client.aclose()
    return len(passed) == 5 and all(passed)


if __name__ == "__main__":
    ok = asyncio.run(main())
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
