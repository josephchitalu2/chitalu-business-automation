"""Financial workflow services with integer money and atomic SQLite writes."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import uuid

from .db import get_db


class DomainError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _id() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


@contextmanager
def _transaction(connection):
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _customer_exists(connection, customer_id: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM customers WHERE id = ?", (customer_id,)
    ).fetchone() is not None


def _balance(connection, customer_id: str) -> int:
    row = connection.execute(
        """
        SELECT COALESCE(SUM(
            CASE WHEN entry_type = 'credit_sale'
                 THEN amount_ngwee
                 ELSE -amount_ngwee
            END
        ), 0) AS balance_ngwee
        FROM ledger_entries
        WHERE customer_id = ?
        """,
        (customer_id,),
    ).fetchone()
    return int(row["balance_ngwee"])


def _request_hash(material: dict) -> str:
    encoded = json.dumps(
        material, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _existing_idempotent_result(connection, key: str, request_hash: str):
    existing = connection.execute(
        "SELECT request_hash, response_json FROM ledger_entries "
        "WHERE idempotency_key = ?",
        (key,),
    ).fetchone()
    if existing is None:
        return None
    if existing["request_hash"] != request_hash:
        raise DomainError(
            "idempotency_conflict",
            "This Idempotency-Key was already used with a different request or operator.",
            409,
        )
    result = json.loads(existing["response_json"])
    result["replayed"] = True
    return result


def _audit(connection, actor_id: str, action: str, entity_type: str,
           entity_id: str, details: dict) -> None:
    connection.execute(
        """
        INSERT INTO audit_events
            (id, actor_id, action, entity_type, entity_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _id(), actor_id, action, entity_type, entity_id,
            json.dumps(details, sort_keys=True, separators=(",", ":")), _now(),
        ),
    )


def create_customer(name: str, actor_id: str) -> dict:
    connection = get_db()
    customer_id = _id()
    created_at = _now()
    with _transaction(connection):
        connection.execute(
            "INSERT INTO customers (id, name, created_at) VALUES (?, ?, ?)",
            (customer_id, name, created_at),
        )
        _audit(
            connection, actor_id, "customer.created", "customer", customer_id,
            {"name_length": len(name)},
        )
    return {"id": customer_id, "name": name, "created_at": created_at}


def create_credit_sale(customer_id: str, amount_ngwee: int, currency: str,
                       reference: str | None, idempotency_key: str,
                       actor_id: str) -> dict:
    connection = get_db()
    request_hash = _request_hash(
        {
            "entry_type": "credit_sale",
            "customer_id": customer_id,
            "amount_ngwee": amount_ngwee,
            "currency": currency,
            "reference": reference,
            "actor_id": actor_id,
        }
    )
    with _transaction(connection):
        replay = _existing_idempotent_result(connection, idempotency_key, request_hash)
        if replay is not None:
            return replay

        if not _customer_exists(connection, customer_id):
            raise DomainError("customer_not_found", "Customer was not found.", 404)

        entry_id = _id()
        created_at = _now()
        connection.execute(
            """
            INSERT INTO ledger_entries
                (id, customer_id, entry_type, amount_ngwee, currency,
                 payment_method, reference, idempotency_key, request_hash,
                 response_json, created_by, created_at)
            VALUES (?, ?, 'credit_sale', ?, ?, NULL, ?, ?, ?, NULL, ?, ?)
            """,
            (
                entry_id, customer_id, amount_ngwee, currency, reference,
                idempotency_key, request_hash, actor_id, created_at,
            ),
        )
        result = {
            "entry": {
                "id": entry_id,
                "customer_id": customer_id,
                "entry_type": "credit_sale",
                "amount_ngwee": amount_ngwee,
                "currency": currency,
                "reference": reference,
                "created_at": created_at,
            },
            "balance_ngwee": _balance(connection, customer_id),
        }
        connection.execute(
            "UPDATE ledger_entries SET response_json = ? WHERE id = ?",
            (json.dumps(result, sort_keys=True, separators=(",", ":")), entry_id),
        )
        _audit(
            connection, actor_id, "credit_sale.created", "ledger_entry", entry_id,
            {"customer_id": customer_id, "amount_ngwee": amount_ngwee, "currency": currency},
        )
    return result


def record_repayment(customer_id: str, amount_ngwee: int, currency: str,
                     payment_method: str, reference: str | None,
                     idempotency_key: str, actor_id: str) -> dict:
    connection = get_db()
    request_hash = _request_hash(
        {
            "entry_type": "repayment",
            "customer_id": customer_id,
            "amount_ngwee": amount_ngwee,
            "currency": currency,
            "payment_method": payment_method,
            "reference": reference,
            "actor_id": actor_id,
        }
    )

    with _transaction(connection):
        replay = _existing_idempotent_result(connection, idempotency_key, request_hash)
        if replay is not None:
            return replay

        if not _customer_exists(connection, customer_id):
            raise DomainError("customer_not_found", "Customer was not found.", 404)

        if payment_method == "cash":
            open_session = connection.execute(
                "SELECT 1 FROM cash_sessions WHERE status = 'open' LIMIT 1"
            ).fetchone()
            if open_session is None:
                raise DomainError(
                    "cash_session_required",
                    "Open a cash session before recording a cash repayment.",
                    409,
                )

        balance_before = _balance(connection, customer_id)
        if amount_ngwee > balance_before:
            raise DomainError(
                "overpayment",
                "Repayment cannot exceed the customer's outstanding balance.",
                409,
            )

        entry_id = _id()
        created_at = _now()
        connection.execute(
            """
            INSERT INTO ledger_entries
                (id, customer_id, entry_type, amount_ngwee, currency,
                 payment_method, reference, idempotency_key, request_hash,
                 response_json, created_by, created_at)
            VALUES (?, ?, 'repayment', ?, ?, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (
                entry_id, customer_id, amount_ngwee, currency, payment_method,
                reference, idempotency_key, request_hash, actor_id, created_at,
            ),
        )

        if payment_method == "cash":
            connection.execute(
                """
                INSERT INTO cash_movements
                    (id, ledger_entry_id, direction, amount_ngwee, reason, actor_id, created_at)
                VALUES (?, ?, 'in', ?, 'customer repayment', ?, ?)
                """,
                (_id(), entry_id, amount_ngwee, actor_id, created_at),
            )

        result = {
            "entry": {
                "id": entry_id,
                "customer_id": customer_id,
                "entry_type": "repayment",
                "amount_ngwee": amount_ngwee,
                "currency": currency,
                "payment_method": payment_method,
                "reference": reference,
                "created_at": created_at,
            },
            "balance_ngwee": _balance(connection, customer_id),
        }
        connection.execute(
            "UPDATE ledger_entries SET response_json = ? WHERE id = ?",
            (json.dumps(result, sort_keys=True, separators=(",", ":")), entry_id),
        )
        _audit(
            connection, actor_id, "repayment.created", "ledger_entry", entry_id,
            {
                "customer_id": customer_id,
                "amount_ngwee": amount_ngwee,
                "currency": currency,
                "payment_method": payment_method,
            },
        )
    return result


def get_customer_statement(customer_id: str) -> dict:
    connection = get_db()
    customer = connection.execute(
        "SELECT id, name, created_at FROM customers WHERE id = ?",
        (customer_id,),
    ).fetchone()
    if customer is None:
        raise DomainError("customer_not_found", "Customer was not found.", 404)

    rows = connection.execute(
        """
        SELECT id, entry_type, amount_ngwee, currency, payment_method,
               reference, created_by, created_at
        FROM ledger_entries
        WHERE customer_id = ?
        ORDER BY rowid
        """,
        (customer_id,),
    ).fetchall()
    items = []
    balance = 0
    for row in rows:
        signed_amount = row["amount_ngwee"] if row["entry_type"] == "credit_sale" else -row["amount_ngwee"]
        balance += signed_amount
        items.append(
            {
                "id": row["id"],
                "entry_type": row["entry_type"],
                "amount_ngwee": row["amount_ngwee"],
                "signed_amount_ngwee": signed_amount,
                "currency": row["currency"],
                "payment_method": row["payment_method"],
                "reference": row["reference"],
                "created_by": row["created_by"],
                "created_at": row["created_at"],
                "balance_after_ngwee": balance,
            }
        )
    return {
        "customer": dict(customer),
        "currency": "ZMW",
        "items": items,
        "balance_ngwee": balance,
    }
