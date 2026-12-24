# Delivery Plan

## Agreed product goal

A small-business operations product with demonstrable credit, cash and approval
workflows, secure user access, usable interfaces, documentation and tested
recovery. Deliver one verified vertical slice at a time.

## Milestones

1. [Complete for first slice] Establish Flask application factory, SQLite schema,
   configuration, user roles and integer-ngwee money validation.
2. [Implemented; CI verification pending] Complete customer creation, authorised
   credit sales, repayment, statement calculation, cash-versus-noncash treatment,
   idempotent financial writes and transactional audit records.
3. [Initial controls implemented; production work remains] Add password hashing,
   signed sessions, CSRF protection, role checks, HTTP security headers and
   explicit secret configuration.
4. [Implemented on dependent branch; CI/review pending] Add a single open cash
   session, opening float, cash-only expected-balance calculation, counted cash,
   variance and transactional audit event. Cash repayments now require an open
   session.
5. [Next] Add non-sale cash adjustments with reasons, historical close lookup,
   cashier/register ownership and a tested close/reopen operating procedure.
6. [Later] Add expenses and approval/payment separation.
7. [Later] Add persistent follow-up tasks, owner reports and scheduled work.
   Do not send customer messages without an agreed communication policy and a
   configured provider.
8. [Release gate] Verify UI, concurrency/retries, permissions, backup restoration,
   deployment persistence, dependency health and operational documentation.
9. [Pilot gate] Run a controlled pilot with fictional or explicitly authorised
   data, document outcomes and maintain release history.

Each milestone must identify implemented behavior, test evidence and remaining
work. No prototype should be described as a full production release. The current
API-first release is not production-ready.
