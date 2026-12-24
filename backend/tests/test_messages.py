"""Return requests, opt-outs, short yeses, off-topic questions and clock times."""

import asyncio
from datetime import date

import pytest

from app.agent.reader import EnglishRules
from app.agent.stop import is_opt_out

TODAY = date(2026, 12, 21)  # Monday


def read(text):
    return asyncio.run(EnglishRules().read(text, TODAY))


@pytest.mark.parametrize("text", ["I didn't order this", "did not order", "I did not order this",
                                  "take it back", "please take this back", "didnt order it"])
def test_return(text):
    assert read(text).action == "rto"


@pytest.mark.parametrize("text", ["don't take it back", "never take it back, deliver tomorrow"])
def test_not_a_return(text):
    assert read(text).action != "rto"


@pytest.mark.parametrize("text", [
    "STOP. I do not want this", "Stop! enough", "stop\nthank you", "Please stop. Busy",
    "stop sending me stuff", "Stop sending me stuff!", "remove my number",
    "please remove my phone number"])
def test_opt_out(text):
    assert is_opt_out(text)


@pytest.mark.parametrize("text", [
    "stop by the gate", "stop, wasting my time", "don't remove my number",
    "bus stop. near the school", "stop at gate 2"])
def test_not_opt_out(text):
    assert not is_opt_out(text)


@pytest.mark.parametrize("text", ["No problem", "no issue, go ahead", "yup", "y", "done",
                                  "👍", "👍🏽", "yes, no problem", "ok done"])
def test_yes_only_as_an_answer(text):
    reading = read(text)
    assert not reading.no
    assert EnglishRules.answer(reading).yes


@pytest.mark.parametrize("text", ["not done", "done?", "no problem but make it friday", "no"])
def test_not_a_yes_even_as_an_answer(text):
    assert not EnglishRules.answer(read(text)).yes


@pytest.mark.parametrize("text", [
    "Any football results today?", "Who won the match today", "today match ka score?",
    "Can you recommend a good movie tonight?", "What is the gold price today?"])
def test_off_topic_with_today(text):
    reading = read(text)
    assert reading.off_topic and reading.day is None and reading.slot is None


@pytest.mark.parametrize("text", ["can you come today?", "what about today?", "will you come today?",
                                  "which slots are open today?",
                                  "what time today?", "today please",
                                  "there is a match, deliver today"])
def test_today_still_means_today(text):
    assert read(text).day == TODAY


@pytest.mark.parametrize("text, slot", [
    ("tomorrow after 6pm", "evening"), ("tomorrow at 10am", "morning"),
    ("after 12 pm", "afternoon"), ("before 12pm", "morning"), ("around 2 pm", "afternoon"),
    ("after 4pm", "evening"), ("tomorrow 6 baje", "evening"), ("10 baje", "morning"),
    ("after 6", "evening"), ("by 11:30", "morning"), ("between 2 and 4pm", "afternoon"),
    ("tomorrow after 9pm", None), ("after 2 days", None), ("after 6th", None),
    ("at 12 Test Lane", None), ("day after tomorrow", None)])
def test_clock_times(text, slot):
    assert read(text).slot == slot


@pytest.mark.parametrize("text", ["tomorrow, not after 6pm", "don't come after 6pm tomorrow"])
def test_a_refused_time_is_never_the_slot(text):
    reading = read(text)
    assert reading.slot is None and reading.rejected_slots == {"evening"}


@pytest.mark.parametrize("text", [
    "stop bhejna band karo", "message mat bhejo", "Mujhe messages mat bhejna",
    "msg karna band karo", "message band kar do", "band karo ye messages",
    "whatsapp mat karo", "aaj se message mat bhejo", "kal bhi bola tha, message mat bhejo",
    "मैसेज मत भेजो", "मैसेज बंद करो", "मुझे मेसेज न भेजें", "संदेश भेजना बंद कीजिए",
    "आज के बाद मैसेज मत करना",
    "மெசேஜ் அனுப்பாதீர்கள்", "மெசேஜ் அனுப்பாதீங்க", "இனி மெசேஜ் வேண்டாம்",
    "குறுஞ்செய்தி அனுப்ப வேண்டாம்", "மெசேஜ் அனுப்புவதை நிறுத்துங்கள்"])
def test_opt_out_in_other_languages(text):
    assert is_opt_out(text)


@pytest.mark.parametrize("text", [
    "Pagal ho kya, baar baar message kyun", "परेशान मत करो", "stop wasting my time",
    "pareshan mat karo", "ஏன் திரும்பத் திரும்ப மெசேஜ்?", "बार बार मैसेज क्यों",
    # not on one day, or not at one time
    "kal mat bhejo", "Sunday ko delivery mat karo", "कल मत भेजो", "रविवार को मत भेजना",
    "நாளை அனுப்பாதீர்கள்", "ஞாயிற்றுக்கிழமை அனுப்ப வேண்டாம்",
    "raat ko message mat karo", "रात को मैसेज मत करना", "இரவு மெசேஜ் அனுப்பாதீங்க",
    "message nahi aaya", "message bhejo", "मैसेज भेजो"])
def test_not_opt_out_in_other_languages(text):
    assert not is_opt_out(text)
