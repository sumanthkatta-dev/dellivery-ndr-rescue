"""Make fresh failed orders in the sandbox for the pilot.

    backend/.venv/Scripts/python scripts/make_pilot_orders.py 2

Uses TMS_API_KEY from .env, which must be the same sandbox key the server has. The customer
name is the marker (PILOT_MARKER, or "Pilot Rescue"): the pilot messages no other order.
"""

import asyncio
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.tms.client import TMSClient  # noqa: E402

KINDS = [("CUSTOMER_NOT_REACHABLE", "hi"), ("FUTURE_DELIVERY_REQUESTED", "en"),
         ("COD_NOT_READY", "ta"), ("ADDRESS_ISSUE", "en"), ("CUSTOMER_REFUSED", "hi")]


async def main(count: int) -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if value.strip() and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())
    client = TMSClient(os.environ["TMS_API_KEY"])
    try:
        for n in range(count):
            reason, language = KINDS[n % len(KINDS)]
            made = await client.create_sandbox_ndr(
                reason_code=reason, language=language, city="Pune",
                customer_name=os.getenv("PILOT_MARKER") or "Pilot Rescue",
                idempotency_key=str(uuid.uuid4()))
            print(made.awb, reason, language)
    finally:
        await client.aclose()


if __name__ == "__main__":
    asyncio.run(main(min(int(sys.argv[1]) if len(sys.argv) > 1 else 1, 10)))
