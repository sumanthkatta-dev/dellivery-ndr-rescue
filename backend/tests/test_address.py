"""The local address reader and the opt-out check, without a server."""

import pytest

from app.agent.stop import is_opt_out
from app.privacy import address


@pytest.mark.parametrize("text, house, landmark, pincode", [
    ("12 Test Lane, near Test Gate, 400050", "12 Test Lane", "near Test Gate", "400050"),
    ("Flat 4B, Evening Star Apartments, opp SBI bank, pincode 560 034",
     "Flat 4B, Evening Star Apartments", "opp SBI bank", "560034"),
    ("2nd floor, 14 MG Road, behind the temple. 400001", "2nd floor, 14 MG Road",
     "behind the temple", "400001"),
    ("my new address is H.No. 7/2 Gandhi Nagar, landmark: blue water tank, 110001",
     "H.No. 7/2 Gandhi Nagar", "blue water tank", "110001"),
    ("B-204 Sunrise Towers, Andheri, next to metro station, 400053, my number is 9812345678",
     "B-204 Sunrise Towers, Andheri", "next to metro station", "400053"),
])
def test_full_address(text, house, landmark, pincode):
    found = address.read(text, expecting=True)
    assert (found.house, found.landmark, found.pincode) == (house, landmark, pincode)


def test_day_and_slot_are_left_over_and_building_names_are_not_slots():
    found = address.read("12 Morning Glory Society, near park, 400050 tomorrow evening",
                         expecting=True)
    assert found.house == "12 Morning Glory Society" and "tomorrow evening" in found.rest
    assert "Morning Glory" not in found.rest


@pytest.mark.parametrize("text", ["tomorrow evening", "24th morning", "24 dec evening",
                                  "yes", "near the metro tomorrow evening", "call 9812345678"])
def test_ordinary_messages_are_not_addresses(text):
    assert not address.read(text, expecting=False)


def test_five_digits_and_single_parts():
    assert address.read("40005", expecting=True).short_pincode
    assert address.read("flat 12", expecting=True).house == "flat 12"
    assert address.read("Ganesh temple", expecting=True, only_landmark_missing=True).landmark


def test_printing_a_result_shows_no_address():
    assert "Test Lane" not in repr(address.read("12 Test Lane, 400050", expecting=True))


@pytest.mark.parametrize("text", [
    "STOP", "stop.", "please stop", "Stop now", "stop msging me yaar", "stop messaging me",
    "yes stop messaging me", "Stop sending me messages", "unsubscribe", "opt out",
    "don't message me again", "do not contact me", "no more messages"])
def test_opt_out_phrases(text):
    assert is_opt_out(text)


@pytest.mark.parametrize("text", [
    "stop wasting my time", "Stop wasting my time!", "don't call, just deliver tomorrow",
    "stop by the gate", "don't message me before 10", "bus stop, near the school"])
def test_not_opt_out(text):
    assert not is_opt_out(text)
