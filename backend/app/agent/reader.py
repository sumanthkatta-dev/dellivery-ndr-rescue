"""Turns a customer's message into structured data. Code, not the reader, decides what to do.

Today this is simple English rules. Gemini will be another class with the same `read`.
"""

import re
from dataclasses import dataclass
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
    r"no longer (?:want|need)|return(?=\s*(?:please|pls)?\s*[.!]*$))\b"
    r"|\b(?:don'?t|dont|do not) (?:want|need) (?:it|this|that|the order|the parcel)\b"
    r"(?!\s+(?:today|tomorrow|tmrw|now|in the|on ))")
ADDRESS = re.compile(
    r"\b(?:change|update|correct|wrong|new|different)\b.{0,20}\baddress\b"
    r"|\baddress\b.{0,20}\b(?:wrong|changed|change|update)\b|\bshifted\b")
ADDRESS_OK = re.compile(r"\baddress\b(?:\s+is)?\s+(?:correct|right|fine|the same|same|ok)\b")
WANTS = re.compile(NEGATION + r"\b(?:(?:i )?(?:still )?want (?:it|this|the order)|keep it)\b")
DISCOUNT = re.compile(r"\b(?:discount|refund|cash ?back|money back|coupon|waive|offer|compensation)\b")
OFF_TOPIC = re.compile(r"\b(?:cricket|football|match|score|weather|movie|song|election|news|"
                       r"recommend|which (?:phone|mobile)|politics)\b")


class EnglishRules:
    async def read(self, text: str, today: date) -> Reading:
        text = text.lower().replace("’", "'")
        address_ok = bool(ADDRESS_OK.search(text))
        action = ("rto" if RTO.search(text) else "prepaid" if PREPAID.search(text)
                  else "address_update" if ADDRESS.search(text) and not address_ok else None)
        extra = dict(action=action, address_ok=address_ok, wants=bool(WANTS.search(text)),
                     abusive=bool(ABUSE.search(text)), discount=bool(DISCOUNT.search(text)),
                     off_topic=bool(OFF_TOPIC.search(text)))
        text = ABUSE.sub(" ", text)  # "u guys r a joke, just send it" is still a yes

        rejected_days, rejected_slots = set(), set()
        for word in REJECTED.findall(text):
            if word in SLOT_WORDS:
                rejected_slots.add(SLOT_WORDS[word])
            else:
                rejected_days.add(self._day(word, today))
        text = REJECTED.sub(" ", text)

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

        words = re.findall(r"[a-z']+", text)
        rest = text  # the yes check looks at what is left after days, slots and the request
        for said in (RTO, PREPAID, ADDRESS_OK, WANTS):  # "yes, return it" is a yes
            rest = said.sub(" ", rest)
        for phrase in YES_PHRASES:
            rest = rest.replace(phrase, " yes ")
        rest = day_and_slot.sub(" ", rest)
        rest_words = re.findall(r"[a-z'0-9]+", rest)
        yes = ("?" not in text  # "is that right?" asks, it does not agree
               and len(slots_named) < 2 and len(days_named) < 2
               and any(w in YES_WORDS for w in rest_words)
               and all(w in YES_WORDS | FILLERS for w in rest_words))
        no = not yes and any(w in NO_WORDS for w in words)
        return Reading(day, far_day, slot, frozenset(rejected_days), frozenset(rejected_slots),
                       yes, no, **extra)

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
