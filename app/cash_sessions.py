"""Cash-session opening, expected-cash calculation and closeout."""

from __future__ import annotations

from .db import get_db
from .ledger import DomainError, _audit, _id, _now, _transaction


def _expected_cash(connection, opened_at: str, as_at: str, opening_float: int) -> int:
    row = connection.execute(
        """
        SELECT COALESCE(SUM(
            CASE WHEN direction = 'in' THEN amount_ngwee ELSE -amount_ngwee END
        ), 0) AS movement_total
        FROM cash_movements
        WHERE created_at >= ? AND created_at <= ?
        """,
        (opened_at, as_at),
    ).fetchone()
    return opening_float + int(row["movement_total"])


def open_cash_session(opening_float_ngwee: int, actor_id: str) -> dict:
    connection = get_db()
    session_id = _id()
    opened_at = _now()
    with _transaction(connection):
        existing = connection.execute(
            "SELECT id FROM cash_sessions WHERE status = 'open' LIMIT 1"
        ).fetchone()
        if existing is not None:
            raise DomainError(
                "cash_session_already_open",
                "A cash session is already open. Close it before opening another.",
                409,
            )
        connection.execute(
            """
            INSERT INTO cash_sessions
                (id, opened_at, opened_by, opening_float_ngwee, status, notes)
            VALUES (?, ?, ?, ?, 'open', '')
            """,
            (session_id, opened_at, actor_id, opening_float_ngwee),
        )
        _audit(
            connection, actor_id, "cash_session.opened", "cash_session", session_id,
            {"opening_float_ngwee": opening_float_ngwee},
        )
    return {
        "id": session_id,
        "opened_at": opened_at,
        "opened_by": actor_id,
        "opening_float_ngwee": opening_float_ngwee,
        "status": "open",
        "expected_cash_ngwee": opening_float_ngwee,
    }


def get_current_cash_session() -> dict | None:
    connection = get_db()
    row = connection.execute(
        "SELECT * FROM cash_sessions WHERE status = 'open' LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["expected_cash_ngwee"] = _expected_cash(
        connection, row["opened_at"], _now(), row["opening_float_ngwee"]
    )
    return result


def close_cash_session(counted_cash_ngwee: int, notes: str, actor_id: str) -> dict:
    connection = get_db()
    with _transaction(connection):
        row = connection.execute(
            "SELECT * FROM cash_sessions WHERE status = 'open' LIMIT 1"
        ).fetchone()
        if row is None:
            raise DomainError("no_open_cash_session", "There is no open cash session to close.", 409)

        closed_at = _now()
        expected = _expected_cash(
            connection, row["opened_at"], closed_at, row["opening_float_ngwee"]
        )
        variance = counted_cash_ngwee - expected
        connection.execute(
            """
            UPDATE cash_sessions
            SET status = 'closed', closed_at = ?, closed_by = ?,
                expected_cash_ngwee = ?, counted_cash_ngwee = ?,
                variance_ngwee = ?, notes = ?
            WHERE id = ? AND status = 'open'
            """,
            (closed_at, actor_id, expected, counted_cash_ngwee, variance, notes, row["id"]),
        )
        _audit(
            connection, actor_id, "cash_session.closed", "cash_session", row["id"],
            {
                "expected_cash_ngwee": expected,
                "counted_cash_ngwee": counted_cash_ngwee,
                "variance_ngwee": variance,
            },
        )
    return {
        "id": row["id"],
        "status": "closed",
        "opened_at": row["opened_at"],
        "closed_at": closed_at,
        "opening_float_ngwee": row["opening_float_ngwee"],
        "expected_cash_ngwee": expected,
        "counted_cash_ngwee": counted_cash_ngwee,
        "variance_ngwee": variance,
        "notes": notes,
    }
