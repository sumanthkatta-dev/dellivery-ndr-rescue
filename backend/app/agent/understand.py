"""One reading of one message: the address on our own code first, then day, slot and yes.

The chat flow and evals/run_samples.py both use this, so the score is of what really runs.
"""

from dataclasses import replace
from datetime import date

from app.privacy import address

from .reader import Reader, Reading
from .refusals import ruled_out


async def understand(reader: Reader, text: str, today: date, *, collecting: bool,
                     only_landmark_missing: bool = False) -> tuple[Reading, address.Found]:
    original = address.plain(text)  # Hindi and Tamil digits
    text, refused = ruled_out(original, today)  # "not tomorrow": no reader sees that day
    reading = await reader.read(text, today)
    found = address.read(original if not refused else text, expecting=collecting or reading.action == "address_update",
                         only_landmark_missing=only_landmark_missing)
    if found:  # read day, slot and yes from what is left once the address is taken out
        rest = await reader.read(found.rest, today)
        reading = replace(rest, action="address_update", abusive=reading.abusive,
                          discount=reading.discount)
    if refused:
        reading = replace(reading, rejected_days=reading.rejected_days | refused, yes=False,
                          day=None if reading.day in refused else reading.day)
    return reading, found
