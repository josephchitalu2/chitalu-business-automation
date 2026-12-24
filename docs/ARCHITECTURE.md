# Application Architecture

## Implemented first-slice structure

| Path | Responsibility |
|---|---|
| app/__init__.py | Flask application factory, API routes, request checks, error handling and CLI commands. |
| app/db.py | SQLite schema, per-request connections, foreign-key enforcement and cleanup. |
| app/ledger.py | Customer, credit-sale, repayment, statement and audit business rules. |
| run.py | Flask development and WSGI entry point. |
| tests/test_credit_workflow.py | Integration tests using a temporary database and fictional records. |
| docs/ | API contract, acceptance walkthrough, security baseline and verification guidance. |

The next refactoring step may separate route handlers, authentication,
repositories and domain services as the product grows. Do not add layers solely
for appearance; keep financial rules testable and independent of HTTP handling.

## Data integrity

- Store money as positive integer ngwee and calculate balances from signed
  ledger entries. Never use binary floating point for money.
- Store the currency with each financial entry. This first slice accepts ZMW.
- Every financial write requires an idempotency key. The request hash includes
  the operator identity so another operator cannot replay a known key to obtain
  a previous response.
- Repayment recording, balance checks, any applicable cash movement and the
  audit write occur inside one SQLite transaction.
- A credit sale creates a customer liability but does not create physical till
  cash. Only a cash repayment creates a till inflow. Card and mobile-money
  repayments reduce the customer balance without increasing physical cash.
- Reject an overpayment rather than silently creating a negative balance.
- Use database constraints and foreign keys as a second line of validation.
- The first slice records audit events with actor, action, entity, time and
  minimal details. Do not put customer names or sensitive data into audit details.

## Authentication and authorisation

- User accounts are created through a local Flask CLI command; there is no
  public self-registration endpoint.
- Passwords are hashed using Werkzeug's password-hashing functions.
- Signed sessions use HttpOnly and SameSite Strict cookies; Secure is enabled
  when APP_ENV is production.
- Authenticated state-changing requests require a CSRF token.
- Credit sales and customer creation are restricted to admin/manager roles.
  Repayments are available to admin/manager/cashier roles.
- Role checks happen on the server, not in a future user interface.

## Storage and deployment

SQLite is suitable for this initial single-instance local demonstration.
Configure the database under the ignored instance directory. The database file,
WAL/shared-memory files and backups must not be committed.

A hosted multi-instance service should use durable managed storage and a
database selected for its concurrency, backup and operational requirements.
Do not rely on a serverless deployment's temporary filesystem for financial
records. The current project has no production deployment configuration.

## Planned extensions

Cash closing, expenses, approvals, follow-up tasks, reports, correction/reversal
entries, backup/restore and a browser interface remain future milestones.
An operator must never approve an expense and silently cause it to be paid:
approval and payment are separate state transitions.
