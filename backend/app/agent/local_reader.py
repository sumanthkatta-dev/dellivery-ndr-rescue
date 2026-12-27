"""Reads Hinglish, Hindi and Tamil. English messages go straight to EnglishRules.

A message is split into words, and each thing we understand is taken out of it: requests
first, then days and slots. In these languages the "not" comes after the word it refuses
("subah mat aana"). A yes is only a yes if nothing but agreeing words is left.
"""

import re
import unicodedata
from dataclasses import replace
from datetime import date, timedelta

from .language import detect
from .reader import DAY_NUMBER, TIME, EnglishRules, Reading, clock_slot

# "kal" is tomorrow here, never yesterday: nobody asks for a delivery in the past.
DAYS = {"kal": 1, "कल": 1, "parso": 2, "parson": 2, "परसों": 2, "परसो": 2, "aaj": 0, "आज": 0,
        "tomorrow": 1, "tmrw": 1, "today": 0}
WEEKDAY_WORDS = [  # Monday first
    "monday mon somvar somwar सोमवार", "tuesday tue mangalvar mangalwar मंगलवार",
    "wednesday wed budhvar budhwar बुधवार", "thursday thu guruvar guruwar गुरुवार बृहस्पतिवार",
    "friday fri shukravar shukrawar शुक्रवार", "saturday sat shanivar shaniwar शनिवार",
    "sunday raviwar ravivar itvar itwar रविवार इतवार"]
WEEKDAYS = {name: number for number, names in enumerate(WEEKDAY_WORDS) for name in names.split()}
TAMIL_WEEKDAYS = ("திங்க", "செவ்வா", "புத", "வியாழ", "வெள்ளி", "சனி", "ஞாயி")  # word beginnings
SLOTS = {"morning": "subah subha savere sawere सुबह सवेरे morning morn mrng",
         "afternoon": "dopahar dopaher dophar dupahar दोपहर afternoon noon",
         "evening": "shaam sham शाम evening eve tonight raat रात night"}
SLOT_WORDS = {word: slot for slot, words in SLOTS.items() for word in words.split()}
TAMIL_SLOTS = (("காலை", "morning"), ("மதிய", "afternoon"), ("மத்தியான", "afternoon"),
               ("மாலை", "evening"), ("சாயங்கால", "evening"), ("சாயந்தர", "evening"), ("இரவு", "evening"), ("ராத்திரி", "evening"))
NIGHT = re.compile(r"(?<!\S)(?:raat|रात|night|tonight|இரவு\S*|ராத்திரி\S*)(?!\S)")
POLITE = set("ji जी sorry arre अरे bhai bhaiya sir madam".split())
# "don't", as it follows or precedes a verb.
DONT = set("mat मत".split())
DONT_AFTER = set("mat मत nahi nahin नहीं வேண்டாம் வேணாம்".split())
TAMIL_DONT = re.compile(r"(?:ாதீ|ாதே|ாதிங்க|கூடாது)")

NOT = set("mat nahi nahin nai nhi ni मत नहीं नही न ना வேண்டாம் வேணாம் வேண்டா இல்லை not".split())
AFTER_NOT = set("tha thi the था थी थे toh to तो".split())  # "nahi tha", "nahi toh": not a refusal
BETWEEN = set("ko ke ka mein me men को के का में तो bhi भी".split())
LATER_THAN = (["ke", "baad"], ["के", "बाद"])  # "kal ke baad": not tomorrow, some day after it
NO_WORDS = set("nahi nahin nhi nai no नहीं नही இல்லை இல்ல".split())
YES_WORDS = set("""haan han haa ha ji haanji theek thik thek sahi bilkul pakka zaroor yes ok okay
हाँ हां जी ठीक सही बिल्कुल पक्का ज़रूर जरूर ஆம் ஆமா ஆமாம் சரி ஓகே சரிதான் சரிங்க""".split())
# Words that add nothing to a yes: "kar dijiye", "bhej do", "அனுப்புங்க".
FILLERS = set("""hai h he है हैं kar karo kardo karde dijiye kijiye kariye do de dena den लें लो
कर करो करें दीजिए दीजिये दो दें कीजिए भेज भेजो भेजिए भेजें bhej bhejo bhejiye bhejdo jao aao aaiye
आ आओ आइए जाइए जाओ भैया bhai bhaiya yaar please plz bas call kr lena phir hi ही அனுப்புங்க
அனுப்புங்கள் அனுப்பு வாங்க வாருங்கள் பண்ணுங்க பண்ணிடுங்க செய்யுங்கள் அதே நேரத்துல""".split())

# "I will not be there": the day they say it about is refused.
AWAY = re.compile(r"(?<!\S)(?:(?:nahi|nahin|nhi)\s+(?:rahunga|rahungi|rahenge|milunga|milungi|hoon|hun|hu)"
                  r"|नहीं\s+(?:रहूँगा|रहूंगा|रहूँगी|रहूंगी|रहेंगे|मिलूँगा|मिलूंगा|हूँ|हूं)"
                  r"|(?:இருக்க\s*)?(?:இருக்க)?மாட்டேன்|இருக்கமாட்டோம்|இருக்க\s+மாட்டோம்)(?!\S)")
# "aaj nahi chahiye" refuses a day, "online payment nahi chahiye" a payment: neither is a return.
PAYMENT_WORDS = set("online payment upi cash paytm gpay ऑनलाइन भुगतान नकद".split())
WANT_WORDS = set("chahiye chaiye चाहिए".split())
DATE_WORD = re.compile(r"(?<!\S)(\d{1,2})\s+(?:tarikh|tareekh|तारीख|தேதி\S*)(?!\S)")

# Requests, as they are said. Each is looked for in the text with punctuation removed.
_NOT_AFTER = r"(?!\s+(?:mat|nahi|nahin|मत|नहीं|வேண்டாம்)(?!\S))"  # "cancel mat karo"
RTO = re.compile(
    r"(?<!\S)(?:(?:nahi|nahin|nhi)\s+chahiye|chahiye\s+(?:nahi|nahin)|नहीं\s+चाहिए"
    r"|(?:wapas|wapis|vapas)\s+(?:le|lo|bhej|kar)\S*(?:\s+(?:jao|lo|do|dena|dijiye))?"
    r"|वापस\s+(?:ले|भेज|कर)\S*(?:\s+(?:जाइए|जाओ|लो|दो|दें|दीजिए))?"
    rf"|(?:cancel|return)\s+(?:kar|karo|kardo|kijiye|kar\s+do|kar\s+dijiye){_NOT_AFTER}"
    r"|(?:रद्द|कैंसल|कैंसिल|रिटर्न)\s+(?:कर\s*(?:दो|दें|दीजिए)|करो|करें|कीजिए)"
    r"|order\s+(?:hi\s+)?(?:nahi|nahin)\s+(?:kiya|diya)|ऑर्डर\s+(?:ही\s+)?नहीं\s+(?:किया|दिया)"
    r"|(?:இனி|எனக்கு|ஆர்டர்)\s+(?:வேண்டாம்|வேணாம்)|திருப்பி\s+(?:அனுப்ப|எடுத்)\S*"
    r"|(?:ரத்து|கேன்சல்)\s+(?:செய்|பண்ண)\S*|ரிட்டர்ன்\S*|ஆர்டர்\s+(?:செய்யவில்லை|பண்ணல\S*|பண்ணவில்லை))(?!\S)")
PREPAID = re.compile(
    r"(?<!\S)(?:online\s+(?:pay\S*|payment)|pay\S*\s+online|upi(?:\s+link)?|payment\s+link|g\s?pay|phone\s?pe|paytm"
    r"|link\s+(?:bhej\S*|bhejo)|ऑनलाइन\s+(?:भुगतान|पेमेंट|पे)\S*|(?:भुगतान|पेमेंट)\s+ऑनलाइन"
    r"|ஆன்லைன\S*(?:\s+(?:பேமெண்ட்|பணம்))?\s*(?:செலுத்|கட்ட|பண்ண|பேமெண்ட்)\S*)(?!\S)" + _NOT_AFTER)  # (?!\S): the whole word
ADDRESS = re.compile(
    r"(?<!\S)(?:(?:address|adress|pata)\s+(?:galat|wrong|badal\S*|change)|(?:naya|sahi)\s+(?:address|pata)"
    r"|pincode\s+galat|पता\s+(?:ग\u093c?लत|बदल\S*)|नया\s+पता|पिनकोड\s+ग\u093c?लत"
    r"|முகவரி\S*\s+(?:தவறு|தவறானது|தப்பு|மாற்ற\S*))")
ADDRESS_OK = re.compile(r"(?<!\S)(?:(?:address|adress|pata)\s+(?:sahi|theek)(?:\s+hai)?"
                        r"|पता\s+(?:सही|ठीक)(?:\s+है)?|முகவரி\s+சரி\S*)")
WANTS = re.compile(r"(?<!\S)(?<!nahi )(?<!नहीं )(?:chahiye|chaiye|चाहिए|வேண்டும்|வேணும்)"
                   r"(?!\s+(?:nahi|nahin|नहीं))(?!\S)")
DISCOUNT = re.compile(
    r"(?<!\S)(?:discount|refund|cashback|छूट|डिस्काउंट|रिफ\u093c?ंड|रिफंड|पैसे\s+वापस|paise?\s+(?:wapas|wapis)"
    r"|தள்ளுபடி\S*|ரீஃபண்ட்\S*|பணம்\s+திருப்பி)(?!\S)")
ABUSE = re.compile(
    r"(?<!\S)(?:bekaa?r|bakwaa?s|pagal|bewakoof|chor|ghatiya|dimaag\s+mat\s+kha\S*"
    r"|(?:baar\s+)+baar\s+(?:message|msg|call)|pareshan\s+mat\s+kar\S*"
    r"|बेकार|बकवास|पागल|बेवकूफ\S*|घटिया|परेशान\s+मत\s+कर\S*|दिमाग\S*\s+मत\s+खा\S*"
    r"|பயனற்ற\S*|தொல்லை\S*(?:\s+செய்யாதீ\S*)?|மோசம்\S*|கேவலம்\S*)(?!\S)")
OFF_TOPIC = re.compile(
    r"(?<!\S)(?:match|cricket|score|movie|gaana|mausam|election|kaun\s+jeeta|मैच|क्रिकेट|मौसम|फ़िल्म"
    r"|कौन\s+जीता|(?:accha|achha|kaunsa)\s+(?:sa\s+)?(?:phone|mobile)|(?:phone|mobile)\s+(?:batao|bataiye)"
    r"|மேட்ச்\S*|கிரிக்கெட்\S*|யார்\s+ஜெயி\S*)(?!\S)")
NEXT_WEEK = re.compile(r"(?<!\S)(?:(?:agle|next)\s+(?:hafte|week|mahine)|अगले\s+(?:हफ\u093c?्?ते|सप्ताह|महीने)"
                       r"|அடுத்த\s+(?:வார|மாத)\S*)")
LET_IT_BE = re.compile(r"(?<!\S)(?:rehne\s+do|रहने\s+दो|रहने\s+दीजिए)(?!\S)")

# A yes given as an order, "haan book kar do". Only for chats.py, while we wait for "Is that
# right?" about a booking, address or online payment. Send words are left out on purpose.
AGREE_WORDS = YES_WORDS | {"chalega", "perfect", "done"}
DO_WORDS = set("kar karo kardo kardio kr krdo कर करो कीजिए பண்ணுங்க செய்யுங்க".split())
WITH_THEM = set("""book lock final confirm do dijiye wahi yahi hai h bhai bhaiya yaar please plz
sir madam बुक दो दीजिए है भाई புக்""".split())


# A short yes, only when it is the whole reply to a yes we are waiting for. A return too.
SHORT_YES = {"ha", "haa", "hn", "tk", "tk he", "tk hai", "thik h",
             "yea", "yea thats fine", "yessir", "yes sir", "sounds right", "thats fine",
             "works for me", "yes do that", "aama", "aama correct", "seri"}


def short_yes(text: str) -> bool:
    return "?" not in text and "👎" not in text and " ".join(words(text)).replace("'", "") in SHORT_YES


# "dont ask again", "mat pucho". "guard se mat pucho" is about someone else.
STOP_ASKING = re.compile(
    r"\b(?:don'?t|do not) ask(?: me)? (?:again|this again)\b|\bstop asking\b"
    r"|\b(?:don'?t|do not) ask me\b(?! (?:for|to|about)\b)"
    r"|(?<!se )(?<!ko )\bmat (?:pu|poo)ch+(?:o|na|iye|ie)?\b"
    r"|(?<!se )(?<!ko )\b(?:pu|poo)ch+(?:o|na|iye|ie)? mat\b"
    r"|(?<!से )(?<!को )(?:मत पूछ|पूछो मत)"
    r"|(?:கேட்காத(?:ீங்க|ீர்கள்|ே)|கேட்க வேண்டாம்)")
# "stop asking about the return": what they name there is not a request for it.
ABOUT = r"(?: about(?: (?:the|my|a))? \w+)?"
TO_US = re.compile(r"\bmujh ?se |मुझ ?से ")  # "mujh se mat pucho" is said to us


def without_stop_asking(text: str) -> str:
    """What else they said. Its "mat" or "don't" must not turn the rest round."""
    text = " ".join(text.lower().replace("’", "'").split())
    return re.sub(f"(?:{STOP_ASKING.pattern}){ABOUT}", " ", TO_US.sub("", text))


def stop_asking(text: str) -> bool:
    text = " ".join(text.lower().replace("’", "'").split())
    return bool(STOP_ASKING.search(TO_US.sub("", text)))


def laughter(text: str) -> bool:
    """"ha ha" is not two yeses."""
    said = words(text)
    return len(said) > 1 and set(said) <= {"ha", "haha"}


def command_yes(text: str) -> bool:
    """Every word is agreement, "do it" or harmless, and at least one of the first two."""
    said = words(text)
    return ("?" not in text and "👎" not in text and not laughter(text)
            and any(w in AGREE_WORDS | DO_WORDS for w in said)
            and all(w in AGREE_WORDS | DO_WORDS | WITH_THEM for w in said))


# "tuesday ko", "subah ke liye": they only tie a day or slot to the order.
JOINING = re.compile(r"(?<!\S)(?:ke\s+liye|के\s+लिए|ko|को|for|on)(?!\S)")


def without_choice(text: str, day: date | None, slot: str | None, today: date) -> str:
    """text without the words that repeat the day and slot we asked about, for command_yes to
    judge what is left. If any word names another day, date or time, text comes back as it was."""
    if "?" in text or "👎" in text:  # splitting into words would lose these
        return text
    rules = LocalRules()
    said, dated, unusable = rules._date(" ".join(words(text)), today)
    clock = TIME.search(said)
    said, timed, refused = rules._clock(said)
    if unusable or dated not in (None, day) or (clock and (refused or timed != slot)):
        return text
    tokens, rest, i = said.split(), [], 0
    while i < len(tokens):  # every one of them: _times would keep only the first of two
        found = rules._time_word(tokens, i, today)
        if not found:
            rest.append(tokens[i])
            i += 1
        elif found[1] == (day if found[0] == "day" else slot):
            i += found[2]
        else:
            return text
    return JOINING.sub(" ", " ".join(rest))


def words(text: str) -> list[str]:
    """Split on spaces and punctuation. Python's \\b does not work with Hindi or Tamil."""
    # Emoji go: "theek hai 👍" is a yes. (So and Sk are symbols; Hindi vowel signs are not.)
    text = "".join(c for c in text.lower().replace("’", "'")
                   if unicodedata.category(c) not in ("So", "Sk") and c not in "\ufe0f\u200d")
    text = text.replace("बजे", "baje").replace("மணிக்கு", "baje").replace("மணி", "baje")
    return [word for word in re.split(r"[\s,.!?।;:\"()\[\]/-]+", text) if word]


class LocalRules(EnglishRules):
    async def read(self, text: str, today: date) -> Reading:
        if detect(text) not in ("hinglish", "hi", "ta"):
            reading = await super().read(text, today)
            # "actually agle hafte" has too few words to be told from English.
            if not reading.day and NEXT_WEEK.search(text.lower()):
                reading = replace(reading, far_day=True)
            return reading
        said = " ".join(self._not_returns(words(text), today))

        discount = bool(DISCOUNT.search(said))
        abusive = bool(ABUSE.search(said))
        off_topic = bool(OFF_TOPIC.search(said))
        clauses = [" ".join(self._not_returns(words(part), today))
                   for part in re.split(r"[,.!?;।\n]+", text)]
        address_ok = self._asked(ADDRESS_OK, clauses)[0]
        action, told_not_to = None, False
        for name, pattern in (("rto", RTO), ("prepaid", PREPAID), ("address_update", ADDRESS)):
            wanted, refused_request = self._asked(pattern, clauses)
            told_not_to = told_not_to or refused_request
            if wanted and not (name == "rto" and discount):
                action = action or name
        far_day = bool(NEXT_WEEK.search(said))
        let_it_be = bool(LET_IT_BE.search(said))
        for pattern in (RTO, PREPAID, ADDRESS_OK, ABUSE, NEXT_WEEK, LET_IT_BE, ADDRESS):
            said = pattern.sub(" ", said)
        wants = self._asked(WANTS, clauses)[0]
        said = WANTS.sub(" ", said)

        said, dated, far = self._date(said, today)
        said, clock, refused_clock = self._clock(said)
        day, slot, rejected_days, rejected_slots, rest = self._times(said.split(), today)
        day, slot, far_day = dated or day, slot or clock, far_day or far
        if refused_clock:
            rejected_slots.add(refused_clock)
        if off_topic and not action:
            day = None  # "aaj match kaun jeeta" books nothing

        agreeing = not let_it_be and "?" not in text and all(w in YES_WORDS | FILLERS for w in rest)
        yes = agreeing and any(w in YES_WORDS for w in rest)
        first = next((i for i, word in enumerate(rest) if word not in POLITE), len(rest))
        # "don't send it back" is not a "no" to the delivery: a "no" can mean return it.
        no = not yes and not told_not_to and (let_it_be or bool(rest) and (
            (rest[first:first + 1] != [] and rest[first] in NO_WORDS and rest[first + 1:first + 2] != ["tha"])
            or (all(w in NOT | FILLERS for w in rest) and any(w in NOT for w in rest))
            or any(w in ("galat", "गलत", "தவறு") for w in rest)))
        return Reading(day, far_day, slot, frozenset(rejected_days), frozenset(rejected_slots),
                       yes, no, action=action, wants=wants and not action, address_ok=address_ok,
                       abusive=abusive, discount=discount, off_topic=off_topic)

    @staticmethod
    def _asked(pattern, clauses: list[str]) -> tuple[bool, bool]:
        """(they ask for it, they say not to do it)."""
        wanted = refused = False
        for clause in clauses:
            for found in pattern.finditer(clause):
                before = clause[:found.start()].split()[-1:]
                after = clause[found.end():].split()[:2]  # the helper verb may come first
                inside = found[0].split()
                if (any(TAMIL_DONT.search(word) for word in inside + after)
                        or DONT & set(before + inside) or DONT_AFTER & set(after[:1])
                        or (DONT_AFTER - {"nahi", "nahin", "नहीं"}) & set(after)):
                    refused = True
                else:
                    wanted = True
        return wanted and not refused, refused

    def _not_returns(self, tokens: list[str], today: date) -> list[str]:
        drop = set()
        for i, word in enumerate(tokens):
            if word in WANT_WORDS and i >= 2 and tokens[i - 1] in NOT:
                before = i - 2 - (tokens[i - 2] in BETWEEN and i >= 3)
                if tokens[before] in PAYMENT_WORDS:
                    drop.update(range(before, i + 1))
                elif self._time_word(tokens, before, today):
                    drop.add(i)  # leaves "aaj nahi": a refused day
        return [word for i, word in enumerate(tokens) if i not in drop]

    def _date(self, said: str, today: date):
        """"26 dec" or "26 तारीख". (the rest, the day, a date we cannot use)"""
        found = DAY_NUMBER.search(said) or DATE_WORD.search(said)
        if not found:
            return said, None, False
        month = (found[2] or found[3]) if found.re is DAY_NUMBER else None
        day = self._day_of_month(int(found[1]), month, today)
        return said[:found.start()] + " " + said[found.end():], day, day is None

    @staticmethod
    def _clock(said: str):
        """"6 baje", read as the English rules do. (the rest, the slot, a refused slot)"""
        found = TIME.search(said)
        if not found:
            return said, None, None
        after = said[found.end():].split()
        later = after[:2] in LATER_THAN
        after = after[2:] if later else after
        rest = said[:found.start()] + " " + " ".join(after)
        slot = clock_slot(found)
        if NIGHT.search(said):  # "raat 8 baje" is 8 in the evening; "raat 11 baje" we cannot do
            late = int(found["hour"]) % 12
            slot = "evening" if 4 <= late <= 8 else None
            rest = NIGHT.sub(" ", rest)
        if after[:1] and after[0] in NOT:
            return said[:found.start()] + " " + " ".join(after[1:]), None, slot
        return rest, slot, None

    def _times(self, tokens: list[str], today: date):
        """(day, slot, refused days, refused slots, the words that are neither)."""
        marks, rest, i = [], [], 0
        while i < len(tokens):
            found = self._time_word(tokens, i, today)
            if found:
                kind, value, used = found
                marks.append((kind, value, i, i + used))
                i += used
            else:
                rest.append(tokens[i])
                i += 1

        refused, used_nots = set(), []
        for index, (_, _, _, end) in enumerate(marks):
            if tokens[end:end + 2] in LATER_THAN:
                refused.add(index)
                continue
            after = end
            while after < len(tokens) and tokens[after] in BETWEEN:
                after += 1
            if (after < len(tokens) and tokens[after] in NOT
                    and tokens[after + 1:after + 2] != [] and tokens[after + 1] in AFTER_NOT):
                continue
            if after < len(tokens) and tokens[after] in NOT:
                used_nots.append(tokens[after])
                group = index  # "parso subah mat aana" refuses both words
                refused.add(group)
                while group and marks[group][2] - marks[group - 1][3] <= 1 and (  # "subah subah mat"
                        marks[group - 1][0] != marks[group][0]
                        or marks[group - 1][1] == marks[group][1]):
                    group -= 1
                    refused.add(group)
        away = AWAY.search(" ".join(tokens))
        days = [index for index, mark in enumerate(marks) if mark[0] == "day"]
        if away and days:
            at = len(" ".join(tokens)[:away.start()].split())
            refused.add(min(days, key=lambda index: abs(marks[index][2] - at)))
            used_nots += [word for word in away[0].split() if word in NOT]

        for word in used_nots:
            if word in rest:
                rest.remove(word)

        day = slot = None
        days_refused, slots_refused = set(), set()
        for index, (kind, value, _, _) in enumerate(marks):
            if index in refused:
                (days_refused if kind == "day" else slots_refused).add(value)
            elif kind == "day":
                day = day or value  # "kal, nahi toh parso": the first choice
            else:
                slot = slot or value
        return (None if day in days_refused else day, None if slot in slots_refused else slot,
                days_refused, slots_refused, rest)

    def _time_word(self, tokens: list[str], i: int, today: date):
        """("day" or "slot", value, how many words it took) or None."""
        word = tokens[i]
        if word.startswith("நாளை"):
            if tokens[i + 1:i + 2] and tokens[i + 1].startswith("மறுநாள்"):
                return "day", today + timedelta(days=2), 2
            return "day", today + timedelta(days=1), 1
        if word.startswith("மறுநாள்"):
            return "day", today + timedelta(days=2), 1
        if word.startswith("இன்று") or word.startswith("இன்னைக்கு"):
            return "day", today, 1
        if word in DAYS:
            return "day", today + timedelta(days=DAYS[word]), 1
        weekday = WEEKDAYS.get(word)
        if weekday is None:
            weekday = next((n for n, start in enumerate(TAMIL_WEEKDAYS) if word.startswith(start)), None)
        if weekday is not None:
            return "day", today + timedelta(days=(weekday - today.weekday()) % 7), 1
        if word in SLOT_WORDS:
            return "slot", SLOT_WORDS[word], 1
        for start, slot in TAMIL_SLOTS:
            if word.startswith(start):
                return "slot", slot, 1
        return None
