"""The date rules and the English reader, without a server."""

import asyncio
from datetime import date, datetime

import pytest

from app.agent.dates import IST, open_days, open_slots
from app.agent.reader import EnglishRules

TODAY = date(2026, 12, 23)  # Wednesday


def read(text):
    return asyncio.run(EnglishRules().read(text, TODAY))


@pytest.mark.parametrize("hour, expected", [
    (11, ["morning", "afternoon", "evening"]), (12, ["afternoon", "evening"]),
    (16, ["evening"]), (20, [])])
def test_same_day_cut_offs(hour, expected):
    assert open_slots(TODAY, datetime(2026, 12, 23, hour, tzinfo=IST)) == expected


def test_no_sunday_no_past_and_three_days_ahead():
    now = datetime(2026, 12, 24, 21, tzinfo=IST)  # Thursday night
    assert open_days(now) == [date(2026, 12, 25), date(2026, 12, 26)]


@pytest.mark.parametrize("text, day, slot", [
    ("tomorrow evening", date(2026, 12, 24), "evening"),
    ("plz deliver tmrw mrng, not aftnoon", date(2026, 12, 24), "morning"),
    ("day after tomorrow in the afternoon", date(2026, 12, 25), "afternoon"),
    ("Saturday morning", date(2026, 12, 26), "morning"),
    ("24th", date(2026, 12, 24), None),
    ("Thu 24 Dec evening", date(2026, 12, 24), "evening"),
    ("not afternoon, morning", None, "morning"),
    ("don't come today, come tomorrow", date(2026, 12, 24), None),
])
def test_days_and_slots(text, day, slot):
    reading = read(text)
    assert (reading.day, reading.slot) == (day, slot)


@pytest.mark.parametrize("text", ["yes", "Yes please", "ok", "yeah sure", "go ahead",
                                  "that works, thanks", "Yes, that's right",
                                  "yes, tomorrow evening", "Yes, go ahead and book"])
def test_yes(text):
    assert read(text).yes


@pytest.mark.parametrize("text", ["yes but evening", "ok but not now", "not sure",
                                  "yes stop messaging me", "is that right?", "no", "thanks",
                                  "that's not right", "yes tomorrow or friday"])
def test_not_a_yes(text):
    assert not read(text).yes
