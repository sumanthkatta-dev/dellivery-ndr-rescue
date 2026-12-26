"""The chat found on the live link on 25 Dec, 9:21 PM: a booked delivery, a change we cannot
make, then a request for a person."""

from datetime import datetime

import pytest

from app.agent.dates import IST
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import booked, empty_database, rows, run, say, server, start  # noqa: F401
from test_ops import PASSWORDS, log_in

FRIDAY_NIGHT = datetime(2026, 12, 25, 21, 21, tzinfo=IST)  # Tuesday the 29th is 4 days ahead
MONDAY = ("2026-12-28", "evening")


def friday(scenario, **options):
    async def wrapped():
        fake = fake_for()
        async with server(fake, now=FRIDAY_NIGHT, **options) as web:
            chat = (await start(web))["conversation_id"]

            async def said(text):
                return await say(web, chat, text)

            await scenario(web, fake, said, chat)

    run(wrapped())


async def state():
    return (await rows("SELECT state FROM conversations"))[0]["state"]


@pytest.mark.parametrize("book, yes, tuesday, person, expect", [
    ("monday evening", "yes", "actually tuesday", "can I talk to a person?",
     ("still booked for Mon 28 Dec, evening", "3 days ahead", "Tue 29 Dec", "Sat 26 Dec")),
    ("somvar shaam ko bhejo", "haan", "actually mangalvar", "kisi insaan se baat kar sakta hoon?",
     ("abhi bhi", "3 din", "Iske badle")),
])
def test_the_live_chat(book, yes, tuesday, person, expect):
    async def scenario(web, fake, said, chat):
        await said(book)
        await said(yes)
        assert booked(fake) == [MONDAY] and await state() == "resolved"

        refused = await said(tuesday)
        assert all(part in refused for part in expect), refused
        assert await state() == "resolved"

        asked = await said(person)
        assert ("still booked" in asked or "abhi bhi" in asked), asked
        assert "subah, dopahar" not in asked and "morning, afternoon" not in asked
        assert await state() == "resolved"

        await said("hello")
        assert await state() == "resolved" and booked(fake) == [MONDAY]

    friday(scenario)


def test_yes_to_the_offered_day_is_confirmed_before_it_is_booked():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        await said("actually tuesday")
        asked = await said("yes")
        assert "Sat 26 Dec" in asked and "evening" in asked and booked(fake) == [MONDAY]
        await said("yes")
        assert booked(fake) == [MONDAY, ("2026-12-26", "evening")]

    friday(scenario)


def test_no_to_the_offer_keeps_the_booking():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        await said("actually tuesday")
        assert "still booked for Mon 28 Dec" in await said("no")
        assert await state() == "resolved" and booked(fake) == [MONDAY]

    friday(scenario)


@pytest.mark.parametrize("asked, reason", [
    ("make it sunday", "on Sundays"), ("today evening instead", "slots are over"),
    ("31 dec", "3 days ahead"), ("actually agle hafte", "3 days ahead")])
def test_the_real_reason_is_given(asked, reason):
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        reply = await said(asked)
        assert reason in reply and "still booked" in reply, reply
        assert await state() == "resolved"

    friday(scenario)


def test_asking_for_the_booked_day_again_is_not_a_new_choice():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        assert "already booked" in await said("monday evening")
        assert await state() == "resolved"

    friday(scenario)


def test_with_nothing_booked_a_far_day_says_why():
    async def scenario(web, fake, said, chat):
        reply = await said("tuesday evening")
        assert "3 days ahead" in reply and fake.posts() == []

    friday(scenario)


def test_a_change_the_tms_refuses_leaves_the_chat_resolved():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        await said("saturday")
        fake.post_faults = ["422"]
        reply = await said("yes")
        assert "still booked for Mon 28 Dec" in reply, reply
        assert await state() == "resolved"
        listed = (await web.get("/api/ops/chats", headers=await log_in(web))).json()
        assert listed["chats"][0]["attention"]  # a person still hears of the refusal

    friday(scenario, passwords=PASSWORDS)


@pytest.mark.parametrize("book_first", [True, False])
def test_after_a_hand_back_an_unanswered_customer_hears_once(book_first):
    async def scenario(web, fake, said, chat):
        if book_first:
            await said("monday evening")
            await said("yes")
        headers = await log_in(web)
        await web.post(f"/api/ops/chats/{chat}/takeover", headers=headers)
        await said("tomorrow morning")
        before = len(fake.posts())
        await web.post(f"/api/ops/chats/{chat}/return", headers=headers)
        [message] = [r["text"] for r in
                     await rows("SELECT text FROM messages WHERE author = 'unprompted'")]
        assert ("still booked" if book_first else "day and slot") in message, message
        assert len(fake.posts()) == before
        assert await state() == ("resolved" if book_first else "collecting_details")
        assert message in await said("ok")  # an eval caller gets it with the next reply

    friday(scenario, passwords=PASSWORDS)


@pytest.mark.parametrize("asked", ["actually agle hafte", "actually tuesday"])
def test_the_reason_is_still_given_when_the_ai_does_not_answer(asked):
    """Found on the live link: Gemini timed out and the reply only repeated the booking."""
    gemini = FakeGemini(status=500)

    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        reply = await said(asked)
        assert "3 days ahead" in reply and "still booked" in reply, reply
        assert await state() == "resolved" and booked(fake) == [MONDAY]

    friday(scenario, ai=gemini.reader())


def test_opening_the_order_again_does_not_book_it_twice():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        assert (await start(web))["conversation_id"] == chat  # lost the chat, opens it again
        assert "already booked" in await said("monday evening")
        assert booked(fake) == [MONDAY] and len(fake.posts()) == 1

    friday(scenario)


def test_opening_the_order_again_and_changing_the_day_keeps_only_the_new_one():
    async def scenario(web, fake, said, chat):
        await said("monday evening")
        await said("yes")
        assert (await start(web))["conversation_id"] == chat
        await said("saturday evening")
        await said("yes")
        assert booked(fake) == [MONDAY, ("2026-12-26", "evening")]
        assert fake.shipment["next_attempt"] == {"date": "2026-12-26", "slot": "evening"}
        decisions = await rows("SELECT decision_number FROM tms_writes ORDER BY id")
        assert [r["decision_number"] for r in decisions] == [1, 2]

    friday(scenario)
