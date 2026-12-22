"""Errors the TMS client raises. Messages never contain keys or what we sent."""


class TmsError(Exception):
    """Base class, so callers can catch every TMS problem at once."""


class RejectedError(TmsError):
    """The TMS said no (a 4xx). Sending the same thing again will not help."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"TMS rejected the request: {status} {code}: {message}")
        self.status = status
        self.code = code
        self.shipment = None  # filled in when we read the shipment before reporting


class OptedOutError(RejectedError):
    """409 OPTED_OUT. Final."""


class NotFoundError(RejectedError):
    """404."""


class AuthError(RejectedError):
    """401 or 403: the API key is wrong or not allowed."""


class UnavailableError(TmsError):
    """A read, or a call we never retry, got no usable answer.

    maybe_sent is True when the TMS may have received and acted on the request.
    """

    def __init__(self, message: str, *, maybe_sent: bool):
        super().__init__(message)
        self.maybe_sent = maybe_sent


class BadReplyError(TmsError):
    """The TMS answered 2xx, but not in the shape we expect."""
