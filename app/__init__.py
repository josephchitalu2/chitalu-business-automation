"""Flask application factory and versioned API for the first business workflow."""

from __future__ import annotations

import hmac
import os
import re
import secrets
import sqlite3
from pathlib import Path

import click
from flask import Flask, g, jsonify, request, session
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from .db import close_db, get_db, init_db
from .ledger import (
    DomainError,
    create_credit_sale,
    create_customer,
    get_customer_statement,
    record_repayment,
)
from .cash_sessions import (
    close_cash_session,
    get_current_cash_session,
    open_cash_session,
)

_USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,50}$")
_ALLOWED_ROLES = ("admin", "manager", "cashier")


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    default_database = Path(app.instance_path) / "business.sqlite3"
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE=os.environ.get("DATABASE_PATH", str(default_database)),
        APP_ENV=os.environ.get("APP_ENV", "development"),
        MAX_CONTENT_LENGTH=16 * 1024,
        SESSION_COOKIE_NAME="chitalu_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.environ.get("APP_ENV") == "production",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
    )
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is required. Generate one with: "
            "python3 -c 'import secrets; print(secrets.token_hex(32))'"
        )

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(close_db)

    @app.before_request
    def load_authenticated_user():
        user_id = session.get("user_id")
        g.user = None
        if user_id:
            row = get_db().execute(
                "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                session.clear()
            else:
                g.user = dict(row)

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.endpoint != "api_login" and g.user is not None:
                expected = session.get("csrf_token", "")
                supplied = request.headers.get("X-CSRF-Token", "")
                if not expected or not hmac.compare_digest(expected, supplied):
                    return _error(
                        "csrf_failed",
                        "A valid X-CSRF-Token header is required for this request.",
                        403,
                    )
        return None

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        response.headers.setdefault("Cache-Control", "no-store")
        if app.config.get("APP_ENV") == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @app.errorhandler(DomainError)
    def handle_domain_error(error: DomainError):
        return _error(error.code, error.message, error.status)

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        if request.path.startswith("/api/"):
            return _error("http_error", error.description, error.code or 500)
        return error

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        app.logger.exception("Unhandled application error")
        return _error("internal_error", "The request could not be completed.", 500)

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    @app.post("/api/v1/auth/login")
    def api_login():
        payload = _json_object()
        if payload is None or not _only_keys(payload, {"username", "password"}):
            return _error("invalid_request", "Provide username and password as JSON.", 400)

        username = payload.get("username")
        password = payload.get("password")
        if (
            not isinstance(username, str)
            or not isinstance(password, str)
            or not 1 <= len(username) <= 50
            or not 1 <= len(password) <= 1024
        ):
            return _error("invalid_credentials", "Username or password is incorrect.", 401)

        row = get_db().execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
        if row is None or not check_password_hash(row["password_hash"], password):
            return _error("invalid_credentials", "Username or password is incorrect.", 401)

        session.clear()
        session.permanent = True
        session["user_id"] = row["id"]
        session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify(
            {
                "user": {"username": row["username"], "role": row["role"]},
                "csrf_token": session["csrf_token"],
            }
        )

    @app.post("/api/v1/auth/logout")
    def api_logout():
        denial = _require_user()
        if denial:
            return denial
        session.clear()
        return jsonify({"status": "logged_out"})

    @app.post("/api/v1/cash-sessions")
    def api_open_cash_session():
        denial = _require_user({"admin", "manager"})
        if denial:
            return denial
        payload = _json_object()
        if payload is None or not _only_keys(payload, {"opening_float_ngwee"}):
            return _error("invalid_request", "Provide opening_float_ngwee as JSON.", 400)
        opening_float = _non_negative_integer(payload.get("opening_float_ngwee"))
        if opening_float is None:
            return _error(
                "invalid_amount",
                "opening_float_ngwee must be a non-negative integer.",
                400,
            )
        result = open_cash_session(opening_float, g.user["id"])
        return jsonify({"session": result}), 201

    @app.get("/api/v1/cash-sessions/current")
    def api_current_cash_session():
        denial = _require_user()
        if denial:
            return denial
        return jsonify({"session": get_current_cash_session()})

    @app.post("/api/v1/cash-sessions/close")
    def api_close_cash_session():
        denial = _require_user({"admin", "manager"})
        if denial:
            return denial
        payload = _json_object()
        if payload is None or not _only_keys(payload, {"counted_cash_ngwee", "notes"}):
            return _error(
                "invalid_request",
                "Provide counted_cash_ngwee and optional notes as JSON.",
                400,
            )
        counted = _non_negative_integer(payload.get("counted_cash_ngwee"))
        notes = payload.get("notes", "")
        if counted is None:
            return _error(
                "invalid_amount",
                "counted_cash_ngwee must be a non-negative integer.",
                400,
            )
        if (
            not isinstance(notes, str)
            or len(notes) > 500
            or (notes and not notes.isprintable())
        ):
            return _error("invalid_notes", "Notes must be printable text up to 500 characters.", 400)
        result = close_cash_session(counted, notes.strip(), g.user["id"])
        return jsonify({"session": result})

    @app.post("/api/v1/customers")
    def api_create_customer():
        denial = _require_user({"admin", "manager"})
        if denial:
            return denial
        payload = _json_object()
        if payload is None or not _only_keys(payload, {"name"}):
            return _error("invalid_request", "Provide a customer name as JSON.", 400)
        name = payload.get("name")
        if not isinstance(name, str):
            return _error("invalid_name", "Customer name must be text.", 400)
        cleaned = name.strip()
        if not 1 <= len(cleaned) <= 120 or not cleaned.isprintable():
            return _error("invalid_name", "Customer name must be 1–120 printable characters.", 400)
        customer = create_customer(cleaned, g.user["id"])
        return jsonify({"customer": customer}), 201

    @app.post("/api/v1/credit-sales")
    def api_create_credit_sale():
        denial = _require_user({"admin", "manager"})
        if denial:
            return denial
        payload = _json_object()
        allowed = {"customer_id", "amount_ngwee", "currency", "reference"}
        if payload is None or not _only_keys(payload, allowed):
            return _error("invalid_request", "Invalid credit-sale request fields.", 400)
        customer_id = payload.get("customer_id")
        amount = _positive_integer(payload.get("amount_ngwee"))
        currency = payload.get("currency")
        reference = _optional_reference(payload.get("reference"))
        key = request.headers.get("Idempotency-Key", "")
        if not isinstance(customer_id, str) or not customer_id:
            return _error("invalid_customer", "A customer_id is required.", 400)
        if amount is None:
            return _error("invalid_amount", "amount_ngwee must be a positive integer.", 400)
        if currency != "ZMW":
            return _error("invalid_currency", "Only ZMW is supported by this first release.", 400)
        if reference is False:
            return _error("invalid_reference", "Reference must be at most 80 printable characters.", 400)
        if not _valid_idempotency_key(key):
            return _error("idempotency_key_required", "Provide an Idempotency-Key header.", 400)

        result = create_credit_sale(
            customer_id, amount, currency, reference, key, g.user["id"]
        )
        replayed = bool(result.get("replayed", False))
        return jsonify(result), 200 if replayed else 201

    @app.post("/api/v1/repayments")
    def api_record_repayment():
        denial = _require_user({"admin", "manager", "cashier"})
        if denial:
            return denial
        payload = _json_object()
        allowed = {"customer_id", "amount_ngwee", "currency", "payment_method", "reference"}
        if payload is None or not _only_keys(payload, allowed):
            return _error("invalid_request", "Invalid repayment request fields.", 400)
        customer_id = payload.get("customer_id")
        amount = _positive_integer(payload.get("amount_ngwee"))
        currency = payload.get("currency")
        method = payload.get("payment_method")
        reference = _optional_reference(payload.get("reference"))
        key = request.headers.get("Idempotency-Key", "")

        if not isinstance(customer_id, str) or not customer_id:
            return _error("invalid_customer", "A customer_id is required.", 400)
        if amount is None:
            return _error("invalid_amount", "amount_ngwee must be a positive integer.", 400)
        if currency != "ZMW":
            return _error("invalid_currency", "Only ZMW is supported by this first release.", 400)
        if not isinstance(method, str) or method not in {"cash", "card", "mobile_money"}:
            return _error("invalid_payment_method", "Use cash, card or mobile_money.", 400)
        if reference is False:
            return _error("invalid_reference", "Reference must be at most 80 printable characters.", 400)
        if not _valid_idempotency_key(key):
            return _error("idempotency_key_required", "Provide an Idempotency-Key header.", 400)

        result = record_repayment(
            customer_id, amount, currency, method, reference, key, g.user["id"]
        )
        replayed = bool(result.get("replayed", False))
        return jsonify(result), 200 if replayed else 201

    @app.get("/api/v1/customers/<customer_id>/statement")
    def api_customer_statement(customer_id: str):
        denial = _require_user()
        if denial:
            return denial
        return jsonify(get_customer_statement(customer_id))

    @app.cli.command("init-db")
    def init_db_command():
        """Create the local SQLite schema."""
        init_db()
        click.echo("Database schema initialised.")

    @app.cli.command("create-user")
    @click.argument("username")
    @click.option("--role", type=click.Choice(_ALLOWED_ROLES), required=True)
    def create_user_command(username: str, role: str):
        """Create an application user; the password is entered without echo."""
        cleaned = username.strip()
        if not _USERNAME.fullmatch(cleaned):
            raise click.ClickException(
                "Username must be 3–50 characters: letters, numbers, dot, underscore or hyphen."
            )
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
        if len(password) < 12:
            raise click.ClickException("Use a password with at least 12 characters.")
        init_db()
        connection = get_db()
        try:
            connection.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at) "
                "VALUES (?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                (secrets.token_hex(16), cleaned, generate_password_hash(password), role),
            )
        except sqlite3.IntegrityError as error:
            raise click.ClickException("That username already exists.") from error
        click.echo(f"Created {role} user {cleaned}.")

    return app


def _error(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def _json_object():
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else None


def _only_keys(payload: dict, allowed: set[str]) -> bool:
    return set(payload).issubset(allowed)


def _positive_integer(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _non_negative_integer(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _optional_reference(value):
    if value is None:
        return None
    if not isinstance(value, str):
        return False
    cleaned = value.strip()
    if len(cleaned) > 80 or (cleaned and not cleaned.isprintable()):
        return False
    return cleaned or None


def _valid_idempotency_key(key) -> bool:
    return (
        isinstance(key, str)
        and 1 <= len(key) <= 128
        and key == key.strip()
        and key.isprintable()
    )


def _require_user(roles: set[str] | None = None):
    user = getattr(g, "user", None)
    if user is None:
        return _error("authentication_required", "Please sign in.", 401)
    if roles is not None and user["role"] not in roles:
        return _error("forbidden", "Your role is not allowed to perform this action.", 403)
    return None
