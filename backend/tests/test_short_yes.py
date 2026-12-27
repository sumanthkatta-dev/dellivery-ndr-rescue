"""Found live: "tk he" to "Return it?" was not our yes, so the AI was asked. It heard "wants the
order", the return was dropped, and no return was ever saved."""

import pytest

from test_ai import FakeGemini
from test_chat_flow import HOME
from test_eval_flow import booked, empty_database  # noqa: F401
from test_spoken_yes import MONDAY, talk, writes

SHORT = ["ha", "haa", "hn", "tk", "tk he", "tk hai", "thik h", "Ha.", "tk he 👍"]
NOT_SHORT = ["ha ha", "ha?", "ha par...", "ha nahi"]
ASKS_WHEN = ("slot", "kaunsa din")  # in every Hinglish question for a day or a time
PERSON = "kisi insaan se baat kar sakta hoon?"


def heard_wants():
    return FakeGemini({"answer": "yes", "wants_order": True})


def asks_when(reply: str) -> bool:
    return any(words in reply.lower() for words in ASKS_WHEN)


def test_the_live_chat():
    async def scenario(fake, said):
        assert not asks_when(await said("cancel kar do"))
        for text in ("tk he", "cancel kar do", "ha"):
            assert not asks_when(await said(text))
        assert writes(fake) == ["rto"]

    talk(scenario, ai=heard_wants().reader())


def test_cancel_twice_then_ha_saves_one_return():
    async def scenario(fake, said):
        for text in ("cancel kar do", "cancel kar do"):
            assert not asks_when(await said(text))
        assert writes(fake) == []
        reply = await said("ha")
        assert writes(fake) == ["rto"] and "return" in reply.lower() and not asks_when(reply)

    talk(scenario, ai=heard_wants().reader())


@pytest.mark.parametrize("text", SHORT)
def test_a_short_yes_saves_a_return_without_the_ai(text):
    gemini = heard_wants()

    async def scenario(fake, said):
        await said("cancel kar do")
        await said(text)
        assert writes(fake) == ["rto"]

    talk(scenario, ai=gemini.reader())
    assert gemini.sent == []


@pytest.mark.parametrize("text", NOT_SHORT)
@pytest.mark.parametrize("ai", [None, {"answer": "yes", "wants_order": True}])
def test_not_a_short_yes(text, ai):
    async def scenario(fake, said):
        await said("cancel kar do")
        await said(text)
        assert writes(fake) == []

    talk(scenario, ai=ai and FakeGemini(ai).reader())


@pytest.mark.parametrize("text", ["ha", "tk he"])
def test_a_short_yes_to_a_day_and_slot_books_once(text):
    async def scenario(fake, said):
        assert "Sahi hai" in await said("monday shaam ko")
        await said(text)
        await said(text)
        assert booked(fake) == [MONDAY] and writes(fake) == ["reattempt"]

    talk(scenario, ai=heard_wants().reader())


@pytest.mark.parametrize("ai", [None, {"answer": "yes"}])
def test_laughter_does_not_book(ai):
    async def scenario(fake, said):
        await said("monday shaam ko")
        await said("ha ha")
        assert writes(fake) == []

    talk(scenario, ai=ai and FakeGemini(ai).reader())


@pytest.mark.parametrize("first, reason, action", [
    (["online payment karunga"], "COD_NOT_READY", "payment-mode"),
    ([HOME], "ADDRESS_ISSUE", "address")])
def test_a_short_yes_to_payment_and_address(first, reason, action):
    async def scenario(fake, said):
        for text in first:
            await said(text)
        await said("tk he")
        assert writes(fake) == [action]

    talk(scenario, reason=reason)


@pytest.mark.parametrize("text", ["ha", "tk he"])
@pytest.mark.parametrize("reason", ["CUSTOMER_NOT_REACHABLE", "CUSTOMER_REFUSED"])
@pytest.mark.parametrize("ai", [None, {"answer": "yes", "wants_order": True}])
def test_a_short_yes_nobody_asked_for_does_nothing(text, reason, ai):
    async def scenario(fake, said):
        await said(text)
        await said(text)
        assert fake.posts() == []

    talk(scenario, reason=reason, ai=ai and FakeGemini(ai).reader())


def test_a_yes_only_the_ai_heard_saves_no_return():
    gemini = FakeGemini({"answer": "yes"})

    async def scenario(fake, said):
        await said("cancel kar do")
        await said("arre suno zara")
        assert writes(fake) == []

    talk(scenario, ai=gemini.reader())
    assert gemini.sent


def test_wants_only_the_ai_heard_keeps_the_return_waiting():
    gemini = FakeGemini({"wants_order": True})

    async def scenario(fake, said):
        await said("cancel kar do")
        reply = await said("arre suno zara")
        assert "return" in reply.lower() or "parcel" in reply.lower()
        assert not asks_when(reply) and writes(fake) == []
        await said("haan")
        assert writes(fake) == ["rto"]

    talk(scenario, ai=gemini.reader())
    assert gemini.sent


def test_wants_in_their_own_words_still_drops_the_return():
    async def scenario(fake, said):
        await said("cancel kar do")
        assert asks_when(await said("mujhe chahiye"))
        await said("haan")
        assert writes(fake) == []

    talk(scenario, ai=heard_wants().reader())


@pytest.mark.parametrize("ai", [None, {"wants_order": True}])
@pytest.mark.parametrize("text", [PERSON, f"{PERSON} monday", f"koi nahi aaya. {PERSON}"])
def test_asking_for_a_person_is_not_answered_with_a_day_question(text, ai):
    async def scenario(fake, said):
        await said("kal nahi")
        reply = await said(text)
        assert "team" in reply and not asks_when(reply) and writes(fake) == []

    talk(scenario, ai=ai and FakeGemini(ai).reader())


def test_a_return_stays_waiting_after_asking_for_a_person():
    async def scenario(fake, said):
        await said("cancel kar do")
        reply = await said(PERSON)
        assert "team" in reply and "return" in reply.lower() and not asks_when(reply)
        assert writes(fake) == []
        await said("ha")
        assert writes(fake) == ["rto"]

    talk(scenario)


@pytest.mark.parametrize("text", ["ha, koi nahi aaya", "koi nahi aaya. ha", "tk he, koi nahi aaya"])
@pytest.mark.parametrize("ai", [None, {"answer": "yes", "wants_order": True}])
def test_a_short_yes_beside_a_complaint_is_not_the_whole_reply(text, ai):
    async def scenario(fake, said):
        await said("cancel kar do")
        await said(text)
        assert writes(fake) == []

    talk(scenario, ai=ai and FakeGemini(ai).reader())
