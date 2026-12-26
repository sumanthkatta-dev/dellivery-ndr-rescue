"""Code first, AI second: asks Gemini about what code did not fully understand, and merges.

Where the two disagree, the field is dropped and the customer is asked. A "yes" that only the
AI heard never counts, and a day either of them saw refused stays refused.
The chat flow and evals/run_samples.py both use this.
"""

from dataclasses import dataclass, replace
from datetime import date

from app.privacy import address
from app.privacy.mask import mask

from .doubt import unsure
from .questions import ASKS
from .reader import Reading
from .refusals import refused_actions


@dataclass(frozen=True)
class Assisted:
    reading: Reading
    topics: list
    failed: bool = False  # the AI was needed and gave nothing: ask, do not act on half a reading
    calls: tuple = ()
    by: str = "code"  # who read it: code, Gemini or both
    agreed: bool = False  # the AI heard a plain yes: it counts only beside a yes word of ours


def asks_something_unknown(text: str, topics: list) -> bool:
    return not topics and bool(ASKS.search(text))


def needed(text: str, reading: Reading, topics: list, today: date) -> bool:
    if reading.yes or reading.soft_yes:
        return False  # a yes means every word was explained; never risk losing one
    asks = (reading.action or reading.day or reading.far_day or reading.slot or reading.wants
            or reading.address_ok or reading.rejected_days or reading.rejected_slots)
    if (reading.abusive or reading.discount or reading.off_topic) and not asks:
        return False  # code has its own answer; the AI once made "stop bothering me" a return
    content = reading.understood or reading.discount or reading.off_topic or reading.abusive
    if asks_something_unknown(text, topics) and not content:
        return True  # try the AI before saying we do not know
    if not (content or topics):
        return True
    return unsure(text, today)


def merge(code: Reading, ai, confirming: bool = False) -> Reading:
    """confirming: we asked "is that right?". Only then does a "no" from the AI alone count:
    anywhere else it could propose a return the customer never asked for."""
    said = ai.reading
    rejected_days = code.rejected_days | said.rejected_days
    rejected_slots = code.rejected_slots | said.rejected_slots

    def pick(mine, theirs, refused=frozenset()):
        if mine and theirs and mine != theirs:
            return None  # they disagree: ask
        value = mine or theirs
        return None if value in refused else value

    # "Saturday is a wedding, send it Monday": code took the first day, the AI saw it refused.
    # Offer the AI's day; like any day, it is booked only after the customer's yes.
    mine = None if code.day in said.rejected_days else code.day
    day = pick(mine, said.day, rejected_days)
    # A slot the customer ruled out is no answer at all, so it does not count as disagreeing.
    slot = pick(code.slot, None if said.slot in code.rejected_slots else said.slot, rejected_slots)
    action = pick(code.action, said.action)
    far_day = code.far_day or said.far_day
    if ai.depends or far_day:  # "after my exam": we cannot choose a day or time for them
        day = None
        slot = None if ai.depends else slot
    disagree = (code.day and said.day and code.day != said.day) or (
        code.action and said.action and code.action != said.action) or (code.yes and said.no) or (
        code.no and said.yes)
    return replace(
        code, day=day, slot=slot, action=action, far_day=far_day and not day,
        rejected_days=rejected_days, rejected_slots=rejected_slots,
        yes=code.yes and not (disagree or ai.depends or said.rejected_days or said.rejected_slots),
        soft_yes=code.soft_yes and not (disagree or ai.depends),
        no=not code.yes and not disagree and (code.no or (confirming and said.no)),
        wants=(code.wants or said.wants) and not action)


async def assist(ai, text: str, reading: Reading, found: address.Found, topics: list,
                 today: date, *, question_text: str, collecting: bool, asked: str = "none",
                 name: str | None = None, awb: str | None = None,
                 confirming: bool = False) -> Assisted:
    """text: the whole message. question_text: what is left after questions were cut out.
    collecting: we are waiting for address parts, so nothing they type goes to the AI."""
    plain = Assisted(reading, topics)
    if ai is None or collecting:  # nothing goes out while an address is being typed
        return plain
    if found:  # the address stays here; only the words around it may go
        text = question_text = found.rest
    if not text.strip(" ,;") or not needed(question_text, reading, topics, today):
        return plain
    masked = mask(text, name=name, awb=awb)
    if masked is None:  # needed, but it may not leave: ask rather than act on half a reading
        return Assisted(reading, topics, failed=True, by="code (too private to send to Gemini)")
    result, calls = await ai.read(masked, today, asked)
    if result is None:
        return Assisted(reading, topics, failed=True, calls=tuple(calls),
                        by="code (Gemini did not answer)")
    merged = merge(reading, result, confirming)
    # "We cannot answer that" is only for a message in which nothing was understood.
    extra = [t for t in result.topics
             if t not in topics and not (t == "unknown" and (topics or merged.understood))]
    refused = refused_actions(text)  # "don't send it back": the AI may not turn that round
    if merged.action in refused:
        merged = replace(merged, action=None)
    if refused:
        merged = replace(merged, no=reading.no and merged.no)
    theirs = result.reading.understood or result.topics
    mine = reading.understood or topics or reading.discount or reading.off_topic or reading.abusive
    by = "code" if not theirs else "both" if mine else "Gemini"
    said = result.reading
    agreed = said.yes and not (result.depends or result.topics or said.action or said.far_day
                               or said.rejected_days or said.rejected_slots)
    return Assisted(merged, topics + extra, calls=tuple(calls), by=by, agreed=agreed)
