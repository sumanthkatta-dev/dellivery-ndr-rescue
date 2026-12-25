"""Masking, the Gemini reader and how its answer is merged. Gemini here is a fake that
records exactly what would have left our server."""

import asyncio
import json
from datetime import date, datetime

import httpx
import pytest

from app.agent.dates import IST
from app.agent.doubt import unsure
from app.agent.gemini import GeminiReader
from app.agent.local_reader import LocalRules
from app.agent.refusals import refused_actions
from app.agent.understand import understand
from app.privacy.mask import mask
from test_chat_flow import actions, chat, column, fake_for
from test_eval_flow import empty_database, rows, run  # noqa: F401

TODAY = date(2026, 12, 21)  # Monday
# The chat tests run on Wednesday 23 Dec.
THU, FRI = "2026-12-24", "2026-12-25"
NOTHING = {"day": "none", "rejected_days": [], "slot": "none", "rejected_slots": [],
           "request": "none", "answer": "none", "depends": False, "questions": [],
           "wants_order": False}


class FakeGemini:
    def __init__(self, *answers, status=200, delay=0.0, finish="STOP"):
        self.answers = list(answers) or [{}]
        self.status, self.delay, self.finish = status, delay, finish
        self.sent = []  # the decoded request bodies

    async def handle(self, request):
        self.sent.append(json.loads(request.content))
        self.url, self.headers = str(request.url), request.headers
        await asyncio.sleep(self.delay)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "no"}})
        answer = self.answers[min(len(self.sent), len(self.answers)) - 1]
        text = answer if isinstance(answer, str) else json.dumps({**NOTHING, **answer})
        return httpx.Response(200, json={
            "candidates": [{"finishReason": self.finish, "content": {"parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 60}})

    def reader(self, **options):
        return GeminiReader("test-key", http=httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle)), **options)

    def message(self):
        return self.sent[-1]["contents"][0]["parts"][0]["text"]


def talk(fake, gemini, *texts, **options):
    return chat(fake, *texts, ai=gemini.reader(**options))


# ---------- masking ----------

@pytest.mark.parametrize("text, secrets", [
    ("I am Ravi Kumar, call +91 98765 43210 tomorrow", ["Ravi", "Kumar", "98765", "43210"]),
    ("my order AB12345678IN is late, pincode 400 050", ["AB12345678IN", "400", "050"]),
    ("मेरा नंबर ९८७६५४३२१० है, कल आना", ["98765", "९८७६५"]),
    ("என் எண் 98765-43210, நாளை", ["98765", "43210"]),
    ("main Suresh bol raha hoon, kal", ["Suresh"]),
    ("mail me at ravi@okaxis kal", ["okaxis"]),
])
def test_masking_removes_identity(text, secrets):
    masked = mask(text, name="Ravi Kumar", awb="DL0001")
    assert masked and not any(secret in masked for secret in secrets)


@pytest.mark.parametrize("text", [
    "12 Gandhi Road me nahi rahunga", "flat no 4, Shanti Nagar", "near City Mall, kal aana",
    "सेक्टर 21 के पास", "அண்ணா நகர், நாளை", "plot 7/12 tomorrow"])
def test_address_text_is_not_sent_at_all(text):
    assert mask(text) is None


@pytest.mark.parametrize("text", ["முகவரி மாத்தணும்", "address badalna hai", "kal main ghar pe nahi"])
def test_talk_about_an_address_may_be_sent(text):
    assert mask(text) == text


def test_the_exact_request_holds_nothing_personal_and_the_key_is_not_in_the_url():
    fake, gemini = fake_for(), FakeGemini()
    talk(fake, gemini, "after my exam maybe, I am Ravi Kumar 9876543210, order AWB1")
    body = json.dumps(gemini.sent, ensure_ascii=False)
    assert gemini.sent and "9876543210" not in body and "Ravi" not in body and "AWB1" not in body
    assert "test-key" not in body + gemini.url and gemini.headers["x-goog-api-key"] == "test-key"


def test_an_address_is_never_sent():
    fake, gemini = fake_for("ADDRESS_ISSUE"), FakeGemini()
    talk(fake, gemini, "12 Test Lane", "near Test Gate, 400050", "it is the blue one")
    assert "Test Lane" not in json.dumps(gemini.sent) and "Test Gate" not in json.dumps(gemini.sent)


# ---------- when it is asked ----------

@pytest.mark.parametrize("text", [
    "tomorrow evening", "yes", "no", "ji nahi", "kal shaam ko bhej do", "नहीं", "return it"])
def test_clear_messages_stay_with_code(text):
    assert not unsure(text, TODAY)


@pytest.mark.parametrize("text", [
    "not tomorrow", "any day except friday", "tomorrow or friday", "after my exam tomorrow",
    "kal agar ghar pe raha", "tomorrow evening, my dog bites"])
def test_doubtful_messages_go_to_the_ai(text):
    assert unsure(text, TODAY)


@pytest.mark.parametrize("text, refused", [
    ("any day but tomorrow", "2026-12-22"), ("anytime except tomorrow", "2026-12-22"),
    ("nobody will be home tomorrow", "2026-12-22"), ("kal chhod ke koi bhi din", "2026-12-22"),
    ("நாளை தவிர எப்போதும்", "2026-12-22")])
def test_except_and_but_refuse_a_day(text, refused):
    reading, _ = asyncio.run(understand(LocalRules(), text, TODAY, collecting=False))
    assert reading.day is None and date.fromisoformat(refused) in reading.rejected_days


# ---------- what is done with the answer ----------

@pytest.mark.parametrize("message", [
    "cash nahi hai online kar sakte hai kya", "I will pay by gpay", "मैं ऑनलाइन पैसे दे दूंगा"])
def test_paying_online_is_understood(message):
    fake, gemini = fake_for("COD_NOT_READY"), FakeGemini({"request": "pay_online"})
    _, reply = talk(fake, gemini, message)
    assert "online" in reply.lower() or "ऑनलाइन" in reply
    assert fake.posts() == []  # asked to confirm first


@pytest.mark.parametrize("message, answer, expected", [
    ("எனக்கு இந்த பார்சல் வேண்டாம்", {"request": "return_order"}, "rto"),
    ("venam return pannidunga", {"request": "return_order"}, "rto"),
    ("முகவரி மாத்தணும்", {"request": "change_address"}, "address_update"),
])
def test_requests_only_the_ai_understands(message, answer, expected):
    fake, gemini = fake_for(), FakeGemini(answer)
    talk(fake, gemini, message)
    assert column("draft_action") == expected and fake.posts() == []


def test_tamil_in_english_letters():
    fake, gemini = fake_for(), FakeGemini({"day": THU, "slot": "evening"}, {"answer": "yes"})
    _, confirm, again = talk(fake, gemini, "naalaiku evening vaanga", "aama seri")
    assert "Thu 24 Dec" in confirm and "evening" in confirm
    assert fake.posts() == []  # a yes only Gemini understood never writes
    assert "Thu 24 Dec" in again


def test_disagreement_asks_the_customer():
    fake, gemini = fake_for(), FakeGemini({"day": FRI})
    _, reply = talk(fake, gemini, "tomorrow evening if possible")  # code: Thu, fake AI: Fri
    assert column("draft_date") is None and "24 Dec" in reply and fake.posts() == []


def test_not_tomorrow_maybe_after_the_weekend_never_offers_tomorrow():
    fake, gemini = fake_for(), FakeGemini({"day": "another_day", "rejected_days": [THU],
                                           "depends": True})
    _, reply = talk(fake, gemini, "not tomorrow, I'm travelling, maybe after the weekend")
    assert column("draft_date") is None and fake.posts() == []
    assert "not tomorrow" in gemini.message()  # the AI sees the refusal itself


def test_a_condition_means_no_day_is_chosen():
    fake, gemini = fake_for(), FakeGemini({"day": THU, "depends": True})
    talk(fake, gemini, "tomorrow after my exam")
    assert column("draft_date") is None


def test_the_ai_cannot_bring_back_a_refused_day():
    fake, gemini = fake_for(), FakeGemini({"day": THU, "slot": "evening"})
    talk(fake, gemini, "I won't be home tomorrow")
    assert column("draft_date") is None


def test_question_and_answer_in_one_message():
    fake, gemini = fake_for(), FakeGemini({"day": THU, "questions": ["why_failed"]})
    _, reply = talk(fake, gemini, "enakku puriyala, naalaiku vaanga")
    assert "Thu 24 Dec" in reply and len(reply.split(".")) > 1


def test_stop_never_reaches_the_ai():
    fake, gemini = fake_for(), FakeGemini()
    talk(fake, gemini, "STOP")
    assert gemini.sent == []


@pytest.mark.parametrize("message, answer", [
    ("online payment nahi karna", {"request": "pay_online", "answer": "no"}),
    ("திருப்பி அனுப்பாதீங்க", {"request": "return_order"}),
    ("wapas mat bhejo yaar, kuch bhi karo", {"request": "return_order", "answer": "no"}),
    ("please do not cancel it, my dog ate the slip", {"request": "return_order"})])
def test_the_ai_cannot_turn_a_refusal_into_a_request(message, answer):
    fake, gemini = fake_for(), FakeGemini(answer)
    talk(fake, gemini, message)
    assert column("draft_action") is None and fake.posts() == []


@pytest.mark.parametrize("text", ["please do not cancel it", "don't send it back",
                                  "wapas mat bhejo", "रद्द मत कीजिए"])
@pytest.mark.parametrize("reason", ["CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE"])
def test_do_not_cancel_never_asks_to_return_even_without_the_ai(monkeypatch, reason, text):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake = fake_for(reason)
    chat(fake, text, "yes")
    assert "rto" not in actions(fake) and column("draft_action") != "rto"


@pytest.mark.parametrize("text", [
    "cancel kar do nahi chahiye", "wapas le jao nahi chahiye", "not interested please cancel",
    "i don't want it cancel it", "ரிட்டர்ன் பண்ணுங்க வேண்டாம்"])
def test_a_clear_return_without_a_comma_is_not_vetoed(text):
    assert "rto" not in refused_actions(text)


@pytest.mark.parametrize("text, action", [
    ("this is not the correct address", "address_update"),
    ("cash nahi hai online kar sakte hai kya", "prepaid")])
def test_a_not_elsewhere_is_not_a_veto(text, action):
    assert action not in refused_actions(text)


@pytest.mark.parametrize("yes", ["yes", "yup", "done", "👍", "go ahead", "sounds good", "haan"])
def test_a_clear_yes_never_depends_on_the_ai(yes):
    fake, gemini = fake_for(), FakeGemini(status=500)
    talk(fake, gemini, "tomorrow evening", yes)
    assert actions(fake) == ["reattempt"] and gemini.sent == []


def test_a_failure_after_booking_keeps_the_booking():
    fake, gemini = fake_for(), FakeGemini(status=500)
    *_, first, second = talk(fake, gemini, "tomorrow evening", "yes", "blah blub", "blub blah")
    assert column("state") == "resolved" and "24 Dec" in first and "24 Dec" in second


def test_a_failure_with_a_question_answers_it_and_acts_on_nothing():
    fake = fake_for()
    _, reply = talk(fake, FakeGemini(status=500), "why did it fail? tomorrow evening if my dog allows")
    assert column("draft_date") is None and "could not reach" in reply and "24 Dec" not in reply


def test_text_that_may_not_leave_is_asked_about_not_acted_on():
    fake, gemini = fake_for(), FakeGemini()
    talk(fake, gemini, "tomorrow evening if the road is open")
    assert gemini.sent == [] and column("draft_date") is None


def test_nothing_goes_to_the_ai_while_an_address_is_being_confirmed():
    fake, gemini = fake_for("ADDRESS_ISSUE"), FakeGemini()
    talk(fake, gemini, "Flat 12, near Test Gate, 400050", "no, it is Sharma Tea Stall")
    assert gemini.sent == []


@pytest.mark.parametrize("text", ["mere paas cash nahi hai", "5-6 baje aana", "25/12 ko nahi"])
def test_ordinary_messages_are_not_blocked(text):
    assert mask(text) == text


@pytest.mark.parametrize("text", [
    "आप सब बेकार हैं, तंग मत कीजिए", "थोड़ी छूट मिलेगी तो रख लूँगा", "pehle discount do tab lenge",
    "தள்ளுபடி தந்தால் எடுத்துக்கொள்கிறேன்", "some discount and then I will accept",
    "who won the football match", "accha mobile batao yaar"])
def test_abuse_discounts_and_off_topic_stay_with_code(text):
    fake, gemini = fake_for("CUSTOMER_REFUSED"), FakeGemini({"request": "return_order"})
    talk(fake, gemini, text)
    assert gemini.sent == [] and column("draft_action") is None and fake.posts() == []


def test_not_understood_is_not_claimed_when_something_was():
    fake, gemini = fake_for(), FakeGemini({"day": THU, "questions": ["unknown"]})
    _, reply = talk(fake, gemini, "enakku naalaiku venum")
    assert "Thu 24 Dec" in reply and "cannot answer" not in reply.lower()


@pytest.mark.parametrize("reason", ["CUSTOMER_REFUSED", "CUSTOMER_NOT_REACHABLE", "COD_NOT_READY"])
def test_a_no_only_the_ai_heard_proposes_nothing(reason):
    fake = fake_for(reason)
    talk(fake, FakeGemini({"answer": "no"}), "courier wala aaya hi tha kya")
    assert column("draft_action") is None and column("state") != "needs_ops" and fake.posts() == []


def test_a_workplace_in_passing_reaches_the_ai():
    fake, gemini = fake_for(), FakeGemini()
    talk(fake, gemini, "I'm at the office tomorrow, come Monday")
    assert "office" in gemini.message() and fake.posts() == []


FRIDAY = datetime(2026, 12, 25, 10, 0, tzinfo=IST)  # so Monday the 28th can still be booked


@pytest.mark.parametrize("message, slot", [
    ("kal office jaana hai, monday theek rahega", None),
    ("saturday ko shaadi hai, somvar shaam ko bhejo", "evening"),
    ("tomorrow I have an exam so monday evening", "evening"),
    ("skip saturday, monday morning pls", "morning")])
def test_when_code_took_the_refused_day_the_ais_day_is_offered(message, slot):
    fake = fake_for()
    gemini = FakeGemini({"day": "2026-12-28", "rejected_days": ["2026-12-26"],
                         "slot": slot or "none"})
    _, reply = chat(fake, message, ai=gemini.reader(), now=FRIDAY)
    assert gemini.sent and "Mon 28" in reply
    if "Sat 26" in reply:  # only ever as the day turned down
        assert "(not Sat 26 Dec)" in reply or "(Sat 26 Dec nahi)" in reply
    assert column("draft_date") == date(2026, 12, 28) and fake.posts() == []  # not booked without a yes


OFFICE = "kal office jaana hai, monday theek rahega"
MONDAY = "2026-12-28"


@pytest.mark.parametrize("answer", [
    {"day": MONDAY, "rejected_days": ["2026-12-26"]},
    {"day": MONDAY}])  # the AI may not call Saturday refused
def test_the_office_chat_books_monday_evening_and_never_offers_saturday(answer):
    fake, gemini = fake_for(), FakeGemini(answer, {"slot": "evening"})
    _, asked, confirm, done = chat(fake, OFFICE, "shaam ko", "haan", ai=gemini.reader(), now=FRIDAY)
    assert "26" not in asked and "Mon 28" in asked
    assert "Mon 28" in confirm and "Sat 26 Dec nahi" in confirm and "Sat 26 Dec," not in confirm
    assert "Sat 26" not in done
    assert fake.bookings[0][1]["date"] == MONDAY and fake.bookings[0][1]["slot"] == "evening"
    assert actions(fake) == ["reattempt"]


@pytest.mark.parametrize("gemini", [None, FakeGemini(status=500)])
def test_the_office_chat_never_books_saturday_without_the_ai(monkeypatch, gemini):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake = fake_for()
    replies = chat(fake, OFFICE, "shaam ko", "haan", now=FRIDAY,
                   ai=gemini.reader() if gemini else None)
    assert fake.posts() == [] and "Sat 26 Dec, shaam" not in " ".join(replies)


def test_a_question_code_does_not_know_is_tried_on_the_ai_first():
    fake, gemini = fake_for(), FakeGemini({"questions": ["why_failed"]})
    _, reply = talk(fake, gemini, "yeh sab kya chakkar hai?")
    assert len(gemini.sent) == 1
    assert reply == talk(fake_for(), FakeGemini(), "delivery kyun nahi hui?")[1]


def test_nothing_goes_to_the_ai_while_an_address_is_typed_even_a_question():
    fake, gemini = fake_for("ADDRESS_ISSUE"), FakeGemini({"questions": ["why_address"]})
    talk(fake, gemini, "yeh sab kisliye?")
    assert gemini.sent == []


@pytest.mark.parametrize("text", ["kal shaam, nahi toh parso subah", "tomorrow evening or friday morning"])
def test_a_second_choice_is_not_shown_as_a_refused_day(text):
    reply = chat(fake_for(), text)[-1]
    assert "(not " not in reply and "nahi)" not in reply


@pytest.mark.parametrize("gemini", [None, FakeGemini(status=500)])
def test_without_the_ai_a_day_argued_against_is_left_out_of_the_list(monkeypatch, gemini):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    replies = chat(fake_for(), OFFICE, "shaam ko", now=FRIDAY, ai=gemini.reader() if gemini else None)
    assert "Mon 28" in replies[-1] and "Sat 26" not in " ".join(replies)


@pytest.mark.parametrize("gemini", [None, FakeGemini(status=500)])
def test_without_the_ai_we_ask_which_of_two_days(monkeypatch, gemini):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake = fake_for()
    reply = chat(fake, "kal office jaana hai monday theek rahega", now=FRIDAY,
                 ai=gemini.reader() if gemini else None)[-1]
    assert "Sat 26" in reply and "Mon 28" in reply and "Tue" not in reply and fake.posts() == []


# ---------- failures ----------

@pytest.mark.parametrize("gemini", [
    FakeGemini(status=500), FakeGemini(delay=0.3), FakeGemini("not json"),
    FakeGemini(finish="MAX_TOKENS"), FakeGemini({"day": "2030-01-01"}), FakeGemini({"slot": "night"})])
def test_failure_asks_once_then_goes_to_the_team(gemini):
    fake = fake_for()
    _, first, second = talk(fake, gemini, "blah blub", "blub blah", timeout=0.1)
    assert column("state") == "needs_ops" and first != second and fake.posts() == []
    assert len(gemini.sent) == 4  # one retry each


def test_half_a_reading_is_not_acted_on_when_the_ai_fails():
    fake = fake_for()
    talk(fake, FakeGemini(status=500), "tomorrow evening if my dog allows")
    assert column("draft_date") is None and fake.posts() == []


def test_rate_limit_is_not_retried():
    fake, gemini = fake_for(), FakeGemini(status=429)
    talk(fake, gemini, "blah blub")
    assert len(gemini.sent) == 1


def test_each_call_is_recorded_without_text():
    fake = fake_for()
    talk(fake, FakeGemini({"day": THU}), "enakku naalaiku venum please")
    [row] = run(rows("SELECT * FROM ai_calls"))
    assert (row["result"], row["input_tokens"], row["output_tokens"]) == ("ok", 400, 60)
    assert float(row["cost_usd"]) == pytest.approx((400 * 0.25 + 60 * 1.50) / 1e6)
    assert "naalaiku" not in str(dict(row))


def test_without_a_key_the_code_reads_alone(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    fake = fake_for()
    _, confirm, done = chat(fake, "tomorrow evening if possible", "yes")
    assert "booked" in done and actions(fake) == ["reattempt"]
