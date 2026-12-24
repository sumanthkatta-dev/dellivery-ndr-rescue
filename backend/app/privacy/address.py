"""Reads house or flat, landmark and pincode out of a message, on our own server.

Address text is never sent to an AI. Whatever is not address is handed back in `rest`,
so the day and slot are read from that and "Evening Star Apartments" is not an evening.
"""

import re
import unicodedata
from dataclasses import dataclass

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PIN_WORD = (r"(?:\bpin\s*(?:co?de?)?|पिन(?:\s*कोड)?|பின்(?:\s*கோடு)?|அஞ்சல்\s*குறியீடு(?:\s*எண்)?)"
            r"\s*(?:is\b|:|-|है)?\s*")
PINCODE = re.compile(rf"(?:{PIN_WORD})?(?<!\d)(\d{{3}} ?\d{{3}})(?!\d)", re.I)
SHORT_PINCODE = re.compile(rf"(?:{PIN_WORD})?(?<!\d)\d{{5}}(?!\d)", re.I)
# Words that announce an address. They are dropped, and what follows is read as one.
LEAD_IN = re.compile("|".join([
    # English
    r"\bchange\s+(?:my\s+|the\s+)?address\s+to\b",
    r"(?:\b(?:my|the)\s+)?\baddress\s+(?:is\s+)?(?:wrong|incorrect|not\s+(?:correct|right))\b"
    r"(?:[\s.,!:-]*(?:it\s+is|it'?s|(?:the\s+)?(?:correct|right)\s+(?:one|address)\s+is)\b)?",
    r"\b(?:house|flat|door)\s*(?:no\.?|number)\s+(?:is\s+|was\s+)?missing\b",
    r"(?:\b(?:my|the)\s+)?(?:\b(?:new|correct|full|complete)\s+)?\baddress\s*(?:is\b|:|-)",
    # Hinglish
    r"\b(?:address|adress|pata)\s+(?:galat|wrong|sahi\s+(?:nahi|nahin))(?:\s+likha)?"
    r"(?:\s+(?:hai|h|tha)\b)?",
    r"\b(?:ghar|makan|flat|house)\s+(?:ka\s+)?(?:number|no\.?)\s+(?:missing|nahi|nahin)"
    r"(?:\s+(?:hai|h|tha)\b)?",
    r"\b(?:sahi|naya|poora|pura)\s+(?:address|adress|pata)\b(?:\s+(?:ye|yeh)\b)?(?:\s+hai\b)?",
    # Hindi
    r"पता\s+(?:ग\u093c?लत|सही\s+नहीं|बदल\s+गया)(?:\s+(?:है|था))?",
    r"(?:घर|मकान|फ्लैट)\s+(?:का\s+)?नंबर\s+(?:छूट\s+गया|गायब|नहीं|मिसिंग)(?:\s+(?:है|था))?",
    r"(?:सही|नया|पूरा)\s+पता(?:\s+यह)?(?:\s+है)?",
    # Tamil
    r"(?:சரியான|புதிய|முழு)\s+முகவரி",
    r"முகவரி\s+(?:தவறானது|தவறு|தப்பு)",
    r"(?:வீட்டு|கதவு)\s+எண்\s+(?:விடுபட்டது|இல்லை|காணவில்லை)",
]), re.I)
# Where talk about the delivery starts. Slot words alone are not here.
TALK = re.compile(
    r"\b(?:and\s+(?=deliver|come|send|pay)|deliver|come|send|tomorrow|tmrw|today|day after|"
    r"next week|please|pls|plz|(?:on\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"kal\b|parso\b|aaj\b|bhej|(?:after|before|around|by)\s+\d{1,2}\s*(?:[ap]\.?m|baje)|"
    r"\d{1,2}\s*(?:[ap]m|baje)\b)"
    r"|(?<!\S)(?:कल|परसों|आज|भेज|நாளை|இன்று|அனுப்ப)", re.I)
# A landmark announced before the place, or marked after it.
LANDMARK = re.compile(
    r"\b(?:landmark\s*(?:is\b|:|-)?\s*|(?=(?:near|opp|opposite|behind|next to|beside|in front of)\b))",
    re.I)
NEAR = re.compile(r"^(?:near(?:\s*by)?|close to)\s+(?:to\s+)?", re.I)
AFTER_PLACE = [  # (words that follow the place, what to keep in front of it)
    (re.compile(r"\s*(?<!\S)(?:के\s+(?:पास|नज\u093c?दीक|करीब)|ke\s+(?:paas|pass|pas|nazdeek|nazdik|kareeb)|"
                r"அருகில்|அருகே|பக்கத்தில்|கிட்ட|near)$", re.I), ""),
    (re.compile(r"\s*(?<!\S)(?:के\s+सामने|ke\s+(?:saamne|samne)|எதிரில்|எதிரே)$", re.I), "opposite "),
    (re.compile(r"\s*(?<!\S)(?:के\s+पीछे|ke\s+(?:peeche|piche|pichhe)|பின்னால்|பின்புறம்)$", re.I), "behind "),
]
# With no comma, "Sector 21 SBI ATM ke paas": the landmark starts after the last number or area word.
HOUSE_THEN_MARK = re.compile(
    r"^(.*\d.*?\b(?:road|street|lane|nagar|colony|society|sector\s*\d+|phase\s*\d+|apartments?|"
    r"towers?|residency|enclave|heights|complex)|.*?\b(?:flat|house|plot|door)\s*(?:no\.?\s*)?\d+)"
    r"\s+(\S.*)$", re.I)
COPULA = re.compile(r"(?:^|\s+)(?:hai|hain|tha|है|हैं|था)$", re.I)
DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "0123456789" * 2)
HOUSE_WORD = re.compile(r"\b(?:flat|house|h\.?\s?no|door|plot|room|apartment|apt|shop|qtr|quarter|"
                        r"block|wing|tower|villa|building|ghar|makan)\b"
                        r"|(?<!\S)(?:मकान|घर|फ्लैट|प्लॉट|வீட்டு|கதவு)|^no\.?\s*\d", re.I)
STARTS_WITH_NUMBER = re.compile(
    r"^#?\s*(?:no\.?\s*)?(?:[a-z][\s/-]?)?\d+[a-z]?(?:[/-]\d*[a-z]?)*(?![\w]|\s*(?:st|nd|rd|th)\b(?!\s+floor))", re.I)
DATE = re.compile(r"^\d{1,2}\s*(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
AREA = re.compile(r"\b(?:road|rd|street|st|lane|nagar|colony|society|sector|phase|layout|main|cross|"
                  r"floor|apartments?|towers?|residency|enclave|marg|gali|chowk|heights|complex|salai)\b"
                  r"|नगर|कॉलोनी|रोड|மார்க்|நகர்|சாலை|தெரு", re.I)
CHAT = re.compile(r"\b(?:yes|no|not|ok|okay|thanks|thank|morning|afternoon|evening|pay|return|cancel|"
                  r"is|it|i|you|right|correct|wrong|change|address|what|why|how|sorry|haan|nahi|sahi)\b"
                  r"|(?<!\S)(?:हाँ|नहीं|सही|माफ़|ஆம்|சரி)|\?", re.I)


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


def plain(text: str) -> str:
    """Hindi and Tamil digits become 0-9, and each letter is stored one way."""
    return unicodedata.normalize("NFC", text).translate(DIGITS)


def _after_place(segment: str) -> tuple[str, str | None]:
    """("", "SBI ATM") for "SBI ATM ke paas". A house typed before it comes back first."""
    for words, keep in AFTER_PLACE:
        mark = words.search(segment)
        if not mark:
            continue
        place = segment[:mark.start()].strip(" .:-")
        place = NEAR.sub("", LANDMARK.sub("", place, count=1) if place.lower().startswith("landmark")
                         else place)
        if not place:
            break
        split = HOUSE_THEN_MARK.search(place)
        if split:
            return split[1].strip(" .:-"), keep + split[2]
        return "", keep + place
    return segment, None


def read(text: str, *, expecting: bool, only_landmark_missing: bool = False) -> Found:
    """expecting: we are collecting an address, so a bare "12 Test Lane" counts as one."""
    text = plain(text)
    work = PHONE.sub(" ", text)
    pin = PINCODE.search(work)
    pincode = pin[1].replace(" ", "") if pin else None
    work = PINCODE.sub(",", work)
    short = bool(SHORT_PINCODE.search(work)) and not pincode
    work, announced = LEAD_IN.subn(",", SHORT_PINCODE.sub(",", work))
    expecting = expecting or bool(announced)

    house, landmark, rest = [], None, []
    for segment in re.split(r"[,;\n।!]|(?<=[a-z]{3})\.\s", work):
        segment = segment.strip(" .:-")
        talk = TALK.search(segment)
        if talk:
            rest.append(segment[talk.start():])
            segment = segment[:talk.start()].strip(" .:-")
        segment = COPULA.sub("", segment).strip(" .:-")
        segment, after = _after_place(segment)
        if after:
            landmark = after
        else:
            mark = LANDMARK.search(segment)
            if mark:
                landmark = NEAR.sub("", segment[mark.end():].strip(" .:-")) or landmark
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
        whole = NEAR.sub("", text.strip(" .:-"))
        if whole and not CHAT.search(whole) and not TALK.search(whole):
            return Found(landmark=whole)
    return Found(line, landmark, pincode, short, " , ".join(rest))
