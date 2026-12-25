"""Complaints about our service: apologise for that thing, ask what is still needed."""

import pytest

from app.agent import complaints
from app.api import status
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import empty_database, rows, run, say, server, start  # noqa: F401
from test_ops import PASSWORDS, log_in


def chat_with(scenario, *, reason="CUSTOMER_NOT_REACHABLE", **options):
    async def wrapped():
        fake = fake_for(reason)
        async with server(fake, **options) as web:
            chat = (await start(web))["conversation_id"]

            async def said(text):
                return await say(web, chat, text)

            await scenario(web, fake, said)

    run(wrapped())


async def row():
    return (await rows("SELECT * FROM conversations"))[0]


@pytest.mark.parametrize("text, sorry, dispute", [
    ("delivery boy ne call hi nahi kiya, bahut bekar service hai", "call nahi aaya", "nobody_called"),
    ("nobody came, worst service ever", "nobody reached you", "nobody_came"),
    ("बहुत खराब सर्विस है, कोई आया ही नहीं", "कोई नहीं पहुँचा", "nobody_came"),
    ("யாரும் வரல, மோசமான சர்வீஸ்", "யாரும் வரவில்லை", "nobody_came"),
    ("no one called me", "did not get a call", "nobody_called"),
    ("kal koi nahi aaya", "nahi pahuncha", "nobody_came"),
    ("nobody came today", "nobody reached you", "nobody_came"),
])
def test_a_service_complaint_is_answered_and_the_chat_stays_open(text, sorry, dispute):
    # An AI that would turn anything into a return: it must not even be asked.
    gemini = FakeGemini({"action": "rto"})

    async def scenario(web, fake, said):
        reply = await said(text)
        chat = await row()
        assert sorry in reply, reply
        assert chat["state"] == "waiting_for_customer" and chat["dispute"] == dispute
        assert chat["ops_label"] == "Customer disputes the reason"
        assert chat["draft_action"] is None and chat["draft_date"] is None
        assert gemini.sent == [] and fake.posts() == []

    chat_with(scenario, ai=gemini.reader())


@pytest.mark.parametrize("text", ["I never refused it", "maine mana nahi kiya tha",
                                  "nahi, maine mana nahi kiya"])
def test_never_refused_asks_whether_they_want_it(text):
    async def scenario(web, fake, said):
        reply = await said(text)
        chat = await row()
        assert chat["dispute"] == "never_refused" and chat["draft_action"] != "rto", reply
        assert chat["state"] in ("waiting_for_customer", "collecting_details")
        assert fake.posts() == []

    chat_with(scenario, reason="CUSTOMER_REFUSED")


def test_insults_alone_still_close_politely():
    async def scenario(web, fake, said):
        await said("you people are useless")
        chat = await row()
        assert (chat["state"], chat["ops_label"], chat["dispute"]) == \
            ("needs_ops", "Closed politely", None)

    chat_with(scenario)


@pytest.mark.parametrize("text", ["parcel mil gaya hai", "already received it",
                                  "पार्सल मिल गया है", "பார்சல் கிடைத்துவிட்டது"])
def test_already_delivered_goes_to_the_team_with_no_slot_offered(text):
    async def scenario(web, fake, said):
        reply = await said(text)
        chat = await row()
        assert (chat["state"], chat["ops_label"]) == ("needs_ops", "Customer says it was delivered")
        assert not any(word in reply.lower() for word in ("slot", "return", "morning", "subah"))
        assert fake.posts() == []

    chat_with(scenario)


def test_damaged_is_flagged_with_no_refund_promise():
    async def scenario(web, fake, said):
        reply = await said("the product is damaged, I want a refund")
        chat = await row()
        assert chat["ops_label"] == "Product reported damaged"
        assert "cannot offer" in reply or "not something I can give" in reply
        assert "arrange a return" not in reply
        await said("delivery boy was very rude")
        assert (await row())["ops_label"] == "Rudeness reported"

    chat_with(scenario)


def test_a_complaint_with_a_day_still_reaches_the_confirmation_and_the_booking_settles_it():
    async def scenario(web, fake, said):
        reply = await said("nobody came, send it tomorrow evening")
        assert "evening" in reply and "Thu 24 Dec" in reply, reply
        assert "booked" in await said("yes")
        chat = await row()
        assert (chat["state"], chat["ops_label"], chat["dispute"]) == ("resolved", None, "nobody_came")
        listed = (await web.get("/api/ops/chats", headers=await log_in(web))).json()
        assert not listed["chats"][0]["attention"]

    chat_with(scenario, passwords=PASSWORDS)


def test_a_booking_after_a_polite_close_clears_the_flag():
    async def scenario(web, fake, said):
        await said("you people are useless")
        await said("tomorrow evening")
        await said("yes")
        chat = await row()
        assert (chat["state"], chat["ops_label"]) == ("resolved", None)

    chat_with(scenario)


def test_an_address_chat_does_not_take_a_complaint_for_an_address():
    async def scenario(web, fake, said):
        await said("delivery boy ne call hi nahi kiya")
        chat = await row()
        assert chat["draft_house"] is None and chat["draft_landmark"] is None

    chat_with(scenario, reason="ADDRESS_ISSUE")


def test_words_that_only_look_like_complaints():
    for text in ("Sorry I missed the call. Please come tomorrow evening.", "parcel nahi mila",
                 "I have not received it", "I haven't received it yet", "I received a call",
                 "bas call kr lena", "call mat karna, kal bhej do", "I was not at home",
                 "please call me before you come", "अभी तक नहीं मिला", "ok, I got it",
                 "I'll pay when it is delivered", "call me before it is delivered",
                 "I have not already received it", "has it already been delivered?",
                 "jab parcel mil gaya tab paise dunga", "parcel mil gaya kya?",
                 "agar parcel mil gaya to bata dunga", "पार्सल मिल गया क्या?",
                 "जब पार्सल मिल गया तब"):
        assert complaints.find(text) == complaints.Complaint((), text), text


def test_each_label_says_what_to_do():
    for label in ("Customer says it was delivered", "Product reported damaged",
                  "Rudeness reported", "Customer disputes the reason"):
        chat = {"ops_label": label, "state": "needs_ops", "owner": "agent", "opted_out_at": None,
                "taken_over_by": None, "idle": False}
        assert "could not finish" not in status.why(chat, [])


def test_a_yes_with_a_complaint_still_books_once():
    async def scenario(web, fake, said):
        await said("kal shaam ko")
        reply = await said("haan, par pichli baar koi nahi aaya")
        assert len(fake.posts()) == 1, reply
        assert (await row())["state"] == "resolved"

    chat_with(scenario)


def test_a_complaint_does_not_bring_back_a_day_they_argued_against():
    async def scenario(web, fake, said):
        reply = await said("nobody came, kal office jaana hai, saturday theek rahega")
        assert "Thu 24" not in reply and fake.posts() == [], reply
        await said("shaam")
        await said("haan")
        assert all(body["date"] != "2026-12-24" for _, body in fake.bookings)

    chat_with(scenario, ai=FakeGemini(status=500).reader())
