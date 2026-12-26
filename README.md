# NDR rescue agent

TMS (poll or webhook) -> agent -> web chat -> TMS write-back -> ops console.

## Run locally
    pip install -r requirements.txt
    export ENABLE_EVAL_HOOKS=1 CONSOLE_PASSWORD=change-me
    uvicorn app.main:app --port 8000 --no-access-log

Open http://localhost:8000 (any username, your password). Enter an AWB and TMS key to start a chat.

## Tests and eval
    python -m pytest -q
    python eval/run_eval.py path/to/conversations.jsonl

Against a stand-in TMS with injected 500s and lost responses, the 300 sample conversations score 300/300.
The rules were written using those samples, so this is **not** an estimate of accuracy on unseen messages.

## Design
- `app/tms.py`: 30/min limiter per key, backoff, Retry-After, pagination, Idempotency-Key.
- `app/nlu.py`: rules for four languages. `app/llm.py`: optional fallback, masked text only.
- `app/agent.py`: state machine. Writes happen only after confirmation (opt-out is immediate).
- `app/messages.py`: every reply is a fixed template, so no discount or refund can be invented.
- `brands.json`: allowed actions and languages per brand.

## Test hooks (ENABLE_EVAL_HOOKS=1)
    POST /api/eval/conversations                {"awb": "...", "tms_api_key": "..."}
    POST /api/eval/conversations/{id}/messages  {"text": "..."}

## Cost per rescued shipment
Rules-only mode has no model cost. Set COST_PER_MESSAGE_INR to your channel price; the console divides it by rescued shipments. Hosting is not included.

## Limitations
- TMS response formats are assumed; the docs do not describe them.
- SQLite is lost when a free host restarts. Use a persistent disk or database in production.
- A sleeping free host does not send reminders.
- The LLM fallback has not been tried against a real provider.
- Voice calls are not built.
- Not tested against the live TMS sandbox: on 26 Dec (about 2:15 to 3:40 PM IST), `POST /v1/sandbox/tenants` returned HTTP 500 on more than 40 tries. Behaviour is verified only against a local stand-in (`tests/mock_tms.py`).
