# Architecture

## Diagram
```mermaid
flowchart LR
  TMS[TMS sandbox] -->|poll, webhook or test hook| AGENT[Agent]
  AGENT <--> CHAT[Web chat]
  AGENT -->|confirmed write-back| TMS
  AGENT <--> DB[(SQLite)]
  CONSOLE[Ops console] <--> DB
```

## Files
| File | Job |
|---|---|
| app/main.py | API, test hooks, console, poller, webhook |
| app/agent.py | Conversation steps and TMS writes |
| app/nlu.py | Rules for intent, date, slot, address |
| app/llm.py | Optional AI fallback, off by default |
| app/messages.py | Fixed replies in four languages |
| app/tms.py | Rate limit, retries, pagination, idempotency |
| app/pii.py | Masks personal data |
| app/db.py | Storage |

## Data model
| Table | Columns | Holds |
|---|---|---|
| conv | id, awb, data (JSON) | Status, messages, outcome, TMS key, customer name and address |
| timeline | awb, scope, at, event, detail | History per shipment, customer text masked |
| optout | scope, phone (hashed) | Customers who said STOP |

`scope` is a hash of the TMS key, which keeps tenants apart.

## Trade-offs
- Rules instead of an AI model: no model cost and predictable, but weaker on new wording.
- Fixed replies: safe, but less natural.
- SQLite: simple, but data is lost when the free host restarts, and the TMS key and customer details are stored unencrypted.
- Confirm before writing: one extra message, fewer wrong updates (STOP acts at once).
