"""Optional fallback for messages the rules cannot read. Off unless LLM_URL is set.
Only masked text is sent. The model picks a label; it never writes replies or calls the TMS."""
import logging
import httpx

from .config import env
from .pii import mask

LABELS = ("refuses", "wants_prepaid", "opt_out", "abusive", "off_topic", "discount", "other")


def classify(text, names=()):
    if not env("LLM_URL"):
        return None
    masked = mask(text, names)
    if masked == "[ADDRESS]":
        return None
    prompt = ("Classify this delivery customer message. Reply with one word from: "
              + ", ".join(LABELS) + ".\nMessage: " + masked)
    try:
        r = httpx.post(env("LLM_URL"), timeout=10, headers={"Authorization": f"Bearer {env('LLM_KEY')}"},
                       json={"model": env("LLM_MODEL"), "temperature": 0,
                             "messages": [{"role": "user", "content": prompt}]})
        label = r.json()["choices"][0]["message"]["content"].strip().lower()
    except Exception as e:
        logging.warning("llm failed: %s", type(e).__name__)
        return None
    return label if label in LABELS else None
