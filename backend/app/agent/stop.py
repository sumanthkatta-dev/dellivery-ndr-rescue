"""Is this message an opt-out? Checked before anything else, and never by AI."""

import re

# "stop", "please stop", "STOP now!" and nothing else.
BARE = re.compile(r"^\W*(?:(?:please|pls|plz)\s+)?stop(?:\s+(?:it|this|now|please|pls|plz|yaar|all))*\W*$")
# STOP as a sentence of its own at the start: "Stop. I am busy". Not "stop by the gate".
FIRST = re.compile(r"^\W*(?:(?:please|pls|plz)\s+)?stop\s*(?:[.!;।\n]|$)")
# Clear phrases anywhere. "Stop wasting my time" is abuse and is not here.
PHRASES = re.compile(
    r"\b(?:unsubscribe|opt(?:\s+me)?[\s-]?out"
    r"|stop\s+(?:(?:sending|sendin)\s+(?:me\s+)?)?(?:(?:the|these|your)\s+)?"
    r"(?:messages?|messaging|msgs?|msging|texts?|texting|sms|whatsapp|contacting|calling|spamming)"
    r"|(?:don'?t|do not)\s+(?:message|msg|text|contact)\s+me(?!\s+(?:before|after|at|on|in|during|today|tonight))"
    r"|stop\s+(?:sending|sendin)\s+(?:me\s+)?(?:stuff|things|this|these|anything)"
    r"|(?<!don't )(?<!dont )(?<!not )(?:remove|delete)\s+my\s+(?:(?:phone|mobile|contact)\s+)?"
    r"(?:number|no\b)"
    r"|no more (?:messages|msgs|texts))\b")


# The same in Hinglish, Hindi and Tamil. Each needs a word for "message": "kal mat bhejo" is
# about the delivery, and "pareshan mat karo" is anger, so neither opts anyone out.
# No \b around Hindi or Tamil: Python does not count their vowel signs as letters.
_MSG = r"\b(?:messages?|mess?ag\w*|msgs?|sms|whats?app)\b"
_BETWEEN = r"(?:\s+(?:mujhe|mujhko|hume|humko|ab|aage\s+se|bhi|karna|bhejna))*\s+"
_HI_MSG = r"(?:मैसेज(?:ेस)?|मेसेज(?:ेस)?|संदेश|एसएमएस|व्हाट्सएप|व्हाट्सऐप)"
_HI_BETWEEN = r"(?:\s+(?:मुझे|हमें|अब|आगे\s+से|भी|करना|भेजना))*\s+"
_HI_DO = r"(?:ो|ें|िए|िये|िएगा|ना|\s*(?:दो|दें|दीजिए|दीजिये))(?![\u0900-\u097F])"
_TA_MSG = r"(?:மெசேஜ்|மெஸேஜ்|குறுஞ்செய்தி|செய்தி|எஸ்எம்எஸ்)(?:கள்)?"
LOCAL = re.compile("|".join([
    r"\bstop\s+bhej\w*\s+band\s+kar",
    _MSG + _BETWEEN + r"(?:mat|na)\s+(?:bhej|kar(?:o|na|iye|iyega|en)\b)",
    _MSG + _BETWEEN + r"band\s+(?:karo|kare|karen|kariye|karna|kar\s*(?:do|dijiye|den)|kijiye)\b",
    r"\bband\s+(?:karo|kar\s*do|kijiye)\s+(?:(?:ye|yeh|apne|sab)\s+)*" + _MSG,
    _HI_MSG + _HI_BETWEEN + r"(?:मत|ना|न)\s+(?:भेज|कर" + _HI_DO + ")",
    _HI_MSG + _HI_BETWEEN + r"बंद\s+(?:कर" + _HI_DO + "|कीजिए|कीजिये)",
    _TA_MSG + r"\s+(?:எனக்கு\s+|இனி\s+)?(?:(?:அனுப்ப|பண்ண)(?:ாதீ|ாதே|ாதிங்க|\s*வேண்டாம்)"
    r"|(?:அனுப்புவதை|அனுப்புறத)\s*நிறுத்து|வேண்டாம்)",
]))
# "raat ko message mat karo" limits when we write. It does not end the messages.
# "aaj se" and "आज के बाद" mean from now on, so they still opt out.
ONE_TIME = re.compile(
    r"(?:\b(?:kal|aaj|abhi|parso|raat|subah|dopahar|shaam|baje|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
    r"|(?<!\S)(?:कल|आज|अभी|परसों|रात|सुबह|दोपहर|शाम|बजे|रविवार|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार)"
    r"|நாளை|இன்று|இப்போ|இரவு|காலை|மதியம்|மாலை|ஞாயிறு|மணி)"
    r"(?!\S*\s+(?:se|ke\s+baad|से|के\s+बाद|முதல்)(?!\S))")
CLAUSE = re.compile(r"[,.!?;।\n]")


def is_opt_out(text: str) -> bool:
    text = text.lower().replace("’", "'")
    if BARE.search(text) or FIRST.search(text) or PHRASES.search(text):
        return True
    return any(LOCAL.search(part) and not ONE_TIME.search(part) for part in CLAUSE.split(text))
