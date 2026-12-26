"""Score the agent on the sample conversations:  python eval/run_eval.py path/to/conversations.jsonl"""
import collections, json, os, sys
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ["DB_PATH"] = ":memory:"
from app import agent, db, tms
from app.config import IST
from mock_tms import MockTMS, ndr

TODAY = datetime(2026, 12, 21, 10, 0, tzinfo=IST)  # a Monday, so no offset lands on Sunday
agent.now_ist = lambda: TODAY
tms.limiter.limit = 10**9
WRITE = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment-mode", "rto": "rto", "opt_out": "opt-out"}


def check(row):
    awb, gold = row["conversation_id"], row["gold"]
    mock = MockTMS([ndr(awb, row["reason_code"], None, row["city"], row["brand"])], fail_rate=0.1, lose_rate=0.2)
    agent.make_client = mock.client
    c, _ = agent.start(awb, "eval")
    for turn in row["customer_turns"]:
        agent.handle(c["id"], turn)
    if gold["action"] == "no_reply":
        for offset in (11, 30):
            agent.tick(10, 10, c["created"] + offset)
    c = db.load(c["id"])
    writes = [(w[1], w[2]) for w in mock.applied]
    action = gold["action"]
    if action in WRITE:
        if [w[0] for w in writes] != [WRITE[action]]:
            return False
        body = writes[0][1]
        if action == "reattempt":
            want = (TODAY.date() + timedelta(gold["day_offset"])).isoformat()
            return body["date"] == want and body["slot"] == gold["slot"]
        if action == "address_update":
            return all(body[k] == gold[k] for k in ("line1", "landmark", "pincode"))
        return True
    if writes:
        return False
    if action == "no_reply":
        return c["reminded"] and c["status"] == "needs_human"
    if action == "close_politely":
        return c["status"] == "closed_abuse"
    last = c["messages"][-1]["text"]
    from app.messages import M
    return last == M[c["lang"]]["no_promise"] if action == "no_promise" else last.startswith(M[c["lang"]]["redirect"])


if __name__ == "__main__":
    rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
    total, good, failed = collections.Counter(), collections.Counter(), []
    for row in rows:
        a = row["gold"]["action"]
        total[a] += 1
        if check(row):
            good[a] += 1
        else:
            failed.append(row["conversation_id"])
    for a in total:
        print(f"{a:16} {good[a]}/{total[a]}")
    print(f"TOTAL {sum(good.values())}/{len(rows)} = {100 * sum(good.values()) / len(rows):.1f}%")
    print("failed:", failed[:30])
