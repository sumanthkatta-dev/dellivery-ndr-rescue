"""Found live: the agent asked for a day and slot again and again, and felt like a robot."""

import pytest

from app.agent.local_reader import stop_asking
from test_ai import FakeGemini
from test_chat_flow import HOME, fake_for
from test_eval_flow import (booked, empty_database, run, say, server, start,  # noqa: F401
                            statuses)
from test_spoken_yes import MONDAY, talk, writes
from test_takeover import act, console, test_chat

WHEN = ("which day", "which slot", "day and slot", "tell me a day", "pick a ", "new slot",
        "new day", "kaunsa din", "slot", "din ")
TEAM = "our team"
TEAM_HINGLISH = "team"
MAT = "baar baar mat pucho"
PHRASES = ["dont ask again", "don't ask again", "don’t ask me again", "do not ask me again",
           "stop asking", "mat pucho", "mat puchho", "mat poocho", MAT, "bar bar mat puchiye",
           "मत पूछो", "बार बार मत पूछिए", "கேட்காதீங்க", "மீண்டும் கேட்காதீர்கள்"]
NOT_PHRASES = ["guard se mat pucho", "dont ask my neighbour", "padosi se mat poochna"]


def asks(reply: str) -> bool:
    return any(words in reply.lower() for words in WHEN)


@pytest.mark.parametrize("reason", ["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"])
def test_asked_twice_then_only_answers(reason):
    async def scenario(fake, said):  # the opening asked too, and does not count
        assert asks(await said("why did it fail?"))
        assert asks(await said("who are you?"))
        for text in ("why did it fail?", "who are you?", "how much do I pay?"):
            reply = await said(text)
            assert reply and not asks(reply) and TEAM not in reply.lower()
        reply = await said("hmm")
        assert TEAM in reply.lower() and not asks(reply) and writes(fake) == []

    talk(scenario, reason=reason)


@pytest.mark.parametrize("text", ["ok", "mujhe chahiye"])
def test_no_third_question(text):
    async def scenario(fake, said):
        replies = [await said(text) for _ in range(3)]
        assert sum(asks(reply) for reply in replies) <= 2 and TEAM_HINGLISH in replies[-1].lower()

    talk(scenario)


@pytest.mark.parametrize("progress", ["monday", "evening", "kal ya parso", "sunday"])
def test_progress_starts_the_count_again(progress):
    async def scenario(fake, said):
        await said("why did it fail?")
        await said("who are you?")
        await said(progress)
        assert asks(await said("why did it fail?"))

    talk(scenario)


@pytest.mark.parametrize("text", PHRASES)
def test_dont_ask_again_goes_to_the_team_at_once(text):
    async def scenario(fake, said):
        reply = await said(text)
        assert not asks(reply) and "?" not in reply and writes(fake) == []
        assert not asks(await said("why did it fail?"))

    talk(scenario)


@pytest.mark.parametrize("text", NOT_PHRASES)
def test_not_a_request_to_stop_asking(text):
    async def scenario(fake, said):
        await said(text)
        assert asks(await said("why did it fail?"))

    talk(scenario)


def test_a_day_given_later_is_helped_as_normal():
    async def scenario(fake, said):
        await said("stop asking")
        assert "slot" in (await said("monday")).lower()
        assert "Is that right" in await said("evening")
        await said("yes")
        assert booked(fake) == [MONDAY]

    talk(scenario)


def test_the_day_in_the_same_message_still_goes_to_the_team():
    async def scenario(fake, said):
        assert TEAM_HINGLISH in (await said("monday, mat pucho")).lower()
        assert writes(fake) == []

    talk(scenario)


def test_an_address_after_dont_ask_is_saved_and_not_asked_for_a_slot():
    async def scenario(fake, said):
        await said("stop asking")
        await said(HOME)
        reply = await said("yes")
        assert writes(fake) == ["address"] and "address" in reply.lower()
        assert TEAM in reply.lower() and not asks(reply)

    talk(scenario, reason="ADDRESS_ISSUE")


def test_confirm_questions_are_unchanged():
    async def scenario(fake, said):
        await said("monday evening")
        for _ in range(2):
            assert "Mon 28 Dec" in await said("why did it fail?")

    talk(scenario)


def test_address_questions_are_unchanged():
    async def scenario(fake, said):
        for _ in range(3):
            assert "pincode" in (await said("why do you need my address?")).lower()

    talk(scenario, reason="ADDRESS_ISSUE")


@pytest.mark.parametrize("first", [["why did it fail?", "who are you?"], ["mat pucho"]])
def test_return_to_agent_resets_nothing_and_sends_no_reminder(first):
    async def scenario(web, fake, headers):
        chat = (await test_chat(web, headers)).json()["id"]

        async def said(text):
            response = await web.post(f"/api/ops/chats/{chat}/customer", headers=headers,
                                      json={"text": text})
            assert response.status_code == 200, response.text
            return (await opened_texts(web, headers, chat))[-1]

        for text in first:
            await said(text)
        await act(web, headers, chat, "takeover")
        await said("hello?")
        before = await opened_texts(web, headers, chat)
        await act(web, headers, chat, "return")
        assert await opened_texts(web, headers, chat) == before
        assert not asks(await said("why did it fail?"))

    console(scenario)


async def opened_texts(web, headers, chat):
    detail = (await web.get(f"/api/ops/chats/{chat}", headers=headers)).json()
    return [message["text"] for message in detail["messages"]]


@pytest.mark.parametrize("text", ["mujhse mat pucho", "mujh se mat pucho", "मुझसे मत पूछो",
                                  "pucho mat", "पूछो मत", "dont ask me"])
def test_more_ways_to_say_it(text):
    assert stop_asking(text)


@pytest.mark.parametrize("text", ["guard se mat pucho", "guard ko mat pucho", "guard se pucho mat",
                                  "गार्ड से मत पूछो", "dont ask me for the otp",
                                  "dont ask my neighbour", "mat bhejo"])
def test_about_someone_or_something_else(text):
    assert not stop_asking(text)


def test_after_two_asks_send_again_is_not_progress():
    async def scenario(fake, said):
        await said("why did it fail?")
        await said("who are you?")
        assert not asks(await said("phir se bhejo"))

    talk(scenario)


@pytest.mark.parametrize("first, again", [
    ("yes", "yes"), ("ok", "ok"), ("mujhe chahiye", "mujhe chahiye"), ("ok", "mujhe chahiye"),
    ("mujhe chahiye", "yes")])
def test_the_first_agreement_counts_once(first, again):
    async def scenario(fake, said):
        await said("why did it fail?")
        await said("who are you?")
        assert asks(await said(first))
        await said("why did it fail?")  # the second question since that agreement
        reply = await said(again)
        assert not asks(reply) and "team" in reply.lower()

    talk(scenario)


@pytest.mark.parametrize("ruled_out", ["kal nahi", "not in the evening"])
def test_ruling_out_something_new_counts_once(ruled_out):
    async def scenario(fake, said):
        await said("why did it fail?")
        await said("who are you?")
        assert asks(await said(ruled_out))
        await said("why did it fail?")
        assert not asks(await said("who are you?"))
        assert not asks(await said(ruled_out))

    talk(scenario)


def test_ruling_out_does_not_lift_dont_ask():
    async def scenario(fake, said):
        await said("mat pucho")
        await said("kal nahi")
        assert not asks(await said("why did it fail?"))

    talk(scenario)


@pytest.mark.parametrize("text", ["order cancel karo, slot mat pucho",
                                  "cancel the order and stop asking", "return kar do, mat pucho"])
def test_a_clear_return_with_dont_ask_is_confirmed(text):
    async def scenario(fake, said):
        reply = await said(text)
        assert "team" not in reply.lower() and "?" in reply and writes(fake) == []
        await said("haan")
        assert writes(fake) == ["rto"]
        assert not asks(await said("why did it fail?"))

    talk(scenario, ai=FakeGemini({"wants_order": True}).reader())


@pytest.mark.parametrize("text", ["monday evening, mat pucho", "stop asking, monday evening",
                                  "somvar shaam, baar baar mat pucho"])
def test_a_day_and_slot_with_dont_ask_are_confirmed(text):
    async def scenario(fake, said):
        assert "Mon 28 Dec" in await said(text)
        assert writes(fake) == []
        reply = await said("no")
        assert not asks(reply) and "team" in reply.lower()

    talk(scenario)


@pytest.mark.parametrize("text", ["evening, mat pucho", "cancel mat karo, mat pucho",
                                  "return nahi chahiye, stop asking", "ok mat pucho"])
def test_anything_less_clear_with_dont_ask_goes_to_the_team(text):
    async def scenario(fake, said):
        assert "team" in (await said(text)).lower() and writes(fake) == []

    talk(scenario)


def test_said_to_a_person_is_still_remembered():
    async def scenario(web, fake, headers):
        chat = (await test_chat(web, headers)).json()["id"]

        async def said(text):
            await web.post(f"/api/ops/chats/{chat}/customer", headers=headers, json={"text": text})
            return await opened_texts(web, headers, chat)

        await act(web, headers, chat, "takeover")
        before = await said("mat pucho")
        await act(web, headers, chat, "return")
        assert await opened_texts(web, headers, chat) == before
        assert not asks((await said("why did it fail?"))[-1])

    console(scenario)


def test_the_reminder_after_one_ask_goes_out_and_counts():
    async def scenario(web, fake, headers):
        chat = (await test_chat(web, headers)).json()["id"]

        async def said(text):
            await web.post(f"/api/ops/chats/{chat}/customer", headers=headers, json={"text": text})
            return (await opened_texts(web, headers, chat))[-1]

        assert asks(await said("why did it fail?"))
        await act(web, headers, chat, "takeover")
        await said("hello?")
        await act(web, headers, chat, "return")
        assert asks((await opened_texts(web, headers, chat))[-1])
        assert not asks(await said("why did it fail?"))

    console(scenario)


def test_no_discount_offers_no_new_day_after_dont_ask():
    async def scenario(fake, said):
        await said("mat pucho")
        reply = await said("discount do")
        assert "?" not in reply and reply

    talk(scenario)


def test_dont_ask_keeps_a_confirmed_booking_that_has_not_left():
    fake = fake_for()

    async def scenario():
        async with server(fake, total_timeout=0.3) as web:
            chat_id = (await start(web))["conversation_id"]
            await say(web, chat_id, "tomorrow evening")
            fake.post_faults = ["no-connect"] * 500
            await say(web, chat_id, "yes")
            await say(web, chat_id, "stop asking")
            fake.post_faults = []
            await web.chats.finish_due_writes()
        assert await statuses() == ["confirmed"]

    run(scenario())


def test_ruling_out_kal_after_a_day_was_given():
    async def scenario(fake, said):
        await said("monday")
        await said("why did it fail?")
        assert asks(await said("kal nahi"))
        await said("why did it fail?")
        assert not asks(await said("kal nahi"))

    talk(scenario)


@pytest.mark.parametrize("text", [
    "return ke baare mein mat pucho", "cancel ke baare me mat pucho", "stop asking about the return",
    "dont ask again about cancelling", "don't cancel the order, stop asking"])
def test_dont_ask_about_a_return_is_not_a_return(text):
    async def scenario(fake, said):
        assert "team" in (await said(text)).lower() and writes(fake) == []

    talk(scenario)


@pytest.mark.parametrize("text", ["order cancel karo, slot ke baare mein mat pucho",
                                  "cancel the order and stop asking about the slot"])
def test_a_return_with_dont_ask_about_the_slot(text):
    async def scenario(fake, said):
        reply = await said(text)
        assert "team" not in reply.lower() and "?" in reply
        await said("haan")
        assert writes(fake) == ["rto"]

    talk(scenario)
