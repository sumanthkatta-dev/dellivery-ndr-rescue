"""Finds the customer's questions in a message, with our own code and no AI.

The question is cut out and the rest of the message is read as usual, so
"Why did it fail? Anyway, come tomorrow evening" is both a question and an answer.
English first, then Hinglish, Hindi and Tamil. No \\b around Hindi or Tamil: Python does not count
their vowel signs as letters.
"""

import re

_ORDER = r"(?:(?:my|the)\s+)?(?:parcel|package|order|delivery|item)"
_PERSON = r"(?:(?:a|an|some)\s+)?(?:real\s+)?(?:person|human|someone|somebody|agent|executive)"

# "i need someone else to collect it" is not a request for a person.
_NOT_A_HELPER = r"(?!\s+(?:else|to\s+(?:collect|receive|take|pick|accept)))"
# A question we have no pattern for.
ASKS = re.compile(r"^(?!\W*(?:hello|hi|hey|ok|okay|yes|no|sure|really)\W*$)"  # "hello?" is not one
                  r"(?:.*\?\s*$|\W*(?:what|why|how|where|when|who|which|kya|kyu|kyun|kab|kahan|kaun|kitna)\b"
                  r"|\W*(?:क्या|क्यों|कब|कहाँ|कौन|कितना|ஏன்|எப்போ|எங்கே|யார்))", re.I | re.S)

_MONEY = r"(?:(?:my|the|a|any)\s+)?(?:money|amount|refund)(?:\s+back)?"  # not "payment link"
# Asking whether money comes back. "Give me a refund" and any discount stay with the refusal.
_MONEY_BACK = (rf"\b(?:will|would|can|do|shall)\s+i\s+(?:get|receive|have)\s+{_MONEY}\b"
               rf"|\b(?:how|when)\s+(?:will|do|can)\s+i\s+(?:get|receive)\s+{_MONEY}\b"
               r"|\b(?:where\s+is|what\s+about)\s+(?:my|the)\s+(?:money|refund)\b"
               r"|\bwill\s+(?:my\s+|the\s+)?(?:money|amount)\s+(?:be\s+|get\s+)?(?:refunded|returned)\b"
               r"|\bwill\s+(?:you|i)\s+(?:be\s+)?refund(?:ed)?(?:\s+(?:me|it|my\s+money))?\b")

PATTERNS = [  # tried in this order: "are you a real person" is not a request for a person
    ("bot", r"\b(?:are|r)\s+(?:you|u)\s+(?:a\s+|an\s+)?(?:real(?:\s+(?:person|human))?|bot|robot|"
            r"human|person|machine|ai|automated)\b"
            r"|\b(?:is\s+this|am\s+i\s+(?:talking|chatting|speaking)\s+(?:to|with))\s+(?:a\s+|an\s+)?"
            r"(?:bot|robot|human|real\s+person|machine)\b"),
    ("scam", r"\bis\s+(?:this|it)\s+(?:a\s+)?(?:scam|fraud|fake|spam|genuine|legit|real)\b"
             r"|\b(?:are|r)\s+(?:you|u)\s+(?:a\s+)?(?:scam(?:mer)?|fraud|genuine|legit|fake)\b"),
    ("money_back", rf"(?:{_MONEY_BACK})(?:\s+if\b[^,.?!]*)?"),  # "... if I return it" asks
    ("who", r"\bwho\s+(?:are|r)\s+(?:you|u)\b|\bwho\s+is\s+this\b|\bwho'?s\s+this\b"
            r"|\b(?:which|what)\s+(?:order|parcel|package)(?:\s+is\s+(?:this|it))?(?=\W*$)"
            r"|\bwhat(?:\s+is|'s)\s+this(?:\s+(?:about|for))?(?=\W*$)"),
    ("open_days", r"\b(?:which|what)\s+(?:slots?|days?|times?|dates?)\s+(?:(?:are|is)\s+)?"
                  r"(?:available|open|free|possible)\b"
                  r"|\b(?:which|what)\s+(?:slots?|days?|times?|dates?)\s+can\s+(?:you|u)\s+"
                  r"(?:come|deliver)\b|\bwhen\s+can\s+(?:you|u)\s+(?:come|deliver)\b"),
    ("why_address", r"\bwhy\s+(?:do|should|must)\s+(?:you|i)\s+(?:need|want|send|share|give|"
                    r"have\s+to\s+(?:send|share|give))\s+(?:you\s+)?(?:my|the|this|an)\s+address\b"
                    r"(?:\s+again)?"),
    ("why_failed", rf"\bwhy\s+(?:did|was|wasn'?t|didn'?t|has|is|isn'?t)\s+(?:it|{_ORDER})\s+"
                   r"(?:not\s+)?(?:fail\w*|deliver\w*|come|coming|arrive\w*)\b"
                   r"|\bwhy\s+(?:did\s+)?(?:you|they)\s+(?:not|didn'?t)\s+(?:deliver|come)\b"
                   r"|\bwhy\s+(?:didn'?t|did\s+not)\s+(?:you|they)\s+(?:deliver|come)\b"
                   r"|\bwhat\s+happened\b"
                   r"|^\W*(?:(?:but|and)\s+)?why(?:\s+so)?(?=\W*$)"),
    ("where", rf"\bwhere(?:\s+is|'s)\s+(?:it\b|{_ORDER})"),
    ("when", rf"\bwhen\s+(?:will|is|would|can)\s+(?:it|you|{_ORDER})\s+"
             r"(?:come|coming|arrive|arriving|be\s+delivered|deliver(?:ed)?|reach)(?:\s+(?:me|it))?\b"
             rf"|\bwhen\s+is\s+{_ORDER}\b"
             rf"|\bwhen\s+will\s+i\s+(?:get|receive)\s+(?:it\b|{_ORDER})"),
    ("amount", r"\bhow\s+much(?:\s+(?:do|should|will|must)\s+i\s+(?:have\s+to\s+)?pay(?:\s+now)?|"
               r"\s+is\s+(?:it|this|the\s+amount|the\s+order|my\s+order)\b|\s+money\b|"
               r"\s+to\s+pay\b|(?=\W*$))"
               r"|\bwhat\s+is\s+the\s+amount\b"),
    ("person", rf"\b(?:can|could|may)\s+i\s+(?:talk|speak|chat)\s+(?:to|with)\s+{_PERSON}\b"
               rf"|\bi\s+(?:want|need)\s+(?:to\s+(?:talk|speak|chat)\s+(?:to|with)\s+)?{_PERSON}\b{_NOT_A_HELPER}"
               rf"|\b(?:talk|speak|connect\s+me|transfer\s+me)\s+(?:to|with)\s+{_PERSON}\b"),
]
# The same questions in Hinglish, Hindi and Tamil.
_HI_ORDER = r"(?:parcel|order|saa?man|package)"
_KYU = r"(?:kyu|kyun|kyon|kyo)"
_BARE = r"^\W*(?:(?:par|lekin|पर|लेकिन)\s+)?{}(?:\s+(?:hua|हुआ))?(?=\W*$)"
LOCAL = [
    ("bot", r"\b(?:kya\s+)?(?:aap|tum)\s+(?:ek\s+)?(?:insaan|insan|aadmi|robot|bot|real|asli)"
            r"(?:\s+(?:ho|hai|hain))?\b|\bkya\s+(?:ye|yeh)\s+(?:bot|robot)\s+hai\b"
            r"|(?:क्या\s+)?(?:आप|तुम)\s+(?:एक\s+)?(?:इंसान|रोबोट|बॉट|असली\s+इंसान)(?:\s+(?:हो|हैं|है))?"
            r"|(?:நீங்கள்|நீங்க)\s+(?:ஒரு\s+)?(?:மனிதரா|மனிதனா|மனுஷனா|ரோபோவா|பாட்டா|ஆளா)\S*"),
    ("scam", r"\b(?:kya\s+)?(?:(?:ye|yeh)\s+)?(?:scam|fraud|fake|dhokha)\s+(?:hai(?:\s+kya)?|toh\s+nahi)\b"
             r"|\bkya\s+(?:ye|yeh)\s+(?:scam|fraud|fake|asli)(?:\s+hai)?\b"
             r"|(?:क्या\s+)?(?:यह|ये)\s+(?:कोई\s+)?(?:धोखा|फ्रॉड|स्कैम|फर्जी|असली)(?:\s+है)?"
             r"|(?:இது\s+)?(?:மோசடியா|ஸ்கேமா|உண்மையா(?:னதா)?)"),
    ("money_back", r"\b(?:(?:mera|meri)\s+)?(?:paisa|paise|refund)\s+(?:(?:wapas|wapis)\s+)?"
                   r"(?:milega|milenge|kab\s+\S+|aayega)(?:\s+kya)?\b"
                   r"|(?:मेरा\s+|मेरे\s+)?(?:पैसा|पैसे|रिफंड|रिफ़ंड)\s+(?:वापस\s+)?(?:मिलेगा|मिलेंगे|कब\s+\S+|आएगा)"
                   r"|(?:பணம்|ரீஃபண்ட்)\s+(?:(?:திரும்ப|திருப்பி)\s+)?(?:கிடைக்குமா|வருமா|எப்போ\S*\s+\S+)"),
    ("who", r"\b(?:aap|tum)\s+kaun(?:\s+(?:ho|hai|hain|bol\s+rahe(?:\s+ho|\s+hain)?))?\b"
            r"|\bkaun\s+(?:bol|message\s+kar)\s+raha(?:\s+hai)?\b"
            r"|(?:आप|तुम)\s+कौन(?:\s+(?:हो|हैं|बोल\s+रहे(?:\s+हो|\s+हैं)?))?|कौन\s+बोल\s+रहा(?:\s+है)?"
            r"|(?:நீங்கள்|நீங்க)\s+(?:யார்|யாரு)\S*|(?:இது\s+)?யார்\s+(?:இது|பேசுறது)"),
    ("why_address", rf"\b(?:address|pata)\s+{_KYU}\s+chahiye\b|\b{_KYU}\s+chahiye\s+(?:address|pata)\b"
                    r"|पता\s+क्यों\s+चाहिए|क्यों\s+चाहिए\s+पता|முகவரி\s+(?:ஏன்|எதற்கு)(?:\s+\S+)?"),
    ("why_failed", rf"\b(?:delivery|order|parcel)\s+{_KYU}\s+(?:nahi|nahin|fail)(?:\s+(?:hua|hui|aaya|aayi|mila|diya))?\b"
                   rf"|\b{_KYU}\s+(?:nahi|nahin)\s+(?:aaya|aayi|hua|hui|mila|diya|pahuncha|deliver\s+hua)\b"
                   r"|\bkya\s+hua(?:\s+tha)?(?=\W*$)|" + _BARE.format(_KYU) +
                   r"|(?:डिलीवरी|ऑर्डर|पार्सल)\s+क्यों\s+नहीं(?:\s+(?:हुई|हुआ|आया|आई|मिला))?"
                   r"|क्यों\s+नहीं\s+(?:हुई|हुआ|आया|आई|मिला|पहुँचा)|क्या\s+हुआ(?:\s+था)?(?=\W*$)|"
                   + _BARE.format("क्यों") +
                   r"|ஏன்\s+(?:(?:டெலிவரி|பார்சல்|ஆர்டர்)\s+)?(?:வரவில்லை|வரல\S*|ஆகவில்லை|ஆகல\S*)"
                   r"|(?:டெலிவரி|பார்சல்|ஆர்டர்)\s+ஏன்(?:\s+\S+)?|என்ன\s+ஆச்சு|^\W*ஏன்(?=\W*$)"),
    ("where", rf"\b(?:(?:mera|meri)\s+)?{_HI_ORDER}\s+(?:abhi\s+)?(?:kahan|kaha|kidhar)(?:\s+(?:hai|pahuncha))?\b"
              rf"|\b(?:kahan|kidhar)\s+hai\s+(?:(?:mera|meri)\s+)?{_HI_ORDER}\b"
              r"|(?:(?:मेरा|मेरी)\s+)?(?:पार्सल|ऑर्डर|सामान)\s+(?:अभी\s+)?कहाँ(?:\s+(?:है|पहुँचा))?"
              r"|(?:(?:என்|என்னோட)\s+)?(?:பார்சல்|ஆர்டர்)\s+எங்(?:கே|க)\S*(?:\s+இருக்கு\S*)?"),
    ("open_days", r"\b(?:kaunse|kaun\s*se|kis)\s+(?:din|time|slot)\s+(?:khule|available|milega|aa\s+sakte)(?:\s+(?:hai|hain|ho))?\b"
                  r"|(?:कौन\s*से|किस)\s+(?:दिन|समय)\s+(?:खुले|उपलब्ध|आ\s+सकते)(?:\s+(?:हैं|हो))?"
                  r"|எந்த\s+(?:நாள்|நேரம்)\S*\s+(?:வர\s+முடியும்|கிடைக்கும்|இருக்கு)\S*"),
    ("when", rf"\b(?:(?:mera|meri)\s+)?(?:{_HI_ORDER}\s+)?kab\s+(?:tak\s+)?(?:aayega|aaega|aayegi|milega|milegi|doge|aaoge)\b"
             r"|(?:(?:मेरा|मेरी)\s+)?(?:(?:पार्सल|ऑर्डर|सामान)\s+)?कब\s+(?:तक\s+)?(?:आएगा|आएगी|मिलेगा|मिलेगी|आओगे)"
             r"|(?:(?:பார்சல்|ஆர்டர்)\s+)?எப்போ(?:து)?\s+(?:வரும்|கிடைக்கும்|வருவீங்க)\S*"),
    ("amount", r"\bkitn[ae]\s+(?:(?:paisa|paise|rupaye|amount)(?:\s+(?:dena|deni|dene|bharna)(?:\s+(?:hai|hoga|padega))?)?"
               r"|(?:dena|dene|pay\s+karna)(?:\s+(?:hai|hoga|padega))?)\b"
               r"|कितन[ेा]\s+(?:(?:पैसे|पैसा|रुपये|रुपए)(?:\s+(?:देने|देना)(?:\s+(?:हैं|है|होगा|होंगे))?)?|(?:देना|देने)(?:\s+(?:है|हैं|होगा))?)"
               r"|எவ்வளவு(?:\s+(?:பணம்|ரூபாய்|கட்ட|செலுத்த|கொடுக்க)\S*(?:\s*(?:வேண்டும்|வேணும்|கட்டணும்))?|(?=\W*$))"),
    ("person", r"\b(?:(?:kisi|ek)\s+)?(?:insaan|insan|aadmi|person|agent|executive)\s+se\s+(?:baat\s+(?:kar\S*(?:\s+(?:hai|sakta\s+hoon|do))?)|baat)\b"
               r"|\bbaat\s+kar(?:wao|ao|wa\s+do|a\s+do)\b"
               r"|(?:(?:किसी|एक)\s+)?(?:इंसान|व्यक्ति|आदमी|एजेंट)\s+से\s+बात(?:\s+(?:कर\S*(?:\s+(?:है|दो|दीजिए|सकता\s+हूँ))?))?"
               r"|(?:ஒருவரிடம்|ஆளிடம்|ஆள்\s*கிட்ட|மனிதரிடம்|ஏஜென்ட்\s*கிட்ட)\s+பேச\S*(?:\s+(?:வேண்டும்|வேணும்|முடியுமா))?"),
]
# The same again with the words in the other order: "kaun ho aap", "fraud to nahi hai na".
_BOT = r"(?:insaan|insan|robot|bot|machine)"
_FRAUD = r"(?:scam|fraud|fake|dhokha)"
LOCAL += [
    ("who", r"\bkaun\s+(?:ho|hai|hain|h)\s+(?:aap|tum|ye|yeh)\b|\bkaun\s+(?:ho|hain)(?=\W*$)"
            r"|\b(?:ye|yeh)\s+kaun\s+(?:hai|h)\b|\bwho\s+you\s+are\b"
            r"|कौन\s+(?:हो|हैं|है)\s+(?:आप|तुम|ये|यह)|(?:ये|यह)\s+कौन\s+है"
            r"|(?:யார்|யாரு)\s+(?:நீங்க(?:ள்)?|இது)"),
    ("bot", rf"\b{_BOT}\s+(?:ho|hai|hain)\s+(?:kya\s+)?(?:aap|tum)\b|\b{_BOT}\s+ho\s+kya\b"
            r"|(?:इंसान|रोबोट|मशीन)\s+(?:हो|हैं)\s+(?:क्या|आप)(?:\s+(?:आप|तुम))?"
            r"|(?:மனிதரா|ரோபோவா)\s+நீங்க(?:ள்)?"),
    ("scam", rf"\b{_FRAUD}\s+(?:to|toh)\s+(?:nahi|nahin)(?:\s+(?:hai|h))?(?:\s+na)?\b"
             rf"|\b{_FRAUD}\s+(?:hai|h)\s+(?:kya\s+)?(?:ye|yeh)(?:\s+kya)?\b"
             r"|(?:धोखा|फ्रॉड|स्कैम)\s+(?:तो\s+नहीं(?:\s+है)?(?:\s+ना)?|है\s+क्या)"
             r"|(?:இது\s+)?(?:ஏமாத்து|ஏமாற்று|மோசடி|ஃப்ராடு|ஸ்கேம்)\s*(?:வேலை(?:யா|\s+இல்லையே)|தானா|இல்லையே)"
             r"|ஏமாத்துறீங்களா"),
    ("when", rf"\b(?:(?:mera|meri)\s+)?(?:{_HI_ORDER}\s+)?(?:aayega|aaega|aayegi|milega|milegi)\s+kab\b"
             r"|(?:आएगा|आएगी|मिलेगा|मिलेगी)\s+कब"
             r"|(?:(?:பார்சல்|ஆர்டர்)\s+)?(?:எப்ப|எப்போ|எப்போது)\s+(?:வரும்|கிடைக்கும்|வருவீங்க)\S*"
             r"|வரும்\s+(?:எப்ப|எப்போ)\S*"),
    ("where", rf"\b(?:kahan|kidhar)\s+(?:pahuncha\s+)?(?:hai\s+)?(?:(?:mera|meri)\s+)?{_HI_ORDER}\b"
              r"|कहाँ\s+(?:है\s+)?(?:(?:मेरा|मेरी)\s+)?(?:पार्सल|ऑर्डर|सामान)"
              r"|எங்(?:கே|க)\s+(?:இருக்கு\s+)?(?:(?:என்|என்னோட)\s+)?(?:பார்சல்|ஆர்டர்)"),
    ("amount", r"\b(?:paisa|paise|rupaye|dena)\s+kitn[ae](?:\s+(?:dena|hai|hoga))*\b"
               r"|(?:पैसे|पैसा|रुपये|देना)\s+कितन[ेा](?:\s+(?:देने|देना|है|हैं))*|பணம்\s+எவ்வளவு\S*"),
    ("why_failed", rf"\b(?:nahi|nahin)\s+(?:aaya|aayi|hua|mila)\s+{_KYU}\b|नहीं\s+(?:आया|आई|हुई|मिला)\s+क्यों"
                   r"|(?:வரல|வரவில்லை)\s+ஏன்"),
    ("why_address", rf"\b(?:address|pata)\s+chahiye\s+{_KYU}\b|चाहिए\s+क्यों\s+पता|पता\s+चाहिए\s+क्यों"),
    ("money_back", r"\b(?:wapas|wapis)\s+(?:milega|milenge)\s+(?:paisa|paise)\b|(?:मिलेगा|मिलेंगे)\s+(?:पैसा|पैसे)\s+वापस"),
    ("person", r"\bbaat\s+karni\s+hai\s+(?:kisi\s+)?(?:insaan|insan|aadmi|agent)\s+se\b"),
    ("open_days", r"\b(?:din|slot|time)\s+(?:kaunse|kaun\s*se)\s+(?:khule|available)(?:\s+(?:hai|hain))?\b"),
]
QUESTIONS = [(topic, re.compile(rf"(?:{words})(?:\s*[?.!।])*", re.I))
             for topic, words in PATTERNS + LOCAL]


def find(text: str) -> tuple[list[str], str]:
    """(topics in the order asked, the message without the questions).

    A message holding none comes back untouched: line breaks matter in an address.
    """
    original, text = text, text.replace("’", "'")
    found = []
    for topic, pattern in QUESTIONS:
        match = pattern.search(text)
        if match and topic not in (done for _, done in found):
            found.append((match.start(), topic))
            text = text[:match.start()] + " " * len(match[0]) + text[match.end():]
    if not found:
        return [], original
    return [topic for _, topic in sorted(found)], re.sub(r"[ \t]+", " ", text).strip(" ,;\n")
