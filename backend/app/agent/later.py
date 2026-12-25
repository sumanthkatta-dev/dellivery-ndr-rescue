""""After X": what it rules out, in all four languages.

"Dopahar ke baad" is not an afternoon delivery: it leaves only the evening. A slot that starts
before X is ruled out. The evening stays when X falls inside it. "After tomorrow" rules out
today and tomorrow. "After lunch, don't come" says the opposite, and offers nothing.

The phrase is taken out of the text, so no reader takes the slot or day in it as a choice.
"""

import re
from datetime import date, timedelta

from .local_reader import SLOT_WORDS, TAMIL_SLOTS, LocalRules
from .refusals import CLAUSES, LEADING_NO, NOT_THEN, TAMIL_NEGATIVE

STARTS = {"morning": 7, "afternoon": 12, "evening": 16}
_NAMED = "|".join(sorted([*SLOT_WORDS, "lunch", "लंच", "noon"], key=len, reverse=True))
_TAMIL = "|".join(start for start, _ in TAMIL_SLOTS)
_HALF = r"(?:a\.?m\.?|p\.?m\.?|baje|बजे|o'?clock|மணி\S*)"
_CLOCK = rf"(?<![\d:/-])(?P<hour>[01]?\d|2[0-3])(?::\d\d)?(?:\s*(?P<half>{_HALF}))?"
_X = rf"(?:{_CLOCK}|(?P<named>(?:12\s+)?(?:{_NAMED})|(?:{_TAMIL})\S*))"
# "after lunch" comes first in English; "lunch ke baad" comes after in the other languages.
BEFORE_X = re.compile(rf"(?<!\bday )\bafter\s+(?:the\s+)?{_X}(?![\w:])"
                      r"(?!\s*(?:day|din|week|hour|hr|ghant|month|min))", re.I)
AFTER_X = re.compile(rf"(?<![\w]){_X}\s+(?:(?:ke|के)\s+(?:baa?d|बाद)|(?:அப்புறம்|பிறகு|மேல\S*))"
                     r"(?!\S)", re.I)
_DAY = r"(?P<day>[^\s,.!?]+)"
DAY_BEFORE = re.compile(rf"(?<!\bday )\bafter\s+{_DAY}", re.I)
DAY_AFTER_WORD = re.compile(rf"(?<!\S){_DAY}\s+(?:(?:ke|के)\s+(?:baa?d|बाद)|அப்புறம்|பிறகு)(?!\S)",
                            re.I)
REFUSING = {"not", "no", "don't", "dont", "cannot", "can't", "cant", "never"}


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


def _negated(before: str, after: str) -> bool:
    ahead = after.lower().replace("’", "'").split()[:3]
    behind = before.lower().replace("’", "'").split()[-3:]
    return (any(word in NOT_THEN or TAMIL_NEGATIVE.search(word) for word in ahead)
            or bool(REFUSING & set(behind)))


def later(text: str, today: date) -> tuple[str, frozenset, frozenset, str | None]:
    """(the text without the phrases, slots ruled out, days ruled out, the only slot left)."""
    reader, slots, days, wanted = LocalRules(), set(), set(), False
    pieces = CLAUSES.split(text)
    for index in range(0, len(pieces), 2):  # odd pieces are the separators
        for pattern in (AFTER_X, BEFORE_X):
            while match := pattern.search(pieces[index]):
                clause = pieces[index]
                before = LEADING_NO.sub(" ", clause[:match.start()])
                negated = _negated(before, clause[match.end():])
                gone = _ruled_out(match, negated)
                if not gone:
                    break
                slots |= gone
                wanted = wanted or not negated
                pieces[index] = f"{clause[:match.start()]} {clause[match.end():]}"
        for pattern in (DAY_AFTER_WORD, DAY_BEFORE):
            if match := pattern.search(pieces[index]):
                clause = pieces[index]
                found = reader._time_word([match["day"].lower()], 0, today)
                if found and found[0] == "day" and not _negated(
                        clause[:match.start()], clause[match.end():]):
                    days |= {today + timedelta(days=n)
                             for n in range((found[1] - today).days + 1)}
                    pieces[index] = f"{clause[:match.start()]} {clause[match.end():]}"
    if not slots and not days:
        return text, frozenset(), frozenset(), None
    left = [slot for slot in STARTS if slot not in slots]
    only = left[0] if wanted and len(left) == 1 else None
    return "".join(pieces), frozenset(slots), frozenset(days), only
