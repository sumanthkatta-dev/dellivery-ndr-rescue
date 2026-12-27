"""A day that cannot be booked: the reason once, then only what is open. The reply used to say
"not possible" and then "cannot book that day" as well."""

from datetime import date, datetime

import pytest

from app.agent.dates import IST
from app.agent.templates import phrase
from app.agent.texts import LINES, WORDS
from test_chat_flow import chat, column, fake_for
from test_eval_flow import empty_database  # noqa: F401

WEDNESDAY = datetime(2026, 12, 23, 10, 0, tzinfo=IST)  # open: Wed 23 to Sat 26
OPEN = [date(2026, 12, day) for day in (23, 24, 25, 26)]
FIVE_AHEAD = date(2026, 12, 28)
SLOTS = ("morning", "afternoon", "evening")

# language: (next week, the 28th, next week in the morning, the 28th in the morning)
ASKS = {
    "en": ("next week please", "28 dec please", "next week morning", "28 dec morning"),
    "hi": ("अगले हफ़्ते भेजिए", "28 तारीख को भेजिए", "अगले हफ़्ते सुबह", "28 तारीख सुबह"),
    "ta": ("அடுத்த வாரம் அனுப்புங்க", "28 தேதி அனுப்புங்க", "அடுத்த வாரம் காலை",
           "28 தேதி காலை"),
    "hinglish": ("agle hafte bhejo", "28 tarikh ko bhejo", "agle hafte subah",
                 "28 tarikh subah"),
}
# Refuses Thursday (tomorrow) and the evening, in an earlier message.
REFUSE = {"en": "not tomorrow, not in the evening", "hi": "कल नहीं, शाम को नहीं",
          "ta": "நாளை வேண்டாம், மாலை வேண்டாம்", "hinglish": "kal nahi, shaam ko nahi"}


def reason_for(language: str, asked_date: bool) -> str:
    name = "why_not_far" if asked_date else "why_not_far_date"
    return LINES[name][0][language].format(asked=phrase(FIVE_AHEAD, language))


def rest_of(reply: str, language: str, asked_date: bool) -> str:
    """What follows the reason, after checking the reason is there once and nothing repeats it."""
    reason = reason_for(language, asked_date)
    assert reply.count(reason) == 1, reply
    for line in LINES["bad_day"]:  # "cannot book that day", "not available", "can only book"
        assert max(line[language].split("{days}"), key=len).strip() not in reply, reply
    return reply.replace(reason, "")


def check_listed(rest: str, language: str, days: list, slots: tuple):
    for day in [*OPEN, date(2026, 12, 27), FIVE_AHEAD]:
        assert (phrase(day, language) in rest) == (day in days), (day, rest)
    for slot in SLOTS:
        assert (WORDS[slot][language] in rest) == (slot in slots), (slot, rest)


@pytest.mark.parametrize("language", ASKS)
@pytest.mark.parametrize("which", [0, 1], ids=["next-week", "28th"])
def test_without_a_slot(language, which):
    [_, reply] = chat(fake_for(), ASKS[language][which], now=WEDNESDAY)
    check_listed(rest_of(reply, language, which == 1), language, OPEN, SLOTS)
    assert column("state") == "collecting_details" and column("draft_date") is None


@pytest.mark.parametrize("language", ASKS)
@pytest.mark.parametrize("which", [2, 3], ids=["next-week", "28th"])
def test_with_a_slot(language, which):
    [_, reply] = chat(fake_for(), ASKS[language][which], now=WEDNESDAY)
    check_listed(rest_of(reply, language, which == 3), language, OPEN, ("morning",))
    assert column("draft_slot") == "morning" and column("draft_date") is None


@pytest.mark.parametrize("language", ASKS)
@pytest.mark.parametrize("which", [0, 1, 2, 3])
def test_with_a_refused_day_and_slot(language, which):
    fake = fake_for()
    [_, _, reply] = chat(fake, REFUSE[language], ASKS[language][which], now=WEDNESDAY)
    assert column("refused_days") == [date(2026, 12, 24)]
    assert column("refused_slots") == ["evening"]
    days = [OPEN[0], OPEN[2], OPEN[3]]
    slots = ("morning",) if which >= 2 else ("morning", "afternoon")
    check_listed(rest_of(reply, language, which % 2 == 1), language, days, slots)
    assert fake.posts() == []


def test_a_day_with_only_some_slots_left_says_so():
    [_, reply] = chat(fake_for(), "next week please",
                      now=WEDNESDAY.replace(hour=13))  # this morning has passed
    assert "Wed 23 Dec (afternoon or evening only)" in rest_of(reply, "en", False)


def test_a_day_they_argued_against_is_not_offered_back():
    replies = chat(fake_for(), "kal office jaana hai, parso theek rahega", "agle hafte bhejo",
                   now=WEDNESDAY)
    assert column("draft_not_date") == date(2026, 12, 24)
    assert "Thu 24" not in rest_of(replies[-1], "hinglish", False)


def test_asking_again_and_again_still_reaches_our_team():
    replies = chat(fake_for(), *["agle hafte bhejo"] * 8, now=WEDNESDAY)
    assert column("state") == "needs_ops"
    after = [reply for reply in replies[1:] if reason_for("hinglish", False) in reply]
    assert len(set(after)) == len(after)  # never the same words twice
