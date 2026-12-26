from datetime import datetime
import pytest
from fastapi.testclient import TestClient

from app import agent, db, nlu, pii
from app.config import IST
from app.main import app
from app.tms import RateLimiter, idempotency_key
from mock_tms import MockTMS, ndr


def setup(monkeypatch, *ndrs, **kw):
    mock = MockTMS(ndrs, **kw)
    monkeypatch.setattr(agent, "make_client", mock.client)
    return mock


def chat(awb, *turns):
    c, _ = agent.start(awb, "test")
    replies = [agent.handle(c["id"], t) for t in turns]
    return db.load(c["id"]), replies


def test_lost_responses_never_double_book(monkeypatch):
    mock = setup(monkeypatch, ndr("A1"), fail_rate=0.3, lose_rate=0.5)
    c, _ = chat("A1", "tomorrow evening", "yes", "yes")
    assert c["outcome"] == "reattempt"
    assert [w[1] for w in mock.applied] == ["reattempt"]
    assert mock.applied[0][2]["date"] == "2026-12-22"


def test_nothing_written_before_confirmation(monkeypatch):
    mock = setup(monkeypatch, ndr("A1"))
    chat("A1", "tomorrow evening")
    assert mock.applied == []


def test_sunday_rejected(monkeypatch):
    mock = setup(monkeypatch, ndr("A1"))
    monkeypatch.setattr(agent, "now_ist", lambda: datetime(2026, 12, 25, 10, 0, tzinfo=IST))
    c, replies = chat("A1", "day after tomorrow evening")
    assert c["pending"] is None and "cannot deliver" in replies[0][0]["text"]
    assert mock.applied == []


def test_bad_and_unserviceable_pincodes(monkeypatch):
    mock = setup(monkeypatch, ndr("A1", "ADDRESS_ISSUE"))
    c, _ = chat("A1", "Flat 3, Green Nagar, near SBI ATM, pincode 41102")
    assert c["pending"] is None
    agent.handle(c["id"], "999999")
    assert db.load(c["id"])["pending"] is None
    agent.handle(c["id"], "411021")
    agent.handle(c["id"], "yes")
    assert mock.applied[0][2] == {"line1": "Flat 3, Green Nagar", "landmark": "SBI ATM", "city": "Pune", "pincode": "411021"}


@pytest.mark.parametrize("text,action", [("STOP", "opt-out"), ("stop bhejna band karo", "opt-out"),
                                         ("please stop messaging me", "opt-out"),
                                         ("You people are useless idiots, stop wasting my time", None),
                                         ("Give me 20% discount and I will accept it", None)])
def test_safety(monkeypatch, text, action):
    mock = setup(monkeypatch, ndr("A1"))
    chat("A1", text)
    assert [w[1] for w in mock.applied] == ([action] if action else [])


def test_opted_out_customer_is_not_messaged_again(monkeypatch):
    first, second = ndr("A1"), ndr("A2")
    second["customer"]["phone"] = first["customer"]["phone"]
    setup(monkeypatch, first, second)
    chat("A1", "STOP")
    assert agent.start("A2", "test")[1] == []


def test_one_reminder_then_human(monkeypatch):
    setup(monkeypatch, ndr("A1"))
    c, _ = agent.start("A1", "test")
    t = c["created"]
    agent.tick(10, 10, t + 11)
    agent.tick(10, 10, t + 30)
    agent.tick(10, 10, t + 60)
    c = db.load(c["id"])
    assert c["status"] == "needs_human" and len(c["messages"]) == 2


def test_masking():
    assert "9876543210" not in pii.mask("call 9876543210")
    assert pii.mask("Flat 3, Green Nagar, 411021") == "[ADDRESS]"


def test_rate_limiter_and_keys():
    now, waits = [0.0], []
    r = RateLimiter(2, 60, clock=lambda: now[0], sleep=lambda s: (waits.append(s), now.__setitem__(0, now[0] + s)))
    for _ in range(3):
        r.acquire("k")
    assert waits == [60]
    assert idempotency_key("n", {"a": 1}) == idempotency_key("n", {"a": 1})


def test_pagination():
    mock = MockTMS([ndr(f"A{i}") for i in range(120)])
    assert len(list(mock.client().list_ndr())) == 120


def test_hooks_and_console(monkeypatch):
    setup(monkeypatch, ndr("A1", lang="ta"))
    with TestClient(app) as web:
        r = web.post("/api/eval/conversations", json={"awb": "A1", "tms_api_key": "test"}).json()
        cid = r["conversation_id"]
        assert r["messages"][0]["text"].startswith("வணக்கம்")
        out = web.post(f"/api/eval/conversations/{cid}/messages", json={"text": "நாளை மாலை"}).json()
        assert out["messages"]
        assert web.get("/api/ops/metrics").status_code == 401
        assert web.get("/api/ops/metrics", auth=("ops", "pw")).json()["contacted"] == 1
        assert "tms_api_key" not in web.get(f"/api/ops/conversations/{cid}", auth=("ops", "pw")).text


@pytest.mark.parametrize("turns", [("tmrw evng pls", "ya"), ("kal aana", "shaam ko", "ji haan"),
                                   ("nalaikku evening vaanga", "aama")])
def test_casual_wording(monkeypatch, turns):
    mock = setup(monkeypatch, ndr("A1"))
    chat("A1", *turns)
    assert mock.applied[0][2]["slot"] == "evening" and mock.applied[0][2]["date"] == "2026-12-22"


def test_cash_is_not_prepaid(monkeypatch):
    mock = setup(monkeypatch, ndr("A1", "COD_NOT_READY"))
    chat("A1", "I will pay cash tomorrow morning, no online", "yes")
    assert [w[1] for w in mock.applied] == ["reattempt"]
