# Discovery note: NDR rescue pilot

## Users
- **NDR desk (40 people, Gurugram)**: call customers from a spreadsheet. Lead: Fatima.
- **Head of last-mile ops (Ritu)**: owns RTO rate and cost.
- **Customers**: COD buyers writing English, Hinglish, Hindi or Tamil.
- **Brands**: pay for RTOs; sensitive about promises.

## Today's process
Failed attempt -> NDR in TMS -> desk calls from a spreadsheet -> reaches about 35%, often after the shipment is already marked for return -> RTO costs INR 150-200.

## Success metrics
| Metric | Today | Target (4 weeks) |
|---|---|---|
| RTO rate, pilot brands | 31% | below 24% |
| Re-attempt success | not given | above 70% |
| Median time to resolve | not given | under 2 hours |
| First contact after failed attempt | not given | under 30 minutes |
| Cost per rescued shipment | not given | INR 10 or less |

The console shows "rescued" (customer agreed a fix). Real success needs delivery status from the TMS later.

## Data seen (2,000 NDR events)
Not reachable 38%, address 23%, future delivery 14%, refused 13%, COD not ready 12%. About half are second attempts. Preferred language is blank for 31%.

## In scope
Chat for the five failure reasons, four languages, TMS write-back, one reminder, human takeover, console, opt-out, masking.

## Not in scope
Real WhatsApp, voice calls, refunds or discounts, courier routing, payment collection (the TMS sends the link).

## Risks
| Risk | Mitigation |
|---|---|
| Lost write response causes double booking | Deterministic Idempotency-Key; one conversation per NDR |
| TMS 500s and 30/min limit | Backoff, Retry-After, per-key limiter; hand to a human if writes still fail |
| Bot misreads a message | Confirm before writing; hand to a human after 3 misses |
| PII leaks | Masked timeline, no message text in logs, only masked text to any LLM |
| Rules do not cover new wording | Optional LLM fallback; review handoffs weekly |
| Shared phone or wrong person | Confirmation step; ops takeover |

## Assumptions
- Reminder after 2 hours, handoff 2 hours later (not specified).
- "Not ordered" or "don't want" is confirmed once, then RTO.
- An address fix writes only the address; no re-attempt is booked unless the customer asks.
- Slots end at 12:00, 16:00 and 20:00.

## Open questions
1. The 31% RTO rate and 18% first-attempt failure rate cannot share a base. What is each measured on?
2. How many attempts are allowed before automatic RTO?
3. Should an address fix also book a re-attempt?
4. Which channel and message costs apply in production?
