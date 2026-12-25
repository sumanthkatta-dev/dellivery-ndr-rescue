""""After X": what it rules out, in all four languages.

"Dopahar ke baad" is not an afternoon delivery: it leaves only the evening. A slot that starts
before X is ruled out. The evening stays when X falls inside it. "After tomorrow" rules out
today and tomorrow. "After lunch, don't come" and "after 2 I won't be home" say the opposite, and
offer nothing. When we cannot tell what the "not" is about, we choose no slot and ask.

The phrase is taken out of the text, so no reader takes the slot or day in it as a choice.
"""

import re
from datetime import date, timedelta

from .local_reader import SLOT_WORDS, TAMIL_SLOTS, LocalRules
from .refusals import CLAUSES, HARMLESS, LEADING_NO, NOT_THEN, TAMIL_NEGATIVE

STARTS = {"morning": 7, "afternoon": 12, "evening": 16}
_NAMED = "|".join(sorted([*SLOT_WORDS, "lunch", "लंच", "noon"], key=len, reverse=True))
_TAMIL = "|".join(start for start, _ in TAMIL_SLOTS)
_HALF = r"(?:a\.?m\.?|p\.?m\.?|baje|बजे|o'?clock|மணி\S*)"
_CLOCK = rf"(?<![\d:/-])(?P<hour>[01]?\d|2[0-3])(?::\d\d)?(?:\s*(?P<half>{_HALF}))?"
_X = rf"(?:{_CLOCK}|(?P<named>(?:12\s+)?(?:{_NAMED})|(?:{_TAMIL})\S*))"
# "after 1 jan" is a date and "after 2 din" a wait, not two o'clock.
_NOT_A_TIME = (r"(?!\s*(?:(?:st|nd|rd|th)\b|day|din|दिन|நாள்|week|hour|hr|ghant|घंट|month|min|tarikh|तारीख"
               r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)))")
# "after 2-3 days": taken out whole, so no reader sees "after 2".
WAIT = re.compile(r"\bafter\s+\d+\s*(?:-|–|to\b|or\b|and\b)\s*\d+\s*(?:days?|weeks?|hours?|hrs?|din)\b",
                  re.I)
# "after lunch" comes first in English; "lunch ke baad" comes after in the other languages.
BEFORE_X = re.compile(rf"(?<!\bday )\bafter\s+(?:the\s+)?{_X}(?![\w:])"
                      + _NOT_A_TIME, re.I)
AFTER_X = re.compile(rf"(?<![\w]){_X}\s+(?:(?:ke|के)\s+(?:baa?d|बाद)|(?:அப்புறம்|பிறகு|மேல\S*))"
                     r"(?!\S)", re.I)
_DAY = r"(?P<day>[^\s,.!?]+)"
DAY_BEFORE = re.compile(rf"(?<!\bday )\bafter\s+{_DAY}", re.I)
DAY_AFTER_WORD = re.compile(rf"(?<!\S){_DAY}\s+(?:(?:ke|के)\s+(?:baa?d|बाद)|அப்புறம்|பிறகு)(?!\S)",
                            re.I)


def _ruled_out(match, negated: bool) -> set:
    named = (match["named"] or "").lower()
    if named:
        if "lunch" in named or "लंच" in named:
            slot = "afternoon"
        elif named.endswith("noon") and "after" not in named:  # "noon", "12 noon": twelve
            return {"afternoon", "evening"} if negated else {"morning"}
        else:
            slot = SLOT_WORDS.get(named.split()[-1]) or next(
                value for start, value in TAMIL_SLOTS if named.startswith(start))
        if negated:
            return {"morning": {"afternoon", "evening"}, "afternoon": {"evening"}}.get(slot, set())
        return {"morning": {"morning"}, "afternoon": {"morning", "afternoon"}}.get(slot, set())
    hour, half = int(match["hour"]), (match["half"] or "").lower().replace(".", "")
    if half in ("am", "pm"):
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif hour < 8:  # "after 2" is two in the afternoon
        hour += 12
    if not 7 < hour < 20:
        return set()
    if negated:
        return {slot for slot, start in STARTS.items() if start >= hour or slot == "evening"}
    return {slot for slot, start in STARTS.items() if start < hour and slot != "evening"}


def _negative(clause: str) -> bool:
    """Does this clause say "not then" about anything?"""
    text = HARMLESS.sub(" ", clause.lower().replace("’", "'"))
    text = re.sub(r"(?<!\S)(?:nahi|nahin|नहीं)\s+(?:toh|to|तो)(?!\S)", " ", text)  # "otherwise"
    text = LEADING_NO.sub(" ", text)
    return any(word in NOT_THEN or word == "never" or TAMIL_NEGATIVE.search(word)
               for word in text.split())


def _times_in(clause: str, today: date) -> list:
    words = clause.lower().split()
    found = (LocalRules()._time_word(words, at, today) for at in range(len(words)))
    return [(kind, value) for kind, value, _ in filter(None, found)]


def _unclear(rest: str, others: list, today: date) -> bool:
    """A "not" that may be about something else, or may sit in another clause.

    rest is the clause without the "after X" phrase; others are the other clauses."""
    if _negative(rest):  # "don't come in the morning, come after 5", "kal nahi parso ..."
        times = _times_in(rest, today)
        return any(kind == "slot" for kind, _ in times) or len(set(times)) > 1
    return any(_negative(other) and not _times_in(other, today) and len(other.split()) > 1
               for other in others)  # "after 2, I won't be home"


def later(text: str, today: date) -> tuple[str, frozenset, frozenset, str | None]:
    """(the text without the phrases, slots ruled out, days ruled out, the only slot left)."""
    reader, slots, days, wanted = LocalRules(), set(), set(), False
    pieces = CLAUSES.split(WAIT.sub(" ", text))
    changed = bool(WAIT.search(text))
    for index in range(0, len(pieces), 2):  # odd pieces are the separators
        for pattern in (AFTER_X, BEFORE_X):
            while match := pattern.search(pieces[index]):
                clause = pieces[index]
                rest = f"{clause[:match.start()]} {clause[match.end():]}"
                if _unclear(rest, pieces[:index:2] + pieces[index + 2::2], today):
                    pieces[index], changed = rest, True
                    continue
                negated = _negative(rest)
                gone = _ruled_out(match, negated)
                if not gone:
                    break
                slots |= gone
                wanted = wanted or not negated
                pieces[index] = rest
        for pattern in (DAY_AFTER_WORD, DAY_BEFORE):
            if match := pattern.search(pieces[index]):
                clause = pieces[index]
                found = reader._time_word([match["day"].lower()], 0, today)
                rest = f"{clause[:match.start()]} {clause[match.end():]}"
                if found and found[0] == "day" and not _negative(rest):
                    days |= {today + timedelta(days=n)
                             for n in range((found[1] - today).days + 1)}
                    pieces[index] = rest
    if not slots and not days and not changed:
        return text, frozenset(), frozenset(), None
    left = [slot for slot in STARTS if slot not in slots]
    only = left[0] if wanted and len(left) == 1 else None
    return "".join(pieces), frozenset(slots), frozenset(days), only
