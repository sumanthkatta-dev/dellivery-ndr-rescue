"""What may leave our server for the AI. Names, phones, addresses, pincodes and AWBs may not.

We cannot list every name or place, so the rule is the other way round: anything that might be
one is removed. Numbers go unless they are clearly a time or date; a capitalised word we do not
know is taken for a name; a message that seems to name a place is not sent at all. Removing too
much only means one more question. What can still slip through is listed in docs/decisions.md.
"""

import re

from app.agent import doubt

from . import address

EMAIL = re.compile(r"\S+@\S+")  # also a UPI ID like name@bank
AWB_LIKE = re.compile(r"\b(?=[A-Za-z-]*\d)(?=[\d-]*[A-Za-z])[A-Za-z0-9-]{8,}\b")
NUMBER = re.compile(r"(?<!\d)\d(?:[\s().-]{0,2}\d){2,}(?!\d)")  # three digits or more
# Numbers that are clearly a time or a date: "5-6 baje", "1130 hrs", "25/12 ko", "dec 2026".
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
CLOCK = r"(?=\s*(?:baje\b|a\.?m\b|p\.?m\b|hrs\b|o'clock|बजे|மணி))"
WHEN = re.compile(
    rf"\b\d{{1,2}}\s*(?:-|to)\s*\d{{1,2}}{CLOCK}|\b\d{{1,2}}:\d\d\b|\b\d{{1,4}}{CLOCK}"
    r"|\b(?:[12]?\d|3[01])[/-](?:0?[1-9]|1[0-2])(?:[/-]20\d\d)?(?=\s*(?:ko\b|को|tarikh|तारीख|[,.!?]|$))"
    rf"|(?<={MONTH} )20\d\d\b", re.I)
LONG = re.compile(r"(?<!\d)\d(?:[\s().-]{0,2}\d){4,}(?!\d)")  # phones, pincodes
HOUSE_NUMBER = re.compile(r"#\s*\d+|\b\d+\s*[/-]\s*\d+[a-z]?\b|\b[a-z][-/]\d+\b", re.I)

# Signs that address text is still there.
PLACE = re.compile(
    r"\b(?:road|rd|street|lane|nagar|colony|society|sector|phase|layout|apartments?|towers?|"
    r"residency|enclave|marg|gali|chowk|circle|junction|heights|complex|salai|villa|plot|landmark|"
    r"opposite|opp|behind|beside|next to|near|bagal|bazu|baju|floor|manzil|temple|mandir|masjid|"
    r"church|gurudwara|pharmacy|medical|chemist|shop|store|stall|dukaan|dukan|showroom|mall|"
    r"hospital|clinic|university|station|metro|bus st(?:and|op)|airport|market|"
    r"bazaar|hotel|bank|atm|park|factory|godown|hostel|reception|gate|"
    r"ke (?:paas|pass|peeche|piche|saamne|samne))\b"
    r"|\b(?:flat|house|door|room|block|wing|building|ghar|makan)\s*(?:no\.?|number)?\s*\d"
    r"|नगर|कॉलोनी|सोसाइटी|सेक्टर|गली|रोड|मार्ग|के पास|के सामने|के पीछे|मकान नंबर|फ्लैट|बगल|बाजू|பக்கத்த"
    r"|मंदिर|मस्जिद|दुकान|मंज़िल|मंजिल|माले|अस्पताल|स्टेशन|बाज़ार|बाजार"
    r"|நகர்|சாலை|தெரு|அருகில்|அருகே|எதிரில்|பின்னால்|வீட்டு எண்|கதவு எண்|கோயில்|கோவில்"
    r"|கடை|மாடி|பள்ளி|மருத்துவமனை|நிலையம்|மெடிக்கல்", re.I)
# Endings of Indian locality names, on a word we do not otherwise know.
LOCALITY = re.compile(r"\S{2,}(?:pally|palli|palem|puram|nagar|pur|pet|ganj|guda|halli|wadi|pakkam|"
                      r"peta|abad|पल्ली|पेट|पुरम|गंज|पुर|बाद|वाड़ी|பூர்|ஊர்|புரம்|பேட்டை|பாக்கம்|சேரி)", re.I)

# A workplace mentioned in passing ("office jaana hai") says nothing about where they are.
# With a name or locality next to it ("Madhapur office") it does.
WORK = r"office|daftar|school|college|factory|ऑफिस|दफ्तर|स्कूल|ஆபீஸ்|அலுவலக"
WORKPLACE = re.compile(rf"(?:([^\s,.!?;:।]+)[ \t]+)?(?<![A-Za-z])(?:{WORK})[^\s,.!?;:।]*"
                       r"(?:[ \t]+(?:in|at|near)[ \t]+([^\s,.!?;:।]+))?", re.I)
# "flat three zero two"
HOUSE_IN_WORDS = re.compile(r"(?:\b(?:flat|house|door|room|plot|block|makan)|फ्लैट|मकान)\s*(?:no\.?|number|नंबर)?\s*"
                            r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|ek|teen|chaar|char|"
                            r"paanch|panch|saat|aath|nau)\b", re.I)
# "ravi.kumar at gmail dot com"
SPOKEN_EMAIL = re.compile(
    r"(?:\S+\s+dot\s+)*\S+\s*(?:\bat the rate\b|\bat\b|\(at\))\s*(?:(?:gmail|yahoo|hotmail|outlook|"
    r"rediffmail|icloud)\b(?:\s*(?:dot|\.)\s*\w+)*|\w+\s+dot\s+(?:com|in|net|org|co)\b)", re.I)

# Words we know are not names or places, on top of the ones the readers know.
COMMON = set("""monday tuesday wednesday thursday friday saturday sunday january february march
april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec morning afternoon evening night
today tomorrow tonight yesterday week month next last gpay phonepe paytm upi cod otp stop dellivery
online offline payment money cash card link refund return cancel change address pincode landmark
here there out not no yes ok okay busy free home away at in on the my your our their his her a an
travelling traveling outside coming going getting waiting working sick fine good back again
what why how when where who which whose is are was were has have had been being do does did
wapas vapas kal aaj parso baad pehle abhi aata aati aane jaana jaunga rahunga nahi mat
about after before because but if then than them they he she it we i im ill ive dont cant wont
just only also very too more some any all none other another same new old
वापस आज कल परसों बाद पहले अभी मुझे मेरा मेरे मेरी पर में पे को से तक नहीं मत हाँ
sundays mondays tuesdays wednesdays thursdays fridays saturdays mornings evenings
office daftar school college factory ऑफिस दफ्तर स्कूल ஆபீஸ் hamare humare apne apna mere meri late early
exam shaadi accha acha achha arre are haan thank thanks shukriya dhanyavaad namaste dear good dedo
पैसे पैसा paise paisa धन्यवाद शुक्रिया नमस्ते अरे अच्छा நன்றி வணக்கம்
interested shifted married delayed cancelled canceled ordered needed changed received confirmed
delivered missed called asked tried failed returned
jaldi turant karke karna call aaram please possible sharp around by till
जल्दी तुरंत करके कॉल फोन व्यस्त बाहर
சீக்கிரம் உடனே கால் பண்ணிட்டு
வீடு வீட்டுக்கு திருப்பி இப்போது அப்புறம் வேண்டாம் வேணாம் வேண்டும் இல்லை ஆமா ஆமாம்""".split())
VOCABULARY = doubt.KNOWN | doubt.NEGATIVE | doubt.CONDITION | COMMON
TOKEN = r"[^\s,.!?;:।()\"\[\]]+"
# "I am ravi kumar", "mera naam Ravi Kumar", "my husband Suresh": the words after these.
BEFORE_NAME = re.compile(
    r"(?<!\S)(?:(?:my )?name is|mera naam|naam|i am|i'm|im|this is|myself|customer|mr\.?|mrs\.?|ms\.?"
    r"|shri|smt\.?|husband|wife|son|daughter|brother|sister|father|mother|mom|dad|friend|neighbour"
    r"|neighbor|uncle|aunty|aunt|pati|patni|bhai|behen|bhabhi|मेरा नाम|पति|पत्नी|भाई"
    r"|ग्राहक|என் பெயர்|கணவர்|மனைவி|அண்ணன்|தம்பி)(?=\s)", re.I)
# "Imran bhai", "रवि जी": the word before these.
HONORIFIC = re.compile(rf"(?<!\S)({TOKEN})(?=\s+(?:bhai|bhaiya|ji|sir|madam|didi|anna|भाई|भैया|जी|दीदी|அண்ணா)"
                       r"(?![\w\u0900-\u0BFF]))", re.I)
# "Ravi here", "ravi kumar bol raha hoon": the words before these.
AFTER_NAME = re.compile(rf"(?:^|(?<=[.,!?।\n]))(\s*)((?:{TOKEN}\s+){{1,3}}?)"
                        r"(?=(?:here|this side|speaking|bol rah\w|बोल रह\S|பேசுகிறேன்)(?!\w))", re.I)
# A word we do not know right after "send to", or right before "bhej do", is a place.
SEND_TO = re.compile(r"\b(?:send|deliver|leave|drop|bring|come|give)\s+(?:(?:it|them|this|the \w+)\s+)?"
                     rf"(?:to|at|in|by)\s+(?:(?:the|my)\s+)?({TOKEN})", re.I)
SENT_THERE = re.compile(
    rf"({TOKEN})\s+(?:(?:pe|par|mein|me|में|पर|पे)\s+)?(?:bhej\S*|de do|de dena|de dijiye|dedo|दे दो|दे देना|दे दीजिए|aana|aao|भेज\S*|आना|आओ|आइए"
    r"|(?:வீட்டுக்கு|வாங்க)(?![^\s,.!?])|அனுப்பு\S*)", re.I)
_DIGIT_WORDS = (
    "zero|oh|one|two|three|four|five|six|seven|eight|nine|ten|double|triple|twenty|thirty|forty|fifty|"
    "sixty|seventy|eighty|ninety|hundred|thousand|shunya|ek|do|teen|chaar|char|paanch|panch|chhah|"
    "chhe|che|saat|aath|nau|शून्य|एक|दो|तीन|चार|पांच|पाँच|छह|छः|सात|आठ|नौ|பூஜ்யம்|ஒன்று|ஒண்ணு|இரண்டு|"
    "ரெண்டு|மூன்று|மூணு|நான்கு|நாலு|ஐந்து|அஞ்சு|ஆறு|ஏழு|எட்டு|ஒன்பது")
SPELLED = re.compile(rf"(?<!\S)(?:(?:{_DIGIT_WORDS})(?:[\s,.-]+|$)){{3,}}", re.I)


# "5pm", "26th", "11:30" are not names or places.
TIME_TOKEN = re.compile(r"\d+(?:[:.-]\d+)*(?:am|pm|a\.m|p\.m|baje|st|nd|rd|th)?")
# "main ravi hoon", "मैं रवि हूँ"
I_AM = re.compile(rf"(?<!\S)(main|mai|मैं)\s+((?:{TOKEN}\s+){{1,2}}?)(?=(?:hoon|hun|hu|हूँ|हूं)(?![\w\u0900-\u097F]))", re.I)


def _known(word: str) -> bool:
    lowered = word.lower().replace("’", "'").strip("'-")
    return (not lowered or lowered in VOCABULARY or lowered.startswith(("[", *doubt.TAMIL_KNOWN))
            or bool(TIME_TOKEN.fullmatch(lowered)) or lowered.endswith(("ing", "n't")))


def _names(text: str) -> str:
    def before(match):  # up to three words before "here" or "bol raha"
        said = [w if _known(w) else "[name]" for w in match[2].split()]
        return match[1] + " ".join(said) + " "

    text = HONORIFIC.sub(lambda m: m[1] if _known(m[1]) else "[name]", text)
    text = AFTER_NAME.sub(before, text)
    text = I_AM.sub(lambda m: m[1] + " " + " ".join(
        w if _known(w) else "[name]" for w in m[2].split()) + " ", text)
    for mark in reversed(list(BEFORE_NAME.finditer(text))):
        head, tail = text[:mark.end()], text[mark.end():]
        words = re.match(rf"(?:\s+{TOKEN}){{0,3}}", tail)[0]
        kept, hiding = [], True
        for gap, word in re.findall(rf"(\s+)({TOKEN})", words):
            hiding = hiding and not _known(word)
            kept.append(gap + ("[name]" if hiding else word))
        text = head + "".join(kept) + tail[len(words):]

    def capital(match):
        start = text[:match.start()].rstrip()
        first = not start or start[-1] in ".!?।"
        following = re.match(r"\s+([A-Z][A-Za-z']*)", text[match.end():])
        if first and not (following and not _known(following[1])):  # "Ravi Kumar" is a name
            return match[0]
        return match[0] if _known(match[0]) else "[name]"

    return re.sub(r"(?<![\w\[])[A-Z][A-Za-z']*", capital, text)


def _names_a_place(text: str) -> bool:
    if HOUSE_IN_WORDS.search(text):
        return True
    if any(word and not _known(word) for match in WORKPLACE.finditer(text) for word in match.groups()):
        return True
    numbered = LONG.sub(" ", WHEN.sub(" ", text))  # a phone number is not a house
    if PLACE.search(text) or HOUSE_NUMBER.search(numbered):
        return True
    if any(LOCALITY.fullmatch(word) and not _known(word) for word in re.findall(TOKEN, text)):
        return True
    return any(not _known(match[1]) for pattern in (SEND_TO, SENT_THERE)
               for match in pattern.finditer(text))


def mask(text: str, *, name: str | None = None, awb: str | None = None) -> str | None:
    """The message as the AI may see it, or None if it must not be sent."""
    text = address.plain(text)  # Hindi and Tamil digits first, so numbers are found
    if _names_a_place(text):  # looked at before names go, or "Madhapur" is only a "name"
        return None
    if awb:
        text = re.sub(re.escape(awb), "[order]", text, flags=re.I)
    for part in (name or "").split():
        if len(part) >= 3:
            text = re.sub(rf"(?<![A-Za-z]){re.escape(part)}(?![A-Za-z])", "[name]", text, flags=re.I)
    text = EMAIL.sub("[id]", SPOKEN_EMAIL.sub("[id]", text))
    text = AWB_LIKE.sub("[order]", text)
    times = WHEN.findall(text)
    text = WHEN.sub("\x00", text)
    text = NUMBER.sub("[number]", text)
    text = SPELLED.sub("[number] ", text)
    for said in times:
        text = text.replace("\x00", said, 1)
    return _names(text).strip() or None
