"""Masking. Anything leaving the process (logs, LLM) goes through mask()."""
import re

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PIN = re.compile(r"(?<!\d)\d{5,6}(?!\d)")
ADDRESS_HINT = re.compile(
    r"(flat|house|plot|sector|lane|road|street|nagar|colony|apartment|cross|extension|landmark|"
    r"near|ke paas|के पास|அருகில்|address|पता|முகவரி|[A-Z]-\d+)", re.I)


def mask(text, names=()):
    text = str(text or "")
    if ADDRESS_HINT.search(text) and ("," in text or PIN.search(text)):
        return "[ADDRESS]"
    text = EMAIL.sub("[EMAIL]", PHONE.sub("[PHONE]", text))
    text = PIN.sub("[PIN]", text)
    for name in names:
        for part in str(name or "").split():
            if len(part) > 2:
                text = re.sub(re.escape(part), "[NAME]", text, flags=re.I)
    return text
