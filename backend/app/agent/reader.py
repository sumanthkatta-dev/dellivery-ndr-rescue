"""Turns a customer's message into structured data. Code, not the reader, decides what to do.

Today this is simple English rules. Gemini will be another class with the same `read`.
"""

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Protocol


@dataclass(frozen=True)
class Reading:
    day: date | None = None       # the day they asked for, allowed or not
    far_day: bool = False         # "next week" and the like: a day we cannot work out
    slot: str | None = None
    rejected_days: frozenset = frozenset()
    rejected_slots: frozenset = frozenset()
    yes: bool = False             # agreement, and nothing else apart from a day or slot
    no: bool = False
    action: str | None = None     # address_update, prepaid or rto
    wants: bool = False           # "I want it"
    address_ok: bool = False      # "the address is correct"
    abusive: bool = False         # separate from the request: an angry customer still gets help
    discount: bool = False        # asks for a discount or a refund
    off_topic: bool = False
    other_days: frozenset = frozenset()  # every day named, when there is more than one
    argued: frozenset = frozenset()  # of those, days they gave a reason against
    soft_yes: bool = False        # "done", "y": agreement only as an answer to "Is that right?"

    @property
    def understood(self) -> bool:
        return bool(self.day or self.far_day or self.slot or self.rejected_days
                    or self.rejected_slots or self.yes or self.no or self.action
                    or self.wants or self.address_ok)


class Reader(Protocol):
    async def read(self, text: str, today: date) -> Reading: ...


SLOT_WORDS = {"morning": "morning", "mrng": "morning", "morn": "morning",
              "afternoon": "afternoon", "noon": "afternoon",
              "evening": "evening", "eve": "evening", "tonight": "evening"}
WEEKDAYS = {name: number for number, names in enumerate([
    ("monday", "mon"), ("tuesday", "tue", "tues"), ("wednesday", "wed"),
    ("thursday", "thu", "thur", "thurs"), ("friday", "fri"), ("saturday", "sat"),
    ("sunday",)]) for name in names}
NEAR_DAYS = {"day after tomorrow": 2, "tomorrow": 1, "tmrw": 1, "tmr": 1,
             "today": 0, "tonight": 0}
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

DAY_OR_SLOT = "|".join(sorted([*NEAR_DAYS, *WEEKDAYS, *SLOT_WORDS], key=len, reverse=True))
REJECTED = re.compile(
    rf"\b(?:not|no|don'?t come|don'?t deliver|do not come|do not deliver)\s+"
    rf"(?:on\s+|in the\s+|the\s+)?({DAY_OR_SLOT})\b")
DAY_NUMBER = re.compile(
    rf"\b(\d{{1,2}})(?:\s*(?:st|nd|rd|th)\b(?:\s+({'|'.join(MONTHS)})[a-z]*)?"
    rf"|\s+({'|'.join(MONTHS)})[a-z]*)")

YES_WORDS = {"yes", "yeah", "yep", "ya", "ok", "okay", "sure", "confirm", "confirmed",
             "correct", "right"}
YES_PHRASES = ("go ahead", "that works", "sounds good", "book it", "do it", "just send it")
# Words that add nothing to a yes. Anything not listed ("but", "not", "stop") means it is not one.
FILLERS = {"please", "pls", "plz", "thanks", "thank", "you", "it", "that", "is", "that's",
           "thats", "it's", "fine", "good", "great", "perfect", "and", "then", "so", "book",
           "the", "on", "in", "for"}
NO_WORDS = {"no", "nope", "nah", "cancel", "wrong", "incorrect"}
# "no problem" is not a no. With "yup" and the rest, it is a yes only while we are asking.
SOFT_YES = re.compile(r"\bno (?:problem|issues?)\b|(?<![\w'])(?:yup|y|done)(?![\w'])|👍")
SKIN_TONE = re.compile("[\U0001F3FB-\U0001F3FF\uFE0F]")

# Clock times. A slot runs: morning to 12, afternoon 12 to 16, evening 16 to 20.
_SUFFIX = r"(?:\s*(?P<{0}>[ap])\.?m\.?(?![a-z])|\s*(?:baje|o'?clock)\b)"
_HOUR = r"(?P<{0}>1[0-2]|0?[1-9])(?::[0-5]\d)?"
TIME = re.compile(
    r"(?:\b(?P<word>after|before|by|at|around|between)\s+)?(?<![\d:/-])" + _HOUR.format("hour")
    + "(?:" + _SUFFIX.format("half") + r"|(?<=:\d\d)"
    # A bare number counts only after "after 6" and the like, at the end of a phrase.
    + r"|(?(word)(?=\s*(?:$|[.,!?]|please\b|pls\b|is\b|works\b|only\b|tomorrow\b|tmrw\b|today\b|(?:and|to|-)\s*\d))|(?!)))"
    + r"(?:\s*(?:and|to|-)\s*" + _HOUR.format("end") + _SUFFIX.format("end_half") + ")?")
QUESTION = re.compile(r"^\W*(?:what|who|which|why|how|tell me|can you|do you|did|is|are|will)\b|\?")
DELIVERY_WORDS = re.compile(
    r"\b(?:deliver\w*|come|send|orders?|parcel|package|reattempt|book\w*|slots?|times?|arriv\w*|"
    r"reach|pay\w*|address|return|cancel)\b")
# "not after 6pm", "don't come at 10am": a time they refuse.
NEGATED_TIME = re.compile(r"\b(?:not|no|don'?t come|don'?t deliver|do not come|do not deliver)\s+"
                          + TIME.pattern)


def clock_slot(match) -> str | None:
    """The slot a time falls in, or None if we do not deliver then."""
    hour = int(match["hour"])
    half = match["half"] or match["end_half"]  # "between 2 and 4pm"
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    elif hour < 8:  # "after 6" means the evening, "10 baje" the morning
        hour += 12
    if match["word"] == "before":
        hour -= 1
    if not 7 <= hour < 20:
        return None
    return "morning" if hour < 12 else "afternoon" if hour < 16 else "evening"


ABUSE = re.compile(
    r"(?:\b(?:u|you)(?:\s+(?:guys|people|all))?\s+(?:r|are)\s+(?:a\s+|such\s+)?)?"
    r"\b(?:stop wasting my time|wasting my time|waste of time|useless|idiots?|stupid|bakwas|"
    r"bloody|frauds?|scam(?:mers)?|cheats?|cheaters|pathetic|worst|nonsense|rubbish|garbage|joke|"
    r"shut up|wtf|damn|fuck\w*)\b(?:\s+(?:people|service|company|guys|fellows))?")
NEGATION = r"(?<!not )(?<!don't )(?<!dont )(?<!can't )(?<!cant )(?<!cannot )(?<!won't )(?<!never )"
PREPAID = re.compile(
    NEGATION + r"\b(?:pay(?:ing)?\s+(?:it\s+)?(?:online|now)|online payment|pre-?paid|"
    r"(?:pay\w*\s+)?(?:by|via|with|through)\s+(?:upi|card)|payment link)\b")
RTO = re.compile(
    NEGATION + r"\b(?:return (?:it|this|the order|the parcel|my order)|send (?:it|this) back|"
    r"cancel (?:it|this|the order|my order|the delivery)|not interested|never ordered|"
    r"no longer (?:want|need)|return(?=\s*(?:please|pls)?\s*[.!]*$)|"
    r"(?:didn'?t|did not) order(?: (?:it|this|that|anything))?|"
    r"take (?:it|this|the order|the parcel) back)\b"
    r"|\b(?:don'?t|dont|do not) (?:want|need) (?:it|this|that|the order|the parcel)\b"
    r"(?!\s+(?:today|tomorrow|tmrw|now|in the|on ))")
ADDRESS = re.compile(
    r"\b(?:change|update|correct|wrong|new|different)\b.{0,20}\baddress\b"
    r"|\baddress\b.{0,20}\b(?:wrong|changed|change|update)\b|\bshifted\b")
ADDRESS_OK = re.compile(r"\baddress\b(?:\s+is)?\s+(?:correct|right|fine|the same|same|ok)\b")
WANTS = re.compile(NEGATION + r"\b(?:(?:i )?(?:still )?want (?:it|this|the order)|keep it)\b")
DISCOUNT = re.compile(r"\b(?:discount|refund|cash ?back|money back|coupon|waive|offer|compensation)\b")
OFF_TOPIC = re.compile(r"\b(?:cricket|football|match|score|weather|movie|song|election|news|"
                       r"recommend|which (?:phone|mobile)|politics|ipl|"
                       r"(?:gold|silver|petrol|stock|share) (?:price|rate|market))\b")


class EnglishRules:
    async def read(self, text: str, today: date) -> Reading:
        text = SKIN_TONE.sub("", text.lower().replace("’", "'"))
        address_ok = bool(ADDRESS_OK.search(text))
        action = ("rto" if RTO.search(text) else "prepaid" if PREPAID.search(text)
                  else "address_update" if ADDRESS.search(text) and not address_ok else None)
        extra = dict(action=action, address_ok=address_ok, wants=bool(WANTS.search(text)),
                     abusive=bool(ABUSE.search(text)), discount=bool(DISCOUNT.search(text)),
                     off_topic=bool(OFF_TOPIC.search(text)))
        # "What is the score today?" asks about something else: its "today" books nothing.
        asked = bool(QUESTION.search(text)) and not DELIVERY_WORDS.search(text)
        if asked and extra["off_topic"] and not (action or extra["wants"]):
            text = re.sub(r"\b(?:today|tonight)\b", " ", text)
        text = ABUSE.sub(" ", text)  # "u guys r a joke, just send it" is still a yes

        rejected_days, rejected_slots = set(), set()
        for word in REJECTED.findall(text):
            if word in SLOT_WORDS:
                rejected_slots.add(SLOT_WORDS[word])
            else:
                rejected_days.add(self._day(word, today))
        text = REJECTED.sub(" ", text)
        for refused in NEGATED_TIME.finditer(text):
            if refused["word"] != "before" and clock_slot(refused):  # "not before 6" bans nothing
                rejected_slots.add(clock_slot(refused))
        text = NEGATED_TIME.sub(" ", text)

        day_and_slot = re.compile(rf"\b(?:{DAY_OR_SLOT})\b|{DAY_NUMBER.pattern}")
        found = re.findall(rf"\b(?:{DAY_OR_SLOT})\b", text)
        slots_named = {SLOT_WORDS[w] for w in found if w in SLOT_WORDS}
        days_named = {self._day(w, today) for w in found if w in NEAR_DAYS or w in WEEKDAYS}

        day, far_day = None, False
        number = DAY_NUMBER.search(text)
        near = next((w for w in NEAR_DAYS if re.search(rf"\b{w}\b", text)), None)
        weekday = re.search(rf"\b({'|'.join(WEEKDAYS)})\b", text)
        if number:  # "24th" or "24 Dec" is the most exact thing they can say
            day = self._day_of_month(int(number[1]), number[2] or number[3], today)
            if day and days_named - {day}:  # "Friday 24th" when the 24th is a Thursday
                day = None
            far_day = day is None
        elif near:
            day = self._day(near, today)
        elif weekday:
            day = self._day(weekday[1], today)
        elif re.search(r"\bnext (week|month)\b", text):
            far_day = True

        slot = next((SLOT_WORDS[w] for w in re.findall(r"[a-z]+", text) if w in SLOT_WORDS), None)
        time = TIME.search(text)
        if time and not slot:  # "evening, 6 baje" keeps the word they used
            slot = clock_slot(time)

        rest = text  # the yes check looks at what is left after days, slots and the request
        for said in (RTO, PREPAID, ADDRESS_OK, WANTS):  # "yes, return it" is a yes
            rest = said.sub(" ", rest)
        for phrase in YES_PHRASES:
            rest = rest.replace(phrase, " yes ")
        rest = TIME.sub(" ", day_and_slot.sub(" ", rest))
        soft = bool(SOFT_YES.search(rest))
        rest = SOFT_YES.sub(" ", rest)
        rest_words = re.findall(r"[a-z'0-9]+", rest)
        agreeing = ("?" not in text  # "is that right?" asks, it does not agree
                    and len(slots_named) < 2 and len(days_named) < 2
                    and all(w in YES_WORDS | FILLERS for w in rest_words))
        yes = agreeing and not soft and any(w in YES_WORDS for w in rest_words)
        soft_yes = agreeing and soft
        words = re.findall(r"[a-z']+", SOFT_YES.sub(" ", text))
        no = not (yes or soft_yes) and any(w in NO_WORDS for w in words)
        return Reading(day, far_day, slot, frozenset(rejected_days), frozenset(rejected_slots),
                       yes, no, soft_yes=soft_yes, **extra)

    @staticmethod
    def _day(word: str, today: date) -> date:
        if word in NEAR_DAYS:
            return today + timedelta(days=NEAR_DAYS[word])
        return today + timedelta(days=(WEEKDAYS[word] - today.weekday()) % 7)

    @staticmethod
    def _day_of_month(number: int, month: str | None, today: date) -> date | None:
        """The next date with this day number, if it is within a month and the month agrees."""
        for n in range(32):
            day = today + timedelta(days=n)
            if day.day == number and (month is None or MONTHS[day.month - 1] == month):
                return day
        return None

    @staticmethod
    def answer(reading: Reading) -> Reading:
        """The same message, read as the answer to "Is that right?"."""
        return replace(reading, yes=True, no=False) if reading.soft_yes else reading
