"""A person takes a chat over, gives it back, marks it done, or plays the test customer."""

import asyncio
import uuid

import pytest

from app.api import status
from app.tms import writes
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import API_KEY, empty_database, rows, run, say, server, start  # noqa: F401
from test_ops import PASSWORDS, log_in


def console(scenario, *, reason="CUSTOMER_NOT_REACHABLE", demo_tms_key=API_KEY, **options):
    async def wrapped():
        fake = fake_for(reason)
        async with server(fake, passwords=PASSWORDS, demo_tms_key=demo_tms_key, **options) as web:
            await scenario(web, fake, await log_in(web))

    run(wrapped())


async def act(web, headers, chat, action, expect=200, **body):
    reply = await web.post(f"/api/ops/chats/{chat}/{action}", headers=headers, json=body or None)
    assert reply.status_code == expect, reply.text
    return reply.json()


async def opened(web, headers, chat):
    return (await web.get(f"/api/ops/chats/{chat}", headers=headers)).json()


async def senders():
    return [r["sender"] for r in await rows("SELECT sender FROM messages ORDER BY id")]


async def test_chat(web, headers, **changes):
    body = {"reason": "CUSTOMER_NOT_REACHABLE", "language": "en", "city": "Pune",
            "request_id": str(uuid.uuid4()), **changes}
    return await web.post("/api/ops/test-chats", headers=headers, json=body)


test_chat.__test__ = False


class Held:
    """An AI that answers only when told to, so something can happen while it thinks."""

    def __init__(self, reader):
        self.reader, self.asked, self.go = reader, asyncio.Event(), asyncio.Event()

    async def read(self, *args):
        self.asked.set()
        await self.go.wait()
        return await self.reader.read(*args)


def test_taking_over_while_the_agent_is_thinking_drops_its_reply():
    gemini = FakeGemini({"day": "2026-12-24", "slot": "evening"})

    async def scenario():
        fake, ai = fake_for(), Held(gemini.reader())
        async with server(fake, passwords=PASSWORDS, ai=ai) as web:
            headers = await log_in(web)
            chat = (await start(web))["conversation_id"]
            saying = asyncio.create_task(say(web, chat, "naalaiku evening vaanga"))
            await ai.asked.wait()
            taking = asyncio.create_task(act(web, headers, chat, "takeover"))
            while (await rows("SELECT owner FROM conversations"))[0]["owner"] != "human":
                await asyncio.sleep(0.02)
            ai.go.set()
            assert await saying == ""
            await taking
            assert await senders() == ["agent", "customer"] and fake.posts() == []
            chat_row = (await opened(web, headers, chat))["chat"]
            assert chat_row["state"] == "collecting_details" and chat_row["taken_over_by"] == "Asha | ops"

    run(scenario())


def test_while_a_person_has_it_nothing_is_read_or_written():
    gemini = FakeGemini({"day": "2026-12-24", "slot": "evening"})

    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "kal shaam")
        await act(web, headers, chat, "takeover")
        assert await say(web, chat, "haan") == "" and await say(web, chat, "naalaiku vaanga") == ""
        assert (await start(web))["messages"] == []
        assert fake.posts() == [] and gemini.sent == []
        last = (await opened(web, headers, chat))["messages"][-1]
        assert last["read_by"].startswith("Not read")

    console(scenario, ai=gemini.reader())


def test_a_persons_reply_reaches_the_customer_with_the_next_answer():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "reply", expect=409, text="too early")
        await act(web, headers, chat, "takeover")
        await act(web, headers, chat, "reply", text="This is Asha. Shall we come tomorrow?")
        assert await say(web, chat, "ok") == "This is Asha. Shall we come tomorrow?"
        assert await say(web, chat, "ok then") == ""  # sent once
        assert [m["author"] for m in (await opened(web, headers, chat))["messages"]
                if m["sender"] == "human"] == ["Asha | ops"]

    console(scenario)


def test_after_return_a_yes_books_nothing():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "tomorrow evening")
        await act(web, headers, chat, "takeover")
        await act(web, headers, chat, "return")
        assert await say(web, chat, "yes")
        assert fake.posts() == []
        row = (await opened(web, headers, chat))["chat"]
        assert row["owner"] == "agent" and row["outcome"] == "Nothing booked yet"

    console(scenario)


def test_returning_an_address_chat_keeps_typed_text_away_from_the_ai():
    gemini = FakeGemini()

    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "takeover")
        await act(web, headers, chat, "return")
        await say(web, chat, "yeh sab kisliye?")
        assert gemini.sent == []

    console(scenario, reason="ADDRESS_ISSUE", ai=gemini.reader())


def test_stop_works_while_a_person_has_the_chat_and_ends_it():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "takeover")
        assert await say(web, chat, "STOP")
        assert fake.shipment["opted_out"]
        await act(web, headers, chat, "reply", expect=409, text="hello?")
        await act(web, headers, chat, "takeover", expect=409)

    console(scenario)


def test_a_write_that_has_not_left_is_cancelled():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "tomorrow evening")
        fake.post_faults = ["no-connect"] * 20
        await say(web, chat, "yes")
        await act(web, headers, chat, "takeover")
        fake.post_faults = []
        await web.chats.finish_due_writes()
        assert fake.bookings == []
        assert [r["status"] for r in await rows("SELECT status FROM tms_writes")] == ["superseded"]

    console(scenario)


def test_a_retry_of_a_write_that_never_left_is_stopped_by_a_takeover():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "tomorrow evening")
        fake.post_faults = ["no-connect"] * 40
        await say(web, chat, "yes")
        posts = len(fake.posts())
        fake.post_faults = []
        waiting, go = asyncio.Event(), asyncio.Event()
        acquire = web.chats.make_client(API_KEY)._limiter.acquire
        limiter = web.chats.make_client(API_KEY)._limiter

        async def held_back(*args, **kwargs):  # the retry is waiting for its turn at the TMS
            waiting.set()
            await go.wait()
            return await acquire(*args, **kwargs)

        limiter.acquire = held_back
        retrying = asyncio.create_task(web.chats.finish_due_writes())
        await waiting.wait()
        taking = asyncio.create_task(act(web, headers, chat, "takeover"))
        while (await rows("SELECT owner FROM conversations"))[0]["owner"] != "human":
            await asyncio.sleep(0.02)
        go.set()
        await retrying
        await taking
        assert len(fake.posts()) == posts and fake.bookings == []
        assert [r["status"] for r in await rows("SELECT status FROM tms_writes")] == ["superseded"]

    console(scenario)


def test_after_return_the_customer_can_book():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "takeover")
        await act(web, headers, chat, "reply", text="Asha here. When shall we come?")
        await act(web, headers, chat, "return")
        await say(web, chat, "kal shaam ko")
        await say(web, chat, "haan")
        row = (await opened(web, headers, chat))["chat"]
        assert row["outcome"] == "Booked for Thu 24 Dec, evening. Saved in TMS"
        assert len(fake.bookings) == 1

    console(scenario)


def test_returning_a_booked_address_chat_does_not_ask_for_the_address_again():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "the address is correct, tomorrow evening")
        await say(web, chat, "yes")
        assert len(fake.bookings) == 1
        await act(web, headers, chat, "takeover")
        await act(web, headers, chat, "return")
        reply = await say(web, chat, "make it friday evening")
        assert "Fri 25" in reply and "house" not in reply

    console(scenario, reason="ADDRESS_ISSUE")


def test_a_write_already_sent_is_finished_once():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "tomorrow evening")
        fake.post_faults = ["lost-saved"] + ["no-connect"] * 20
        await say(web, chat, "yes")
        await act(web, headers, chat, "takeover")
        fake.post_faults = []
        await web.chats.finish_due_writes()
        assert len(fake.bookings) == 1
        assert [r["status"] for r in await rows("SELECT status FROM tms_writes")] == ["confirmed"]
        assert "Booked for Thu 24 Dec, evening" in (await opened(web, headers, chat))["chat"]["outcome"]

    console(scenario)


def test_nothing_new_can_be_saved_for_a_chat_a_person_has():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "takeover")
        with pytest.raises(writes.Blocked):
            await writes.save(web.chats.pool, uuid.UUID(chat),
                              [("reattempt", {"date": "2026-12-24", "slot": "evening"})])

    console(scenario)


def test_mark_as_done_clears_it_until_something_new_happens():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "you people are useless")
        first = await opened(web, headers, chat)
        assert first["chat"]["attention"]
        assert first["chat"]["why"] == ("Customer was upset and nothing is booked. "
                                        "Call or reply. The phone number is in the TMS.")
        await act(web, headers, chat, "done", seen_at=first["server_time"])
        done = await opened(web, headers, chat)
        assert not done["chat"]["attention"] and done["chat"]["why"] is None
        assert [e["detail"] for e in done["events"] if e["event"] == "marked_done"] == ["Asha | ops"]
        await say(web, chat, "where is my parcel")
        assert (await opened(web, headers, chat))["chat"]["attention"]

    console(scenario)


def test_a_retry_does_not_undo_done_but_a_refusal_does():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await say(web, chat, "tomorrow evening")
        fake.post_faults = ["no-connect"] * 40
        await say(web, chat, "yes")
        await rows("UPDATE tms_writes SET created_at = now() - interval '5 minutes'")
        seen = await opened(web, headers, chat)
        assert seen["chat"]["attention"] and "not confirmed" in seen["chat"]["why"]
        await act(web, headers, chat, "done", seen_at=seen["server_time"])
        await web.chats.finish_due_writes()
        assert not (await opened(web, headers, chat))["chat"]["attention"]
        fake.post_faults = ["422"]
        await web.chats.finish_due_writes()
        after = (await opened(web, headers, chat))["chat"]
        assert after["attention"] and after["why"].startswith("The TMS refused the delivery booking")

    console(scenario)


def test_a_person_idle_for_30_minutes_needs_attention_and_keeps_the_chat():
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]
        await act(web, headers, chat, "takeover")
        assert not (await opened(web, headers, chat))["chat"]["attention"]
        await rows("UPDATE conversations SET human_active_at = now() - interval '31 minutes'")
        row = (await opened(web, headers, chat))["chat"]
        assert row["attention"] and row["owner"] == "human"
        assert "30 minutes" in row["why"] and "Asha" in row["why"]

    console(scenario)


ACTIONS = [("takeover", {}), ("reply", {"text": "hi"}), ("return", {}),
           ("done", {"seen_at": "2026-12-25T10:00:00+00:00"}), ("customer", {"text": "hi"})]


@pytest.mark.parametrize("action, body", ACTIONS)
def test_who_may_act(action, body):
    async def scenario(web, fake, headers):
        chat = (await start(web))["conversation_id"]  # not a test chat
        path = f"/api/ops/chats/{chat}/{action}"
        assert (await web.post(path, json=body or None)).status_code == 401
        demo = await log_in(web, PASSWORDS["demo"])
        assert (await web.post(path, headers=demo, json=body or None)).status_code == 403
        assert await senders() == ["agent"]

    console(scenario)


def test_the_test_chat():
    async def scenario(web, fake, headers):
        assert (await web.post("/api/ops/test-chats", json={})).status_code in (401, 422)
        demo = await log_in(web, PASSWORDS["demo"])
        once = str(uuid.uuid4())
        first = await test_chat(web, demo, request_id=once)
        again = await test_chat(web, demo, request_id=once)
        assert first.status_code == 200 and first.json() == again.json()
        assert len(fake.posts()) == 1 and fake.posts()[0][3]["city"] == "Pune"
        chat = first.json()["id"]
        await act(web, demo, chat, "customer", text="tomorrow evening")
        await act(web, demo, chat, "takeover")
        row = (await opened(web, demo, chat))["chat"]
        assert row["is_test"] and row["can_act"] and row["owner"] == "human"
        assert (await test_chat(web, demo, city="Kolkata")).status_code == 422
        # The fake always gives the same order, so four more chats of this login are added by hand.
        await rows("INSERT INTO conversations (id, tms_key_hash, awb, reason_code, state, is_test, "
                   "created_role, created_session) SELECT gen_random_uuid(), tms_key_hash, awb || n, "
                   "reason_code, state, true, created_role, created_session "
                   "FROM conversations, generate_series(1, 4) n WHERE test_key IS NOT NULL")
        assert (await test_chat(web, demo)).status_code == 429

    console(scenario)


def write(action, state, decision=1, day="2026-12-28"):
    payload = {"date": day, "slot": "evening"} if action == "reattempt" else {}
    return {"action": action, "status": state, "decision_number": decision, "payload": payload}


@pytest.mark.parametrize("opted_out, made, line", [
    (False, [], "Nothing booked yet"),
    (False, [write("reattempt", "confirmed")], "Booked for Mon 28 Dec, evening. Saved in TMS"),
    (False, [write("rto", "confirmed")], "Return saved in TMS"),
    (True, [write("opt_out", "confirmed")], "Opted out"),
    (True, [write("opt_out", "unknown")], "Opted out. Not yet saved in the TMS"),
    (False, [write("address_update", "confirmed")], "Address change saved in TMS. Nothing booked yet"),
    (False, [write("reattempt", "confirmed"), write("reattempt", "not_sent", 2, "2026-12-29")],
     "Booked for Mon 28 Dec, evening. Saved in TMS. A newer change is not saved yet"),
    (False, [write("reattempt", "rejected")], "Nothing booked. The TMS refused the last change")])
def test_the_outcome_line(opted_out, made, line):
    assert status.outcome(opted_out, made) == line
