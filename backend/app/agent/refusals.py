"""Finds days the customer has ruled out, in any of our languages, before anything reads them.

One clause at a time: "tomorrow is not possible, monday works" rules out tomorrow only. The
day word is taken out, so no reader can offer it. When in doubt a day is dropped and we ask:
one more question is better than a booking on the day they refused.
"""

import re
from datetime import date

from .local_reader import LocalRules

# Words that start a new thought. "nahi toh" (otherwise) is deliberately not one.
CLAUSES = re.compile(r"([,.!?;।\n]+|(?<!\S)(?:but|because|so|lekin|magar|लेकिन|मगर|ஆனா|ஆனால்)(?!\S))", re.I)
# Said about a day, these mean "not then".
NOT_THEN = set("""not won't wont can't cant cannot don't dont isn't unable impossible unavailable
away busy travelling traveling outside no nahi nahin nhi nai mat bahar bahaar नहीं नही मत बाहर
व्यस्त இல்ல இல்லை வேண்டாம் வேணாம் முடியாது மாட்டேன் வெளியூர் வெளியே
except excluding nobody none chhod chod chhodke chodke chhodkar alawa alava अलावा छोड़ छोड़कर
தவிர தவிர்த்து""".split())
TAMIL_NEGATIVE = re.compile(r"(?:ாதீ|ாதே|ாதிங்க|கூடாது|மாட்டோம்)")
HARMLESS = re.compile(r"\b(?:no problem|no issues?|no worries|why not)\b|\bkoi (?:baat|dikkat) nahi\b"
                      r"|कोई (?:बात|दिक्कत) नहीं|\bnot later than\b", re.I)
LEADING_NO = re.compile(r"^\s*(?:(?:ji|जी)\s+)?(?:no|nope|nahi|nahin|nhi|नहीं|இல்ல|இல்லை)(?:\s+(?:ji|जी))?(?=\s+\S)", re.I)
PAST = set("tha thi the था थी थे was were".split())
# "any day but tomorrow": this "but" refuses, it does not start a new thought.
ANY_BUT = re.compile(r"\b(any\s*(?:day|time)|every ?day|all days|whenever)\s+(?:is\s+(?:fine|ok|okay)\s+)?but\b", re.I)
# "nahi kal", "kal nahi": the "not" sits right against one of two days, so the reader can tell.
_NOT = r"(?:not|no|nahi|nahin|nhi|mat|नहीं|मत|வேண்டாம்|வேணாம்|இல்ல|இல்லை)"
DAY_AFTER = re.compile(r"\bday after (?:tomorrow|tmrw)\b", re.I)


def ruled_out(text: str, today: date) -> tuple[str, frozenset]:
    """(the text without the days they refused, those days)."""
    reader, refused = LocalRules(), set()
    pieces = CLAUSES.split(ANY_BUT.sub(r"\1 except", DAY_AFTER.sub("parso", text)))
    for index in range(0, len(pieces), 2):  # odd pieces are the separators
        clause = LEADING_NO.sub(" ", HARMLESS.sub(" ", pieces[index]))
        words = clause.split()
        lowered = [word.lower().replace("’", "'") for word in words]
        days = []  # (position, day)
        for at in range(len(lowered)):
            found = reader._time_word(lowered, at, today)
            if found and found[0] == "day":
                days.append((at, found[1]))
        marked = [at for at, word in enumerate(lowered)
                  if (word in NOT_THEN or TAMIL_NEGATIVE.search(word))
                  and not (PAST & set(lowered[max(at - 1, 0):at] + lowered[at + 1:at + 2]))
                  and lowered[at + 1:at + 2] not in (["toh"], ["to"], ["तो"])]
        if not days or not marked:
            continue
        if len({day for _, day in days}) > 1 and any(
                re.search(rf"(?<!\S){re.escape(lowered[at])}(?:\s+(?:ko|को))?\s+{_NOT}(?!\S)"
                          rf"|(?<!\S)(?:not|no)\s+{re.escape(lowered[at])}(?!\S)", " ".join(lowered))
                for at, _ in days):
            continue  # two days and a clear "not" on one of them: the reader sorts it out
        refused.update(day for _, day in days)
        gone = {at for at, _ in days}
        pieces[index] = " ".join(word for at, word in enumerate(words) if at not in gone)
    if not refused:
        return text, frozenset()
    return "".join(pieces), frozenset(refused)


# Things they can tell us not to do. In Indian languages the "not" follows ("wapas mat bhejo"),
# in English it comes first, so "cash nahi hai, online kar sakte hai" still asks to pay online.
_SUBJECTS = {
    "rto": r"return|cancel|send(?:\s+\w+)?\s+back|wapas|wapis|vapas|वापस|रद्द|कैंसल|रिटर्न|திருப்பி|ரத்து|கேன்சல்|ரிட்டர்ன்",
    "prepaid": r"online|upi|g\s?pay|phone\s?pe|paytm|prepaid|payment link|ऑनलाइन|ஆன்லைன",
    "address_update": r"address|adress|pata|पता|முகவரி"}
# Only helper words may stand between the "don't" and the thing: "cancel kar do, nahi chahiye"
# and "not interested, please cancel" are clear returns, with or without the comma.
_BEFORE = r"(?:don'?t|do not|never|no need to|won'?t|will not|can'?t|cannot)\s+(?:(?:want to|need to|have to|please|just)\s+)*"
_HELPER = (r"(?:kar|karo|karna|do|dena|bhej|bhejo|bhejna|ko|back|badlo|change|pay|payment|कर|करो|करना|करें|कीजिए"
           r"|भेजो|भेजें|भेजिए|भेजना|दें|बदलें|बदलो|भुगतान|पे|पेमेंट)")
_NOUN_HELPER = r"(?:karna|payment|करना|भुगतान|पेमेंट|பண்ண|செய்ய|செலுத்த)"
_AFTER = (rf"(?:(?:\s+{_HELPER}){{0,2}}\s+(?:mat|मत)"  # "return kar dena mat"
          rf"|(?:\s+{_NOUN_HELPER}){{0,2}}\s+(?:nahi|nahin|नहीं|வேண்டாம்|வேணாம்))(?!\S)")
_REFUSED = {action: re.compile(
    rf"\b{_BEFORE}(?:{subject})|(?:{subject})\S*{_AFTER}", re.I)
    for action, subject in _SUBJECTS.items()}
_TAMIL_VERB = {"rto": ("திருப்பி", "ரத்து", "கேன்சல்", "ரிட்டர்ன்"), "prepaid": ("ஆன்லைன",),
               "address_update": ("முகவரி",)}


def refused_actions(text: str) -> frozenset:
    """What they said not to do. Neither reader may then ask for it."""
    found = set()
    for clause in re.split(r"[,.!?;।\n]+", text.lower().replace("’", "'")):
        for action, pattern in _REFUSED.items():
            if pattern.search(clause) or (TAMIL_NEGATIVE.search(clause)
                                          and any(word in clause for word in _TAMIL_VERB[action])):
                found.add(action)
    return frozenset(found)
