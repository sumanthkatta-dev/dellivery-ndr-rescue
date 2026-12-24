"""Is this message an opt-out? Checked before anything else, and never by AI."""

import re

# "stop", "please stop", "STOP now!" and nothing else.
BARE = re.compile(r"^\W*(?:(?:please|pls|plz)\s+)?stop(?:\s+(?:it|this|now|please|pls|plz|yaar|all))*\W*$")
# Clear phrases anywhere. "Stop wasting my time" is abuse and is not here.
PHRASES = re.compile(
    r"\b(?:unsubscribe|opt(?:\s+me)?[\s-]?out"
    r"|stop\s+(?:(?:sending|sendin)\s+(?:me\s+)?)?(?:(?:the|these|your)\s+)?"
    r"(?:messages?|messaging|msgs?|msging|texts?|texting|sms|whatsapp|contacting|calling|spamming)"
    r"|(?:don'?t|do not)\s+(?:message|msg|text|contact)\s+me(?!\s+(?:before|after|at|on|in|during|today|tonight))"
    r"|no more (?:messages|msgs|texts))\b")


def is_opt_out(text: str) -> bool:
    text = text.lower().replace("’", "'")
    return bool(BARE.search(text) or PHRASES.search(text))
