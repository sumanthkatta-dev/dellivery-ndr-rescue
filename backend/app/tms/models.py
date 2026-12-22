"""The shapes of what the TMS sends back, and what our client returns.

Fields marked repr=False hold private data, so printing an object never shows them.
Unknown extra fields are ignored.
"""

from enum import StrEnum

from pydantic import BaseModel, Field, SecretStr


class Address(BaseModel):
    line1: str | None = Field(None, repr=False)
    landmark: str | None = Field(None, repr=False)
    city: str | None = None
    pincode: str | None = Field(None, repr=False)


class NextAttempt(BaseModel):
    date: str
    slot: str


class TimelineEvent(BaseModel):
    at: str
    event: str
    detail: str = Field("", repr=False)  # can contain the street address


class Shipment(BaseModel):
    """A shipment read, or a write reply (which has fewer fields)."""

    awb: str
    status: str | None = None
    brand: str | None = None
    payment_mode: str | None = None
    cod_amount: int | None = None
    address: Address | None = None
    next_attempt: NextAttempt | None = None
    opted_out: bool = False
    payment_link: str | None = None
    timeline: list[TimelineEvent] = []


class Customer(BaseModel):
    name: str | None = Field(None, repr=False)
    phone: str | None = Field(None, repr=False)
    preferred_language: str | None = None


class Item(BaseModel):
    sku: str
    name: str | None = None
    qty: int


class Ndr(BaseModel):
    ndr_id: str
    awb: str
    reason_code: str
    brand: str | None = None
    status: str | None = None  # missing on items listed with ?status=open
    courier_remark: str | None = Field(None, repr=False)
    attempt_no: int | None = None
    attempted_at: str | None = None
    payment_mode: str | None = None
    cod_amount: int | None = None
    customer: Customer | None = None
    address: Address | None = None
    items: list[Item] = []


class NdrPage(BaseModel):
    data: list[Ndr]
    page: int
    per_page: int
    total: int
    next_page: int | None = None


class Pincode(BaseModel):
    pincode: str = Field(repr=False)
    valid: bool
    serviceable: bool  # check this one: "valid" is true even for 000000


class SandboxTenant(BaseModel):
    tenant_id: str
    api_key: SecretStr


class Outcome(StrEnum):
    CONFIRMED = "confirmed"  # the TMS has what we asked for
    MISMATCH = "mismatch"    # the TMS has something else
    UNKNOWN = "unknown"      # something was sent and we cannot tell if it was saved
    NOT_SENT = "not_sent"    # nothing left our server


class WriteResult(BaseModel):
    outcome: Outcome
    shipment: Shipment | None = None  # latest state we saw, if any
    attempts: int = 0                 # how many times the write was sent
    replayed: bool = False            # the TMS answered from an earlier call with this key
