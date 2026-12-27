"""The eval endpoints against a real Postgres (docker compose up -d) and the fake TMS."""

import asyncio
import contextlib
import logging
from datetime import date, datetime

import asyncpg
import httpx
import pytest
from cryptography.fernet import Fernet

from app.agent.dates import IST
from app.main import create_app
from app.tms.limiter import RateLimiter
from database import DATABASE_URL
from fake_tms import AWB, FakeTMS

SECRET = Fernet.generate_key().decode()
API_KEY = "eval-key-do-not-leak"
WEDNESDAY = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
THURSDAY = datetime(2026, 12, 24, 10, 0, tzinfo=IST)  # Sunday the 27th is then 3 days ahead


@pytest.fixture(autouse=True)
def empty_database():
    async def wipe():
        db = await asyncpg.connect(DATABASE_URL)
        await db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        await db.close()

    asyncio.run(wipe())


@contextlib.asynccontextmanager
async def server(fake, *, now=WEDNESDAY, hooks=True, worker_seconds=3600, ai=None,
                 passwords=None, demo_tms_key=None, pilot_env=None, limiter=None, **tms):
    """A running app. Leaving the block and entering again is a server restart."""
    options = {"base_url": "http://tms", "total_timeout": 1.0, "attempt_timeout": 0.2,
               "backoff": 0.01, **tms}
    app = create_app(database_url=DATABASE_URL, secret=SECRET, eval_hooks=hooks,
                     http=fake.client(), limiter=limiter or RateLimiter(), now=lambda: now,
                     worker_seconds=worker_seconds, retry_base=0, tms_options=options, ai=ai,
                     passwords=passwords or {}, demo_tms_key=demo_tms_key,
                     pilot_env=pilot_env or {})
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://app") as web:
            web.chats = app.state.chats
            web.pilot = app.state.pilot
            yield web


async def start(web, key=API_KEY):
    reply = await web.post("/api/eval/conversations", json={"awb": AWB, "tms_api_key": key})
    assert reply.status_code == 200, reply.text
    return reply.json()


async def say(web, chat, text):
    reply = await web.post(f"/api/eval/conversations/{chat}/messages", json={"text": text})
    assert reply.status_code == 200, reply.text
    return " ".join(m["text"] for m in reply.json()["messages"])


async def rows(sql, *values):
    db = await asyncpg.connect(DATABASE_URL)
    try:
        return await db.fetch(sql, *values)
    finally:
        await db.close()


async def statuses():
    return [r["status"] for r in await rows("SELECT status FROM tms_writes ORDER BY id")]


def booked(fake):
    return [(body["date"], body["slot"]) for _, body in fake.bookings]


def run(coroutine):
    return asyncio.run(coroutine)


def test_happy_path():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            opened = await start(web)
            chat = opened["conversation_id"]
            assert set(opened) == {"conversation_id", "messages"}
            assert "which day and slot" in opened["messages"][0]["text"]
            question = await say(web, chat, "tomorrow evening please")
            assert "Thu 24 Dec" in question and "evening" in question
            assert fake.posts() == []                       # nothing written before "yes"
            assert "booked for Thu 24 Dec, evening" in await say(web, chat, "yes")
            assert "already booked" in await say(web, chat, "yes")   # a second yes
        assert booked(fake) == [("2026-12-24", "evening")]
        assert [r[1] for r in fake.requests if r[0] == "GET"] == ["/v1/ndr"]  # one read only
        assert await statuses() == ["confirmed"]
        senders = [r["sender"] for r in await rows("SELECT sender FROM messages ORDER BY id")]
        assert senders == ["agent", "customer", "agent", "customer", "agent", "customer", "agent"]
        counting = ("asked_when", "gave_time", "gave_choice", "agreed")  # not shown in the console
        events = [r["event"] for r in await rows("SELECT event FROM timeline_events ORDER BY id")]
        assert [e for e in events if e not in counting] == [
            "conversation_opened", "choice_confirmed", "write_confirmed"]

    run(scenario())


def test_changed_day_while_confirming():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            changed = await say(web, chat, "no, make it friday")
            assert "Fri 25 Dec" in changed and "evening" in changed  # the slot is kept
            assert "Fri 25 Dec, morning" in await say(web, chat, "yes but morning")
            assert fake.posts() == []
            await say(web, chat, "yes")
        assert booked(fake) == [("2026-12-25", "morning")]

    run(scenario())


def test_change_after_booking_is_a_new_decision_with_a_new_key():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            for text in ("thursday evening", "yes", "friday instead", "yes",
                         "thursday instead", "yes"):
                await say(web, chat, text)
        keys = [r[2] for r in fake.posts()]
        assert len(set(keys)) == 3                    # back to Thursday is still a new key
        assert fake.shipment["next_attempt"] == {"date": "2026-12-24", "slot": "evening"}
        saved = await rows("SELECT decision_number FROM tms_writes ORDER BY id")
        assert [r["decision_number"] for r in saved] == [1, 2, 3]

    run(scenario())


@pytest.mark.parametrize("answer", [
    "Yes, that's right", "yes, tomorrow evening", "Yes, go ahead and book",
    "ok 24th evening"])
def test_natural_yes_books(answer):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            assert "booked" in await say(web, chat, answer)
        assert booked(fake) == [("2026-12-24", "evening")]

    run(scenario())


@pytest.mark.parametrize("answer", [
    "yes but evening", "yes evening", "yes?", "that's not right",
    "yes friday", "yes, friday 24th", "yes tomorrow friday"])
def test_not_really_a_yes_books_nothing(answer):
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow morning")
            await say(web, chat, answer)
        assert fake.posts() == []

    run(scenario())


def test_resumed_write_that_never_left_is_checked_before_failing():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            fake.post_faults = ["no-connect"] * 500
            await say(web, chat, "yes")
            assert await statuses() == ["not_sent"]
            fake.post_faults, before = ["409"], len(fake.requests)
            await web.chats.finish_due_writes()
            assert [r[0] for r in fake.requests[before:]] == ["POST", "GET"]
            assert await statuses() == ["rejected"]

    run(scenario())


def test_lost_reply_gives_one_booking():
    fake = FakeTMS()
    fake.post_faults = ["lost-saved"]

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            assert "booked" in await say(web, chat, "yes")

    run(scenario())
    assert len(fake.bookings) == 1 and len(fake.posts()) == 2
    assert fake.posts()[0][2] == fake.posts()[1][2]


def test_time_limit_says_processing_then_the_worker_finishes():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            fake.post_faults = ["500"] * 500
            reply = await say(web, chat, "yes")
            assert "still being processed" in reply and "booked" not in reply.lower()
            assert await statuses() == ["unknown"]
            fake.post_faults = []
            await web.chats.finish_due_writes()
            assert await statuses() == ["confirmed"]
            assert "already booked" in await say(web, chat, "any update?")
        assert len(fake.bookings) == 1 and len({r[2] for r in fake.posts()}) == 1

    run(scenario())


@pytest.mark.parametrize("fault, then", [
    ("saved-hang", None),   # the TMS saved it before we died
    ("hang", None),         # it did not
    ("saved-hang", "409"),  # it did, and now refuses the resend
    ("saved-hang", "422"),
])
def test_restart_in_the_middle_of_a_write(fault, then):
    fake = FakeTMS()

    async def scenario():
        async with server(fake, total_timeout=30, attempt_timeout=30) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            fake.post_faults = [fault]
            request = asyncio.create_task(say(web, chat, "yes"))
            while not fake.posts():
                await asyncio.sleep(0.01)
            request.cancel()                      # the server dies mid-call
            with contextlib.suppress(asyncio.CancelledError):
                await request
        assert await statuses() == ["pending"]    # saved before the call was made

        fake.post_faults = [then] if then else []
        async with server(fake, worker_seconds=0.05) as web:     # the real worker loop
            for _ in range(200):
                if await statuses() == ["confirmed"]:
                    break
                await asyncio.sleep(0.02)
            assert await statuses() == ["confirmed"]
            assert "already booked" in await say(web, chat, "hello")   # the chat reopened
        assert len(fake.bookings) == 1
        assert len({r[2] for r in fake.posts()}) == 1              # same key both times

    run(scenario())


def test_refused_resend_that_was_never_saved_goes_to_ops():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            fake.post_faults = ["500"] * 500
            await say(web, chat, "yes")
            fake.post_faults = ["422"]
            await web.chats.finish_due_writes()
            assert await statuses() == ["rejected"]
            assert "could not book" in (await say(web, chat, "hello")).lower()
        assert fake.bookings == []

    run(scenario())


def test_old_unknown_write_cannot_overwrite_a_new_choice():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            fake.post_faults = ["500"] * 500
            await say(web, chat, "yes")
            fake.post_faults = []
            await say(web, chat, "friday instead")
            await say(web, chat, "yes")
            await web.chats.finish_due_writes()
        assert booked(fake) == [("2026-12-25", "evening")]
        assert await statuses() == ["superseded", "confirmed"]

    run(scenario())


def test_two_messages_at_once_are_handled_in_order():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            first, second = await asyncio.gather(say(web, chat, "tomorrow evening"),
                                                 say(web, chat, "yes"))
            assert "Thu 24 Dec" in first and "booked" in second
            await asyncio.gather(say(web, chat, "yes"), say(web, chat, "yes"))
        assert len(fake.bookings) == 1
        texts = [r["sender"] for r in await rows("SELECT sender FROM messages ORDER BY id")]
        assert texts == ["agent"] + ["customer", "agent"] * 4

    run(scenario())


def test_two_yeses_at_once_book_once():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            await asyncio.gather(say(web, chat, "yes"), say(web, chat, "yes"))
        assert len(fake.posts()) == 1

    run(scenario())


@pytest.mark.parametrize("text", ["sunday evening", "27 dec morning", "next week"])
def test_sunday_and_far_days_are_refused(text):
    fake = FakeTMS()

    async def scenario():
        async with server(fake, now=THURSDAY) as web:
            chat = (await start(web))["conversation_id"]
            reply = await say(web, chat, text)
            assert "Thu 24 Dec, Fri 25 Dec or Sat 26 Dec" in reply and "Sun 27" not in reply
            await say(web, chat, "yes")
        assert fake.posts() == []

    run(scenario())


def test_eval_hooks_off_returns_404():
    fake = FakeTMS()

    async def scenario():
        async with server(fake, hooks=False) as web:
            body = {"awb": AWB, "tms_api_key": API_KEY}
            assert (await web.post("/api/eval/conversations", json=body)).status_code == 404
            assert (await web.post("/api/eval/conversations", json={})).status_code == 404
            url = "/api/eval/conversations/00000000-0000-0000-0000-000000000000/messages"
            assert (await web.post(url, json={"text": "hi"})).status_code == 404
            assert (await web.get("/health")).json() == {"status": "ok"}
        assert fake.requests == []

    run(scenario())


def test_starting_the_same_shipment_again_reuses_the_chat():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            first = (await start(web))["conversation_id"]
            assert (await start(web))["conversation_id"] == first
            assert (await start(web, "another-key"))["conversation_id"] != first

    run(scenario())


def test_bad_requests():
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            unknown = await web.post("/api/eval/conversations",
                                     json={"awb": "NOPE", "tms_api_key": API_KEY})
            assert unknown.status_code == 404
            bad = await web.post("/api/eval/conversations", json={"tms_api_key": API_KEY})
            assert bad.status_code == 422 and API_KEY not in bad.text
            missing = await web.post("/api/eval/conversations/abc/messages", json={"text": "hi"})
            assert missing.status_code == 404

    run(scenario())


def test_tms_key_is_not_in_the_logs_or_the_database_and_is_deleted_later(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeTMS()

    async def scenario():
        async with server(fake) as web:
            chat = (await start(web))["conversation_id"]
            await say(web, chat, "tomorrow evening")
            await say(web, chat, "yes")
            for table in ("conversations", "messages", "tms_writes", "timeline_events"):
                dump = str([dict(r) for r in await rows(f"SELECT * FROM {table}")])
                assert API_KEY not in dump
            await rows("UPDATE conversations SET last_message_at = now() - interval '25 hours'")
            await web.chats.forget_old_keys()
            assert (await rows("SELECT tms_key_encrypted FROM conversations"))[0][0] is None
            await say(web, chat, "friday instead")
            assert "team" in await say(web, chat, "yes")
        assert len(fake.bookings) == 1

    run(scenario())
    assert API_KEY not in caplog.text
