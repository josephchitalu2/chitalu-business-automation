"""SQLite connection and schema management."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'manager', 'cashier')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    entry_type TEXT NOT NULL CHECK (entry_type IN ('credit_sale', 'repayment')),
    amount_ngwee INTEGER NOT NULL CHECK (
        typeof(amount_ngwee) = 'integer' AND amount_ngwee > 0
    ),
    currency TEXT NOT NULL CHECK (currency = 'ZMW'),
    payment_method TEXT,
    reference TEXT,
    idempotency_key TEXT NOT NULL UNIQUE,
    request_hash TEXT NOT NULL,
    response_json TEXT,
    created_by TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    CHECK (
        (entry_type = 'credit_sale' AND payment_method IS NULL)
        OR
        (entry_type = 'repayment'
            AND payment_method IN ('cash', 'card', 'mobile_money'))
    )
);

CREATE INDEX IF NOT EXISTS idx_ledger_customer_created
    ON ledger_entries(customer_id, created_at, id);

CREATE TABLE IF NOT EXISTS cash_movements (
    id TEXT PRIMARY KEY,
    ledger_entry_id TEXT NOT NULL UNIQUE REFERENCES ledger_entries(id),
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    amount_ngwee INTEGER NOT NULL CHECK (
        typeof(amount_ngwee) = 'integer' AND amount_ngwee > 0
    ),
    reason TEXT NOT NULL,
    actor_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_entity_created
    ON audit_events(entity_type, entity_id, created_at);


CREATE TABLE IF NOT EXISTS cash_sessions (
    id TEXT PRIMARY KEY,
    opened_at TEXT NOT NULL,
    opened_by TEXT NOT NULL REFERENCES users(id),
    opening_float_ngwee INTEGER NOT NULL CHECK (
        typeof(opening_float_ngwee) = 'integer' AND opening_float_ngwee >= 0
    ),
    status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    closed_at TEXT,
    closed_by TEXT REFERENCES users(id),
    expected_cash_ngwee INTEGER,
    counted_cash_ngwee INTEGER,
    variance_ngwee INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    CHECK (
        (status = 'open' AND closed_at IS NULL AND closed_by IS NULL
            AND expected_cash_ngwee IS NULL AND counted_cash_ngwee IS NULL
            AND variance_ngwee IS NULL)
        OR
        (status = 'closed' AND closed_at IS NOT NULL AND closed_by IS NOT NULL
            AND expected_cash_ngwee IS NOT NULL AND counted_cash_ngwee IS NOT NULL
            AND variance_ngwee IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_single_open_cash_session
    ON cash_sessions(status) WHERE status = 'open';
"""


def _database_path() -> Path:
    return Path(current_app.config["DATABASE"])


def connect_database(path: str | Path) -> sqlite3.Connection:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(
        str(database_path),
        timeout=5,
        isolation_level=None,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_database(_database_path())
    return g.db


def close_db(_error=None) -> None:
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db() -> None:
    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect_database(path)
    try:
        connection.executescript(SCHEMA)
        connection.execute("PRAGMA user_version = 1")
    finally:
        connection.close()
