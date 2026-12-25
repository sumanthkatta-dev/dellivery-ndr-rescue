"""One reading of one message: the address on our own code first, then day, slot and yes.

The chat flow and evals/run_samples.py both use this, so the score is of what really runs.
"""

from dataclasses import replace
import re
from datetime import date

from app.privacy import address

from .later import later
from .local_reader import LocalRules, words
from .reader import Reader, Reading
from .refusals import DAY_AFTER, refused_actions, ruled_out


# "kal, nahi toh parso" and "tomorrow or friday" give a first choice. Without one of these, two
# days mean we do not know which they want: "kal office jaana hai, monday theek rahega".
CHOICE = re.compile(r"(?<!\S)(?:or|ya|nahi\s+toh?|nahin\s+toh?|warna|varna|otherwise|else|if not|या|वरना|"
                    r"नहीं\s+तो|அல்லது|இல்லன்னா|இல்லாட்டி|இல்லை\s*என்றால்)(?!\S)", re.I)


def days_named(text: str, today: date) -> frozenset:
    tokens = words(DAY_AFTER.sub("parso", text))
    found = (LocalRules()._time_word(tokens, at, today) for at in range(len(tokens)))
    return frozenset(item[1] for item in found if item and item[0] == "day")


# "kal office jaana hai, monday theek rahega": the part with a reason in it names the day they
# cannot do. A place alone ("office") is not a reason: they may want it delivered there.
REASON = re.compile(r"(?<!\S)(?:jaana|jana|jaunga|jaungi|going|shaadi|shadi|wedding|exam|interview|"
                    r"travel\w*|busy|bahar|kaam|meeting|जाना|शादी|परीक्षा|काम|व्यस्त|बाहर|"
                    r"கல்யாணம்|தேர்வு|வேலை\S*|போகணும்|பிஸி)(?!\S)", re.I)
CLAUSE = re.compile(r"[,.;!?।\n]|(?<!\S)(?:so|and|but|isliye|aur|lekin|par|इसलिए|और|लेकिन)(?!\S)", re.I)


def days_argued(text: str, today: date) -> frozenset:
    days = set()
    for part in CLAUSE.split(text):
        named = days_named(part, today) if REASON.search(part) else ()
        if len(named) == 1:  # two days in one part: we cannot tell which the reason is about
            days |= named
    return frozenset(days)


async def understand(reader: Reader, text: str, today: date, *, collecting: bool,
                     only_landmark_missing: bool = False) -> tuple[Reading, address.Found]:
    original = address.plain(text)  # Hindi and Tamil digits
    original, not_slots, not_days, only = later(original, today)  # "after lunch"
    text, refused = ruled_out(original, today)  # "not tomorrow": no reader sees that day
    refused |= not_days
    reading = await reader.read(text, today)
    found = address.read(original if not refused else text, expecting=collecting or reading.action == "address_update",
                         only_landmark_missing=only_landmark_missing)
    if found:  # read day, slot and yes from what is left once the address is taken out
        rest = await reader.read(found.rest, today)
        reading = replace(rest, action="address_update", abusive=reading.abusive,
                          discount=reading.discount)
    if refused:
        reading = replace(reading, rejected_days=reading.rejected_days | refused, yes=False,
                          day=None if reading.day in refused else reading.day)
    if not_slots:
        refused_slots = reading.rejected_slots | not_slots
        slot = reading.slot or only
        reading = replace(reading, rejected_slots=refused_slots,
                          slot=None if slot in refused_slots else slot)
    not_these = refused_actions(original)
    if reading.action in not_these:
        reading = replace(reading, action=None)
    if "rto" in not_these:  # "do not cancel it" is not a "no", which can mean return it
        reading = replace(reading, no=False)
    named = days_named(original, today)
    if len(named) > 1 and not CHOICE.search(original):  # a second choice is not a refused day
        reading = replace(reading, other_days=named, argued=days_argued(original, today))
        if len(named - reading.rejected_days) > 1:
            reading = replace(reading, day=None, yes=False)  # ask, or let the AI say which
    return reading, found
