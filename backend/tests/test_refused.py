"""A slot or day the customer has ruled out is never offered to them again."""

from datetime import date, datetime

import pytest

from app.agent.dates import IST
from app.agent.later import later
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import booked, empty_database, rows, run, say, server, start  # noqa: F401
from test_ops import PASSWORDS, log_in

WEDNESDAY = date(2026, 12, 23)
LIVE = "haan chahiye, monday dopahar ke baad koi bhi time"  # Thursday: Monday is 4 days ahead
AFTERNOON = ("afternoon", "dopahar", "दोपहर", "மதியம்")


def chat_with(scenario, **options):
    async def wrapped():
        fake = fake_for()
        async with server(fake, **options) as web:
            chat = (await start(web))["conversation_id"]

            async def said(text):
                return await say(web, chat, text)

            await scenario(web, fake, said)

    run(wrapped())


@pytest.mark.parametrize("text, slots", [
    ("after lunch", {"morning", "afternoon"}), ("after 2", {"morning", "afternoon"}),
    ("after 2pm please", {"morning", "afternoon"}), ("2 baje ke baad", {"morning", "afternoon"}),
    ("dopahar ke baad", {"morning", "afternoon"}), ("लंच के बाद", {"morning", "afternoon"}),
    ("दोपहर के बाद", {"morning", "afternoon"}), ("2 बजे के बाद", {"morning", "afternoon"}),
    ("மதியத்துக்கு அப்புறம்", {"morning", "afternoon"}), ("2 மணிக்கு மேல்", {"morning", "afternoon"}),
    ("after 12", {"morning"}), ("after 5", {"morning", "afternoon"}),
    ("subah ke baad", {"morning"}),
])
def test_after_x_rules_out_what_starts_before_it(text, slots):
    _, refused, _, only = later(text, WEDNESDAY)
    assert refused == slots, text
    assert only == ("evening" if len(slots) == 2 else None)


@pytest.mark.parametrize("text", [
    "dopahar ke baad mat aana", "not after 2", "don't come after lunch",
    "दोपहर के बाद मत आना", "மதியத்துக்கு அப்புறம் வேண்டாம்"])
def test_do_not_come_after_x_offers_nothing_later(text):
    _, refused, _, only = later(text, WEDNESDAY)
    assert "evening" in refused and only is None, text


def test_after_a_day_and_words_that_are_not_a_time():
    for text in ("kal ke baad", "कल के बाद", "after tomorrow", "நாளைக்கு அப்புறம்"):
        assert later(text, WEDNESDAY)[2] == {WEDNESDAY, date(2026, 12, 24)}, text
    for text in ("day after tomorrow evening", "I will be back after 2 days", "after my exam",
                 "Sorry I missed the call. Please come day after tomorrow morning."):
        assert later(text, WEDNESDAY) == (text, frozenset(), frozenset(), None), text


@pytest.mark.parametrize("text", [
    "haan chahiye, saturday dopahar ke baad koi bhi time", "saturday after lunch",
    "शनिवार 2 बजे के बाद", "சனிக்கிழமை மதியத்துக்கு அப்புறம்"])
@pytest.mark.parametrize("answer", [None, {"slot": "afternoon", "day": "2026-12-26"}])
def test_after_lunch_offers_that_evening_and_books_only_on_yes(text, answer):
    ai = {} if answer is None else {"ai": FakeGemini(answer).reader()}

    async def scenario(web, fake, said):
        reply = await said(text)
        assert not any(word in reply.lower() for word in AFTERNOON), reply
        assert "26 Dec" in reply or "26" in reply, reply
        assert fake.posts() == []
        await said("yes")
        assert booked(fake) == [("2026-12-26", "evening")]

    chat_with(scenario, **ai)


@pytest.mark.parametrize("ai", [None, FakeGemini({"slot": "afternoon"}), FakeGemini(status=500)])
def test_the_live_sentence_never_lists_the_afternoon_again(ai):
    options = {} if ai is None else {"ai": ai.reader()}

    async def scenario(web, fake, said):
        for text in (LIVE, "hmm pata nahi", "kal"):
            reply = await said(text)
            assert "dopahar" not in reply.lower() and "subah" not in reply.lower(), reply
        assert fake.posts() == []

    chat_with(scenario, **options)


def test_a_refused_day_is_not_listed_again():
    async def scenario(web, fake, said):
        assert "Thu 24" not in await said("kal nahi")
        for text in ("evening", "kuch samajh nahi aaya"):
            assert "Thu 24" not in await said(text)

    chat_with(scenario)


def test_a_yes_that_also_says_after_five_books_the_evening():
    async def scenario(web, fake, said):
        await said("tomorrow evening")
        await said("haan, 5 baje ke baad")
        assert booked(fake) == [("2026-12-24", "evening")]

    chat_with(scenario)


def test_after_lunch_on_a_booked_evening_is_not_a_new_choice():
    async def scenario(web, fake, said):
        await said("tomorrow evening")
        await said("yes")
        reply = await said("dopahar ke baad")
        assert "book" in reply.lower() and len(fake.posts()) == 1, reply
        assert (await rows("SELECT state FROM conversations"))[0]["state"] == "resolved"

    chat_with(scenario)


def test_naming_it_again_takes_it_off_the_list():
    async def scenario(web, fake, said):
        await said("after lunch")
        assert "afternoon" in await said("actually tomorrow afternoon")

    chat_with(scenario)


def test_the_complaint_is_shown_under_the_message():
    async def scenario(web, fake, said):
        await said("delivery boy ne call hi nahi kiya")
        headers = await log_in(web)
        listed = (await web.get("/api/ops/chats", headers=headers)).json()["chats"][0]
        messages = (await web.get(f"/api/ops/chats/{listed['id']}", headers=headers)).json()["messages"]
        assert [m["understood"] for m in messages if m["sender"] == "customer"] == [
            {"complaint": ["no_call"]}]

    chat_with(scenario, passwords=PASSWORDS)


def test_test_chats_are_counted_by_default_for_the_demo_login_only():
    async def scenario(web, fake, said):
        for password, expected in (("demo", True), ("ops", False)):
            headers = await log_in(web, PASSWORDS[password])
            found = (await web.get("/api/ops/numbers", headers=headers)).json()
            assert found["include_tests"] is expected

    chat_with(scenario, passwords=PASSWORDS)


@pytest.mark.parametrize("answer", [None, {"slot": "afternoon", "day": "2026-12-28"}, "failed"])
def test_the_live_sentence_on_a_friday_night(answer):
    options = {} if answer is None else {"ai": (FakeGemini(status=500) if answer == "failed"
                                                else FakeGemini(answer)).reader()}

    async def scenario(web, fake, said):
        reply = await said(LIVE)
        assert "dopahar" not in reply.lower() and "subah" not in reply.lower(), reply
        assert fake.posts() == []
        if answer != "failed":  # with no AI answer we only ask; otherwise offer Monday evening
            assert "Mon 28 Dec" in reply and "shaam" in reply, reply
            await said("haan")
            assert booked(fake) == [("2026-12-28", "evening")]

    chat_with(scenario, now=datetime(2026, 12, 25, 22, 48, tzinfo=IST), **options)


def test_the_open_days_answer_leaves_out_what_they_refused():
    async def scenario(web, fake, said):
        await said("after lunch")
        reply = (await said("which days can you deliver?")).lower()
        assert "evening" in reply and "afternoon" not in reply and "morning" not in reply, reply

    chat_with(scenario)


@pytest.mark.parametrize("ai", [None, FakeGemini(status=500)])
@pytest.mark.parametrize("text", [
    "I won't be available after 2", "I won't be at home after 2", "I'm busy after 5",
    "2 baje ke baad main ghar par nahi rahunga", "after 2-3 days", "after 2 or 3 days",
    "after 1 jan", "after 5 jan", "after 2, I will not be home", "दोपहर के बाद मैं घर पर बिल्कुल नहीं रहूँगा",
    "மதியத்துக்கு அப்புறம் நான் வீட்டில் இருக்க மாட்டேன்"])
def test_being_away_or_a_date_never_offers_the_evening(text, ai):
    options = {} if ai is None else {"ai": ai.reader()}

    async def scenario(web, fake, said):
        for message in (text, "yes"):
            reply = (await said(message)).lower()
            assert not any(word in reply and "?" in reply and ("26" in reply or "24" in reply)
                           for word in ("evening", "shaam", "शाम", "மாலை")), reply
        assert fake.posts() == []
        draft = (await rows("SELECT draft_slot FROM conversations"))[0]["draft_slot"]
        assert draft != "evening", reply

    chat_with(scenario, **options)


def test_an_unclear_not_chooses_no_slot():
    assert later("don't come in the morning come after 5", WEDNESDAY)[3] is None
    assert later("kal nahi parso dopahar ke baad", WEDNESDAY)[3] is None
    for text in ("no, after 5", "haan, 5 baje ke baad", "no problem, after 5"):
        assert later(text, WEDNESDAY)[3] == "evening", text


def test_a_date_after_is_told_it_is_too_far():
    async def scenario(web, fake, said):
        assert "3 days ahead" in await said("after 5 jan")

    chat_with(scenario)
