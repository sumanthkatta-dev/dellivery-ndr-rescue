"""What the ops screen may show: phone numbers keep only their last 2 digits."""

import re

# An AWB (left alone), or a run of digits however it is spaced.
_RUN = re.compile(r"(?P<awb>DLV[A-Za-z0-9]+)|\+?\d(?:[ \-.()/,]{0,3}\d)*")


def hide_phones(text: str | None) -> str | None:
    """A 6-digit pincode stays. Ten or more digits are hidden, except the last two.

    \\d also matches Hindi and Tamil digits.
    """
    def hide(match):
        run = match[0]
        digits = sum(c.isdecimal() for c in run)
        if match["awb"] or digits < 10:
            return run
        out, left = [], digits
        for c in run:
            if c.isdecimal():
                out.append(c if left <= 2 else "•")
                left -= 1
            else:
                out.append(c)
        return "".join(out)

    return text and _RUN.sub(hide, text)
