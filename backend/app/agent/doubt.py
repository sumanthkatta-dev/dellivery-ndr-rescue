"""Has our code understood the whole message? If not, the AI is asked too.

"Not sure" is the safe answer: it costs a fraction of a paisa. So a "not" or "except", two
different days, a condition, or any word we cannot explain all count.
"""

import re
from datetime import date

from . import local_reader as local
from . import reader as english
from .refusals import NOT_THEN, TAMIL_NEGATIVE

SPLIT = re.compile(r"[\s,.!?।;:\"()\[\]/+&-]+")
NEGATIVE = NOT_THEN | local.NOT | set("never nothing nobody none without except excluding stop "
                                      "chhod chod alawa alava अलावा छोड़कर தவிர".split())
CONDITION = set("""if unless after until till once when whenever depends depending maybe may might
perhaps probably but or either agar jab baad tabhi shayad lekin magar ya अगर जब बाद तभी शायद लेकिन
मगर या ஆனா ஆனால் அப்புறம் இருந்தா""".split())
# Everyday words that change nothing about when or what.
PLAIN = set("""i i'm im i'll ill me my we us our you u your it its it's this that the a an is are am be
will would can could shall should do does did to at on in for of with from and so then also just only
pls plz please kindly thanks thank thx you sir madam bhai bhaiya yaar ji hello hi hey namaste
come coming deliver delivery send bring drop get give want need like prefer free available home
house ghar pe par ko ka ki ke mein se hi bhi to toh wala wale time slot day date works work fine good
great ok okay yes sure perfect again order parcel package book booking schedule reschedule confirm
kar karo karna karenge karunga karungi kardo do de dena dijiye kijiye bhej bhejo bhejna bhejiye aana
aao aa jao jana chalega chalegi hoga hogi hai hain h hu hoon tha thi raha rahi rahunga mai main mera
meri mujhe hum aap apna abhi phir wapas lelo le lo
में पर को का की के से ही भी तो कर करो करें कीजिए दीजिए दें दो भेज भेजो भेजें भेजिए आना आओ आइए जाओ
चलेगा होगा है हैं हूँ था मैं मेरा मुझे हम आप अभी फिर घर समय दिन पार्सल ऑर्डर डिलीवरी कृपया जी भैया
sorry missed phone call was band ho kya sakta sakte sakti lunga lungi cash pay
माफ़ फ़ोन बंद था हो क्या सकता सकते लूँगा लूंगा नकद
மன்னிக்கவும் போன் எடுக்கவில்லை வாங்குகிறேன் பணம்
அனுப்பு அனுப்புங்க அனுப்புங்கள் வாங்க வாருங்கள் பண்ணுங்க செய்யுங்கள் எனக்கு நான் இந்த அந்த பார்சல்
ஆர்டர் டெலிவரி ஓகே சரி ப்ளீஸ்""".split())
KNOWN = (PLAIN | english.YES_WORDS | english.FILLERS | english.NO_WORDS | local.YES_WORDS
         | local.FILLERS | set(local.DAYS) | set(local.WEEKDAYS) | set(local.SLOT_WORDS)
         | set(english.SLOT_WORDS) | set(english.WEEKDAYS) | {"tmr", "baje", "am", "pm"})
TAMIL_KNOWN = ("நாளை", "மறுநாள்", "இன்று", "இன்னைக்கு", *local.TAMIL_WEEKDAYS,
               *(start for start, _ in local.TAMIL_SLOTS))
PHRASES = [english.RTO, english.PREPAID, english.ADDRESS_OK, english.ADDRESS, english.WANTS,
           english.DISCOUNT, english.ABUSE, english.OFF_TOPIC, local.RTO, local.PREPAID,
           local.ADDRESS_OK, local.ADDRESS, local.WANTS, local.DISCOUNT, local.ABUSE,
           local.OFF_TOPIC, local.NEXT_WEEK, local.LET_IT_BE, english.TIME, english.DAY_NUMBER,
           local.DATE_WORD]
BARE = set("no nope nah nahi nahin nhi नहीं नही இல்லை இல்ல ji जी sorry thanks".split())


def maybe_yes(text: str) -> bool:
    """A yes word among words we do not know ("ha akr"), with nothing that could turn it round.
    It counts only if the AI says yes as well."""
    said = set(local.words(text))
    return ("?" not in text and not local.laughter(text) and bool(said & local.AGREE_WORDS)
            and not said & (NEGATIVE | CONDITION | {"par", "पर", "later", "kya", "क्या"})
            and not TAMIL_NEGATIVE.search(text))


def unsure(text: str, today: date) -> bool:
    """True if something in the message may change its meaning and the code cannot tell how."""
    text = text.lower().replace("’", "'").replace("बजे", "baje").replace("மணிக்கு", "baje")
    words = [word for word in SPLIT.split(text) if word]
    if all(word in BARE for word in words):
        return False  # a plain "no" is clear
    text = re.sub(r"[,!?।;\n]+|\.(?!\d)", " ", text)  # "chahiye," is still "chahiye"
    for pattern in PHRASES:
        text = pattern.sub(" ", text)
    left = [word for word in SPLIT.split(text) if word]
    if any(word in NEGATIVE or word in CONDITION or TAMIL_NEGATIVE.search(word) for word in left):
        return True
    reader = local.LocalRules()
    days = {found[1] for at in range(len(words))
            if (found := reader._time_word(words, at, today)) and found[0] == "day"}
    if len(days) > 1:
        return True
    return any(word not in KNOWN and not word.isdigit() and not word.startswith(TAMIL_KNOWN)
               and any(c.isalpha() for c in word) for word in left)
