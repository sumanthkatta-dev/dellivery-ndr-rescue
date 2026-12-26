"""Found live: a clear Hinglish, Hindi or Tamil yes to "Is that right?" was not read as one,
because every word had to be known. The AI is off here unless a test gives a fake one."""

from datetime import datetime

import pytest

from app.agent.dates import IST
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import booked, empty_database, run, say, server, start  # noqa: F401

FRIDAY_NIGHT = datetime(2026, 12, 25, 21, 21, tzinfo=IST)
SATURDAY = datetime(2026, 12, 26, 18, 0, tzinfo=IST)  # Monday and Tuesday can both be booked
MONDAY = ("2026-12-28", "evening")
TUESDAY = ("2026-12-29", "evening")

MUST_CONFIRM = [
    "haan book kar do", "haan book kardio bhai", "book kar do", "book kardo", "kar do",
    "kardo bhai", "haa kr do", "ha krdo", "thik hai krdo", "ok book kardo", "theek hai book karo",
    "lock kar do", "haan lock kar do", "haan final karo", "haan confirm karo", "haan done",
    "haan chalega", "chalega", "haan wahi", "haan yahi sahi hai", "perfect", "हाँ बुक कर दो",
    "कर दो", "बुक कर दीजिए", "ஆமா புக் பண்ணுங்க", "புக் பண்ணுங்க", "ஆமாம் செய்யுங்க"]
MUST_NOT = [
    "hmm", "kya kar do", "book kar do?", "mat karo", "book mat karo", "kar do nahi", "haan nahi",
    "haan par monday", "haan lekin subah", "haan baad mein", "ok but later", "haan kal",
    "haan wapas kar do", "return kar do", "cancel kar do"]
# Send words, and a command beside a word that is not agreement.
NEVER_ALONE = ["bhej do", "bhejo", "bhej dijiye", "அனுப்புங்க", "call kar do", "do", "kar do 👎"]


def talk(scenario, *, now=FRIDAY_NIGHT, reason="CUSTOMER_NOT_REACHABLE", ai=None):
    async def wrapped():
        fake = fake_for(reason)
        async with server(fake, now=now, ai=ai) as web:
            chat = (await start(web))["conversation_id"]

            async def said(text):
                return await say(web, chat, text)

            await scenario(fake, said)

    run(wrapped())


def writes(fake):
    return [action for action, _ in fake.bookings]


def answer(text, *, ai=None):
    """The bookings after we asked "Mon 28 Dec, evening. Is that right?" and they sent text."""
    seen = []

    async def scenario(fake, said):
        assert "Is that right" in await said("monday evening")
        await said(text)
        seen.extend(booked(fake))

    talk(scenario, ai=ai)
    return seen


@pytest.mark.parametrize("text", MUST_CONFIRM)
def test_a_clear_yes_books(text):
    assert answer(text) == [MONDAY]


@pytest.mark.parametrize("text", MUST_NOT + NEVER_ALONE)
def test_this_is_not_a_yes(text):
    assert answer(text) == []


@pytest.mark.parametrize("text", MUST_NOT + NEVER_ALONE)
def test_this_is_not_a_yes_even_if_the_ai_says_it_is(text):
    assert answer(text, ai=FakeGemini({"answer": "yes"}).reader()) == []


@pytest.mark.parametrize("text", ["kar do", "book kar do", "haan book kar do", "chalega"])
def test_a_command_alone_never_confirms_a_return(text):
    async def scenario(fake, said):
        assert "?" in await said("please return it")
        await said(text)
        assert fake.posts() == []

    talk(scenario)


def test_a_return_is_still_confirmed_by_a_real_yes():
    async def scenario(fake, said):
        await said("please return it")
        await said("haan kar do")
        assert writes(fake) == ["rto"]

    talk(scenario)


@pytest.mark.parametrize("text", ["kar do", "haan book kardio bhai"])
def test_a_command_confirms_online_payment(text):
    async def scenario(fake, said):
        assert "?" in await said("I will pay online")
        await said(text)
        assert writes(fake) == ["payment-mode"]

    talk(scenario, reason="COD_NOT_READY")


@pytest.mark.parametrize("text", ["kar do", "haan book kardio bhai"])
def test_a_command_confirms_a_new_address(text):
    async def scenario(fake, said):
        assert "?" in await said("12 Test Lane, near Test Gate, 400050")
        await said(text)
        assert writes(fake) == ["address"]

    talk(scenario, reason="ADDRESS_ISSUE")


def test_a_command_is_nothing_new_when_we_are_not_asking_for_a_yes():
    async def scenario(fake, said):
        await said("book kar do")  # the first message
        assert fake.posts() == []
        await said("monday evening")
        await said("yes")
        await said("actually tuesday")  # "Want Sat instead?"
        assert "Is that right" not in await said("kar do")
        assert booked(fake) == [MONDAY]

    talk(scenario)


@pytest.mark.parametrize("gemini, expected", [
    (FakeGemini({"answer": "yes"}), [MONDAY]), (FakeGemini({"answer": "no"}), []),
    (FakeGemini({"answer": "none"}), []), (FakeGemini(status=500), []), (None, []),
    (FakeGemini({"answer": "yes", "depends": True}), []),
    (FakeGemini({"answer": "yes", "day": "2026-12-26"}), []),
    (FakeGemini({"answer": "yes", "request": "return_order"}), [])])
def test_a_typo_needs_the_ai_to_say_yes_too(gemini, expected):
    assert answer("ha akr", ai=gemini and gemini.reader()) == expected


def test_a_yes_only_the_ai_heard_writes_nothing():
    assert answer("akr", ai=FakeGemini({"answer": "yes"}).reader()) == []


def test_the_live_chat_changes_monday_to_tuesday():
    # Two days are named, and code never picks between them: the AI reads that one message.
    gemini = FakeGemini({"day": "2026-12-29", "rejected_days": ["2026-12-28"]})

    async def scenario(fake, said):
        await said("monday")
        await said("shaam")
        await said("haan")
        assert booked(fake) == [MONDAY]
        asked = await said("ni yaar mon ko kuch meeting h so tuesday ko kardega")
        assert "Tue 29 Dec" in asked and booked(fake) == [MONDAY], asked
        calls = len(gemini.sent)
        await said("haan book kardio bhai")
        assert booked(fake) == [MONDAY, TUESDAY] and len(gemini.sent) == calls
        assert fake.shipment["next_attempt"] == {"date": "2026-12-29", "slot": "evening"}

    talk(scenario, now=SATURDAY, ai=gemini.reader())
