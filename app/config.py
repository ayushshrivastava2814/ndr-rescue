import json, os
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent.parent


def now_ist():
    return datetime.now(IST)


def env(name, default=""):
    return os.getenv(name, default)


def flag(name):
    return env(name).lower() in ("1", "true", "yes")


def brand_config(brand):
    cfg = json.loads((ROOT / "brands.json").read_text(encoding="utf-8"))
    return {**cfg["default"], **cfg.get(brand or "", {})}
