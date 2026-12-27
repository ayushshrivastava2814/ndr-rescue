# NDR rescue agent

Chats with customers after a failed delivery and writes the outcome to the TMS.

Live: https://ndr-rescue-f0j2.onrender.com (free host: first request may take about a minute)

## Test login
Ops console: username `admin`, password `Live@123` (demo only).

## Setup
    pip install -r requirements.txt
    export ENABLE_EVAL_HOOKS=1 CONSOLE_PASSWORD=change-me
    python -m uvicorn app.main:app --port 8000 --no-access-log

On Windows PowerShell use `$env:NAME="value"` instead of `export`. Settings are listed in `.env.example`.

## Tests
    python -m pytest -q
    python eval/run_eval.py path/to/conversations.jsonl

## Test hooks (ENABLE_EVAL_HOOKS=1)
    POST /api/eval/conversations                {"awb": "...", "tms_api_key": "..."}
    POST /api/eval/conversations/{id}/messages  {"text": "..."}

## Feature status
| Feature | Status |
|---|---|
| Discovery note (docs/discovery.md) | Done |
| TMS client: retries, limits, pagination, idempotency | Done; reschedule and pincode checked on the live sandbox |
| Conversation agent, 4 languages | Done, rule-based |
| Write-back and timeline | Done; reschedule, address and opt-out checked live |
| Ops console and takeover | Done |
| PII masking, STOP, fixed replies | Done |
| Eval on 300 samples | 300/300 on a stand-in; rules were written from these samples |
| Cost per rescued shipment | Calculated once COST_PER_MESSAGE_INR is set |
| Per-brand config | Actions and languages; no tone setting |
| Hindi and Tamil script, pincode check | Done |
| Voice call | Not built |

## AI usage log
| Date | Tool | What it did |
|---|---|---|
| 25-26 Dec | Claude | Explained the brief; wrote the code, tests and documents; guided setup |
| 26 Dec | Me | Installed and ran the tests, uploaded to GitHub, deployed on Render |
| 27 Dec | Me | Tested reschedule, address update, pincode check and STOP on the live TMS |

## Limitations
- Live sandbox tested on 27 Dec: reschedule, address update, pincode check and opt-out.
- Prepaid and return writes are tested only on a stand-in.
- Key creation returned HTTP 500 repeatedly on 26 Dec and worked on 27 Dec.
- SQLite data is lost when the free host restarts.
- A sleeping host does not send reminders.
- The optional LLM fallback is untested.
