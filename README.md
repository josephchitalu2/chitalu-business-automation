# Chitalu Business Automation

**Chitalu Software Solutions**

A small-business operations application focused on traceable customer credit,
repayment reconciliation and cash integrity. The first release is an API-first
vertical slice built with Flask and SQLite.

This is a demonstrator using fictional data. It is not a production accounting
system and must not be connected to live customer or payment data.

## Implemented in the first slice

- Create customer records with a minimal data model.
- Record an authorised credit sale in integer ngwee.
- Record cash, card or mobile-money repayments.
- Derive customer balances from ledger entries.
- Require an idempotency key for every financial write.
- Return the original result for a retry; reject reuse of a key for a different
  request or operator.
- Add a till cash movement only for a cash repayment.
- Write each ledger entry, related cash movement and audit event atomically.
- Open one daily cash session with an opening float and restrict cash repayments
  to an active session.
- Calculate expected drawer cash from the float and cash movements; close with
  a counted amount and recorded variance.
- Enforce admin/manager/cashier roles on the server.
- Protect authenticated state-changing requests with CSRF tokens.
- Store password hashes rather than plaintext passwords.

## Technology

- Python 3.10+
- Flask 3.1.3
- SQLite
- Python unittest
- GitHub Actions

Amounts are stored as integer ngwee. The API accepts only ZMW in this first
release. Floating-point, boolean, zero and negative amounts are rejected.

## Local setup

Create and activate a virtual environment, then install the pinned dependency:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
~~~

Set a local secret key and initialise the database:

~~~bash
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export APP_ENV=development
flask --app run.py init-db
~~~

Create an operator. The password is prompted without being displayed:

~~~bash
flask --app run.py create-user manager01 --role manager
~~~

Start the development server on loopback only:

~~~bash
flask --app run.py run --host 127.0.0.1 --port 5000
~~~

Do not use Flask's development server for production deployment.

## API walkthrough

All API routes are under /api/v1. Sign in first:

~~~bash
curl -i -c cookies.txt -H 'Content-Type: application/json' \
  -d '{"username":"manager01","password":"YOUR_LOCAL_PASSWORD"}' \
  http://127.0.0.1:5000/api/v1/auth/login
~~~

Copy the csrf_token from the response. Use the returned token and session
cookie for each state-changing request.

Create a fictional customer:

~~~bash
curl -i -b cookies.txt -H 'Content-Type: application/json' \
  -H 'X-CSRF-Token: YOUR_CSRF_TOKEN' \
  -d '{"name":"Demo Customer"}' \
  http://127.0.0.1:5000/api/v1/customers
~~~

Record a K2,000.00 credit sale (200000 ngwee):

~~~bash
curl -i -b cookies.txt -H 'Content-Type: application/json' \
  -H 'X-CSRF-Token: YOUR_CSRF_TOKEN' \
  -H 'Idempotency-Key: credit-demo-001' \
  -d '{"customer_id":"CUSTOMER_ID","amount_ngwee":200000,"currency":"ZMW"}' \
  http://127.0.0.1:5000/api/v1/credit-sales
~~~

Record a K750.00 cash repayment:

~~~bash
curl -i -b cookies.txt -H 'Content-Type: application/json' \
  -H 'X-CSRF-Token: YOUR_CSRF_TOKEN' \
  -H 'Idempotency-Key: repayment-demo-001' \
  -d '{"customer_id":"CUSTOMER_ID","amount_ngwee":75000,"currency":"ZMW","payment_method":"cash"}' \
  http://127.0.0.1:5000/api/v1/repayments
~~~

Retry the exact request with the same Idempotency-Key. The API returns the
original result without adding another ledger entry, repayment or cash
movement. Reusing the key with a different request or operator returns HTTP 409.

Retrieve the statement:

~~~bash
curl -i -b cookies.txt \
  http://127.0.0.1:5000/api/v1/customers/CUSTOMER_ID/statement
~~~

## Verification

~~~bash
python3 scripts/check_docs.py
python3 -m unittest discover -s tests -v
python3 -m pip check
~~~

See Verification in docs/TESTING.md, the first workflow in docs/FIRST_SLICE.md,
the API description in docs/API.md and the security baseline in
docs/SECURITY_BASELINE.md.

## Scope not yet implemented

Non-sale cash adjustments, cashier/register-specific drawers, historical close
lookup, expenses and approvals, scheduled follow-ups, a browser dashboard,
automated backup/restore, deployment automation, MFA, rate limiting,
retention/deletion workflows and production monitoring remain future work. Passing this repository's tests does not certify the application
or establish legal compliance.

## Maintenance

- Architecture: docs/ARCHITECTURE.md
- API: docs/API.md
- Security baseline: docs/SECURITY_BASELINE.md
- Security reporting: SECURITY.md
- Contributing: CONTRIBUTING.md
