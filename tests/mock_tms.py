"""Stand-in for the TMS sandbox: serves NDRs, dedupes by Idempotency-Key, can fail or lose responses."""
import json, random
import httpx


class MockTMS:
    def __init__(self, ndrs=(), fail_rate=0.0, lose_rate=0.0, seed=1):
        self.ndrs = {n["awb"]: n for n in ndrs}
        self.fail_rate, self.lose_rate = fail_rate, lose_rate
        self.rng = random.Random(seed)
        self.applied, self.seen = [], set()

    def handler(self, req):
        if self.rng.random() < self.fail_rate:
            return httpx.Response(500)
        parts = req.url.path.strip("/").split("/")
        if parts[1] == "ndr":
            awb = req.url.params.get("awb")
            rows = [self.ndrs[awb]] if awb in self.ndrs else [] if awb else list(self.ndrs.values())
            page, per = int(req.url.params.get("page", 1)), int(req.url.params.get("per_page", 50))
            chunk = rows[(page - 1) * per: page * per]
            return httpx.Response(200, json={"data": chunk, "next_page": page + 1 if page * per < len(rows) else None})
        if parts[1] == "pincodes":
            return httpx.Response(200, json={"serviceable": parts[2] != "999999"})
        key = req.headers.get("Idempotency-Key")
        if not key or key not in self.seen:
            self.seen.add(key)
            self.applied.append((parts[2], parts[3], json.loads(req.content or b"{}")))
        if self.rng.random() < self.lose_rate:  # write succeeded, response lost
            raise httpx.ReadTimeout("lost", request=req)
        return httpx.Response(200, json={"ok": True})

    def client(self, api_key="test"):
        from app.tms import TMSClient
        return TMSClient(api_key, base_url="http://tms", sleep=lambda s: None, attempts=12,
                         http=httpx.Client(transport=httpx.MockTransport(self.handler)))


def ndr(awb, reason="CUSTOMER_NOT_REACHABLE", lang=None, city="Pune", brand="Plum"):
    return {"ndr_id": "N-" + awb, "awb": awb, "brand": brand, "reason_code": reason, "attempt_no": 1,
            "customer": {"name": "Test Person", "phone": "9" + str(abs(hash(awb)))[:9].zfill(9), "preferred_language": lang},
            "address": {"line1": "1 Old Road", "city": city, "pincode": "411001"}}
