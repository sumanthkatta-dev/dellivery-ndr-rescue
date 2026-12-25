"""Complaints, found with our own code and taken out of the message before anything reads it.

"Maine mana nahi kiya" must never be read as a "no" (which can mean "return it"), and "kal koi
nahi aaya" (nobody came yesterday) must never be read as tomorrow. So from the start of that
part of the sentence to the end of the complaint is removed. What follows is kept only if it
asks for something ("... please send it tomorrow").

No \\b around Hindi or Tamil: Python does not count their vowel signs as letters.
"""

import re
from dataclasses import dataclass

_BOY = r"(?:(?:the\s+|your\s+)?(?:delivery\s+(?:boy|guy|man|person|agent)|courier(?:\s+(?:boy|guy))?)|you|they|anyone|he)"
_PARCEL = r"(?:parcel|package|order|product|item|saa?man|box)"
_HI_NO = r"(?:nahi|nahin|nhi|nai)"
_BAD = r"(?:worst|bad|poor|pathetic|terrible|horrible|useless|third[\s-]class|bakwaa?s|bekaa?r|ghatiya|kharab)"

# In this order: the first one found decides what we apologise for.
PATTERNS = {
    "delivered": [
        r"\balready\s+(?:received\s+(?:it|this)|(?:received|got|have)\s+(?:the|my)\s+(?:order|parcel|package))\b",
        r"\bi\s+(?:have\s+)?received\s+(?:it|this)\b|\bi\s+(?:have\s+)?(?:received|got)\s+(?:the|my)\s+(?:order|parcel|package)\b",
        r"\b(?:it\s+(?:was|has\s+been|is)|already)\s+(?:already\s+)?delivered\b",
        rf"\b{_PARCEL}\s+(?:(?:mujhe|to|toh)\s+)?(?:mil\s+(?:gaya|gya|chuka|chuki|gayi)|receive\s+ho\s+(?:gaya|chuka)|aa\s+chuka)\b",
        rf"\b(?:mujhe\s+)?mil\s+(?:gaya|gya|chuka)\s+(?:hai\s+)?{_PARCEL}\b",
        r"(?:पार्सल|ऑर्डर|सामान)\s+(?:(?:मुझे|तो)\s+)?(?:मिल\s+(?:गया|चुका|गई))",
        r"(?:பார்சல்|ஆர்டர்)\s+(?:(?:ஏற்கனவே|முன்பே)\s+)?(?:கிடைச்சிடுச்சு|கிடைத்துவிட்டது|கிடைத்தது|வந்துடுச்சு|வந்துவிட்டது|வந்தாச்சு)",
    ],
    "damaged": [
        rf"\b{_PARCEL}\s+(?:is\s+|was\s+|came\s+|arrived\s+)?(?:damaged|broken|torn|defective)\b",
        rf"\b(?:damaged|broken|defective|torn)\s+{_PARCEL}\b|\b(?:it\s+(?:is|was|arrived|came)\s+damaged)\b",
        rf"\b{_PARCEL}\s+(?:(?:bilkul|poora)\s+)?(?:kharab|toota|tuta|phata|damage)(?:\s+(?:hua|nikla))?\s+(?:hai|tha|h)\b",
        r"(?:सामान|पार्सल|प्रोडक्ट)\s+(?:(?:बिल्कुल|पूरा)\s+)?(?:खराब|ख़राब|टूटा|फटा|डैमेज)",
        r"(?:பொருள்|பார்சல்)\s+(?:உடைஞ்|உடைந்|சேதம|டேமேஜ்|கிழிஞ்|கிழிந்)\S*",
    ],
    "rude": [
        rf"\b{_BOY}\s+(?:was|is|were)\s+(?:(?:so|very|too)\s+)?(?:rude|abusive)\b",
        rf"\b{_BOY}\s+(?:misbehaved|abused\s+me|shouted\s+at\s+me)\b|\brude\s+(?:delivery|courier)\s+\w+",
        r"\b(?:bad\s*tameezi|badtameez\w*|misbehave\s+(?:kiya|kari))\b",
        r"बदतमीज़?ी?|बदतमीज\S*",
        r"(?:மரியாதை\s+(?:இல்லாம\S*|இன்றி)|திட்டினார்\S*|திட்டுனார்\S*)",
    ],
    "no_call": [
        rf"\b(?:nobody|no\s*one|none\s+of\s+you)\s+(?:even\s+)?(?:called|phoned|rang|contacted)(?:\s+me)?\b",
        rf"\b{_BOY}\s+(?:never|did\s*not|didn'?t|did\s+n'?t)\s+(?:even\s+)?(?:call|phone|ring|contact)(?:ed)?(?:\s+me)?\b",
        r"\b(?:did\s*not|didn'?t|never)\s+(?:get|got|receive[d]?)\s+(?:a|any)\s+(?:phone\s+)?call\b|\bno\s+(?:phone\s+)?call\s+(?:came|was\s+made|received)\b|\bgot\s+no\s+call\b",
        rf"\b(?:call|phone|fone)\s+(?:(?:hi|bhi|tak)\s+)?{_HI_NO}\s+(?:kiya|kia|aaya|aya|aayi|lagaya|kara)\b",
        rf"\bkisi\s+ne\s+(?:(?:bhi)\s+)?(?:call|phone)\s+(?:(?:hi|tak)\s+)?{_HI_NO}\b",
        r"(?:कॉल|फ़ोन|फोन)\s+(?:(?:ही|भी|तक)\s+)?नहीं\s+(?:किया|आया|आई|लगाया)",
        r"(?:கால்|போன்|ஃபோன்|அழைப்பு)\s+(?:கூட\s+)?(?:பண்ணவே\s+இல்ல\S*|பண்ணல\S*|பண்ணவில்லை|செய்யவில்லை|வரல\S*|வரவில்லை)",
    ],
    "no_visit": [
        r"\b(?:nobody|no\s*one)\s+(?:even\s+)?(?:came|showed\s+up|turned\s+up|visited|arrived)\b",
        rf"\b{_BOY}\s+(?:never|did\s*not|didn'?t)\s+(?:even\s+)?(?:come|came|show\s+up|turn\s+up|visit|arrive)(?:d)?\b",
        r"\b(?<!not )i\s+was\s+(?:at\s+)?home\b(?:\s+(?:all\s+(?:day|the\s+time)|the\s+whole\s+day))?",
        rf"\bkoi\s+(?:bhi\s+)?(?:(?:aaya|aya)\s+(?:hi\s+)?{_HI_NO}|{_HI_NO}\s+(?:aaya|aya))\b",
        rf"\b(?:delivery\s+(?:boy|wala|waala)|courier\s*(?:wala|boy)?)\s+(?:(?:aaya|aya)\s+hi\s+{_HI_NO}|{_HI_NO}\s+(?:aaya|aya))\b",
        r"कोई\s+(?:भी\s+)?(?:आया\s+(?:ही\s+)?नहीं|नहीं\s+आया)",
        r"(?:யாரும்|டெலிவரி\s+பாய்)\s+(?:வரவே\s+இல்ல\S*|வரல\S*|வரவில்லை)",
    ],
    "not_refused": [
        r"\bi\s+(?:have\s+)?(?:never|did\s*not|didn'?t)\s+(?:refused?|rejected?|reject|cancel(?:led|ed)?|declined?|say\s+no)(?:\s+(?:it|this|that|(?:the|my)\s+(?:order|parcel)))?\b",
        rf"\b(?:maine|mene|humne)\s+(?:(?:to|toh|koi|kabhi)\s+)?(?:mana|cancel|reject|refuse|inkaar)\s+(?:(?:hi)\s+)?{_HI_NO}\s+(?:kiya|kia|kari)\b",
        r"(?:मैंने|हमने)\s+(?:(?:तो|कभी)\s+)?(?:मना|कैंसल|रद्द|इनकार)\s+(?:ही\s+)?नहीं\s+किया",
        r"நான்\s+(?:மறுக்கவே\s+இல்ல\S*|மறுக்கவில்லை|மறுக்கல\S*|வேண்டாம்\s*(?:னு|என்று)\s+சொல்ல(?:வே\s+இல்ல\S*|ல\S*|வில்லை))",
    ],
    "late": [
        rf"\b(?:delivery|{_PARCEL})\s+(?:is\s+|has\s+been\s+|was\s+)?(?:(?:so|very|too)\s+)?(?:late|delayed)\b",
        r"\b(?:so|very|too)\s+late\s+(?:delivery|service)\b|\btaking\s+(?:too|so)\s+long\b|\blate\s+delivery\b",
        r"\b(?:bahut|itn[aei]|kitn[aei])\s+(?:late|der|deri)\b",
        r"(?:बहुत|इतनी|इतना|कितनी)\s+(?:देर|लेट)",
        r"(?:ரொம்ப|இவ்வளவு)\s+(?:லேட்|தாமதம்)\S*",
    ],
    "service": [
        rf"\b{_BAD}\s+(?:delivery\s+)?service\b(?:\s+ever)?",
        rf"\bservice\s+(?:(?:is|was)\s+)?(?:(?:so|very|too|the|bahut|ekdum|bilkul)\s+)?{_BAD}\b",
        r"(?:बेकार|खराब|ख़राब|घटिया|बकवास)\s+(?:डिलीवरी\s+)?(?:सर्विस|सेवा)|(?:सर्विस|सेवा)\s+(?:(?:बहुत|एकदम|बिल्कुल)\s+)?(?:बेकार|खराब|ख़राब|घटिया|बकवास)",
        r"(?:மோசமான|மோசம்|கேவலமான)\s+(?:டெலிவரி\s+)?(?:சர்வீஸ்|சேவை)|(?:சர்வீஸ்|சேவை)\s+(?:ரொம்ப\s+)?(?:மோசம்\S*|கேவலம்\S*)",
    ],
}
FOUND = {kind: re.compile("|".join(f"(?:{p})" for p in patterns), re.I)
         for kind, patterns in PATTERNS.items()}

# What the customer says the courier's reason gets wrong. Saved with the chat, for the numbers.
DISPUTES = {"no_call": "nobody_called", "no_visit": "nobody_came", "not_refused": "never_refused"}

# Parts of a sentence.
SPLIT = re.compile(r"([,.!?;।\n]+|(?<!\S)(?:but|so|and|lekin|par|isliye|लेकिन|पर|इसलिए|ஆனா|ஆனால்)(?!\S))",
                   re.I)
BUTS = ("but", "par", "lekin", "लेकिन", "पर", "ஆனா", "ஆனால்")
# The words after a complaint are kept only if they ask for something.
ASKING = re.compile(r"(?<!\S)(?:please|pls|send|deliver|come|bring|book|bhej\S*|aana|aa\s+ja\S*|aao|"
                    r"aaiye|kar\s+do|kardo|भेज\S*|आना|आओ|आइए|आ\s+जा\S*|அனுப்ப\S*|வாங்க|வாருங்கள்)", re.I)
# "No, nobody called", "nahi, maine mana nahi kiya": this "no" is part of the complaint.
ONLY_NO = re.compile(r"\W*(?:(?:no|nope|nahi|nahin|arre|ji|नहीं|जी|இல்ல|இல்லை)\W*)+")


# "Call me before it is delivered", "jab parcel mil gaya": not saying it has arrived.
NOT_YET = re.compile(r"(?<!\S)(?:when|once|before|after|if|until|unless|not|never|jab|agar|जब|अगर)(?!\S)|n't", re.I)
ASKED = re.compile(r"(?<!\S)(?:kya|क्या)(?!\S)", re.I)


@dataclass(frozen=True)
class Complaint:
    kinds: tuple  # in PATTERNS order
    rest: str     # the message without them

    @property
    def dispute(self) -> str | None:
        return next((DISPUTES[kind] for kind in self.kinds if kind in DISPUTES), None)


def find(text: str) -> Complaint:
    """A message with no complaint comes back untouched: line breaks matter in an address."""
    plain = text.replace("’", "'")
    pieces = SPLIT.split(plain)
    found = set()
    for index in range(0, len(pieces), 2):  # odd pieces are the separators
        matches = {kind: pattern.search(pieces[index]) for kind, pattern in FOUND.items()}
        if delivered := matches["delivered"]:
            asked = "?" in "".join(pieces[index + 1:index + 2]) or ASKED.search(pieces[index])
            if asked or NOT_YET.search(pieces[index][:delivered.start()]):
                matches["delivered"] = None
        ends = [match.end() for match in matches.values() if match]
        if not ends:
            continue
        found.update(kind for kind, match in matches.items() if match)
        tail = pieces[index][max(ends):]
        pieces[index] = tail if ASKING.search(tail) else " "
        # "Haan, par koi nahi aaya": the "but" led into the complaint, so the yes is a plain yes.
        if pieces[index] == " " and index and pieces[index - 1].lower() in BUTS:
            pieces[index - 1] = " "
    if not found:
        return Complaint((), text)
    rest = "".join(" " if ONLY_NO.fullmatch(piece.lower()) else piece for piece in pieces)
    if not re.search(r"\w", rest):
        rest = ""
    return Complaint(tuple(kind for kind in FOUND if kind in found), rest.strip(" ,;.!?।\n"))
