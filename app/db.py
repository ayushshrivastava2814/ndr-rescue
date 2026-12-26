import json, sqlite3, threading, time
from .config import env

_lock = threading.RLock()
_conn = None


def conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(env("DB_PATH", "ndr.db"), check_same_thread=False)
        _conn.executescript("""
        CREATE TABLE IF NOT EXISTS conv(id TEXT PRIMARY KEY, awb TEXT, data TEXT);
        CREATE TABLE IF NOT EXISTS timeline(awb TEXT, scope TEXT, at REAL, event TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS optout(scope TEXT, phone TEXT, PRIMARY KEY(scope, phone));
        """)
    return _conn


def run(sql, args=()):
    with _lock:
        rows = conn().execute(sql, args).fetchall()
        conn().commit()
        return rows


def save(c):
    run("REPLACE INTO conv VALUES(?,?,?)", (c["id"], c["awb"], json.dumps(c, ensure_ascii=False)))


def load(cid):
    rows = run("SELECT data FROM conv WHERE id=?", (cid,))
    return json.loads(rows[0][0]) if rows else None


def all_convs():
    return [json.loads(r[0]) for r in run("SELECT data FROM conv")]


def log(c, event, detail=""):
    run("INSERT INTO timeline VALUES(?,?,?,?,?)", (c["awb"], c["scope"], time.time(), event, detail))


def timeline(c):
    rows = run("SELECT at,event,detail FROM timeline WHERE awb=? AND scope=? ORDER BY at", (c["awb"], c["scope"]))
    return [{"at": a, "event": e, "detail": d} for a, e, d in rows]
