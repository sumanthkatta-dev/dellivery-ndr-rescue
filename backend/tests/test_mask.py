"""Messages that once leaked a name, a place or a number, and ones that must not be blocked."""

import pytest

from app.privacy.mask import mask


@pytest.mark.parametrize("text, secrets", [
    ("I am ravi kumar, come tomorrow", ["ravi", "kumar"]),
    ("mera naam Ravi Kumar hai", ["Ravi", "Kumar"]),
    ("Ravi here", ["Ravi"]),
    ("Imran bhai ko de dena", ["Imran"]),
    ("imran bhai ko de dena", ["imran"]),
    ("charminar ke bagal mein", ["charminar"]),
    ("बेगमपेट में दे देना", ["बेगमपेट"]),
    ("ravi.kumar at gmail dot com", ["ravi", "kumar", "gmail"]),
    ("flat three zero two", ["three", "zero", "two"]),
    ("TCS office pe bhej do", ["TCS"]),
    ("my office in madhapur", ["madhapur"]),
    ("Ravi Kumar", ["Ravi", "Kumar"]),
    ("I am Ahmed, come tomorrow", ["Ahmed"]),
    ("syed here", ["syed"]),
    ("main ravi hoon", ["ravi"]),
    ("मैं रवि हूँ", ["रवि"]),
    ("hello, ravi here", ["ravi"]),
    ("haan, main suresh bol raha hoon", ["suresh"]),
    ("ravi kumar bol raha hoon, kal aana", ["ravi", "kumar"]),
    ("speak to my husband Suresh", ["Suresh"]),
    ("speak to my husband suresh", ["suresh"]),
    ("customer Rajesh Sharma ko chahiye", ["Rajesh", "Sharma"]),
    ("Hello. Priya speaking", ["Priya"]),
    ("kal call Anita please", ["Anita"]),
    ("मेरा नाम रवि कुमार है", ["रवि", "कुमार"]),
    ("என் பெயர் ரவி, நாளை", ["ரவி"]),
    ("third floor, Sai Krishna, Madhapur", ["Sai", "Krishna", "Madhapur", "floor"]),
    ("Madhapur office pe bhej do", ["Madhapur"]),
    ("leave at Apollo Pharmacy", ["Apollo"]),
    ("home is by the temple in Ameerpet", ["Ameerpet", "temple"]),
    ("neighbour ko de do 2nd floor", ["floor"]),
    ("कूकटपल्ली भेज दो", ["कूकटपल्ली"]),
    ("மயிலாப்பூர் வீட்டுக்கு வாங்க", ["மயிலாப்பூர்"]),
    ("send it to madhapur", ["madhapur"]),
    ("kukatpally bhej dena", ["kukatpally"]),
    ("302 mein de dena", ["302"]),
    ("my otp is 4821", ["4821"]),
    ("call nine eight seven six five four three two one zero", ["nine", "eight", "seven", "zero"]),
    ("mera number nau aath saat chhe paanch hai", ["nau", "aath", "saat"]),
    ("एक दो तीन चार पांच छह", ["तीन", "चार"]),
    ("ஒன்பது எட்டு ஏழு ஆறு ஐந்து", ["எட்டு", "ஏழு"]),
    ("number is 98 76 54 32 10", ["98", "76"]),
])
def test_nothing_personal_is_left(text, secrets):
    masked = mask(text) or ""
    assert not [secret for secret in secrets if secret in masked]


@pytest.mark.parametrize("text", [
    "not tomorrow, I'm travelling, maybe after the weekend", "cash nahi hai online kar sakte hai kya",
    "I will pay by GPay", "मैं ऑनलाइन पैसे दे दूंगा", "எனக்கு இந்த பார்சல் வேண்டாம்", "முகவரி மாத்தணும்",
    "naalaiku evening vaanga", "venam return pannidunga", "aama seri", "kal nahi, parso shaam ko aana",
    "I am not at home tomorrow", "I'm busy, come Friday", "mere paas cash nahi hai", "5-6 baje aana",
    "25/12 ko nahi", "26 Dec 2026 please", "after 11:30 only", "Sorry, I missed your call. Monday please",
    "don't send it back", "पार्सल वापस भेज दो", "தள்ளுபடி தந்தால் எடுத்துக்கொள்கிறேன்", "kal jaldi bhej do", "kal call karke aana",
    "come at 5pm tomorrow if possible", "जल्दी भेज दो", "சீக்கிரம் அனுப்புங்க", "main bahar hoon", "kal office jaana hai, monday theek rahega", "I'm at the office tomorrow, come Monday",
    "कल ऑफिस जाना है", "theek hai bhai", "ok sir", "नहीं जी", "main kal nahi hoon", "कल मैं बाहर हूँ", "don't deliver on Sundays", "bhai kal bhej do", "do not come tomorrow"])
def test_ordinary_messages_go_through_unchanged(text):
    assert mask(text) == text

