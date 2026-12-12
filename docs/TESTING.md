# Verification

Requires Python 3.10+.

Install dependencies in an isolated virtual environment:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
~~~

Run the repository checks:

~~~bash
python3 scripts/check_docs.py
python3 -m unittest discover -s tests -v
python3 -m pip check
~~~

The integration tests use a temporary SQLite database, fictional customers and
synthetic transactions. They verify:

- the K2,000.00 credit sale and K750.00 partial repayment walkthrough;
- statement balances derived from ledger entries;
- no till movement for an unpaid credit sale;
- till movement only for cash repayments;
- retries of both credit sales and repayments using idempotency keys;
- rejection of conflicting requests that reuse an idempotency key;
- role-based restrictions on credit sales;
- CSRF protection for authenticated writes;
- rejection of zero, negative, boolean, fractional and string amounts;
- rejection of repayments above the outstanding balance;
- rollback when the audit write fails; and
- baseline HTTP security headers.

GitHub Actions runs documentation checks, the unit/integration tests and pip
consistency checks on pull requests and pushes to main. These tests do not
replace a deployment review, independent penetration test, backup-restore test
or legal assessment.
