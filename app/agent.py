"""Conversation state machine. Code decides what is written to the TMS."""
import hashlib, threading, time, uuid
from collections import defaultdict
from datetime import date, timedelta

from . import db, llm, nlu
from .config import brand_config, now_ist
from .messages import M, SLOTS
from .pii import mask
from .tms import TMSClient, TMSError

SLOT_END = {"morning": 12, "afternoon": 16, "evening": 20}
ACTIONS = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment-mode", "rto": "rto"}
locks = defaultdict(threading.Lock)


def make_client(api_key):
    return TMSClient(api_key)


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


def allowed_dates():
    now = now_ist()
    out = [now.date() + timedelta(n) for n in range(4)]
    return [d for d in out if d.weekday() != 6 and (d != now.date() or now.hour < SLOT_END["evening"])]


def pretty(d):
    return date.fromisoformat(d).strftime("%d %b")


def say(c, key, prefix="", **kw):
    text = prefix + M[c["lang"]][key].format(**kw)
    c["messages"].append({"from": "bot", "text": text, "at": time.time()})
    db.log(c, "bot_message", key)
    return {"text": text}


def start(awb, api_key):
    client = make_client(api_key)
    ndr = client.get_ndr(awb)
    cust = ndr.get("customer") or {}
    scope = digest(api_key)
    ndr_id = ndr.get("ndr_id") or ndr.get("id") or f"{awb}-{ndr.get('attempt_no')}"
    with locks[(scope, ndr_id)]:
        for old in db.all_convs():  # one conversation per failed attempt
            if old["scope"] == scope and old["ndr_id"] == ndr_id:
                return old, [{"text": m["text"]} for m in old["messages"][:1] if m["from"] == "bot"]
        pref = cust.get("preferred_language")
        lang = pref if pref in M else "en"
        if lang not in brand_config(ndr.get("brand"))["languages"]:
            lang = "en"
        c = dict(id=uuid.uuid4().hex, awb=awb, ndr_id=ndr_id, scope=scope, key=api_key,
                 brand=ndr.get("brand", ""), reason=ndr.get("reason_code", "CUSTOMER_NOT_REACHABLE"), remark=ndr.get("courier_remark", ""),
                 name=cust.get("name", ""), phone=digest(cust.get("phone")), lang=lang,
                 city=(ndr.get("address") or {}).get("city", ""), address=ndr.get("address") or {},
                 state="open", status="awaiting_reply", outcome=None, pending=None, draft={},
                 messages=[], created=time.time(), updated=time.time(), resolved_at=None,
                 reminded=False, misses=0, replied=False)
        db.log(c, "ndr_received", c["reason"])
        if db.run("SELECT 1 FROM optout WHERE scope=? AND phone=?", (scope, c["phone"])):
            c.update(state="closed", status="opted_out")
            db.save(c)
            return c, []
        reason = c["reason"] if c["reason"] in M[lang] else "CUSTOMER_NOT_REACHABLE"
        msg = say(c, reason, prefix=M[lang]["hi"].format(brand=c["brand"]))
        db.save(c)
        return c, [msg]


def close(c, status, outcome):
    c.update(state="closed", status=status, outcome=outcome, pending=None, resolved_at=time.time())
    db.log(c, "closed", status)


def handoff(c, why):
    c.update(state="human", status="needs_human")
    db.log(c, "handoff", why)
    return say(c, "handoff")


def handle(cid, text):
    with locks[cid]:
        c = db.load(cid)
        if c is None:
            return None
        c["messages"].append({"from": "customer", "text": text, "at": time.time()})
        c.update(updated=time.time(), replied=True)
        db.log(c, "customer_message", mask(text, [c["name"]]))
        try:
            replies = decide(c, text.strip())
        except TMSError as e:
            db.log(c, "tms_error", str(e))
            replies = [handoff(c, "TMS unavailable")]
        db.save(c)
        return replies


def decide(c, t):
    if c["status"] == "opted_out":
        return []
    c["lang"] = nlu.language(t, c["lang"])
    abusive = nlu.abusive(t)
    label = None
    if nlu.opt_out(t) and not (abusive and "band" not in t.lower()):
        return opt_out(c)
    if c["state"] == "human":
        return []
    if c["state"] == "closed":
        return [say(c, "handoff")] if c["outcome"] else []
    if abusive:
        close(c, "closed_abuse", None)
        return [say(c, "abuse")]
    if nlu.discount(t):
        c["pending"] = None
        return [say(c, "no_promise")]
    if nlu.off_topic(t):
        return [say(c, c["reason"], prefix=M[c["lang"]]["redirect"])]

    day = nlu.requested_date(t, now_ist().date())
    slot = nlu.requested_slot(t)
    addr = nlu.address(t)

    if c["pending"] and not (day or slot or addr):
        if nlu.yes(t):
            return execute(c)
        if nlu.no(t):
            c["pending"], c["draft"] = None, {}
            return [say(c, c["reason"])]

    if addr and (c["reason"] == "ADDRESS_ISSUE" or "line1" in addr or "address" in c["draft"]):
        return collect_address(c, addr)
    refuses, prepaid = nlu.refuses(t), nlu.wants_prepaid(t)
    if not (day or slot or refuses or prepaid):
        label = llm.classify(t, [c["name"]])
        if label == "opt_out":
            return opt_out(c)
        if label == "abusive":
            close(c, "closed_abuse", None)
            return [say(c, "abuse")]
    if prepaid or label == "wants_prepaid":
        return propose(c, "prepaid", {"mode": "prepaid"})
    if day or slot:
        return collect_slot(c, day, slot)
    if refuses or label == "refuses":
        return propose(c, "rto", {"reason": "customer_refused"})
    if c["reason"] == "CUSTOMER_REFUSED" and nlu.no(t):
        return propose(c, "rto", {"reason": "customer_refused"})
    c["misses"] += 1
    if c["misses"] >= 3:
        return [handoff(c, "could not understand")]
    return [say(c, "ask_address" if c["reason"] == "ADDRESS_ISSUE" else c["reason"], prefix=M[c["lang"]]["unclear"])]


def opt_out(c):
    db.run("INSERT OR IGNORE INTO optout VALUES(?,?)", (c["scope"], c["phone"]))
    close(c, "opted_out", "opt_out")
    try:
        make_client(c["key"]).write(c["awb"], "opt-out", {}, c["ndr_id"])
        db.log(c, "tms_write", "opt-out")
    except TMSError as e:  # local block still applies; ops must sync the TMS
        db.log(c, "tms_error", f"opt-out not synced: {e}")
    return [say(c, "optout")]


def collect_slot(c, day, slot):
    d = c["draft"]
    options = ", ".join(pretty(x.isoformat()) for x in allowed_dates())
    if day:
        if day not in allowed_dates():
            d.pop("date", None)
            d["slot"] = slot or d.get("slot")
            c["pending"] = None
            return [say(c, "bad_date", options=options)]
        d["date"] = day.isoformat()
    if slot:
        d["slot"] = slot
    if not d.get("date"):
        return [say(c, "ask_date", options=options)]
    today = now_ist()
    if not d.get("slot") or (d["date"] == today.date().isoformat() and today.hour >= SLOT_END[d["slot"]]):
        d.pop("slot", None)
        return [say(c, "ask_slot", date=pretty(d["date"]))]
    return propose(c, "reattempt", {"date": d["date"], "slot": d["slot"], "note": "confirmed by customer on chat"})


def collect_address(c, found):
    c["pending"] = None
    a = c["draft"].setdefault("address", {})
    a.update(found)
    if "line1" not in a:  # landmark or pincode only: keep the address we already have
        if c["reason"] == "ADDRESS_ISSUE" and ("landmark" in a or "pincode" in a) and c["address"].get("line1") \
                and "missing" not in c.get("remark", ""):
            a["line1"] = c["address"]["line1"]
        else:
            return [say(c, "ask_address")]
    pin = a.get("pincode") or c["address"].get("pincode", "")
    if len(str(pin)) != 6:
        a.pop("pincode", None)
        return [say(c, "ask_pin")]
    if not make_client(c["key"]).serviceable(pin):
        a.pop("pincode", None)
        db.log(c, "pincode_rejected")
        return [say(c, "pin_no")]
    body = {"line1": a["line1"], "landmark": a.get("landmark", ""), "city": c["city"], "pincode": str(pin)}
    return propose(c, "address_update", body)


def propose(c, action, body):
    if action not in brand_config(c["brand"])["allowed_actions"]:
        return [handoff(c, f"{action} not allowed for brand")]
    c["pending"] = {"action": action, "body": body}
    kw = {}
    if action == "reattempt":
        kw = {"date": pretty(body["date"]), "slot": SLOTS[c["lang"]][list(SLOT_END).index(body["slot"])]}
    if action == "address_update":
        kw = {"address": ", ".join(x for x in (body["line1"], body["landmark"], body["pincode"]) if x)}
    return [say(c, "c_" + action, **kw)]


def execute(c):
    action, body = c["pending"]["action"], c["pending"]["body"]
    make_client(c["key"]).write(c["awb"], ACTIONS[action], body, c["ndr_id"])
    db.log(c, "tms_write", action)
    kw = {}
    if action == "reattempt":
        kw = {"date": pretty(body["date"]), "slot": SLOTS[c["lang"]][list(SLOT_END).index(body["slot"])]}
    close(c, "resolved", action)
    return [say(c, "d_" + action, **kw)]


def tick(reminder_after, handoff_after, now=None):
    """One reminder, then hand to the ops team."""
    now = now or time.time()
    for c in db.all_convs():
        if c["state"] != "open" or c["replied"]:
            continue
        with locks[c["id"]]:
            c = db.load(c["id"])
            if not c["reminded"] and now - c["created"] >= reminder_after:
                c.update(reminded=True, updated=now)
                say(c, "reminder")
                db.save(c)
            elif c["reminded"] and now - c["updated"] >= handoff_after:
                c.update(state="human", status="needs_human")
                db.log(c, "handoff", "no reply after reminder")
                db.save(c)
