"""The ops console's endpoints: who may see what, and what is hidden."""

import json
import re

import pytest

from app.privacy.screen import hide_phones
from test_ai import FakeGemini
from test_chat_flow import fake_for
from test_eval_flow import API_KEY, empty_database, run, say, server, start  # noqa: F401

OPS, DEMO = "ops-pass-for-tests", "demo-pass-for-tests"
PASSWORDS = {"ops": OPS, "demo": DEMO}


async def log_in(web, password=OPS):
    reply = await web.post("/api/ops/login", json={"name": "Asha | ops", "password": password})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['token']}"}


def console(texts, *, reason="CUSTOMER_NOT_REACHABLE", password=OPS, demo_tms_key=API_KEY, **options):
    """Runs a chat, then returns (the list, the open chat) as that login sees them."""
    seen = []

    async def scenario():
        async with server(fake_for(reason), passwords=PASSWORDS, demo_tms_key=demo_tms_key,
                          **options) as web:
            chat = (await start(web))["conversation_id"]
            for text in texts:
                await say(web, chat, text)
            headers = await log_in(web, password)
            listed = await web.get("/api/ops/chats", headers=headers)
            opened = await web.get(f"/api/ops/chats/{chat}", headers=headers)
            seen.extend([listed, opened])

    run(scenario())
    return seen


def test_nothing_without_a_login():
    async def scenario():
        async with server(fake_for(), passwords=PASSWORDS) as web:
            chat = (await start(web))["conversation_id"]
            for headers in ({}, {"Authorization": "Bearer made-up"}):
                for path in ("/api/ops/chats", f"/api/ops/chats/{chat}"):
                    assert (await web.get(path, headers=headers)).status_code == 401
            wrong = await web.post("/api/ops/login", json={"name": "a", "password": "guess"})
            assert wrong.status_code == 401 and "guess" not in wrong.text

    run(scenario())


def test_no_passwords_means_no_console():
    async def scenario():
        async with server(fake_for()) as web:
            assert (await web.post("/api/ops/login", json={"name": "a", "password": "x"})).status_code == 404

    run(scenario())


@pytest.mark.parametrize("demo_tms_key, sees", [(API_KEY, 1), ("another-key", 0), (None, 0)])
def test_the_demo_login_sees_only_chats_made_with_our_sandbox_key(monkeypatch, demo_tms_key, sees):
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    listed, opened = console([], password=DEMO, demo_tms_key=demo_tms_key)
    assert len(listed.json()["chats"]) == sees
    assert opened.status_code == (200 if sees else 404)


def test_the_list_holds_no_message_text_and_the_open_chat_hides_phones():
    texts = ["change my address", "flat 12, Sai Residency, near City Mall, 500081",
             "call me on 98765 43210"]
    listed, opened = console(texts, reason="ADDRESS_ISSUE")
    for private in ("Sai Residency", "City Mall", "500081", "43210", "text"):
        assert private not in listed.text
    body = opened.json()
    assert "Sai Residency" in opened.text
    assert "98765" not in opened.text and "•••••" in opened.text and "10" in opened.text
    assert "tms_key" not in opened.text and API_KEY not in opened.text
    assert body["chat"]["phone_last2"] is None or len(body["chat"]["phone_last2"]) == 2


def test_hide_phones():
    assert hide_phones("+91 98765-43210") == "+•• •••••-•••10"
    assert hide_phones("९८७६५४३२१०") == "••••••••१०"
    assert hide_phones("flat 12, 500081, DLVS09150802") == "flat 12, 500081, DLVS09150802"
    assert "98765" not in hide_phones("pincode 500081 9876543210")
    for text in ("ph9876543210", "no9876543210", "98765/43210", "98765, 43210"):
        assert "98765" not in hide_phones(text) and hide_phones(text).endswith("10")
    assert hide_phones("flat 12, Sai Residency, 500081") == "flat 12, Sai Residency, 500081"


@pytest.mark.parametrize("texts", [
    ["kal shaam ko bhejo", "haan"], ["நாளைக்கு மாலை அனுப்புங்க", "ஆமாம்"],
    ["कल शाम को भेजो, पैसे कितने देने हैं?"], ["kal shaam, discount milega?", "tum bekar ho"]])
def test_every_translated_reply_has_english(texts):
    _, opened = console(texts)
    agent = [m for m in opened.json()["messages"] if m["sender"] == "agent"][1:]
    assert agent
    for message in agent:
        if message["english"] is None:  # only a reply that was in English already
            assert not re.search(r"[ऀ-௿]|\b(hai|aap|hum)\b", message["text"])
        else:
            assert not re.search(r"[ऀ-௿]|\b(hai|aap|hum|nahi)\b", message["english"])


def test_what_we_understood_and_who_read_it():
    _, opened = console(["kal shaam ko bhejo", "haan"])
    first, second = [m for m in opened.json()["messages"] if m["sender"] == "customer"]
    assert first["understood"]["slot"] == "evening" and first["read_by"] == "code"
    assert first["understood"]["day"] and second["understood"] == {"answer": "yes"}


def test_gemini_is_named_and_its_text_is_not_stored():
    gemini = FakeGemini({"day": "2026-12-24", "slot": "evening"})
    _, opened = console(["naalaiku evening vaanga"], ai=gemini.reader())
    customer = [m for m in opened.json()["messages"] if m["sender"] == "customer"][0]
    assert customer["read_by"] in ("Gemini", "both") and customer["understood"]["day"] == "2026-12-24"
    assert "masked" not in opened.text and len(opened.json()["ai_calls"]) == 1
    assert "naalaiku" not in json.dumps(opened.json()["ai_calls"])


def test_stop_is_recorded_as_read_by_code():
    _, opened = console(["STOP"])
    customer = [m for m in opened.json()["messages"] if m["sender"] == "customer"][0]
    assert customer["understood"] == {"request": "opt_out"} and customer["read_by"] == "code"
