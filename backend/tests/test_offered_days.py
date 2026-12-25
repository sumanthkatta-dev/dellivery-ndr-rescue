"""Days we offer once the slot is known, and how lists of missing parts read."""

from datetime import datetime, timedelta

import pytest

from app.agent.dates import IST
from app.agent.templates import Missing, phrase
from test_chat_flow import chat, column, fake_for
from test_eval_flow import empty_database  # noqa: F401

FRIDAY_3PM = datetime(2026, 12, 25, 15, 0, tzinfo=IST)  # this morning has passed
TODAY_SAID = {"en": "Fri 25", "hi": "25", "ta": "25", "hinglish": "Fri 25"}


@pytest.mark.parametrize("language, text", [
    ("en", "Sunday morning"), ("hi", "रविवार सुबह"), ("ta", "ஞாயிறு காலை"),
    ("hinglish", "ravivar subah aana")])
@pytest.mark.parametrize("also", [[], ["why did it fail?"]])  # sunday_slot, then remind_day
def test_a_passed_slot_drops_today(language, text, also):
    fake = fake_for()
    replies = chat(fake, text, *also, now=FRIDAY_3PM)
    offered = replies[1]
    assert TODAY_SAID[language] not in offered and "26" in offered
    if also:  # the reminder after a question
        assert "25 " not in replies[2] and "26" in replies[2]
    assert column("draft_slot") == "morning" and fake.posts() == []


@pytest.mark.parametrize("texts", [
    ["morning please"],                       # ask_day
    ["morning please", "hmm"],                # ask_day again, as the unclear question
    ["next week morning"],                    # bad_day
])
def test_every_listing_with_a_known_slot(texts):
    for reply in chat(fake_for(), *texts, now=FRIDAY_3PM)[1:]:
        assert "Fri 25" not in reply and "Sat 26" in reply


def test_today_is_still_offered_when_the_slot_is_open():
    [_, reply] = chat(fake_for(), "evening please", now=FRIDAY_3PM)
    assert "Fri 25" in reply


def test_a_slot_that_closes_while_we_wait():
    at_eleven = FRIDAY_3PM - timedelta(hours=4)
    [_, reply] = chat(fake_for(), "morning please", now=at_eleven)
    assert "Fri 25" in reply


@pytest.mark.parametrize("language, joined", [
    ("en", "house or flat number, landmark and 6-digit pincode"),
    ("hi", "घर या फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड"),
    ("ta", "வீடு அல்லது ஃபிளாட் எண், அடையாளக் குறி மற்றும் 6 இலக்க பின்கோடு"),
    ("hinglish", "ghar ya flat number, landmark aur 6-digit pincode")])
def test_missing_parts_end_with_and(language, joined):
    parts = ("house or flat number", "landmark", "6-digit pincode")
    assert phrase(Missing(parts), language) == joined
    assert phrase(Missing(parts[:1]), language) == joined.split(",")[0]
