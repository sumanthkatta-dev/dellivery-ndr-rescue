"""Reads house or flat, landmark and pincode out of a message, on our own server.

Address text is never sent to an AI. Whatever is not address is handed back in `rest`,
so the day and slot are read from that and "Evening Star Apartments" is not an evening.
"""

import re
from dataclasses import dataclass

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PINCODE = re.compile(r"(?:\bpin\s*(?:code)?\s*(?:is\b|:|-)?\s*)?(?<!\d)(\d{3} ?\d{3})(?!\d)", re.I)
SHORT_PINCODE = re.compile(r"(?:\bpin\s*(?:code)?\s*(?:is\b|:|-)?\s*)?(?<!\d)\d{5}(?!\d)", re.I)
LEAD_IN = re.compile(
    r"\b(?:change\s+(?:my\s+|the\s+)?address\s+to|(?:my\s+|the\s+)?(?:new\s+|correct\s+|full\s+)?"
    r"address\s*(?:is\b|:|-))\s*:?", re.I)
# Where talk about the delivery starts. Slot words alone are not here.
TALK = re.compile(
    r"\b(?:and\s+(?=deliver|come|send|pay)|deliver|come|send|tomorrow|tmrw|today|day after|"
    r"next week|please|pls|plz|(?:on\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)
LANDMARK = re.compile(
    r"\b(?:landmark\s*(?:is\b|:|-)?\s*|(?=(?:near|opp|opposite|behind|next to|beside|in front of)\b))",
    re.I)
HOUSE_WORD = re.compile(r"\b(?:flat|house|h\.?\s?no|door|plot|room|apartment|apt|shop|qtr|quarter|"
                        r"block|wing|tower|villa|building)\b", re.I)
STARTS_WITH_NUMBER = re.compile(
    r"^#?\s*(?:[a-z][\s/-]?)?\d+[a-z]?(?:[/-]\d*[a-z]?)*(?![\w]|\s*(?:st|nd|rd|th)\b(?!\s+floor))", re.I)
DATE = re.compile(r"^\d{1,2}\s*(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
AREA = re.compile(r"\b(?:road|rd|street|st|lane|nagar|colony|society|sector|phase|layout|main|cross|"
                  r"floor|apartments?|towers?|residency|enclave|marg|gali|chowk|heights|complex)\b", re.I)
CHAT = re.compile(r"\b(?:yes|no|not|ok|okay|thanks|thank|morning|afternoon|evening|pay|return|cancel|"
                  r"is|it|i|you|right|correct|wrong|change|address|what|why|how)\b|\?", re.I)


@dataclass(frozen=True)
class Found:
    house: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    short_pincode: bool = False  # 5 digits
    rest: str = ""

    def __bool__(self) -> bool:
        return bool(self.house or self.landmark or self.pincode or self.short_pincode)

    def __repr__(self) -> str:  # never print an address
        return "Found(...)"


def read(text: str, *, expecting: bool, only_landmark_missing: bool = False) -> Found:
    """expecting: we are collecting an address, so a bare "12 Test Lane" counts as one."""
    work = PHONE.sub(" ", text)
    pin = PINCODE.search(work)
    pincode = pin[1].replace(" ", "") if pin else None
    work = PINCODE.sub(",", work)
    short = bool(SHORT_PINCODE.search(work)) and not pincode
    work = LEAD_IN.sub(",", SHORT_PINCODE.sub(",", work))

    house, landmark, rest = [], None, []
    for segment in re.split(r"[,;\n]|(?<=[a-z]{3})\.\s", work):
        segment = segment.strip(" .:-")
        talk = TALK.search(segment)
        if talk:
            rest.append(segment[talk.start():])
            segment = segment[:talk.start()].strip(" .:-")
        mark = LANDMARK.search(segment)
        if mark:
            landmark = segment[mark.end():].strip(" .:-") or landmark
            segment = segment[:mark.start()].strip(" .:-")
        if not segment:
            continue
        numbered = bool(re.search(r"\d", segment))
        starts = ((HOUSE_WORD.search(segment) and numbered)
                  or (expecting and STARTS_WITH_NUMBER.search(segment) and not DATE.search(segment)))
        continues = (expecting or house or pincode) and (
            AREA.search(segment) or (house and not CHAT.search(segment)))
        (house if starts or continues else rest).append(segment)

    line = ", ".join(house) if any(re.search(r"\d", part) for part in house) else None
    if not line:
        rest += house
    if not (expecting or line or pincode):  # "near the metro" in passing is not an address change
        return Found(rest=text)
    if expecting and only_landmark_missing and not (line or landmark or pincode or short):
        whole = text.strip(" .:-")
        if whole and not CHAT.search(whole) and not TALK.search(whole):
            return Found(landmark=whole)
    return Found(line, landmark, pincode, short, " , ".join(rest))
