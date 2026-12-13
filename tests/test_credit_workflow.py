"""Integration tests for the first credit-to-repayment workflow."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db, init_db


class CreditWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = TemporaryDirectory()
        database = Path(self.tempdir.name) / "test.sqlite3"
        self.app = create_app(
            {
                "TESTING": True,
                "PROPAGATE_EXCEPTIONS": False,
                "SECRET_KEY": "test-only-secret-key-do-not-use-in-production",
                "DATABASE": str(database),
                "APP_ENV": "test",
                "SESSION_COOKIE_SECURE": False,
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            init_db()
            connection = get_db()
            connection.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    "manager-1",
                    "manager01",
                    generate_password_hash("CorrectHorseBattery!2027"),
                    "manager",
                    "2026-12-12T00:00:00Z",
                ),
            )
            connection.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    "cashier-1",
                    "cashier01",
                    generate_password_hash("CorrectHorseBattery!2027"),
                    "cashier",
                    "2026-12-12T00:00:00Z",
                ),
            )

    def tearDown(self):
        self.tempdir.cleanup()

    def login(self, username="manager01"):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "CorrectHorseBattery!2027"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        return {"X-CSRF-Token": response.get_json()["csrf_token"]}

    def create_customer(self, headers):
        response = self.client.post(
            "/api/v1/customers",
            json={"name": "Demo Customer"},
            headers=headers,
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["customer"]["id"]

    def open_cash_session(self, headers, opening_float_ngwee=0):
        response = self.client.post(
            "/api/v1/cash-sessions",
            json={"opening_float_ngwee": opening_float_ngwee},
            headers=headers,
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["session"]

    def post_credit(self, headers, customer_id, amount, key="credit-001"):
        return self.client.post(
            "/api/v1/credit-sales",
            json={
                "customer_id": customer_id,
                "amount_ngwee": amount,
                "currency": "ZMW",
                "reference": "TEST-CREDIT-001",
            },
            headers={**headers, "Idempotency-Key": key},
        )

    def post_repayment(self, headers, customer_id, amount, method, key):
        return self.client.post(
            "/api/v1/repayments",
            json={
                "customer_id": customer_id,
                "amount_ngwee": amount,
                "currency": "ZMW",
                "payment_method": method,
                "reference": "TEST-PAYMENT",
            },
            headers={**headers, "Idempotency-Key": key},
        )

    def count_rows(self, table):
        with self.app.app_context():
            return get_db().execute(
                f"SELECT COUNT(*) AS n FROM {table}"
            ).fetchone()["n"]

    def test_credit_partial_cash_repayment_idempotency_and_final_payment(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        self.open_cash_session(headers, 50_000)

        credit = self.post_credit(headers, customer_id, 200_000)
        self.assertEqual(credit.status_code, 201, credit.get_json())
        self.assertEqual(credit.get_json()["balance_ngwee"], 200_000)
        credit_id = credit.get_json()["entry"]["id"]
        retry_credit = self.post_credit(headers, customer_id, 200_000)
        self.assertEqual(retry_credit.status_code, 200)
        self.assertTrue(retry_credit.get_json()["replayed"])
        self.assertEqual(retry_credit.get_json()["entry"]["id"], credit_id)
        self.assertEqual(self.count_rows("ledger_entries"), 1)
        self.assertEqual(self.count_rows("cash_movements"), 0)

        first = self.post_repayment(headers, customer_id, 75_000, "cash", "repayment-001")
        self.assertEqual(first.status_code, 201, first.get_json())
        first_id = first.get_json()["entry"]["id"]
        self.assertEqual(first.get_json()["balance_ngwee"], 125_000)
        self.assertEqual(self.count_rows("cash_movements"), 1)

        retry = self.post_repayment(headers, customer_id, 75_000, "cash", "repayment-001")
        self.assertEqual(retry.status_code, 200, retry.get_json())
        self.assertTrue(retry.get_json()["replayed"])
        self.assertEqual(retry.get_json()["entry"]["id"], first_id)
        self.assertEqual(self.count_rows("ledger_entries"), 2)
        self.assertEqual(self.count_rows("cash_movements"), 1)

        conflict = self.post_repayment(headers, customer_id, 74_000, "cash", "repayment-001")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.get_json()["error"]["code"], "idempotency_conflict")
        self.assertEqual(self.count_rows("ledger_entries"), 2)
        self.assertEqual(self.count_rows("cash_movements"), 1)

        final = self.post_repayment(
            headers, customer_id, 125_000, "mobile_money", "repayment-002"
        )
        self.assertEqual(final.status_code, 201, final.get_json())
        self.assertEqual(final.get_json()["balance_ngwee"], 0)
        self.assertEqual(self.count_rows("cash_movements"), 1)

        statement = self.client.get(
            f"/api/v1/customers/{customer_id}/statement"
        )
        self.assertEqual(statement.status_code, 200)
        self.assertEqual(statement.get_json()["balance_ngwee"], 0)
        self.assertEqual(len(statement.get_json()["items"]), 3)
        self.assertEqual(self.count_rows("audit_events"), 5)

    def test_cashier_cannot_authorise_credit_sale(self):
        manager_headers = self.login()
        customer_id = self.create_customer(manager_headers)
        self.post_credit(manager_headers, customer_id, 25_000)

        cashier_headers = self.login("cashier01")
        response = self.post_credit(cashier_headers, customer_id, 1_000)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count_rows("ledger_entries"), 1)

    def test_write_requires_csrf_token(self):
        self.login()
        response = self.client.post(
            "/api/v1/customers",
            json={"name": "No CSRF Customer"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count_rows("customers"), 0)

    def test_non_positive_boolean_and_fractional_amounts_are_rejected(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        for amount in (0, -1, True, 1.5, "2000"):
            with self.subTest(amount=amount):
                response = self.post_credit(headers, customer_id, amount, f"invalid-{amount!s}")
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count_rows("ledger_entries"), 0)

    def test_overpayment_is_rejected_without_changing_ledger(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        self.open_cash_session(headers, 0)
        self.post_credit(headers, customer_id, 20_000)
        response = self.post_repayment(
            headers, customer_id, 20_001, "cash", "too-much"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.count_rows("ledger_entries"), 1)
        self.assertEqual(self.count_rows("cash_movements"), 0)

    def test_failed_audit_write_rolls_back_the_credit_sale(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        with self.app.app_context():
            get_db().execute(
                """
                CREATE TRIGGER reject_credit_audit
                BEFORE INSERT ON audit_events
                WHEN NEW.action = 'credit_sale.created'
                BEGIN
                    SELECT RAISE(ABORT, 'simulated audit storage failure');
                END;
                """
            )

        response = self.post_credit(headers, customer_id, 12_000)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.count_rows("ledger_entries"), 0)
        self.assertEqual(self.count_rows("audit_events"), 1)


    def test_cash_session_close_calculates_float_movements_and_variance(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        opened = self.open_cash_session(headers, 50_000)
        self.assertEqual(opened["expected_cash_ngwee"], 50_000)

        self.post_credit(headers, customer_id, 20_000, "cash-session-credit")
        cash_payment = self.post_repayment(
            headers, customer_id, 5_000, "cash", "cash-session-payment"
        )
        self.assertEqual(cash_payment.status_code, 201, cash_payment.get_json())

        current = self.client.get(
            "/api/v1/cash-sessions/current"
        ).get_json()["session"]
        self.assertEqual(current["expected_cash_ngwee"], 55_000)

        closed = self.client.post(
            "/api/v1/cash-sessions/close",
            json={"counted_cash_ngwee": 54_000, "notes": "Synthetic test close"},
            headers=headers,
        )
        self.assertEqual(closed.status_code, 200, closed.get_json())
        session = closed.get_json()["session"]
        self.assertEqual(session["expected_cash_ngwee"], 55_000)
        self.assertEqual(session["counted_cash_ngwee"], 54_000)
        self.assertEqual(session["variance_ngwee"], -1_000)
        self.assertEqual(session["status"], "closed")
        self.assertIsNone(
            self.client.get("/api/v1/cash-sessions/current").get_json()["session"]
        )

    def test_cash_repayment_requires_an_open_session(self):
        headers = self.login()
        customer_id = self.create_customer(headers)
        self.post_credit(headers, customer_id, 20_000, "without-session-credit")
        response = self.post_repayment(
            headers, customer_id, 5_000, "cash", "without-session-payment"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"]["code"], "cash_session_required")
        self.assertEqual(self.count_rows("ledger_entries"), 1)
        self.assertEqual(self.count_rows("cash_movements"), 0)

    def test_only_one_cash_session_can_be_open_and_zero_count_is_valid(self):
        headers = self.login()
        self.open_cash_session(headers, 0)
        second = self.client.post(
            "/api/v1/cash-sessions",
            json={"opening_float_ngwee": 0},
            headers=headers,
        )
        self.assertEqual(second.status_code, 409)
        closed = self.client.post(
            "/api/v1/cash-sessions/close",
            json={"counted_cash_ngwee": 0},
            headers=headers,
        )
        self.assertEqual(closed.status_code, 200, closed.get_json())
        self.assertEqual(closed.get_json()["session"]["variance_ngwee"], 0)

    def test_security_headers_are_present(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_bad_login_does_not_create_a_session(self):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"username": "manager01", "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"]["code"], "invalid_credentials")


if __name__ == "__main__":
    unittest.main()
