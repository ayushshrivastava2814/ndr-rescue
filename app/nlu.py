"""Rules-first understanding of en / hinglish / hi / ta. Free, fast, and no PII leaves the server."""
import re
from datetime import timedelta


def has(text, *patterns):
    return any(re.search(p, text, re.I) for p in patterns)


HINGLISH = r"\b(hai|haan|nahi|nahin|kal|parso|aaj|karo|kar|bhej|do|mein|ko|paas|bhaiya|chahiye|lunga|batao|tha|ghar|kaun|kyun|theek|sahi)\b"


def language(text, previous="en"):
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if len(re.findall(HINGLISH, text, re.I)) >= 2 or has(text, r"\b(haan|nahi|parso|chahiye|bhaiya)\b"):
        return "hinglish"
    words = re.findall(r"[a-z]+", text.lower())
    if len(words) >= 3:
        return "en"
    return previous


def abusive(t):
    return has(t, r"\b(idiots?|useless|stupid|shut up|go to hell|worst company|bloody|fraud|scam)\b",
               r"\b(pagal|bekaar|bekar|bakwas|chutiya|harami|kamine)\b", r"dimaag mat",
               r"बेकार|पागल|बकवास", r"பயனற்ற|முட்டாள்|தொல்லை செய்யாத")


def opt_out(t):
    s = t.strip().lower()
    return has(s, r"^\W*stop\W*$", r"\bstop (messaging|texting|sending|contacting)", r"\bunsubscribe\b",
               r"\b(do not|don't|dont) (message|contact|text)", r"(bhejna|message[s]?|msg) (band|mat)",
               r"\bstop\b.*\bband kar", r"(मैसेज|संदेश)\s*(मत|भेजना बंद)", r"^\s*(बंद करो|நிறுத்து\S*)\W*$",
               r"(மெசேஜ்|செய்தி) அனுப்ப(ாதீர்கள்| வேண்டாம்)")


def discount(t):
    return has(t, r"discount|refund|cashback|free delivery|\bcoupon\b", r"छूट|रिफंड|पैसे वापस",
               r"தள்ளுபடி|பணத்தை திருப்பி")


def off_topic(t):
    return has(t, r"\b(match|cricket|score|weather|movie|joke|election)\b", r"recommend .*phone|accha phone",
               r"मैच|क्रिकेट|मौसम", r"மேட்ச்|கிரிக்கெட்|வானிலை")


def refuses(t):
    return has(t, r"never ordered|didn'?t order|did not order|not ordered", r"don'?t want|do not want|return it|cancel",
               r"order (hi )?nahi (kiya|diya)", r"nahi chahiye|wapas le|wapas bhej",
               r"ऑर्डर नहीं (किया|दिया)|नहीं चाहिए|वापस ले|रद्द", r"ஆர்டர் செய்யவில்லை|வேண்டாம்|ரத்து|திருப்பி அனுப்")


def wants_prepaid(t):
    if has(t, r"(no|not) online|online nahi|pay (in |by |with )?cash|cash (de ?)?d(oon|un)ga"):
        return False
    return has(t, r"\b(upi|online|prepaid)\b|pay(ment)? link|no cash|did not have cash|didn'?t have cash",
               r"cash nahi", r"नकद|ऑनलाइन", r"ஆன்லைன்|பணம் இல்லை")


def yes(t):
    return has(t, r"^\W*(yes|yeah|yep|yup|ya|ok|okay|correct|confirm(ed)?|haan?|han|ji|sahi|theek|thik|aa?ma+)\b",
               r"^\W*(हाँ|हां|जी|सही|ठीक)", r"^\W*(ஆம்|ஆமாம்|சரி)")


def no(t):
    return has(t, r"^\W*(no|nope|wrong|incorrect|nahi|nahin|galat)\b", r"^\W*(नहीं|गलत)", r"^\W*(இல்லை|தவறு)")


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def requested_date(t, today):
    s = t.lower()
    if has(s, r"day after\b|\bpars(o|on)\b|परसों", r"நாளை மறுநாள்|நாளன்னைக்கு"):
        return today + timedelta(2)
    if has(s, r"\b(tomorrow|tomorow|tommorow|tmrw|tmr|kal|na+lai(k+u)?)\b|कल", r"நாளை"):
        return today + timedelta(1)
    if has(s, r"\b(today|aaj)\b|आज", r"இன்று|இன்னைக்கு"):
        return today
    for i, day in enumerate(WEEKDAYS):
        if re.search(rf"\b{day}\b", s):
            return today + timedelta((i - today.weekday()) % 7)
    m = re.search(r"\b([12]?\d|3[01])\s*(st|nd|rd|th|tarikh|तारीख)", s)
    if m:
        for n in range(0, 32):
            if (today + timedelta(n)).day == int(m.group(1)):
                return today + timedelta(n)
    return None


def requested_slot(t):
    if has(t, r"\b(morning|mrng|subah|subha|kaa?lai(la)?)\b|सुबह", r"காலை"):
        return "morning"
    if has(t, r"\b(afternoon|dopah[ae]r|noon|ma[dt]h?iyam)\b|दोपहर", r"மதியம்"):
        return "afternoon"
    if has(t, r"\b(evening|evng|eve|sh?aam|saa?yangalam)\b|शाम", r"மாலை"):
        return "evening"
    return None


PREFIX = re.compile(
    r"^\s*(the address is wrong\.?\s*it is|address galat hai\.?|ghar ka number missing tha\.?|"
    r"house no\.? is missing\.?\s*full address:?|my (house|address) is|full address:?|new address:?|address:?|"
    r"पता गलत है।?|முகவரி தவறு\.?)\s*", re.I)
LANDMARK = re.compile(r"^(?:landmark(?:\s+is)?:?|near|opp(?:osite)?\.?|behind)\s+|\s*(?:ke paas|के पास|அருகில்)\s*$", re.I)
PIN_PART = re.compile(r"^(?:pin\s*code|pincode|pin|पिनकोड|பின்கோடு)?\s*[:\-]?\s*(\d{4,7})(?:\s*(?:hai|है))?\.?$", re.I)


def address(t):
    """Returns whatever parts the message contains: line1, landmark, pincode."""
    out = {}
    pins = re.findall(r"(?<!\d)\d{5,7}(?!\d)", t)
    if pins:
        out["pincode"] = pins[-1]
    body = PREFIX.sub("", t.strip())
    lines = []
    body = re.sub(r"(?:\b(?:pin\s*code|pincode|pin)|पिनकोड|பின்கோடு)?\s*[:\-]?\s*(?<!\d)\d{5,7}(?!\d)(\s*(hai|है))?", "", body, flags=re.I)
    for part in (p.strip(" .।") for p in body.split(",")):
        if not part or PIN_PART.match(part) or re.search(r"(?<!\d)\d{5,7}(?!\d)", part) and len(part.split()) <= 4:
            continue
        if LANDMARK.search(part):
            out["landmark"] = LANDMARK.sub("", part).strip()
        else:
            lines.append(part)
    hint = r"flat|house|plot|sector|lane|road|street|nagar|colony|apartment|park|cross|extension|[a-z]-\d|\d+,"
    looks_like_address = bool(lines) and bool(re.search(hint, ", ".join(lines), re.I))
    if looks_like_address:
        out["line1"] = ", ".join(lines)
    return out
