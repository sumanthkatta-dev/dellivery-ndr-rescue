"""Finds the customer's questions in a message, with our own code and no AI.

The question is cut out and the rest of the message is read as usual, so
"Why did it fail? Anyway, come tomorrow evening" is both a question and an answer.
English for now; the other languages come with their replies.
"""

import re

_ORDER = r"(?:(?:my|the)\s+)?(?:parcel|package|order|delivery|item)"
_PERSON = r"(?:(?:a|an|some)\s+)?(?:real\s+)?(?:person|human|someone|somebody|agent|executive)"

# "i need someone else to collect it" is not a request for a person.
_NOT_A_HELPER = r"(?!\s+(?:else|to\s+(?:collect|receive|take|pick|accept)))"
# A question we have no pattern for.
ASKS = re.compile(r"^(?!\W*(?:hello|hi|hey|ok|okay|yes|no|sure|really)\W*$)"  # "hello?" is not one
                  r"(?:.*\?\s*$|\W*(?:what|why|how|where|when|who|which)\b)", re.I | re.S)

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
QUESTIONS = [(topic, re.compile(rf"(?:{words})(?:\s*[?.!])*", re.I)) for topic, words in PATTERNS]


def find(text: str) -> tuple[list[str], str]:
    """(topics in the order asked, the message without the questions).

    A message holding none comes back untouched: line breaks matter in an address.
    """
    original, text = text, text.replace("’", "'")
    found = []
    for topic, pattern in QUESTIONS:
        match = pattern.search(text)
        if match:
            found.append((match.start(), topic))
            text = text[:match.start()] + " " * len(match[0]) + text[match.end():]
    if not found:
        return [], original
    return [topic for _, topic in sorted(found)], re.sub(r"[ \t]+", " ", text).strip(" ,;\n")
