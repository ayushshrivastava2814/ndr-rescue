"""TMS client: per-key rate limit, retries with backoff, pagination, idempotent writes."""
import hashlib, json, random, threading, time
from collections import defaultdict, deque
import httpx

from .config import env


class TMSError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class RateLimiter:
    """Sliding window: at most `limit` calls in any `window` seconds, per API key."""
    def __init__(self, limit=30, window=60.0, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.window, self.clock, self.sleep = limit, window, clock, sleep
        self.calls = defaultdict(deque)
        self.lock = threading.Lock()

    def acquire(self, key):
        while True:
            with self.lock:
                now, q = self.clock(), self.calls[key]
                while q and now - q[0] >= self.window:
                    q.popleft()
                if len(q) < self.limit:
                    q.append(now)
                    return
                wait = self.window - (now - q[0])
            self.sleep(wait)


limiter = RateLimiter()


def idempotency_key(*parts):
    """Same intent -> same key, so a retry after a lost response is deduplicated."""
    raw = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class TMSClient:
    def __init__(self, api_key, base_url=None, http=None, sleep=time.sleep, attempts=6):
        self.api_key = api_key
        self.base = (base_url or env("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")).rstrip("/")
        self.http = http or httpx.Client(timeout=10)
        self.sleep, self.attempts = sleep, attempts

    def request(self, method, path, *, params=None, body=None, idem=None):
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if idem:
            headers["Idempotency-Key"] = idem
        last = None
        for attempt in range(self.attempts):
            limiter.acquire(self.api_key)
            delay = min(0.5 * 2 ** attempt, 8) + random.random() * 0.2
            try:
                r = self.http.request(method, self.base + path, params=params, json=body, headers=headers)
            except httpx.TransportError as e:  # includes a lost response to a write
                last = TMSError(type(e).__name__)
            else:
                if r.status_code < 300:
                    return r.json() if r.content else {}
                last = TMSError(f"HTTP {r.status_code}", r.status_code)
                if r.status_code == 429:
                    delay = float(r.headers.get("Retry-After", delay))
                elif r.status_code < 500:
                    raise last
            if attempt < self.attempts - 1:
                self.sleep(delay)
        raise last

    # reads
    @staticmethod
    def items(data):
        if isinstance(data, list):
            return data
        for k in ("data", "items", "results", "events", "ndr", "ndrs"):
            if isinstance(data.get(k), list):
                return data[k]
        return [data] if data.get("awb") else []

    def list_ndr(self, status="open", per_page=50):
        page = 1
        while page:
            data = self.request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page})
            yield from self.items(data)
            page = data.get("next_page") if isinstance(data, dict) else None

    def get_ndr(self, awb):
        rows = [x for x in self.items(self.request("GET", "/v1/ndr", params={"awb": awb})) if x.get("awb") == awb]
        if not rows:
            raise TMSError("no NDR for this AWB", 404)
        return rows[-1]

    def serviceable(self, pincode):
        try:
            data = self.request("GET", f"/v1/pincodes/{pincode}")
        except TMSError as e:
            if e.status in (400, 404, 422):
                return False
            raise
        return bool(data.get("serviceable", data.get("is_serviceable", True)))

    # writes
    def write(self, awb, action, body, scope):
        return self.request("POST", f"/v1/shipments/{awb}/{action}", body=body,
                            idem=idempotency_key(scope, awb, action, body))
