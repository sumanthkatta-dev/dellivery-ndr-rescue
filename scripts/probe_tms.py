"""Ask the sandbox TMS real questions and record what it answers.

Run one stage at a time:
    python scripts/probe_tms.py <stage> --log <file.jsonl>

The log holds every request attempt, with keys, names, phones and addresses removed.
"""

import argparse
import json
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
DEFAULT_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
GAP_SECONDS = 2.6  # about 23 requests a minute, under our limit of 25
MAX_ATTEMPTS = 6

PRIVATE_FIELDS = re.compile(r"phone|mobile|address|line1|line2|landmark|name|email|key|token|secret", re.I)
PHONE = re.compile(r"(?<![\w-])(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\w-])")


# ---------- .env ----------

def read_env():
    if not ENV_FILE.exists():
        return {}
    pairs = (line.split("=", 1) for line in ENV_FILE.read_text().splitlines() if "=" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def save_env(name, value):
    values = read_env()
    values[name] = value
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in values.items()))


# ---------- redaction ----------

def redact(value, field=""):
    """Hide private values. Objects are kept so we can still see their field names."""
    if isinstance(value, dict):
        if value.get("event") == "ADDRESS_UPDATED":  # its detail text is the street address
            value = {**value, "detail": "<redacted>"}
        return {k: redact(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, field) for v in value]
    if value is not None and PRIVATE_FIELDS.search(field):
        return "<redacted>"
    if isinstance(value, str):
        return PHONE.sub("<phone>", value)
    return value


# ---------- client ----------

class TMS:
    def __init__(self, log_path, api_key=None):
        self.log_path = Path(log_path)
        self.base = read_env().get("TMS_BASE_URL") or DEFAULT_URL
        self.api_key = api_key
        self.http = httpx.Client(timeout=20)
        self.last_sent = time.monotonic()  # each run waits too, so back-to-back runs stay under the limit

    def _record(self, entry):
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def call(self, method, path, body=None, idem=None, label="", show=True):
        """Send one request, retrying 429, 5xx and timeouts.

        A retry reuses the same body and Idempotency-Key, because the server may have
        saved the first attempt before the reply was lost.
        """
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if idem:
            headers["Idempotency-Key"] = idem

        for attempt in range(1, MAX_ATTEMPTS + 1):
            time.sleep(max(0.0, self.last_sent + GAP_SECONDS - time.monotonic()))
            self.last_sent = time.monotonic()
            entry = {
                "at_ist": datetime.now(IST).isoformat(timespec="seconds"),
                "label": label, "attempt": attempt, "method": method, "path": path,
                "sent": redact(body), "idempotency_key": idem,
            }
            try:
                response = self.http.request(method, self.base + path, json=body, headers=headers)
            except httpx.TransportError as error:
                entry["error"] = type(error).__name__
                self._record(entry)
                print(f"  {label} attempt {attempt}: {entry['error']}")
                time.sleep(2 ** attempt)
                continue

            try:
                data = response.json()
            except ValueError:
                data = response.text[:500]
            entry["status"] = response.status_code
            entry["received"] = redact(data)
            entry["headers"] = {k: v for k, v in response.headers.items()
                                if k.lower() in ("retry-after",) or "idempot" in k.lower()}
            self._record(entry)

            if response.status_code == 429:
                time.sleep(float(response.headers.get("Retry-After", 10)))
                continue
            if response.status_code >= 500:
                print(f"  {label} attempt {attempt}: HTTP {response.status_code}")
                time.sleep(2 ** attempt)
                continue
            if show:
                print(f"  {label} {method} {path} -> {response.status_code} "
                      f"{json.dumps(entry['received'], ensure_ascii=False)} {entry['headers'] or ''}")
            return response.status_code, data
        raise RuntimeError(f"{label}: gave up after {MAX_ATTEMPTS} attempts")


def client(log_path):
    """Return a client with our sandbox key, creating the key on first use."""
    key = read_env().get("TMS_API_KEY")
    if not key:
        status, data = TMS(log_path).call("POST", "/v1/sandbox/tenants", {"name": "probe"},
                                          label="create-tenant", show=False)
        fields = [k for k, v in data.items() if "key" in k.lower() and isinstance(v, str)]
        if status >= 300 or len(fields) != 1:
            raise RuntimeError(f"no single key field: HTTP {status}, fields {list(data)}")
        key = data[fields[0]]
        save_env("TMS_API_KEY", key)
        print(f"  sandbox key saved to .env (response fields: {list(data)})")
    return TMS(log_path, key)


# ---------- stages ----------

def explore(tms):
    """Learn the response shapes before testing anything."""
    _, made = tms.call("POST", "/v1/sandbox/ndr",
                       {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en",
                        "customer_name": "Test Customer"}, label="create-ndr")
    awb = made.get("awb") or made.get("ndr", {}).get("awb")
    tms.call("GET", f"/v1/shipments/{awb}", label="shipment")
    tms.call("GET", f"/v1/ndr?awb={awb}", label="ndr")


def day(offset):
    return (datetime.now(IST).date() + timedelta(days=offset)).isoformat()


def next_sunday():
    today = datetime.now(IST).date()
    return (today + timedelta(days=(6 - today.weekday()) % 7 or 7)).isoformat()


def new_ndr(tms, reason="CUSTOMER_NOT_REACHABLE"):
    status, made = tms.call("POST", "/v1/sandbox/ndr",
                            {"reason_code": reason, "language": "en", "customer_name": "Test Customer"},
                            label="create-ndr", show=False)
    if status >= 300:
        raise RuntimeError(f"could not create NDR: HTTP {status}")
    return made["awb"]


def read(tms, awb, label):
    """Read the shipment and its NDR, and print the parts a write could change."""
    _, ship = tms.call("GET", f"/v1/shipments/{awb}", label=label, show=False)
    _, ndr = tms.call("GET", f"/v1/ndr?awb={awb}", label=label, show=False)
    events = [{k: v for k, v in redact(e).items() if k != "at"} for e in ship.get("timeline", [])]
    print(f"    [{label}] status={ship.get('status')} payment={ship.get('payment_mode')} "
          f"opted_out={ship.get('opted_out')} next_attempt={ship.get('next_attempt')} "
          f"pincode={ship.get('address', {}).get('pincode')} "
          f"ndr_status={[n.get('status') for n in ndr.get('data', [])]}")
    print(f"      timeline={json.dumps(events)}")


def write(tms, awb, action, body, label, idem=None):
    return tms.call("POST", f"/v1/shipments/{awb}/{action}", body,
                    idem=idem or str(uuid.uuid4()), label=label)


def visit(offset, slot):
    return {"date": day(offset), "slot": slot, "note": "probe"}


def address(pincode):
    return {"line1": "12 Test Lane", "landmark": "Near Test Gate", "city": "Mumbai", "pincode": pincode}


def replace(tms):
    """Q1: does a second re-attempt replace the first?"""
    awb = new_ndr(tms)
    read(tms, awb, "q1-before")
    write(tms, awb, "reattempt", visit(1, "morning"), "q1-A")
    read(tms, awb, "q1-after-A")
    write(tms, awb, "reattempt", visit(2, "evening"), "q1-B")
    read(tms, awb, "q1-after-B")


def same_key(tms):
    """Q2 (same key twice), its control (two keys), and Q3 (same key, new body)."""
    for label, keys in (("q2-same-key", [str(uuid.uuid4())] * 2),
                        ("q2-control-two-keys", [str(uuid.uuid4()), str(uuid.uuid4())])):
        awb = new_ndr(tms)
        read(tms, awb, f"{label}-before")
        for n, key in enumerate(keys, 1):
            write(tms, awb, "reattempt", visit(1, "morning"), f"{label}-send{n}", idem=key)
            read(tms, awb, f"{label}-after{n}")

    awb, key = new_ndr(tms), str(uuid.uuid4())
    read(tms, awb, "q3-before")
    write(tms, awb, "reattempt", visit(1, "morning"), "q3-first", idem=key)
    read(tms, awb, "q3-after-first")
    write(tms, awb, "reattempt", visit(2, "evening"), "q3-new-body", idem=key)
    read(tms, awb, "q3-after-new-body")


def side_effects(tms):
    """Q4: does an address update or prepaid switch also schedule a re-attempt?"""
    tms.call("GET", "/v1/pincodes/400050", label="q4-pincode")
    awb = new_ndr(tms, "ADDRESS_ISSUE")
    read(tms, awb, "q4-address-before")
    write(tms, awb, "address", address("400050"), "q4-address")
    read(tms, awb, "q4-address-after")

    awb = new_ndr(tms, "COD_NOT_READY")
    read(tms, awb, "q4-prepaid-before")
    write(tms, awb, "payment-mode", {"mode": "prepaid"}, "q4-prepaid")
    read(tms, awb, "q4-prepaid-after")


def limits(tms):
    """Q5: Sunday, 4 days ahead, unserviceable pincode. 3 days ahead is the control."""
    for label, date in (("q5-control-3-days", day(3)), ("q5-4-days", day(4)), ("q5-sunday", next_sunday())):
        awb = new_ndr(tms)
        read(tms, awb, f"{label}-before")
        write(tms, awb, "reattempt", {"date": date, "slot": "morning", "note": "probe"}, label)
        read(tms, awb, f"{label}-after")

    bad = None
    for pincode in ("999999", "000000", "110099"):
        status, data = tms.call("GET", f"/v1/pincodes/{pincode}", label="q5-pincode-lookup")
        if bad is None and (status >= 400 or data.get("serviceable") is False):
            bad = pincode
    if bad:
        awb = new_ndr(tms, "ADDRESS_ISSUE")
        read(tms, awb, "q5-bad-pincode-before")
        write(tms, awb, "address", address(bad), "q5-bad-pincode-write")
        read(tms, awb, "q5-bad-pincode-after")


def opt_out(tms):
    """Q6: after opt-out, are other writes accepted? One fresh shipment per write."""
    for action, body in (("reattempt", visit(1, "morning")), ("address", address("400050")),
                         ("payment-mode", {"mode": "prepaid"}), ("rto", {"reason": "probe"})):
        awb = new_ndr(tms)
        write(tms, awb, "opt-out", {}, f"q6-{action}-optout")
        read(tms, awb, f"q6-{action}-before")
        write(tms, awb, action, body, f"q6-{action}-write")
        read(tms, awb, f"q6-{action}-after")


def shapes(tms):
    """Q7: every field name and type seen across the listing and all logged responses."""
    tms.call("GET", "/v1/ndr?status=open&page=1&per_page=50", label="q7-list", show=False)
    found = {}

    def walk(value, path, group):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, f"{path}.{k}" if path else k, group)
        elif isinstance(value, list):
            for v in value:
                walk(v, path + "[]", group)
        else:
            kind = "redacted" if value == "<redacted>" else type(value).__name__
            found.setdefault(group, {}).setdefault(path, set()).add(kind)

    for line in tms.log_path.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry.get("status", 0) >= 300:
            continue
        path = entry["path"]
        if entry["method"] == "GET" and path.startswith("/v1/ndr"):
            walk(entry["received"], "", "GET /v1/ndr")
        elif entry["method"] == "GET" and path.startswith("/v1/shipments/"):
            walk(entry["received"], "", "GET /v1/shipments/{awb}")
    for group, fields in found.items():
        print(group)
        for path, kinds in fields.items():
            print(f"  {path}: {'|'.join(sorted(kinds))}")


def old_key_again(tms):
    """Q8: after A (key 1) then B (key 2), what does resending A with key 1 do? Then key 3."""
    awb = new_ndr(tms)
    a, b = visit(1, "morning"), visit(2, "evening")
    key1, key2, key3 = (str(uuid.uuid4()) for _ in range(3))
    read(tms, awb, "q8-before")
    for label, body, key in (("q8-A-key1", a, key1), ("q8-B-key2", b, key2),
                             ("q8-A-key1-again", a, key1), ("q8-A-key3", a, key3)):
        write(tms, awb, "reattempt", body, label, idem=key)
        read(tms, awb, f"after-{label}")


def rto(tms):
    """What does a normal (not opted-out) return-to-origin write reply, and leave behind?"""
    awb = new_ndr(tms, "CUSTOMER_REFUSED")
    read(tms, awb, "rto-before")
    write(tms, awb, "rto", {"reason": "probe"}, "rto-write")
    read(tms, awb, "rto-after")


def sunday(tms):
    """Is a Sunday refused when it is inside the date range? The Saturday before is the control."""
    target = datetime.fromisoformat(next_sunday()).date()
    ahead = (target - datetime.now(IST).date()).days
    if ahead > 3:
        raise SystemExit(f"Sunday is {ahead} days ahead: run this on a Thursday, Friday or Saturday")
    for label, date in (("sat-control", (target - timedelta(days=1)).isoformat()),
                        ("sunday", target.isoformat())):
        awb = new_ndr(tms)
        read(tms, awb, f"{label}-before")
        write(tms, awb, "reattempt", {"date": date, "slot": "morning", "note": "probe"}, label)
        read(tms, awb, f"{label}-after")


STAGES = {"sunday": sunday, "explore": explore, "replace": replace, "same-key": same_key, "side-effects": side_effects,
          "limits": limits, "opt-out": opt_out, "shapes": shapes,
          "old-key": old_key_again, "rto": rto}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--log", required=True)
    args = parser.parse_args()
    STAGES[args.stage](client(args.log))
