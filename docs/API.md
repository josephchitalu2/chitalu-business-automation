# API

The implemented API uses the /api/v1 prefix. JSON is used for request and
response bodies. All routes except /healthz and login require an authenticated
session. State-changing authenticated requests require the X-CSRF-Token header
returned by login.

## Implemented routes

| Method | Path | Permission | Behavior |
|---|---|---|---|
| GET | /healthz | Public | Basic process health response; does not expose business records. |
| POST | /api/v1/auth/login | Public | Verify credentials, create a signed session and return a CSRF token. |
| POST | /api/v1/auth/logout | Authenticated | Clear the current session. |
| POST | /api/v1/customers | Admin, manager | Create a customer using a name-only data model. |
| POST | /api/v1/credit-sales | Admin, manager | Record a credit sale; requires Idempotency-Key. |
| POST | /api/v1/repayments | Admin, manager, cashier | Record a repayment; requires Idempotency-Key and payment_method. |
| GET | /api/v1/customers/{id}/statement | Authenticated | Calculate the statement and outstanding balance from ledger entries. |
| POST | /api/v1/cash-sessions | Admin, manager | Open the single daily cash session with an opening float in ngwee. |
| GET | /api/v1/cash-sessions/current | Authenticated | Show the active session and expected physical cash. |
| POST | /api/v1/cash-sessions/close | Admin, manager | Close the session using counted cash; calculate and record variance. |

## Financial write rules

- Amounts must be positive JSON integers in ngwee; booleans and floats are
  rejected.
- Currency must be ZMW in this first release.
- Idempotency keys are unique across financial writes. Repeating the same
  request as the same operator returns the original result. Reusing the key
  with a different request or operator returns HTTP 409.
- A repayment cannot exceed the current outstanding balance.
- Only a cash repayment creates a physical till cash movement. Card and
  mobile-money repayments reduce the customer balance without increasing
  physical cash.
- Ledger, applicable cash movement and audit record are written in one
  SQLite transaction.
- Cash repayments require an open cash session. The opening float plus cash
  movements since opening forms the expected drawer balance.
- Closing records expected cash, counted cash and variance (counted minus
  expected) atomically. Zero is a valid float or count; negative values are
  rejected.
- Only one cash session can be open at a time. The current model records cash
  movements by timestamp; it does not yet provide a cashier-specific drawer
  assignment or multi-register support.

## Authentication and errors

User accounts are created through the Flask CLI, not a public registration
endpoint. Passwords are hashed. Sessions use HttpOnly and SameSite Strict
cookies; cookies are Secure when APP_ENV=production. Authenticated writes
require the CSRF token returned by login.

Errors use a JSON object with an error code and message. The API does not return
stack traces to clients.

## Planned routes (not implemented)

| Method | Proposed path | Intended behavior |
|---|---|---|
| GET | /api/v1/customers | Search authorised customer records with pagination. |
| POST | /api/v1/cash-movements | Record authorised non-sale cash adjustments with reason and actor. |
| GET | /api/v1/cash-sessions/{id} | Retrieve a historical close and its recorded variance. |
| POST | /api/v1/expenses | Request an expense. |
| POST | /api/v1/expenses/{id}/decisions | Record authorised approval/rejection. |
| POST | /api/v1/expenses/{id}/payments | Record actual payment separately from approval. |
| GET | /api/v1/tasks | View follow-up work. |
| PATCH | /api/v1/tasks/{id} | Change task status under allowed transitions. |

Do not describe planned routes as available endpoints.
