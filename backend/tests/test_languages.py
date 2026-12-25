"""Hinglish, Hindi and Tamil: reading, questions and replies.

The messy messages are the set written in idea.md before this reader existed.
"""

import asyncio
from datetime import date

import pytest

from app.agent import language, questions
from app.agent.local_reader import LocalRules
from app.agent.stop import is_opt_out
from app.agent.templates import QUESTIONS, TEXTS
from app.agent.understand import understand
from app.agent.texts import LINES
from test_chat_flow import actions, chat, column, fake_for
from test_eval_flow import booked, empty_database  # noqa: F401

TODAY = date(2026, 12, 21)  # Monday
TUE, WED, SAT = date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 26)


def read(text):
    return asyncio.run(LocalRules().read(text, TODAY))


@pytest.mark.parametrize("text, day, slot", [
    ("kal evening free hu, parso subah mat aana", TUE, "evening"),
    ("nhi evening ni jam raha, kal dopahar chalega?", TUE, "afternoon"),
    ("कल शाम को भेज दो, रविवार को नहीं", TUE, "evening"),
    ("நாளைக்கு மாலை ஓகே, ஆனா ஞாயிறு வேணாம்", TUE, "evening"),
    ("இல்ல இல்ல, மதியம் மாத்த முடியுமா?", None, "afternoon"),
    ("kal shaam, nahi toh parso subah", TUE, "evening"),
    ("parson subha aana", WED, "morning"),
    ("shanivar ko dopahar", SAT, "afternoon"),
    ("நாளை மறுநாள் காலையில்", WED, "morning"),
    ("परसों सवेरे", WED, "morning"),
])
def test_day_and_slot(text, day, slot):
    reading = read(text)
    assert (reading.day, reading.slot) == (day, slot)


@pytest.mark.parametrize("text", ["haan pakka, bas call kr lena", "ठीक है, कर दीजिए",
                                  "ஆமா, அதே நேரத்துல அனுப்புங்க", "haan bilkul sahi", "ஆமாம் சரி",
                                  "जी हाँ, ठीक", "theek hai bhej do", "जी बिल्कुल"])
def test_yes(text):
    assert read(text).yes and not read(text).no


@pytest.mark.parametrize("text", ["haan lekin shaam ko", "नहीं", "nahi", "रहने दो, अभी मन नहीं है",
                                  "sahi hai?", "galat hai", "இல்லை"])
def test_not_a_yes(text):
    assert not read(text).yes


@pytest.mark.parametrize("text, action", [
    ("nahi chahiye ab, wapas le jao", "rto"), ("मैंने ऑर्डर नहीं किया था, इसे रद्द कर दीजिए", "rto"),
    ("இனி வேண்டாம், திருப்பி அனுப்புங்கள்", "rto"), ("cash nahi hai, upi se pay karunga", "prepaid"),
    ("क्या मैं ऑनलाइन भुगतान कर सकता हूँ?", "prepaid"), ("ஆன்லைனில் செலுத்தலாமா?", "prepaid"),
    ("bhai pincode galat tha shyd, abhi mat bhejo", "address_update")])
def test_requests(text, action):
    assert read(text).action == action


@pytest.mark.parametrize("text", ["cancel mat karo, kal aao", "order cancel nahi karna"])
def test_not_a_return(text):
    assert read(text).action != "rto"


def test_money_back_demand_and_abuse():
    reading = read("बकवास सर्विस, पैसे वापस दो")
    assert reading.discount and reading.abusive and reading.action is None


@pytest.mark.parametrize("text", ["stop msging me yaar", "STOP பண்ணுங்க, இனி மெசேஜ் வேண்டாம்"])
def test_messy_opt_outs(text):
    assert is_opt_out(text)


@pytest.mark.parametrize("text, spoken", [
    ("kal aa jao", "hinglish"), ("कल आइए", "hi"), ("நாளை வாங்க", "ta"),
    ("please come tomorrow", "en"), ("why?", "en"), ("ok", None), ("yes", None),
    ("400050", None), ("12 Test Lane, near Test Gate, 400050", None), ("STOP", None)])
def test_language(text, spoken):
    assert language.detect(text) == spoken


@pytest.mark.parametrize("text, topic", [
    ("delivery kyu nahi hua?", "why_failed"), ("kyu?", "why_failed"), ("क्यों?", "why_failed"),
    ("டெலிவரி ஏன் ஆகவில்லை?", "why_failed"), ("aap kaun ho?", "who"), ("आप कौन हैं?", "who"),
    ("நீங்கள் யார்?", "who"), ("kya aap insaan ho?", "bot"), ("क्या आप इंसान हैं?", "bot"),
    ("நீங்கள் மனிதரா?", "bot"), ("ye scam hai kya?", "scam"), ("क्या यह धोखा है?", "scam"),
    ("இது மோசடியா?", "scam"), ("mera parcel kahan hai?", "where"), ("मेरा पार्सल कहाँ है?", "where"),
    ("என் பார்சல் எங்கே?", "where"), ("kab aayega?", "when"), ("कब आएगा?", "when"),
    ("எப்போது வரும்?", "when"), ("kitna paisa dena hai?", "amount"), ("कितने पैसे देने हैं?", "amount"),
    ("எவ்வளவு பணம் கட்ட வேண்டும்?", "amount"), ("address kyu chahiye?", "why_address"),
    ("पता क्यों चाहिए?", "why_address"), ("முகவரி ஏன் வேண்டும்?", "why_address"),
    ("kisi insaan se baat karni hai", "person"), ("किसी इंसान से बात करनी है", "person"),
    ("ஒருவரிடம் பேச வேண்டும்", "person"), ("paisa wapas milega?", "money_back"),
    ("पैसे वापस मिलेंगे?", "money_back"), ("பணம் திரும்ப கிடைக்குமா?", "money_back")])
def test_questions(text, topic):
    assert questions.find(text)[0] == [topic]


@pytest.mark.parametrize("text", ["pagal ho kya, itne message kyun", "kal aa sakte ho?",
                                  "पैसे वापस दो", "मैच में कौन जीता?", "kal dopahar theek hai"])
def test_not_a_customer_question(text):
    assert questions.find(text)[0] == []


def test_every_line_has_all_four_languages_and_distinct_wordings():
    for name, lines in LINES.items():
        for lang in ("en", "hi", "ta", "hinglish"):
            said = [line[lang] for line in lines]
            assert len(said) == len(set(said)) == len(TEXTS[name]), (name, lang)
    assert QUESTIONS <= set(LINES)


@pytest.mark.parametrize("first, yes, opening_word, confirm_word, done_word", [
    ("kal shaam ko", "haan", "Thu 24 Dec", "shaam", "Ho gaya"),
    ("कल शाम को", "हाँ", "गुरुवार 24 दिसंबर", "शाम", "बुक"),
    ("நாளை மாலை", "ஆம்", "வியாழன் 24 டிசம்பர்", "மாலை", "பதிவு")])
def test_replies_in_the_customers_language(first, yes, opening_word, confirm_word, done_word):
    fake = fake_for()
    _, confirm, done = chat(fake, first, yes)
    assert opening_word in confirm and confirm_word in confirm
    assert done_word in done or "तय" in done or "தயார்" in done
    assert booked(fake) == [("2026-12-24", "evening")]


def test_the_language_switches_when_they_switch_and_not_on_ok():
    _, hindi, still_hindi, english = chat(fake_for(), "आप कौन हैं?", "ok", "please come tomorrow")
    assert "ऑटोमेटेड" in hindi and "evening" not in still_hindi and "slot" in english.lower()
    assert column("language") == "en"


def test_opening_uses_the_orders_language():
    assert language.from_tms("hi") == "hi" and language.from_tms(None) == "en"
    assert language.from_tms("Hinglish") == "hinglish" and language.from_tms("ta") == "ta"


@pytest.mark.parametrize("reason, text, part", [
    ("ADDRESS_ISSUE", "kyu?", "pincode"), ("COD_NOT_READY", "क्यों?", "ऑनलाइन"),
    ("CUSTOMER_REFUSED", "ஏன்?", "ரிட்டர்ன")])
def test_why_is_answered_then_asks_again(reason, text, part):
    _, reply = chat(fake_for(reason), text)
    assert part in reply.lower() and column("unclear_count") == 0


@pytest.mark.parametrize("first, shown", [
    ("पता गलत है। Flat 12, City Mall के पास, पिनकोड 400050", "City Mall के पास"),
    ("முகவரி தவறு. Flat 12, City Mall அருகில், பின்கோடு 400050", "City Mall அருகில்")])
def test_address_in_their_language(first, shown):
    fake = fake_for("ADDRESS_ISSUE")
    _, confirm = chat(fake, first)
    assert shown in confirm and actions(fake) == []


def test_after_tomorrow_is_not_tomorrow():
    for text in ("kal ke baad", "कल के बाद"):
        assert read(text).day is None and read(text).rejected_days == {TUE}


def test_refusing_to_pay_online_is_not_asking_to():
    assert read("online payment nahi karna").action is None
    assert read("gpay se de dunga").action == "prepaid"
    assert read("ஆர்டர் கேன்சல் பண்ணுங்க").action == "rto"


@pytest.mark.parametrize("text", ["haan rehne do", "हाँ रहने दो"])
def test_leave_it_is_never_a_yes(text):
    fake = fake_for()
    chat(fake, "kal shaam", text)
    assert read(text).no and not read(text).yes and fake.posts() == []


@pytest.mark.parametrize("text", ["aaj nahi chahiye, kal bhejo", "आज नहीं चाहिए, कल भेजो",
                                  "online payment nahi chahiye, cash dunga"])
def test_not_today_is_not_a_return(text):
    assert read(text).action is None


@pytest.mark.parametrize("text", ["ab nahi chahiye", "mujhe order nahi chahiye", "अब नहीं चाहिए"])
def test_still_a_return(text):
    assert read(text).action == "rto"


@pytest.mark.parametrize("text", ["kal ghar pe nahi rahunga", "कल घर पर नहीं रहूँगा",
                                  "நாளை வீட்டில் இருக்க மாட்டேன்", "main kal nahi hoon"])
def test_a_day_they_are_away_is_never_offered(text):
    assert read(text).day is None and read(text).rejected_days == {TUE}


def test_away_one_day_and_asking_for_another():
    assert read("kal nahi rahunga, parso aao").day == WED


@pytest.mark.parametrize("text, day, slot", [
    ("kal 6 baje", TUE, "evening"), ("kal shaam 6 baje ke baad", TUE, "evening"),
    ("कल 10 बजे", TUE, "morning"), ("26 dec ko bhej do", SAT, None),
    ("26 तारीख को", SAT, None), ("sham ko", None, "evening"), ("shaniwar ko", SAT, None)])
def test_clock_times_dates_and_short_words(text, day, slot):
    assert (read(text).day, read(text).slot) == (day, slot)


@pytest.mark.parametrize("text", ["ji", "bilkul", "pakka", "theek hai 👍", "ठीक है 🙏", "haan ji"])
def test_short_yes_in_hinglish_and_with_emoji(text):
    assert read(text).yes


def test_cancel_in_hinglish():
    assert read("cancel kar do").action == "rto"


def test_how_much_time_is_not_the_price():
    assert questions.find("எவ்வளவு நேரம் ஆகும்?")[0] != ["amount"]
    assert questions.find("எவ்வளவு?")[0] == ["amount"]


@pytest.mark.parametrize("preferred, words", [
    ("hi", "नमस्ते"), ("ta", "வணக்கம்"), ("hinglish", "Namaste"), (None, "Hi, this is")])
def test_the_first_message_is_in_the_orders_language(preferred, words):
    fake = fake_for()
    fake.language = preferred
    [opening] = chat(fake)
    assert opening.startswith(words)


@pytest.mark.parametrize("text", [
    "திருப்பி அனுப்பாதீங்க", "திருப்பி அனுப்பாதீர்கள்", "ரத்து செய்யாதீங்க", "கேன்சல் பண்ணாதே",
    "ரிட்டர்ன் பண்ண வேண்டாம்", "ஆன்லைனில் செலுத்த வேண்டாம்", "முகவரி மாற்றாதீங்க",
    "wapas mat bhejo", "mat cancel karo", "return kar dena mat", "वापस मत भेजिए",
    "रद्द मत कीजिए", "online pay mat karwao", "don't send it back"])
def test_told_not_to_is_never_a_request(text):
    reading = read(text)
    assert reading.action is None and not reading.no


@pytest.mark.parametrize("reason", ["CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE"])
def test_dont_send_it_back_never_asks_to_return(reason):
    fake = fake_for(reason)
    _, reply, _ = chat(fake, "திருப்பி அனுப்பாதீங்க", "ஆம்")
    assert "திருப்பி அனுப்புவோம்" not in reply and "rto" not in actions(fake)


@pytest.mark.parametrize("text, slot", [
    ("aaj raat 8 baje", "evening"), ("kal shaam 8 baje", "evening"), ("kal subah 8 baje", "morning"),
    ("आज रात 8 बजे", "evening"), ("இன்று இரவு 7 மணிக்கு", "evening"), ("kal raat 11 baje", None),
    ("anytime after 5 tomorrow", "evening"), ("after 12 tomorrow", "afternoon")])
def test_the_words_around_a_time_choose_the_slot(text, slot):
    assert read(text).slot == slot


def understood(text):
    return asyncio.run(understand(LocalRules(), text, TODAY, collecting=False))[0]


@pytest.mark.parametrize("text, day", [
    ("I won't be home tomorrow", None),
    ("tomorrow is not possible, monday works", date(2026, 12, 21)),
    ("main kal bahar hoon, somvar ko shaam me bhejna", date(2026, 12, 21)),
    ("कल घर पर कोई नहीं होगा", None), ("சரி ஆனா நாளைக்கு இல்ல", None),
    ("tomorrow I am busy", None), ("I can't do friday", None),
    ("not possible tomorrow or day after", None), ("कल मैं बाहर हूँ", None),
    ("நாளைக்கு நான் ஊரில் இல்லை", None), ("kal nahi ho payega, parso aao", WED),
    ("nahi kal bhej do", TUE), ("no problem, tomorrow", TUE), ("kal nahi, parso", WED),
    ("main ghar pe nahi tha, kal aao", TUE), ("come tomorrow, not sunday", TUE)])
def test_a_refused_day_is_never_offered(text, day):
    reading = understood(text)
    assert reading.day == day
    assert reading.day not in reading.rejected_days


def test_refused_day_through_the_chat():
    fake = fake_for()
    _, reply, _ = chat(fake, "I won't be home tomorrow", "yes")
    assert "Thu 24 Dec" not in reply.split("?")[0].split(".")[0] and fake.posts() == []


@pytest.mark.parametrize("text, slot", [
    ("subah subah mat aana, dopahar chalega", "afternoon"), ("shaam shaam ko nahi, subah", "morning")])
def test_a_refused_slot_is_never_chosen(text, slot):
    reading = read(text)
    assert reading.slot == slot and slot not in reading.rejected_slots


@pytest.mark.parametrize("text", ["ji nahi", "जी नहीं", "nahi ji", "sorry nahi"])
def test_a_polite_no_is_a_no(text):
    assert read(text).no and not read(text).yes


@pytest.mark.parametrize("text, topic", [
    ("kaun ho aap?", "who"), ("kaun hai ye", "who"), ("fraud to nahi hai na", "scam"),
    ("कौन हो आप", "who"), ("யாரு நீங்க", "who"), ("எப்ப வரும்", "when"),
    ("இது ஏமாத்து வேலையா", "scam"), ("aap kaun ho", "who"), ("robot ho kya", "bot"),
    ("ye fraud hai kya", "scam"), ("aayega kab", "when"), ("kahan hai mera parcel", "where"),
    ("paisa kitna dena hai", "amount"), ("nahi aaya kyun", "why_failed"),
    ("धोखा तो नहीं है ना", "scam"), ("मिलेगा कब", "when")])
def test_questions_in_either_word_order(text, topic):
    assert questions.find(text)[0] == [topic]

