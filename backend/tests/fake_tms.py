"""A pretend TMS that can misbehave on purpose.

Queue faults in `post_faults` or `get_faults`; each request takes the next one.
  "500"        fail, nothing saved          "500-saved"   save, then fail
  "lost-saved" save, then drop the reply    "hang"        never answer, nothing saved   "saved-hang"  save, then never answer
  "429"        ask us to wait               "no-connect"  the request never arrives
  "409" "422"  refuse
  "other-date"  save, but the reply shows a different date
  "garbled"     save, but the reply cannot be read
"""

import asyncio
import copy
import json

import httpx

AWB = "AWB1"


class FakeTMS:
    def __init__(self):
        self.shipment = {
            "awb": AWB, "status": "NDR", "payment_mode": "COD", "cod_amount": 399,
            "address": {"line1": "old lane", "city": "Mumbai", "pincode": "400013"},
            "next_attempt": None, "opted_out": False, "timeline": [],
        }
        self.saved = {}        # idempotency key -> first reply
        self.bookings = []     # every change actually saved
        self.post_faults = []
        self.get_faults = []
        self.requests = []     # (method, path, key, body, time)
        self.retry_after = "0.2"
        self.reason = "CUSTOMER_NOT_REACHABLE"
        self.phone = "9000000000"
        self.language = None
        self.name = "T"
        self.attempted_at = None
        self.names = {}  # customer name by awb, for other_orders
        self.other_orders = []  # (awb, phone) of more open orders, listed one to a page
        self.statuses = {}  # shipment status by awb, where it differs

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    def posts(self):
        return [r for r in self.requests if r[0] == "POST"]

    async def handle(self, request):
        method, path = request.method, request.url.path
        key = request.headers.get("Idempotency-Key")
        body = json.loads(request.content) if request.content else None
        self.requests.append((method, path, key, body, asyncio.get_running_loop().time()))

        faults = self.post_faults if method == "POST" else self.get_faults
        fault = faults.pop(0) if faults else None
        if fault == "no-connect":
            raise httpx.ConnectError("refused", request=request)
        if fault == "hang":
            await asyncio.sleep(60)
        if fault == "500":
            return httpx.Response(500)
        if fault == "429":
            return httpx.Response(429, headers={"Retry-After": self.retry_after})
        if fault in ("409", "422"):
            return httpx.Response(int(fault), json={"error": {"code": "NO", "message": "refused"}})

        if method == "GET":
            return self._get(request)

        if path == "/v1/sandbox/ndr":  # always the one order this fake holds
            return httpx.Response(201, json={
                "ndr_id": "N1", "awb": AWB, "reason_code": body["reason_code"],
                "address": {"city": body.get("city", "Mumbai")},
                "customer": {"name": "T", "phone": self.phone,
                             "preferred_language": body.get("language")}})
        action = path.rsplit("/", 1)[-1]
        if self.shipment["opted_out"] and key not in self.saved and action != "opt-out":
            return httpx.Response(409, json={"error": {"code": "OPTED_OUT", "message": "no"}})

        headers = {}
        if key in self.saved:
            headers["Idempotent-Replay"] = "true"
        else:
            self._apply(action, body)
            self.saved[key] = copy.deepcopy(self.shipment)
        if fault == "saved-hang":
            await asyncio.sleep(60)
        if fault == "lost-saved":
            raise httpx.ReadTimeout("reply lost", request=request)
        if fault == "500-saved":
            return httpx.Response(500)
        if fault == "other-date":
            wrong = {**self.saved[key], "next_attempt": {"date": "2000-01-01", "slot": "morning"}}
            return httpx.Response(200, json=wrong)
        if fault == "garbled":
            return httpx.Response(200, text="<html>oops</html>")
        return httpx.Response(200, json=self.saved[key], headers=headers)

    def _get(self, request):
        path = request.url.path
        if path == "/v1/ndr":  # like the sandbox, listed items have no "status"
            item = {"ndr_id": "N1", "awb": AWB, "reason_code": self.reason,
                    "address": {"line1": "old lane", "city": "Mumbai", "pincode": "400013"},
                    "attempted_at": self.attempted_at,
                    "customer": {"name": self.name, "phone": self.phone,
                                 "preferred_language": self.language}}
            wanted = request.url.params.get("awb")
            if wanted:
                item["status"] = "open"
            data = [item] if wanted in (None, AWB) else []
            for awb, phone in self.other_orders:
                if wanted == awb:
                    data = [{**item, "awb": awb, "ndr_id": awb,
                             "customer": {**item["customer"], "phone": phone}}]
            page = int(request.url.params.get("page", 1))
            if not wanted:
                others = [{**item, "awb": awb, "ndr_id": awb,
                           "customer": {**item["customer"], "phone": phone}}
                          for awb, phone in self.other_orders]
                for other in others:
                    other["customer"]["name"] = self.names.get(other["awb"], self.name)
                data = (data + others)[page - 1:page]
            more = not wanted and page < 1 + len(self.other_orders)
            return httpx.Response(200, json={"data": data, "page": page, "per_page": 50 if wanted else 1,
                                             "total": 1 + len(self.other_orders),
                                             "next_page": page + 1 if more else None})
        if path.startswith("/v1/pincodes/"):
            code = path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"pincode": code, "valid": True,
                                             "serviceable": code != "999999"})
        awb = path.rsplit("/", 1)[-1]
        shipment = copy.deepcopy(self.shipment)
        if awb in self.statuses:
            shipment["status"] = self.statuses[awb]
        return httpx.Response(200, json=shipment)

    def _apply(self, action, body):
        self.bookings.append((action, body))
        if action == "reattempt":
            self.shipment["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            self.shipment["status"] = "REATTEMPT_SCHEDULED"
        elif action == "address":
            self.shipment["address"] = dict(body)
        elif action == "payment-mode":
            self.shipment["payment_mode"] = "PREPAID_PENDING"
            self.shipment["payment_link"] = "https://pay.example/AWB1"
        elif action == "rto":
            self.shipment["status"] = "RTO_CONFIRMED"
        elif action == "opt-out":
            self.shipment["opted_out"] = True
