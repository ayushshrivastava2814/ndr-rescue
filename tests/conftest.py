import os, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(DB_PATH=":memory:", DISABLE_BACKGROUND="1", ENABLE_EVAL_HOOKS="1", CONSOLE_PASSWORD="pw")
import pytest
from app import agent, db, tms
from app.config import IST


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    """Fresh DB, fixed Monday 10:00 IST, no real waiting."""
    db._conn = None
    monkeypatch.setattr(agent, "now_ist", lambda: datetime(2026, 12, 21, 10, 0, tzinfo=IST))
    monkeypatch.setattr(tms.limiter, "limit", 10**9)
