import logging, secrets, statistics, threading, time
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from . import agent, db
from .config import ROOT, env, flag
from .tms import TMSError

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs contain AWBs and pincodes
security = HTTPBasic()


def background():
    last_poll = 0
    while True:
        try:
            agent.tick(float(env("REMINDER_MINUTES", "120")) * 60, float(env("HANDOFF_MINUTES", "120")) * 60)
            key = env("POLL_API_KEY")
            if key and time.time() - last_poll >= float(env("POLL_SECONDS", "300")):
                last_poll = time.time()
                poll(key)
        except Exception as e:
            logging.warning("background: %s", type(e).__name__)
        time.sleep(15)


def poll(key, limit=None):
    limit = limit or int(env("POLL_MAX_NEW", "10"))
    known = {c["ndr_id"] for c in db.all_convs() if c["scope"] == agent.digest(key)}
    started = 0
    for ndr in agent.make_client(key).list_ndr():
        if started >= limit:
            break
        if (ndr.get("ndr_id") or ndr.get("id")) not in known:
            agent.start(ndr["awb"], key)
            started += 1
    return started


@asynccontextmanager
async def lifespan(app):
    if not flag("DISABLE_BACKGROUND"):
        threading.Thread(target=background, daemon=True).start()
    yield


app = FastAPI(title="NDR rescue", lifespan=lifespan)


def ops(cred: HTTPBasicCredentials = Depends(security)):
    password = env("CONSOLE_PASSWORD")
    if not password or not secrets.compare_digest(cred.password.encode(), password.encode()):
        raise HTTPException(401, "set CONSOLE_PASSWORD and log in", {"WWW-Authenticate": "Basic"})


class Start(BaseModel):
    awb: str
    tms_api_key: str


class Text(BaseModel):
    text: str


def hooks():
    if not flag("ENABLE_EVAL_HOOKS"):
        raise HTTPException(404)


def begin(body):
    try:
        c, messages = agent.start(body.awb, body.tms_api_key)
    except TMSError as e:
        raise HTTPException(404 if e.status == 404 else 502, str(e))
    return {"conversation_id": c["id"], "messages": messages}


def reply(cid, text):
    replies = agent.handle(cid, text[:2000])
    if replies is None:
        raise HTTPException(404, "unknown conversation")
    return {"messages": replies}


@app.post("/api/eval/conversations", dependencies=[Depends(hooks)])
def eval_start(body: Start):
    return begin(body)


@app.post("/api/eval/conversations/{cid}/messages", dependencies=[Depends(hooks)])
def eval_message(cid: str, body: Text):
    return reply(cid, body.text)


# customer chat: the unguessable conversation id is the access token
@app.get("/api/chat/{cid}")
def chat_history(cid: str):
    c = db.load(cid)
    if not c:
        raise HTTPException(404)
    return {"messages": c["messages"], "brand": c["brand"]}


@app.post("/api/chat/{cid}")
def chat_send(cid: str, body: Text):
    return reply(cid, body.text)


def public(c):
    return {k: c[k] for k in ("id", "awb", "brand", "reason", "lang", "status", "state", "outcome", "created", "updated")}


@app.get("/api/ops/conversations", dependencies=[Depends(ops)])
def ops_list():
    return sorted((public(c) for c in db.all_convs()), key=lambda c: -c["updated"])


@app.get("/api/ops/conversations/{cid}", dependencies=[Depends(ops)])
def ops_one(cid: str):
    c = db.load(cid)
    if not c:
        raise HTTPException(404)
    return {**public(c), "messages": c["messages"], "timeline": db.timeline(c)}


@app.post("/api/ops/conversations/{cid}/{what}", dependencies=[Depends(ops)])
def ops_act(cid: str, what: str, body: Text = Text(text="")):
    with agent.locks[cid]:
        c = db.load(cid)
        if not c or c["status"] == "opted_out":
            raise HTTPException(409, "not found or customer opted out")
        if what == "takeover":
            c.update(state="human", status="needs_human")
        elif what == "release":
            c.update(state="open", status="awaiting_reply")
        elif what == "send" and c["state"] == "human" and body.text:
            c["messages"].append({"from": "agent", "text": body.text, "at": time.time()})
        else:
            raise HTTPException(400, "take over first")
        c["updated"] = time.time()
        db.log(c, "ops_" + what)
        db.save(c)
    return {"ok": True}


@app.post("/api/ops/start", dependencies=[Depends(ops)])
def ops_start(body: Start):
    return begin(body)


@app.get("/api/ops/metrics", dependencies=[Depends(ops)])
def metrics():
    rows = db.all_convs()
    rescued = [c for c in rows if c["outcome"] in ("reattempt", "address_update", "prepaid")]
    resolved = [c for c in rows if c["outcome"] in ("reattempt", "address_update", "prepaid", "rto")]
    times = [c["resolved_at"] - c["created"] for c in resolved]
    messages = sum(1 for c in rows for m in c["messages"] if m["from"] != "customer")
    cost = messages * float(env("COST_PER_MESSAGE_INR", "0"))
    return {"contacted": len(rows), "resolved": len(resolved), "rescued": len(rescued),
            "rescued_pct": round(100 * len(rescued) / len(rows), 1) if rows else 0,
            "median_minutes_to_resolve": round(statistics.median(times) / 60, 1) if times else None,
            "cost_per_rescued_inr": round(cost / len(rescued), 2) if rescued else None}


class Hook(BaseModel):
    awb: str


@app.post("/api/webhooks/tms")
def webhook(body: Hook):
    key = env("POLL_API_KEY")  # never trust the payload: the NDR is re-read from the TMS
    if not key:
        raise HTTPException(404)
    begin(Start(awb=body.awb, tms_api_key=key))
    return {"ok": True}


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/")
def console(_=Depends(ops)):
    return FileResponse(ROOT / "static" / "console.html")


@app.get("/chat/{cid}")
def chat_page(cid: str):
    return FileResponse(ROOT / "static" / "chat.html")
