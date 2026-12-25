"""Every sentence the agent can send.

A question has three wordings, so a chat never asks twice in the same words. When all three are
used, the chat goes to our team (see QUESTIONS below). The sentences are in texts.py.
"""

import re
from dataclasses import dataclass
from datetime import date

from .dates import show
from .texts import LINES, MONTH_NAMES, WEEKDAY_NAMES, WORDS

TEXTS = {name: tuple(line["en"] for line in lines) for name, lines in LINES.items()}
REMINDERS = [name for name in LINES if name.startswith("remind_")]

# Asking one of these again needs new words. With none left, the chat goes to our team.
QUESTIONS = {"ask_pay_or_slot", "ask_want_or_return", "ask_address", "short_pincode",
             "unserved_pincode", "unchecked_pincode", "confirm_address", "confirm_address_day",
             "confirm_prepaid", "confirm_prepaid_day", "confirm_rto", "ask_both", "ask_day",
             "ask_slot", "bad_day", "sunday", "sunday_slot", "bad_slot", "confirm", "yes_or_no",
             "no_discount", "which_day", *REMINDERS}


class OutOfWordings(Exception):
    """Every wording of this question has been sent in this chat."""


# Values are passed in as data and turned into words in the customer's language.

@dataclass(frozen=True)
class Missing:
    """Address parts still needed."""
    parts: tuple


@dataclass(frozen=True)
class PartDay:
    """A day on which only some slots are left."""
    day: date
    slots: tuple


@dataclass(frozen=True)
class Address:
    house: str
    landmark: str
    pincode: str


@dataclass(frozen=True)
class Summary:
    """What a yes would confirm."""
    action: str | None
    address: Address | None
    day: date | None
    slot: str | None


@dataclass(frozen=True)
class SlotNot:
    """A slot, with the day they turned down: "evening (not Sat 26 Dec)"."""
    slot: str
    other: date


def word(key: str, language: str, **values) -> str:
    return WORDS[key][language].format(**values)


def near(landmark: str, language: str = "en") -> str:
    """We save "City Mall" but show "near City Mall". "opposite ..." and the like stay."""
    for relation in ("opposite", "behind"):
        if landmark.lower().startswith(relation + " "):
            return word(relation, language, place=landmark[len(relation) + 1:])
    if re.match(r"(?:near|opp|next to|beside|in front of)\b", landmark, re.I):
        return landmark
    return word("near", language, place=landmark)


def phrase(value, language: str):
    if isinstance(value, date):
        if language in WEEKDAY_NAMES:
            return (f"{WEEKDAY_NAMES[language][value.weekday()]} {value.day} "
                    f"{MONTH_NAMES[language][value.month - 1]}")
        return show(value)
    if isinstance(value, PartDay):
        only = word("only", language, slots=phrase(list(value.slots), language))
        return f"{phrase(value.day, language)} {only}"
    if isinstance(value, list):  # a choice between them
        said = [phrase(item, language) for item in value]
        return said[0] if len(said) == 1 else \
            f"{', '.join(said[:-1])} {word('or', language)} {said[-1]}"
    if isinstance(value, Missing):
        said = [word(part, language) for part in value.parts]
        return said[0] if len(said) == 1 else \
            f"{', '.join(said[:-1])} {word('and', language)} {said[-1]}"
    if isinstance(value, Address):
        return ", ".join((value.house, near(value.landmark, language), value.pincode))
    if isinstance(value, SlotNot):
        return word("not_day", language, slot=phrase(value.slot, language),
                    day=phrase(value.other, language))
    if isinstance(value, Summary):
        parts = []
        if value.action == "rto":
            parts.append(word("returning", language))
        elif value.action == "prepaid":
            parts.append(word("online", language))
        elif value.action == "address_update":
            parts.append(word("the_address", language, address=phrase(value.address, language)))
        if value.day:
            parts.append(word("delivery_on", language, day=phrase(value.day, language),
                              slot=phrase(value.slot, language)))
        return f" {word('and', language)} ".join(parts)
    if isinstance(value, str) and value in WORDS:  # a slot, or the name of a change
        return word(value, language)
    return value


def render(name: str, already_sent: set[str], language: str = "en", **values) -> str:
    return render_pair(name, already_sent, language, **values)[0]


def render_pair(name: str, already_sent: set[str], language: str = "en", **values) -> tuple[str, str]:
    """(what the customer gets, the same wording in English).

    The first wording not yet used in this chat, even inside a longer message.

    A statement may repeat once all are used. A question may not: it raises OutOfWordings.
    """
    said = {key: phrase(value, language) for key, value in values.items()}
    raw = [line[language] for line in LINES[name]]
    options = [text.format(**said) for text in raw]
    sent = [text.lower() for text in already_sent]
    # "Your address is updated. Which day...?" repeats the question, whatever was saved.
    asked = [text.removeprefix("{saved} ").format(**said).lower() for text in raw]
    fresh = next((text for text, part in zip(options, asked)
                  if not any(part in message for message in sent)), None)
    if fresh is None and name in QUESTIONS:
        raise OutOfWordings(name)
    chosen = fresh or options[0]
    plain = {key: phrase(value, "en") for key, value in values.items()}
    return chosen, LINES[name][options.index(chosen)]["en"].format(**plain)
