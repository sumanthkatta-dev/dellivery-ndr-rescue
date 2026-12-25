"""Fill the local console with a few real sandbox chats. Needs run_local.py running.

    backend/.venv/Scripts/python scripts/local_demo.py
"""

import asyncio
import sys

import httpx

import chat  # also puts backend/ on the path

LOCAL = "http://127.0.0.1:8000"
CHATS = [  # (why it failed, what the customer types)
    ("FUTURE_DELIVERY_REQUESTED",
     ["kal office jaana hai, monday theek rahega", "shaam ko", "haan"]),
    ("CUSTOMER_NOT_REACHABLE", ["நாளைக்கு மாலை அனுப்புங்க"]),
    ("ADDRESS_ISSUE", ["flat 12, Sai Residency, near City Mall, 500081", "haan"]),
    ("COD_NOT_READY", ["पैसे कितने देने हैं?"]),
    ("CUSTOMER_REFUSED", ["you people are useless"]),
]


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    key = chat.sandbox_key()
    tms = chat.tms_client(key)
    async with httpx.AsyncClient(base_url=LOCAL, timeout=chat.APP_TIMEOUT) as app:
        for reason, turns in CHATS:
            started = await chat.start_chat(app, tms, key, reason)
            if not started:
                sys.exit("Could not start a chat. Is run_local.py running?")
            for text in turns:
                print("you:", text)
                await chat.send(app, tms, *started, text)
    await tms.aclose()


if __name__ == "__main__":
    asyncio.run(main())
