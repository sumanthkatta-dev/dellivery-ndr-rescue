"""Talk to the live app from your terminal, as the customer.

Creates a fresh sandbox NDR with the TMS key in .env, starts a chat on the live app, then
sends what you type. After every reply it reads the shipment from the TMS and shows its
status, next_attempt and opted_out. Never prints the key.

    backend/.venv/Scripts/python scripts/chat.py
"""

import asyncio
import sys
import time
import uuid

import httpx

from smoke_client import sandbox_key  # also puts backend/ on the path

from app.tms.client import TMSClient
from app.tms.errors import TmsError, UnavailableError
from app.tms.limiter import RateLimiter

APP_URL = "https://dellivery-ndr-rescue-production-48e11197.up.railway.app"
APP_TIMEOUT = 120  # one message can make the app call a slow TMS several times
REASONS = ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "ADDRESS_ISSUE",
           "COD_NOT_READY", "CUSTOMER_REFUSED")
QUIT_WORDS = ("quit", "exit")


def tms_client(key: str) -> TMSClient:
    # The live app uses the same key and the same 30-a-minute limit, so we take about half.
    return TMSClient(key, limiter=RateLimiter(limit=15))


async def new_ndr(tms: TMSClient, reason: str) -> str:
    """A fresh test order. Every try reuses one Idempotency-Key, so a retry is safe."""
    idempotency_key = str(uuid.uuid4())
    for attempt in range(1, 5):
        try:
            ndr = await tms.create_sandbox_ndr(
                reason_code=reason, language="en", customer_name="Test Customer",
                idempotency_key=idempotency_key)
            return ndr.awb
        except UnavailableError:
            if attempt == 4:
                raise
            await asyncio.sleep(attempt)


async def ask_app(app: httpx.AsyncClient, path: str, body: dict) -> tuple[dict | None, float]:
    """One call to the live app. Returns (reply or None, seconds taken).

    Never retried: the app may already have handled the message.
    """
    started = time.perf_counter()
    try:
        response = await app.post(path, json=body)
    except httpx.HTTPError as error:
        seconds = time.perf_counter() - started
        print(f"  app did not answer: {type(error).__name__} ({seconds:.1f}s)")
        return None, seconds
    seconds = time.perf_counter() - started
    if response.status_code != 200:
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = "no details"
        if response.status_code == 422:  # the details would repeat what was sent
            detail = "the app refused the request"
        print(f"  app said {response.status_code}: {detail} ({seconds:.1f}s)")
        return None, seconds
    return response.json(), seconds


def show_reply(reply: dict, seconds: float) -> None:
    for message in reply["messages"]:
        print(f"agent ({seconds:.1f}s): {message['text']}")
    if not reply["messages"]:
        print(f"agent ({seconds:.1f}s): (no reply)")


async def show_shipment(tms: TMSClient, awb: str) -> None:
    try:
        shipment = await tms.get_shipment(awb, timeout=70)  # may wait for our limit
    except TmsError as error:
        print(f"  TMS: could not read the shipment ({type(error).__name__})")
        return
    booked = shipment.next_attempt
    when = f"{booked.date} {booked.slot}" if booked else "none"
    print(f"  TMS: status={shipment.status} next_attempt={when} opted_out={shipment.opted_out}")


async def start_chat(app: httpx.AsyncClient, tms: TMSClient, key: str, reason: str):
    """Returns (conversation id, awb), or None if the app did not start the chat."""
    awb = await new_ndr(tms, reason)
    print(f"\nNew order {awb} ({reason})")
    reply, seconds = await ask_app(app, "/api/eval/conversations",
                                   {"awb": awb, "tms_api_key": key})
    if reply is None:
        return None
    show_reply(reply, seconds)
    await show_shipment(tms, awb)
    return reply["conversation_id"], awb


async def send(app: httpx.AsyncClient, tms: TMSClient, conversation_id: str, awb: str,
               text: str) -> None:
    reply, seconds = await ask_app(
        app, f"/api/eval/conversations/{conversation_id}/messages", {"text": text})
    if reply is not None:
        show_reply(reply, seconds)
    await show_shipment(tms, awb)  # also after a failure: the app may have written something


def pick_reason() -> str:
    for number, reason in enumerate(REASONS, 1):
        print(f"  {number}. {reason}")
    while True:
        choice = input("Why did the delivery fail? (1-5): ").strip()
        if choice in ("1", "2", "3", "4", "5"):
            return REASONS[int(choice) - 1]


async def main() -> None:
    key = sandbox_key()
    reason = pick_reason()
    tms = tms_client(key)
    try:
        async with httpx.AsyncClient(base_url=APP_URL, timeout=APP_TIMEOUT) as app:
            chat = await start_chat(app, tms, key, reason)
            if chat is None:
                return
            conversation_id, awb = chat
            print("\nType your messages. Type quit to stop.")
            while True:
                text = input("\nyou: ").strip()
                if text.lower() in QUIT_WORDS:
                    return
                if text:
                    await send(app, tms, conversation_id, awb, text)
    except TmsError as error:
        print(f"TMS error: {type(error).__name__}")
    finally:
        await tms.aclose()


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Hindi and Tamil on Windows
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print()
