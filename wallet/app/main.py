"""FastAPI application: accounts, transactions, categories, labels, dashboard."""

from __future__ import annotations

import asyncio
import calendar
import re
import sqlite3
import uuid
from datetime import date as date_type
from datetime import datetime, timezone
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from . import auth, crypto, csv_io, db, loan_schedule, setup_analyze, spaces

WWW_DIR = Path(__file__).resolve().parent.parent / "www"

MAX_LABELS_PER_TRANSACTION = 5
HEX_COLOR = r"^#[0-9a-fA-F]{6}$"
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

Name120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Name60 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
BACKUP_TABLES = [
    "accounts",
    "transactions",
    "categories",
    "labels",
    "transaction_labels",
    "budgets",
    "budget_categories",
    "scheduled_payments",
    "scheduled_payment_labels",
    "transaction_templates",
    "template_labels",
    "goals",
    "debts",
    "debt_payments",
    "app_settings",
    "crypto_addresses",
]

CryptoChain = Literal[
    "bitcoin",
    "ethereum",
    "solana",
    "base",
    "arbitrum",
    "optimism",
    "polygon",
    "bsc",
]


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    bank_name: str = Field(default="", max_length=120)
    type: Literal["courant", "epargne", "credit", "pret", "autre", "crypto"] = "courant"
    currency: str = Field(default="EUR", min_length=1, max_length=8)
    initial_balance: float = 0
    overdraft_limit: float = Field(default=0, ge=0)
    max_balance: float | None = Field(default=None, gt=0)
    excluded: bool = False
    archived: bool = False
    color: str = Field(default=db.DEFAULT_ACCOUNT_COLOR, pattern=HEX_COLOR)
    notes: str = ""
    # Credit-card fields: ignored unless type == "credit".
    credit_mode: Literal["renouvelable", "differe"] = "renouvelable"
    card_payment_account_id: int | None = None
    card_settle_day: int | None = Field(default=None, ge=1, le=28)
    # Loan-only fields: ignored unless type == "pret".
    loan_counterparty: str = Field(default="", max_length=120)
    loan_principal: float | None = Field(default=None, gt=0)
    loan_due_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    loan_annual_rate: float | None = Field(default=None, ge=0, le=100)
    loan_duration_months: int | None = Field(default=None, gt=0, le=600)
    loan_insurance_monthly: float | None = Field(default=None, ge=0)
    loan_monthly_payment: float | None = Field(default=None, gt=0)
    loan_first_payment: float | None = Field(default=None, gt=0)
    loan_start_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    loan_payment_account_id: int | None = None
    # Legacy fields ignored for new crypto portfolios (addresses are separate).
    crypto_chain: CryptoChain | None = None
    crypto_address: str | None = Field(default=None, max_length=120)

    @field_validator("loan_due_date", "loan_start_date")
    @classmethod
    def _loan_dates(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value

    @field_validator("loan_counterparty")
    @classmethod
    def _loan_party(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _loan_defaults(self) -> "AccountCreate":
        if self.type == "crypto":
            self.credit_mode = "renouvelable"
            self.card_payment_account_id = None
            self.card_settle_day = None
            self.initial_balance = 0
            self.crypto_chain = None
            self.crypto_address = None
            return self
        self.crypto_chain = None
        self.crypto_address = None
        if self.type == "credit":
            if self.credit_mode == "differe":
                if self.card_payment_account_id is None:
                    raise ValueError("Indiquez le compte de prélèvement")
                if self.card_settle_day is None:
                    raise ValueError("Indiquez le jour de débit (1–28)")
                # Différé: no loan-style terms on the card itself.
                self.loan_monthly_payment = None
                self.loan_first_payment = None
                self.loan_insurance_monthly = None
                self.loan_start_date = None
                self.loan_annual_rate = None
            else:
                self.credit_mode = "renouvelable"
                if self.max_balance is None:
                    raise ValueError("Indiquez le plafond de la carte")
                if self.card_payment_account_id is None:
                    raise ValueError("Indiquez le compte de prélèvement")
                if self.loan_monthly_payment is None:
                    raise ValueError("Indiquez la mensualité")
                if self.loan_start_date is None:
                    raise ValueError("Indiquez la 1ʳᵉ échéance")
                if self.card_settle_day is None:
                    day = int(self.loan_start_date.split("-")[2])
                    self.card_settle_day = min(28, max(1, day))
            return self
        self.credit_mode = "renouvelable"
        self.card_payment_account_id = None
        self.card_settle_day = None
        if self.type != "pret":
            return self
        principal = self.loan_principal
        if principal is None:
            # Allow using a negative initial balance as the capital borrowed.
            if self.initial_balance < 0:
                principal = abs(self.initial_balance)
            elif self.initial_balance > 0:
                principal = self.initial_balance
            else:
                raise ValueError("Indiquez le capital emprunté")
            self.loan_principal = principal
        self.initial_balance = -abs(principal)
        if self.loan_due_date is None and self.loan_start_date and self.loan_duration_months:
            self.loan_due_date = loan_schedule.due_date_from_start(
                self.loan_start_date, self.loan_duration_months
            )
        rate, mensualite = loan_schedule.resolve_terms(
            principal=float(principal),
            months=self.loan_duration_months,
            monthly_payment_ttc=self.loan_monthly_payment,
            insurance_monthly=self.loan_insurance_monthly,
            annual_rate_percent=self.loan_annual_rate,
        )
        self.loan_annual_rate = rate
        self.loan_monthly_payment = mensualite
        return self


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    bank_name: str | None = Field(default=None, max_length=120)
    type: Literal["courant", "epargne", "credit", "pret", "autre", "crypto"] | None = None
    currency: str | None = Field(default=None, min_length=1, max_length=8)
    initial_balance: float | None = None
    overdraft_limit: float | None = Field(default=None, ge=0)
    # An explicit ``null`` removes the cap, so this one is allowed to be None.
    max_balance: float | None = Field(default=None, gt=0)
    excluded: bool | None = None
    archived: bool | None = None
    color: str | None = Field(default=None, pattern=HEX_COLOR)
    notes: str | None = None
    credit_mode: Literal["renouvelable", "differe"] | None = None
    card_payment_account_id: int | None = None
    card_settle_day: int | None = Field(default=None, ge=1, le=28)
    loan_counterparty: str | None = Field(default=None, max_length=120)
    loan_principal: float | None = Field(default=None, gt=0)
    loan_due_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    loan_annual_rate: float | None = Field(default=None, ge=0, le=100)
    loan_duration_months: int | None = Field(default=None, gt=0, le=600)
    loan_insurance_monthly: float | None = Field(default=None, ge=0)
    loan_monthly_payment: float | None = Field(default=None, gt=0)
    loan_first_payment: float | None = Field(default=None, gt=0)
    loan_start_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    loan_payment_account_id: int | None = None
    crypto_chain: CryptoChain | None = None
    crypto_address: str | None = Field(default=None, max_length=120)

    @field_validator("loan_due_date", "loan_start_date")
    @classmethod
    def _loan_dates(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value

    @field_validator("loan_counterparty")
    @classmethod
    def _loan_party(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class CryptoAddressIn(BaseModel):
    chain: CryptoChain
    address: str = Field(min_length=1, max_length=120)
    label: str = Field(default="", max_length=60)

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        return value.strip()


class CryptoAddressUpdate(BaseModel):
    chain: CryptoChain | None = None
    address: str | None = Field(default=None, min_length=1, max_length=120)
    label: str | None = Field(default=None, max_length=60)

    @field_validator("label")
    @classmethod
    def _label(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class TransactionIn(BaseModel):
    """Payload for creating or replacing a transaction.

    ``amount`` is always positive: the sign comes from ``type``.
    For a transfer, ``account_id`` is the source and ``to_account_id`` the
    destination.
    """

    type: Literal["expense", "income", "transfer"]
    account_id: int
    to_account_id: int | None = None
    amount: float = Field(gt=0)
    description: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=2000)
    category_id: int | None = None
    label_ids: list[int] = Field(default_factory=list)
    date: str = Field(pattern=DATE_PATTERN)

    @field_validator("date")
    @classmethod
    def _valid_date(cls, value: str) -> str:
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value


class ReconcileIn(BaseModel):
    reconciled: bool


class CategoryIn(BaseModel):
    name: Name120
    type: Literal["expense", "income"]
    color: str = Field(default=db.DEFAULT_COLOR, pattern=HEX_COLOR)
    parent_id: int | None = None


class LabelIn(BaseModel):
    name: Name60
    color: str = Field(default=db.DEFAULT_COLOR, pattern=HEX_COLOR)


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #


class NormalizePathMiddleware:
    """Collapse repeated slashes (Home Assistant ingress may send '//')."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] in ("http", "websocket"):
            path = re.sub(r"/{2,}", "/", scope.get("path", "/")) or "/"
            scope = dict(scope)
            scope["path"] = path
            if "raw_path" in scope:
                scope["raw_path"] = path.encode("utf-8")
        await self.app(scope, receive, send)


class SpaceMiddleware:
    """Bind each request to a per-user SQLite database when multi_user is on."""

    # Reachable without an ingress user (HA probe + direct login flow).
    OPEN_WITHOUT_USER = {
        "/api/health",
        "/api/auth/status",
        "/api/auth/unlock",
    }

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not spaces.multi_user_enabled():
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "").rstrip("/") or "/"
        headers = scope.get("headers", [])
        space = spaces.parse_user(headers)
        if space is None:
            if path in self.OPEN_WITHOUT_USER or not path.startswith("/api/"):
                await self.app(scope, receive, send)
                return
            token = spaces.extract_wallet_token(headers)
            user_id = spaces.touch_direct_session(token or "", auth.MAX_TIMEOUT_MINUTES)
            if user_id:
                space = spaces.space_from_user_id(user_id)
            if space is None:
                response = JSONResponse(
                    {
                        "detail": "Connexion requise. "
                        "Identifiez-vous ou ouvrez HA Finances depuis Home Assistant."
                    },
                    status_code=401,
                )
                await response(scope, receive, send)
                return

        space = await spaces.ensure_space_ready(space)
        tokens = spaces.set_request_space(space)
        try:
            await self.app(scope, receive, send)
        finally:
            spaces.reset_request_space(tokens)


class AuthMiddleware:
    """Require an unlock token on /api/* once a password lock is configured."""

    PUBLIC_PATHS = {
        "/api/health",
        "/api/auth/status",
        "/api/auth/setup",
        "/api/auth/unlock",
    }

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "").rstrip("/")
            if path.startswith("/api/") and path not in self.PUBLIC_PATHS:
                token = None
                for name, value in scope.get("headers", []):
                    if name == b"x-wallet-token":
                        token = value.decode("latin-1")
                        break
                async with db.get_connection() as conn:
                    locked = await auth.is_enabled(conn) and not await auth.validate_session(
                        conn, token
                    )
                if locked:
                    response = JSONResponse({"detail": "locked"}, status_code=401)
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


app = FastAPI(title="HA Finances", version="1.22.0")
# Last added = outermost. Request order: Normalize → Space → Auth → routes.
app.add_middleware(AuthMiddleware)
app.add_middleware(SpaceMiddleware)
app.add_middleware(NormalizePathMiddleware)


@app.on_event("startup")
async def on_startup() -> None:
    spaces.configure_from_options()
    if not spaces.multi_user_enabled():
        await db.init_db()
    await auth.apply_reset_option()


def _request_headers(request: Request) -> dict[str, str]:
    return {key.lower(): value for key, value in request.headers.items()}


def _attach_user_payload(
    payload: dict[str, Any], request: Request | None = None
) -> dict[str, Any]:
    space = spaces.current_space()
    if space is not None:
        payload["space"] = spaces.space_public_dict(space)
        payload["user"] = spaces.user_public_dict(space)
        return payload
    if request is not None:
        identity = spaces.parse_identity(headers=_request_headers(request))
        if identity is not None:
            payload["user"] = {
                "id": identity["id"],
                "name": identity["name"],
                "login": identity["login"],
            }
    return payload


@app.get("/api/health")
async def health(request: Request) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "ok",
        "version": app.version,
        "multi_user": spaces.multi_user_enabled(),
    }
    return _attach_user_payload(payload, request)


# --------------------------------------------------------------------------- #
# Password lock
# --------------------------------------------------------------------------- #

Password = Annotated[str, Field(min_length=4, max_length=200)]
TimeoutMinutes = Annotated[
    int, Field(ge=auth.MIN_TIMEOUT_MINUTES, le=auth.MAX_TIMEOUT_MINUTES)
]


class LockSetup(BaseModel):
    password: Password
    timeout_minutes: TimeoutMinutes = auth.DEFAULT_TIMEOUT_MINUTES


class LockUnlock(BaseModel):
    password: str = Field(max_length=200)
    username: str | None = Field(default=None, max_length=120)


class LockSettings(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: Password | None = None
    timeout_minutes: TimeoutMinutes | None = None


class LockDisable(BaseModel):
    current_password: str = Field(max_length=200)


class PreferencesUpdate(BaseModel):
    period_start_day: Annotated[
        int,
        Field(
            ge=auth.MIN_PERIOD_START_DAY,
            le=auth.MAX_PERIOD_START_DAY,
        ),
    ]


async def check_password(conn: Any, password: str) -> None:
    """Verify the lock password, applying brute-force throttling."""
    try:
        auth.check_throttle()
    except auth.TooManyAttempts as exc:
        raise HTTPException(
            status_code=429,
            detail=f"Trop de tentatives, réessayez dans {exc.retry_after} s",
        )
    stored = await auth.get_password_hash(conn)
    if stored is None or not auth.verify_password(password, stored):
        auth.register_failure()
        raise HTTPException(status_code=401, detail="Mot de passe incorrect")
    auth.reset_throttle()


@app.get("/api/auth/status")
async def auth_status(
    request: Request,
    x_wallet_token: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    multi = spaces.multi_user_enabled()
    space = spaces.current_space()
    requires_username = multi and space is None
    if requires_username:
        payload: dict[str, Any] = {
            "enabled": True,
            "unlocked": False,
            "timeout_minutes": auth.DEFAULT_TIMEOUT_MINUTES,
            "multi_user": True,
            "requires_username": True,
        }
        return _attach_user_payload(payload, request)

    async with db.get_connection() as conn:
        enabled = await auth.is_enabled(conn)
        unlocked = (not enabled) or await auth.validate_session(conn, x_wallet_token)
        payload = {
            "enabled": enabled,
            "unlocked": unlocked,
            "timeout_minutes": await auth.get_timeout_minutes(conn),
            "multi_user": multi,
            "requires_username": False,
        }
        if multi and unlocked and x_wallet_token and space is not None:
            spaces.register_direct_session(
                x_wallet_token,
                space.user_id,
                await auth.get_timeout_minutes(conn),
            )
        return _attach_user_payload(payload, request)


@app.post("/api/auth/setup")
async def auth_setup(payload: LockSetup) -> dict[str, Any]:
    if spaces.multi_user_enabled() and spaces.current_space() is None:
        raise HTTPException(
            status_code=403,
            detail="Activez le verrouillage depuis Home Assistant (panneau ingress)",
        )
    async with db.get_connection() as conn:
        if await auth.is_enabled(conn):
            raise HTTPException(
                status_code=409, detail="Le verrouillage est déjà activé"
            )
        await auth.enable(conn, payload.password, payload.timeout_minutes)
        token = await auth.create_session(conn)
        space = spaces.current_space()
        if space is not None:
            spaces.register_direct_session(
                token, space.user_id, payload.timeout_minutes
            )
        result = {"token": token, "timeout_minutes": payload.timeout_minutes}
        return _attach_user_payload(result)


@app.post("/api/auth/unlock")
async def auth_unlock(request: Request, payload: LockUnlock) -> dict[str, Any]:
    multi = spaces.multi_user_enabled()
    space = spaces.current_space()
    bind_tokens: tuple[Any, Any] | None = None

    if multi and space is None:
        username = (payload.username or "").strip()
        if not username:
            raise HTTPException(status_code=400, detail="Identifiant requis")
        resolved = spaces.resolve_directory_user(username)
        if resolved is None:
            auth.register_failure()
            raise HTTPException(status_code=401, detail="Identifiant inconnu")
        space = await spaces.ensure_space_ready(resolved)
        bind_tokens = spaces.set_request_space(space)

    try:
        async with db.get_connection() as conn:
            if not await auth.is_enabled(conn):
                raise HTTPException(
                    status_code=409,
                    detail="Le verrouillage n'est pas activé pour cet espace"
                    if multi
                    else "Le verrouillage n'est pas activé",
                )
            await check_password(conn, payload.password)
            token = await auth.create_session(conn)
            timeout = await auth.get_timeout_minutes(conn)
            active = spaces.current_space()
            if active is not None:
                spaces.register_direct_session(token, active.user_id, timeout)
            result = {
                "token": token,
                "timeout_minutes": timeout,
            }
            return _attach_user_payload(result, request)
    finally:
        if bind_tokens is not None:
            spaces.reset_request_space(bind_tokens)


@app.post("/api/auth/lock", status_code=204, response_class=Response, response_model=None)
async def auth_lock(
    x_wallet_token: Annotated[str | None, Header()] = None,
) -> Response:
    spaces.clear_direct_session(x_wallet_token)
    if spaces.multi_user_enabled() and spaces.current_space() is None:
        return Response(status_code=204)
    async with db.get_connection() as conn:
        await auth.delete_session(conn, x_wallet_token)
    return Response(status_code=204)


@app.get("/api/preferences")
async def get_preferences() -> dict[str, Any]:
    async with db.get_connection() as conn:
        return {"period_start_day": await auth.get_period_start_day(conn)}


@app.put("/api/preferences")
async def update_preferences(payload: PreferencesUpdate) -> dict[str, Any]:
    async with db.get_connection() as conn:
        day = await auth.set_period_start_day(conn, payload.period_start_day)
        await conn.commit()
        return {"period_start_day": day}


@app.post("/api/auth/settings")
async def auth_settings(
    payload: LockSettings,
    x_wallet_token: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        if not await auth.is_enabled(conn):
            raise HTTPException(
                status_code=409, detail="Le verrouillage n'est pas activé"
            )
        await check_password(conn, payload.current_password)
        if payload.new_password is not None:
            await auth.set_setting(
                conn, auth.SETTING_PASSWORD, auth.hash_password(payload.new_password)
            )
            await auth.delete_other_sessions(conn, x_wallet_token)
        if payload.timeout_minutes is not None:
            await auth.set_setting(
                conn, auth.SETTING_TIMEOUT, str(payload.timeout_minutes)
            )
        await conn.commit()
        return {"enabled": True, "timeout_minutes": await auth.get_timeout_minutes(conn)}


@app.post("/api/auth/disable", status_code=204, response_class=Response, response_model=None)
async def auth_disable(payload: LockDisable) -> Response:
    async with db.get_connection() as conn:
        if not await auth.is_enabled(conn):
            raise HTTPException(
                status_code=409, detail="Le verrouillage n'est pas activé"
            )
        await check_password(conn, payload.current_password)
        await auth.disable(conn)
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------------- #


async def account_balance(conn: Any, account_id: int, initial_balance: float) -> float:
    cursor = await conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM transactions WHERE account_id = ?",
        (account_id,),
    )
    row = await cursor.fetchone()
    return float(initial_balance) + float(row["total"])


def shape_crypto_address(row: Any) -> dict[str, Any]:
    data = dict(row)
    return {
        "id": data["id"],
        "account_id": data["account_id"],
        "label": data.get("label") or "",
        "chain": data["chain"],
        "address": data["address"],
        "holdings": crypto.holdings_from_json(data.get("holdings")),
        "balance": float(data.get("balance") or 0),
        "synced_at": data.get("synced_at"),
        "created_at": data.get("created_at"),
        "updated_at": data.get("updated_at"),
    }


async def fetch_crypto_addresses(conn: Any, account_id: int) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        """
        SELECT *
        FROM crypto_addresses
        WHERE account_id = ?
        ORDER BY id ASC
        """,
        (account_id,),
    )
    return [shape_crypto_address(row) for row in await cursor.fetchall()]


async def enrich_account(conn: Any, row: Any) -> dict[str, Any]:
    account = db.row_to_dict(row)
    assert account is not None
    account["excluded"] = bool(account["excluded"])
    account["archived"] = bool(account["archived"])
    account["crypto_holdings"] = crypto.holdings_from_json(
        account.get("crypto_holdings")
    )
    account["crypto_balance"] = float(account.get("crypto_balance") or 0)
    account["crypto_addresses"] = []
    if account["type"] == "crypto":
        account["crypto_addresses"] = await fetch_crypto_addresses(conn, account["id"])
        account["balance"] = account["crypto_balance"]
    else:
        account["balance"] = await account_balance(
            conn, account["id"], account["initial_balance"]
        )
    # Credit/loan view: signed balance stays the source of truth; owed is the
    # positive amount still due (purchases/drawdowns drive the balance down).
    owed = max(0.0, -float(account["balance"]))
    account["owed"] = owed
    account["credit_limit"] = None
    account["available"] = None
    account["utilization_percent"] = None
    account["linked_debts"] = []
    account["linked_remaining"] = 0.0
    account["display_owed"] = owed
    mode = account.get("credit_mode") or "renouvelable"
    if mode not in ("renouvelable", "differe"):
        mode = "renouvelable"
    account["credit_mode"] = mode if account["type"] == "credit" else "renouvelable"
    account["card_payment_account_name"] = None
    account["card_settle_scheduled"] = False

    if account["type"] == "credit":
        limit = account.get("max_balance")
        if limit is not None and float(limit) > 0:
            limit = float(limit)
            account["credit_limit"] = limit
            account["available"] = limit - owed
            account["utilization_percent"] = round(
                min(100.0, owed / limit * 100) if limit else 0.0, 1
            )
        pay_id = account.get("card_payment_account_id")
        if pay_id is not None:
            cursor = await conn.execute(
                "SELECT name FROM accounts WHERE id = ?", (pay_id,)
            )
            pay_row = await cursor.fetchone()
            if pay_row is not None:
                account["card_payment_account_name"] = pay_row["name"]
        if mode == "differe":
            cursor = await conn.execute(
                """
                SELECT id FROM scheduled_payments
                WHERE active = 1 AND type = 'transfer' AND frequency = 'monthly'
                  AND to_account_id = ?
                ORDER BY id ASC LIMIT 1
                """,
                (account["id"],),
            )
            account["card_settle_scheduled"] = await cursor.fetchone() is not None
        else:
            # Renouvelable: linked debt tracks plafond/mensualité; encours = account owed.
            # Keep the debt even when encours is 0 (Planifier / terms still apply).
            cursor = await conn.execute(
                """
                SELECT *
                FROM debts
                WHERE account_id = ?
                ORDER BY id ASC
                """,
                (account["id"],),
            )
            linked = []
            for debt in await cursor.fetchall():
                debt_row = dict(debt)
                debt_row["remaining_amount"] = owed
                if limit is not None:
                    debt_row["original_amount"] = limit
                shaped = await shape_debt(conn, debt_row, include_schedule=True)
                shaped["remaining_amount"] = owed
                if limit is not None:
                    shaped["original_amount"] = limit
                linked.append(shaped)
            account["linked_debts"] = linked
            account["linked_remaining"] = owed if linked else 0.0
    elif account["type"] == "pret":
        cursor = await conn.execute(
            """
            SELECT *
            FROM debts
            WHERE account_id = ? AND remaining_amount > 0
            ORDER BY name COLLATE NOCASE ASC, id ASC
            """,
            (account["id"],),
        )
        linked = []
        linked_remaining = 0.0
        for debt in await cursor.fetchall():
            shaped = await shape_debt(conn, debt, include_schedule=True)
            linked_remaining += float(shaped["remaining_amount"])
            linked.append(shaped)
        account["linked_debts"] = linked
        account["linked_remaining"] = linked_remaining
        if linked:
            account["display_owed"] = linked_remaining
    return account


async def fetch_accounts(conn: Any) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        "SELECT * FROM accounts ORDER BY name COLLATE NOCASE ASC"
    )
    rows = await cursor.fetchall()
    return [await enrich_account(conn, row) for row in rows]


@app.get("/api/accounts")
async def list_accounts() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        return await fetch_accounts(conn)


async def insert_linked_loan_debt(
    conn: Any,
    *,
    account_id: int,
    name: str,
    currency: str,
    principal: float,
    counterparty: str,
    due_date: str | None,
    annual_rate: float | None = None,
    duration_months: int | None = None,
    insurance_monthly: float | None = None,
    monthly_payment: float | None = None,
    first_payment: float | None = None,
    start_date: str | None = None,
    payment_account_id: int | None = None,
) -> None:
    rate, mensualite = loan_schedule.resolve_terms(
        principal=principal,
        months=duration_months,
        monthly_payment_ttc=monthly_payment,
        insurance_monthly=insurance_monthly,
        annual_rate_percent=annual_rate,
    )
    await conn.execute(
        """
        INSERT INTO debts
            (name, direction, counterparty, currency, original_amount,
             remaining_amount, account_id, due_date, annual_rate,
             duration_months, insurance_monthly, start_date, payment_account_id,
             monthly_payment, first_payment)
        VALUES (?, 'i_owe', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            counterparty,
            currency,
            principal,
            principal,
            account_id,
            due_date,
            rate,
            duration_months,
            insurance_monthly,
            start_date,
            payment_account_id,
            mensualite,
            first_payment,
        ),
    )


async def insert_linked_revolving_debt(
    conn: Any,
    *,
    account_id: int,
    name: str,
    currency: str,
    plafond: float,
    encours: float,
    annual_rate: float | None = None,
    insurance_monthly: float | None = None,
    monthly_payment: float | None = None,
    first_payment: float | None = None,
    start_date: str | None = None,
    payment_account_id: int | None = None,
) -> None:
    """Linked debt for crédit renouvelable: original = plafond, remaining = encours."""
    await conn.execute(
        """
        INSERT INTO debts
            (name, direction, counterparty, currency, original_amount,
             remaining_amount, account_id, due_date, annual_rate,
             duration_months, insurance_monthly, start_date, payment_account_id,
             monthly_payment, first_payment)
        VALUES (?, 'i_owe', '', ?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?, ?, ?)
        """,
        (
            name,
            currency,
            plafond,
            max(0.0, encours),
            account_id,
            annual_rate,
            insurance_monthly,
            start_date,
            payment_account_id,
            monthly_payment,
            first_payment,
        ),
    )


async def sync_linked_revolving_debt(
    conn: Any,
    *,
    account_id: int,
    name: str,
    currency: str,
    plafond: float | None,
    encours: float,
    annual_rate: float | None = None,
    annual_rate_set: bool = False,
    insurance_monthly: float | None = None,
    insurance_monthly_set: bool = False,
    monthly_payment: float | None = None,
    monthly_payment_set: bool = False,
    first_payment: float | None = None,
    first_payment_set: bool = False,
    start_date: str | None = None,
    start_date_set: bool = False,
    payment_account_id: int | None = None,
    payment_account_id_set: bool = False,
) -> None:
    cursor = await conn.execute(
        """
        SELECT id, original_amount, annual_rate, insurance_monthly, monthly_payment,
               first_payment, start_date, payment_account_id
        FROM debts
        WHERE account_id = ?
        ORDER BY id ASC
        """,
        (account_id,),
    )
    debts = await cursor.fetchall()
    if not debts:
        if plafond is None or monthly_payment is None:
            return
        await insert_linked_revolving_debt(
            conn,
            account_id=account_id,
            name=name,
            currency=currency,
            plafond=float(plafond),
            encours=encours,
            annual_rate=annual_rate,
            insurance_monthly=insurance_monthly,
            monthly_payment=monthly_payment,
            first_payment=first_payment,
            start_date=start_date,
            payment_account_id=payment_account_id,
        )
        return
    if len(debts) != 1:
        return
    debt = debts[0]
    original = float(plafond) if plafond is not None else float(debt["original_amount"])
    rate = annual_rate if annual_rate_set else debt["annual_rate"]
    insurance = (
        insurance_monthly if insurance_monthly_set else debt["insurance_monthly"]
    )
    mensualite = monthly_payment if monthly_payment_set else debt["monthly_payment"]
    first = first_payment if first_payment_set else debt["first_payment"]
    start = start_date if start_date_set else debt["start_date"]
    pay_account = (
        payment_account_id if payment_account_id_set else debt["payment_account_id"]
    )
    await conn.execute(
        """
        UPDATE debts
        SET name = ?, currency = ?, original_amount = ?, remaining_amount = ?,
            annual_rate = ?, duration_months = NULL, insurance_monthly = ?,
            start_date = ?, payment_account_id = ?, monthly_payment = ?,
            first_payment = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            name,
            currency,
            original,
            max(0.0, encours),
            rate,
            insurance,
            start,
            pay_account,
            mensualite,
            first,
            debt["id"],
        ),
    )


async def sync_single_linked_loan_debt(
    conn: Any,
    *,
    account_id: int,
    name: str,
    currency: str,
    principal: float | None,
    counterparty: str | None,
    due_date: str | None,
    due_date_set: bool,
    annual_rate: float | None = None,
    annual_rate_set: bool = False,
    duration_months: int | None = None,
    duration_months_set: bool = False,
    insurance_monthly: float | None = None,
    insurance_monthly_set: bool = False,
    monthly_payment: float | None = None,
    monthly_payment_set: bool = False,
    first_payment: float | None = None,
    first_payment_set: bool = False,
    start_date: str | None = None,
    start_date_set: bool = False,
    payment_account_id: int | None = None,
    payment_account_id_set: bool = False,
) -> None:
    """Update the unique open linked debt when the loan account is edited."""
    cursor = await conn.execute(
        """
        SELECT id, remaining_amount, original_amount, counterparty, due_date,
               annual_rate, duration_months, insurance_monthly, start_date,
               payment_account_id, monthly_payment, first_payment
        FROM debts
        WHERE account_id = ? AND remaining_amount > 0
        ORDER BY id ASC
        """,
        (account_id,),
    )
    debts = await cursor.fetchall()
    if len(debts) != 1:
        return
    debt = debts[0]
    original = float(principal) if principal is not None else float(debt["original_amount"])
    remaining = float(debt["remaining_amount"])
    if principal is not None:
        # Keep the same repaid amount when the principal is adjusted.
        paid = max(0.0, float(debt["original_amount"]) - remaining)
        remaining = max(0.0, original - paid)
    party = (
        counterparty
        if counterparty is not None
        else debt["counterparty"]
    )
    due = due_date if due_date_set else debt["due_date"]
    rate = annual_rate if annual_rate_set else debt["annual_rate"]
    duration = duration_months if duration_months_set else debt["duration_months"]
    insurance = (
        insurance_monthly if insurance_monthly_set else debt["insurance_monthly"]
    )
    mensualite = monthly_payment if monthly_payment_set else debt["monthly_payment"]
    first = first_payment if first_payment_set else debt["first_payment"]
    start = start_date if start_date_set else debt["start_date"]
    pay_account = (
        payment_account_id if payment_account_id_set else debt["payment_account_id"]
    )
    if due_date_set is False and start_date_set and duration_months_set and start and duration:
        due = loan_schedule.due_date_from_start(start, int(duration))
    rate, mensualite = loan_schedule.resolve_terms(
        principal=original,
        months=int(duration) if duration is not None else None,
        monthly_payment_ttc=float(mensualite) if mensualite is not None else None,
        insurance_monthly=float(insurance) if insurance is not None else None,
        annual_rate_percent=float(rate) if rate is not None else None,
    )
    await conn.execute(
        """
        UPDATE debts
        SET name = ?, counterparty = ?, currency = ?, original_amount = ?,
            remaining_amount = ?, due_date = ?, annual_rate = ?,
            duration_months = ?, insurance_monthly = ?, start_date = ?,
            payment_account_id = ?, monthly_payment = ?, first_payment = ?,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            name,
            party,
            currency,
            original,
            remaining,
            due,
            rate,
            duration,
            insurance,
            start,
            pay_account,
            mensualite,
            first,
            debt["id"],
        ),
    )


@app.post("/api/accounts", status_code=201)
async def create_account(payload: AccountCreate) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            """
            INSERT INTO accounts
                (name, bank_name, type, currency, initial_balance, overdraft_limit,
                 max_balance, excluded, archived, color, notes,
                 credit_mode, card_payment_account_id, card_settle_day,
                 crypto_chain, crypto_address, crypto_holdings, crypto_balance)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.bank_name.strip(),
                payload.type,
                payload.currency.strip().upper(),
                payload.initial_balance,
                payload.overdraft_limit,
                payload.max_balance,
                int(payload.excluded),
                int(payload.archived),
                payload.color,
                payload.notes.strip(),
                payload.credit_mode if payload.type == "credit" else "renouvelable",
                payload.card_payment_account_id if payload.type == "credit" else None,
                payload.card_settle_day if payload.type == "credit" else None,
                None,
                None,
                "[]",
                0.0,
            ),
        )
        account_id = cursor.lastrowid
        if payload.type == "credit" and payload.card_payment_account_id is not None:
            await get_account_row(
                conn, payload.card_payment_account_id, "Compte de prélèvement introuvable"
            )
        if (
            payload.type == "credit"
            and payload.credit_mode == "renouvelable"
            and payload.max_balance is not None
            and payload.loan_monthly_payment is not None
        ):
            encours = max(0.0, -float(payload.initial_balance))
            await insert_linked_revolving_debt(
                conn,
                account_id=account_id,
                name=payload.name.strip(),
                currency=payload.currency.strip().upper(),
                plafond=float(payload.max_balance),
                encours=encours,
                annual_rate=payload.loan_annual_rate,
                insurance_monthly=payload.loan_insurance_monthly,
                monthly_payment=payload.loan_monthly_payment,
                first_payment=payload.loan_first_payment,
                start_date=payload.loan_start_date,
                payment_account_id=payload.card_payment_account_id,
            )
        if payload.type == "pret" and payload.loan_principal is not None:
            payment_account_id = payload.loan_payment_account_id
            if payment_account_id is not None:
                await get_account_row(
                    conn, payment_account_id, "Compte de prélèvement introuvable"
                )
            start_date = payload.loan_start_date or date_type.today().isoformat()
            await insert_linked_loan_debt(
                conn,
                account_id=account_id,
                name=payload.name.strip(),
                currency=payload.currency.strip().upper(),
                principal=float(payload.loan_principal),
                counterparty=payload.loan_counterparty,
                due_date=payload.loan_due_date,
                annual_rate=payload.loan_annual_rate,
                duration_months=payload.loan_duration_months,
                insurance_monthly=payload.loan_insurance_monthly,
                monthly_payment=payload.loan_monthly_payment,
                first_payment=payload.loan_first_payment,
                start_date=start_date
                if payload.loan_duration_months or payload.loan_monthly_payment
                else payload.loan_start_date,
                payment_account_id=payment_account_id,
            )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        )
        row = await cursor.fetchone()
        return await enrich_account(conn, row)


async def require_crypto_account(conn: Any, account_id: int) -> Any:
    cursor = await conn.execute(
        "SELECT * FROM accounts WHERE id = ?", (account_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Compte introuvable")
    if row["type"] != "crypto":
        raise HTTPException(
            status_code=400, detail="Ce compte n’est pas un portefeuille crypto"
        )
    return row


async def recompute_crypto_portfolio(conn: Any, account_id: int) -> None:
    """Aggregate address caches onto the parent crypto account."""
    cursor = await conn.execute(
        """
        SELECT holdings, balance, synced_at
        FROM crypto_addresses
        WHERE account_id = ?
        ORDER BY id ASC
        """,
        (account_id,),
    )
    rows = await cursor.fetchall()
    holdings_lists = [crypto.holdings_from_json(row["holdings"]) for row in rows]
    merged, total = crypto.aggregate_holdings(holdings_lists)
    synced_at = None
    for row in rows:
        stamp = row["synced_at"]
        if stamp and (synced_at is None or stamp > synced_at):
            synced_at = stamp
    await conn.execute(
        """
        UPDATE accounts
        SET crypto_holdings = ?, crypto_balance = ?, crypto_synced_at = ?,
            crypto_chain = NULL, crypto_address = NULL,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (crypto.holdings_to_json(merged), float(total), synced_at, account_id),
    )


async def apply_crypto_refresh(conn: Any, account_id: int) -> dict[str, Any]:
    """Fetch on-chain balances for every address and refresh the portfolio cache."""
    account = await require_crypto_account(conn, account_id)
    cursor = await conn.execute(
        """
        SELECT * FROM crypto_addresses
        WHERE account_id = ?
        ORDER BY id ASC
        """,
        (account_id,),
    )
    addresses = await cursor.fetchall()
    if not addresses:
        await conn.execute(
            """
            UPDATE accounts
            SET crypto_holdings = '[]', crypto_balance = 0, crypto_synced_at = NULL,
                crypto_chain = NULL, crypto_address = NULL,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (account_id,),
        )
        cursor = await conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        )
        return await enrich_account(conn, await cursor.fetchone())

    currency = account["currency"] or "EUR"
    errors: list[str] = []
    for row in addresses:
        try:
            snapshot = await asyncio.to_thread(
                crypto.fetch_holdings,
                row["chain"],
                row["address"],
                currency,
            )
        except crypto.CryptoError as exc:
            errors.append(f"{row['chain']}: {exc}")
            continue
        synced_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        await conn.execute(
            """
            UPDATE crypto_addresses
            SET chain = ?, address = ?, holdings = ?, balance = ?, synced_at = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                snapshot["chain"],
                snapshot["address"],
                crypto.holdings_to_json(snapshot["holdings"]),
                float(snapshot["fiat_balance"]),
                synced_at,
                row["id"],
            ),
        )
    await recompute_crypto_portfolio(conn, account_id)
    if errors and len(errors) == len(addresses):
        raise HTTPException(
            status_code=502,
            detail="Actualisation impossible : " + " · ".join(errors[:3]),
        )
    cursor = await conn.execute(
        "SELECT * FROM accounts WHERE id = ?", (account_id,)
    )
    return await enrich_account(conn, await cursor.fetchone())


@app.get("/api/accounts/{account_id}")
async def get_account(account_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Compte introuvable")
        return await enrich_account(conn, row)


@app.post("/api/accounts/{account_id}/crypto/refresh")
async def refresh_crypto_account(account_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        account = await apply_crypto_refresh(conn, account_id)
        await conn.commit()
        return account


@app.post("/api/accounts/{account_id}/crypto/addresses", status_code=201)
async def create_crypto_address(
    account_id: int, payload: CryptoAddressIn
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        account = await require_crypto_account(conn, account_id)
        try:
            chain = crypto.normalize_chain(payload.chain)
            address = crypto.validate_address(chain, payload.address)
        except crypto.CryptoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            cursor = await conn.execute(
                """
                INSERT INTO crypto_addresses
                    (account_id, label, chain, address, holdings, balance)
                VALUES (?, ?, ?, ?, '[]', 0)
                """,
                (account_id, payload.label, chain, address),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=400,
                detail="Cette adresse est déjà dans le portefeuille",
            ) from exc
        address_id = cursor.lastrowid
        try:
            snapshot = await asyncio.to_thread(
                crypto.fetch_holdings,
                chain,
                address,
                account["currency"] or "EUR",
            )
            synced_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            await conn.execute(
                """
                UPDATE crypto_addresses
                SET holdings = ?, balance = ?, synced_at = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    crypto.holdings_to_json(snapshot["holdings"]),
                    float(snapshot["fiat_balance"]),
                    synced_at,
                    address_id,
                ),
            )
        except crypto.CryptoError:
            # Address is kept even if the first sync fails.
            pass
        await recompute_crypto_portfolio(conn, account_id)
        await conn.commit()
        cursor = await conn.execute(
            "SELECT * FROM crypto_addresses WHERE id = ?", (address_id,)
        )
        return shape_crypto_address(await cursor.fetchone())


@app.put("/api/accounts/{account_id}/crypto/addresses/{address_id}")
async def update_crypto_address(
    account_id: int, address_id: int, payload: CryptoAddressUpdate
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        account = await require_crypto_account(conn, account_id)
        cursor = await conn.execute(
            """
            SELECT * FROM crypto_addresses
            WHERE id = ? AND account_id = ?
            """,
            (address_id, account_id),
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Adresse introuvable")
        data = dict(row)
        raw = payload.model_dump(exclude_unset=True)
        if "label" in raw and raw["label"] is not None:
            data["label"] = raw["label"]
        if "chain" in raw and raw["chain"] is not None:
            data["chain"] = raw["chain"]
        if "address" in raw and raw["address"] is not None:
            data["address"] = raw["address"].strip()
        try:
            data["chain"] = crypto.normalize_chain(data["chain"])
            data["address"] = crypto.validate_address(data["chain"], data["address"])
        except crypto.CryptoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        chain_changed = data["chain"] != row["chain"] or data["address"] != row["address"]
        try:
            await conn.execute(
                """
                UPDATE crypto_addresses
                SET label = ?, chain = ?, address = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (data["label"], data["chain"], data["address"], address_id),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=400,
                detail="Cette adresse est déjà dans le portefeuille",
            ) from exc
        if chain_changed:
            try:
                snapshot = await asyncio.to_thread(
                    crypto.fetch_holdings,
                    data["chain"],
                    data["address"],
                    account["currency"] or "EUR",
                )
                synced_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                await conn.execute(
                    """
                    UPDATE crypto_addresses
                    SET holdings = ?, balance = ?, synced_at = ?,
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (
                        crypto.holdings_to_json(snapshot["holdings"]),
                        float(snapshot["fiat_balance"]),
                        synced_at,
                        address_id,
                    ),
                )
            except crypto.CryptoError:
                await conn.execute(
                    """
                    UPDATE crypto_addresses
                    SET holdings = '[]', balance = 0, synced_at = NULL,
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (address_id,),
                )
            await recompute_crypto_portfolio(conn, account_id)
        await conn.commit()
        cursor = await conn.execute(
            "SELECT * FROM crypto_addresses WHERE id = ?", (address_id,)
        )
        return shape_crypto_address(await cursor.fetchone())


@app.delete(
    "/api/accounts/{account_id}/crypto/addresses/{address_id}",
    status_code=204,
)
async def delete_crypto_address(account_id: int, address_id: int) -> Response:
    async with db.get_connection() as conn:
        await require_crypto_account(conn, account_id)
        cursor = await conn.execute(
            """
            DELETE FROM crypto_addresses
            WHERE id = ? AND account_id = ?
            """,
            (address_id, account_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Adresse introuvable")
        await recompute_crypto_portfolio(conn, account_id)
        await conn.commit()
        return Response(status_code=204)


class SetupScheduledItem(BaseModel):
    name: Name120
    type: Literal["expense", "income"]
    amount: float = Field(gt=0)
    start_date: str = Field(pattern=DATE_PATTERN)
    category_id: int | None = None

    @field_validator("start_date")
    @classmethod
    def _valid_start(cls, value: str) -> str:
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value


class SetupScheduledIn(BaseModel):
    items: list[SetupScheduledItem] = Field(default_factory=list, max_length=40)


class SetupCategoryAssignment(BaseModel):
    category_id: int
    transaction_ids: list[int] = Field(min_length=1, max_length=500)


class SetupCategoriesIn(BaseModel):
    assignments: list[SetupCategoryAssignment] = Field(
        default_factory=list, max_length=50
    )


async def _load_account_tx_rows(conn: Any, account_id: int) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        """
        SELECT id, date, amount, description, category_id, transfer_id
        FROM transactions
        WHERE account_id = ?
        ORDER BY date ASC, id ASC
        """,
        (account_id,),
    )
    return [dict(row) for row in await cursor.fetchall()]


@app.post("/api/accounts/{account_id}/analyze/recurring")
async def analyze_account_recurring(account_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await get_account_row(conn, account_id, "Compte introuvable")
        rows = await _load_account_tx_rows(conn, account_id)
        candidates = setup_analyze.analyze_recurring_payments(rows)
        return {"account_id": account_id, "candidates": candidates}


@app.post("/api/accounts/{account_id}/setup/scheduled", status_code=201)
async def setup_account_scheduled(
    account_id: int, payload: SetupScheduledIn
) -> dict[str, Any]:
    created: list[dict[str, Any]] = []
    async with db.get_connection() as conn:
        await get_account_row(conn, account_id, "Compte introuvable")
        for item in payload.items:
            scheduled = ScheduledIn(
                name=item.name,
                type=item.type,
                account_id=account_id,
                amount=item.amount,
                category_id=item.category_id,
                frequency="monthly",
                interval_count=1,
                start_date=item.start_date,
                active=True,
            )
            schedule = normalise_schedule(scheduled)
            label_ids = await validate_transaction_payload(
                conn, scheduled_as_transaction(scheduled, scheduled.start_date)
            )
            cursor = await conn.execute(
                """
                INSERT INTO scheduled_payments
                    (name, type, account_id, to_account_id, amount, category_id,
                     frequency, interval_count, start_date, end_date, max_occurrences,
                     active, debt_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scheduled.name,
                    scheduled.type,
                    account_id,
                    None,
                    scheduled.amount,
                    scheduled.category_id,
                    scheduled.frequency,
                    schedule["interval_count"],
                    scheduled.start_date,
                    schedule["end_date"],
                    schedule["max_occurrences"],
                    1,
                    None,
                ),
            )
            payment_id = cursor.lastrowid
            await save_scheduled_labels(conn, payment_id, label_ids)
            created.append(await fetch_scheduled(conn, payment_id))
        await conn.commit()
    return {"created": len(created), "payments": created}


@app.post("/api/accounts/{account_id}/analyze/categories")
async def analyze_account_categories(account_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await get_account_row(conn, account_id, "Compte introuvable")
        rows = await _load_account_tx_rows(conn, account_id)
        cursor = await conn.execute(
            """
            SELECT description, category_id, amount
            FROM transactions
            WHERE transfer_id IS NULL AND category_id IS NOT NULL
              AND description IS NOT NULL AND TRIM(description) != ''
            """
        )
        global_votes: dict[str, dict[int, int]] = {}
        for row in await cursor.fetchall():
            key = setup_analyze.normalize_description(row["description"]).casefold()
            if len(key) < 3:
                continue
            bucket = global_votes.setdefault(key, {})
            cat = int(row["category_id"])
            bucket[cat] = bucket.get(cat, 0) + 1
        clusters = setup_analyze.analyze_description_categories(
            rows, global_category_votes=global_votes
        )
        return {"account_id": account_id, "clusters": clusters}


@app.post("/api/accounts/{account_id}/setup/categories")
async def setup_account_categories(
    account_id: int, payload: SetupCategoriesIn
) -> dict[str, Any]:
    updated = 0
    async with db.get_connection() as conn:
        await get_account_row(conn, account_id, "Compte introuvable")
        for assignment in payload.assignments:
            category = await fetch_category(conn, assignment.category_id)
            placeholders = ",".join("?" for _ in assignment.transaction_ids)
            cursor = await conn.execute(
                f"""
                SELECT id, amount, transfer_id
                FROM transactions
                WHERE account_id = ? AND id IN ({placeholders})
                """,
                (account_id, *assignment.transaction_ids),
            )
            rows = await cursor.fetchall()
            for row in rows:
                if row["transfer_id"] is not None:
                    continue
                amount = float(row["amount"])
                tx_type = "expense" if amount < 0 else "income"
                if category["type"] != tx_type:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"La catégorie « {category['name']} » "
                            f"ne correspond pas au type {tx_type}"
                        ),
                    )
                await conn.execute(
                    """
                    UPDATE transactions
                    SET category_id = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (assignment.category_id, row["id"]),
                )
                updated += 1
        await conn.commit()
    return {"updated": updated}


async def account_month_totals(
    conn: Any, account_id: int, month: str, start_day: int = 1
) -> dict[str, Any]:
    """Period totals for one account.

    Income / expense / net ignore transfers (cash flow). ``transfer_in`` /
    ``transfer_out`` / ``transfer_net`` and ``balance_delta`` include every
    ledger row so the UI can show the real impact on the account balance.
    """
    start, end = period_bounds(month, start_day)
    cursor = await conn.execute(
        """
        SELECT
          COALESCE(
            SUM(CASE WHEN transfer_id IS NULL AND amount > 0 THEN amount END), 0
          ) AS income,
          COALESCE(
            SUM(CASE WHEN transfer_id IS NULL AND amount < 0 THEN -amount END), 0
          ) AS expense,
          COALESCE(
            SUM(
              CASE
                WHEN transfer_id IS NOT NULL AND amount > 0 THEN amount
              END
            ),
            0
          ) AS transfer_in,
          COALESCE(
            SUM(
              CASE
                WHEN transfer_id IS NOT NULL AND amount < 0 THEN -amount
              END
            ),
            0
          ) AS transfer_out,
          COALESCE(
            SUM(CASE WHEN transfer_id IS NOT NULL THEN amount END), 0
          ) AS transfer_net,
          COALESCE(
            SUM(CASE WHEN amount > 0 THEN amount END), 0
          ) AS inflow,
          COALESCE(
            SUM(CASE WHEN amount < 0 THEN -amount END), 0
          ) AS outflow,
          COALESCE(SUM(amount), 0) AS balance_delta
        FROM transactions
        WHERE account_id = ? AND date >= ? AND date < ?
        """,
        (account_id, start, end),
    )
    totals = await cursor.fetchone()
    income = float(totals["income"])
    expense = float(totals["expense"])
    transfer_in = float(totals["transfer_in"])
    transfer_out = float(totals["transfer_out"])
    transfer_net = float(totals["transfer_net"])
    inflow = float(totals["inflow"])
    outflow = float(totals["outflow"])
    balance_delta = float(totals["balance_delta"])
    return {
        "month": month,
        "income": income,
        "expense": expense,
        "net": income - expense,
        "transfer_in": transfer_in,
        "transfer_out": transfer_out,
        "transfer_net": transfer_net,
        "inflow": inflow,
        "outflow": outflow,
        "balance_delta": balance_delta,
    }


@app.get("/api/accounts/{account_id}/summary")
async def account_summary(
    account_id: int,
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
) -> dict[str, Any]:
    """Income and expenses of one account for a reporting period (transfers excluded)."""
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        month = month or current_period(start_day)
        cursor = await conn.execute(
            "SELECT id FROM accounts WHERE id = ?", (account_id,)
        )
        if await cursor.fetchone() is None:
            raise HTTPException(status_code=404, detail="Compte introuvable")
        current = await account_month_totals(conn, account_id, month, start_day)
        previous = await account_month_totals(
            conn, account_id, previous_month(month), start_day
        )
        return {**current, "previous": previous, "period_start_day": start_day}


ACCOUNT_FORECAST_DAYS = 180


def _spread_amount(
    deltas: dict[str, float], amount: float, start: date_type, end: date_type
) -> None:
    """Distribute ``amount`` evenly across each day in ``[start, end]`` inclusive."""
    if amount == 0 or end < start:
        return
    days = (end - start).days + 1
    daily = amount / days
    day = start
    while day <= end:
        key = day.isoformat()
        deltas[key] = deltas.get(key, 0.0) + daily
        day += timedelta(days=1)


@app.get("/api/accounts/{account_id}/forecast")
async def account_forecast(account_id: int) -> dict[str, Any]:
    """6-month balance projection: scheduled payments plus full budget amounts."""
    today_day = date_type.today()
    today = today_day.isoformat()
    end_day = today_day + timedelta(days=ACCOUNT_FORECAST_DAYS)
    end = end_day.isoformat()
    days = (end_day - today_day).days

    async with db.get_connection() as conn:
        period_day = await auth.get_period_start_day(conn)
        current_month = current_period(period_day, today_day)
        accounts = await fetch_accounts(conn)
        scope, _currencies, currency = select_scope(accounts, account_id, None)
        account = scope[0]
        ids = {account["id"]}
        start_balance = float(account["balance"])

        deltas: dict[str, float] = {}
        incoming = outgoing = 0.0
        count = 0

        cursor = await conn.execute(SCHEDULED_SELECT + " WHERE s.active = 1")
        for row in await cursor.fetchall():
            amount = float(row["amount"])
            net = 0.0
            if row["type"] == "expense" and row["account_id"] in ids:
                net = -amount
            elif row["type"] == "income" and row["account_id"] in ids:
                net = amount
            elif row["type"] == "transfer":
                if row["account_id"] in ids:
                    net -= amount
                if row["to_account_id"] in ids:
                    net += amount
            if net == 0:
                continue
            for _, day in expand_occurrences(row, today, end, today, True):
                key = max(day.isoformat(), today)
                deltas[key] = deltas.get(key, 0.0) + net
                count += 1
                if net > 0:
                    incoming += net
                else:
                    outgoing += -net

        budgets_applied: list[dict[str, Any]] = []
        budget_outgoing = 0.0
        if account["type"] == "courant":
            cursor = await conn.execute(
                "SELECT * FROM budgets ORDER BY name COLLATE NOCASE"
            )
            budget_rows = [
                row
                for row in await cursor.fetchall()
                if row["currency"] == currency
                and row["account_id"] is not None
                and int(row["account_id"]) == account_id
            ]
            end_period = period_for_date(end_day, period_day)
            horizon_months = months_between(current_month, end_period)[:6]

            for brow in budget_rows:
                envelope = max(0.0, float(brow["amount"]))
                if envelope <= 0:
                    continue

                if brow["period_type"] == "custom":
                    if brow["end_date"] < today or brow["start_date"] > end:
                        continue
                    spread_start = max(
                        today_day, date_type.fromisoformat(brow["start_date"])
                    )
                    spread_end = min(
                        end_day, date_type.fromisoformat(brow["end_date"])
                    )
                    if spread_end < spread_start:
                        continue
                    _spread_amount(deltas, -envelope, spread_start, spread_end)
                    budget_outgoing += envelope
                    budgets_applied.append(
                        {
                            "name": brow["name"],
                            "month": brow["start_date"][:7],
                            "amount": round(envelope, 2),
                        }
                    )
                    continue

                for month in horizon_months:
                    month_start = date_type.fromisoformat(
                        period_bounds(month, period_day)[0]
                    )
                    month_end = date_type.fromisoformat(
                        period_last_day(month, period_day)
                    )
                    spread_start = max(today_day, month_start)
                    spread_end = min(end_day, month_end)
                    if spread_end < spread_start:
                        continue
                    _spread_amount(deltas, -envelope, spread_start, spread_end)
                    budget_outgoing += envelope
                    budgets_applied.append(
                        {
                            "name": brow["name"],
                            "month": month,
                            "amount": round(envelope, 2),
                        }
                    )

        series = []
        balance = start_balance
        lowest = start_balance
        day = today_day
        while day <= end_day:
            balance += deltas.get(day.isoformat(), 0.0)
            lowest = min(lowest, balance)
            series.append({"date": day.isoformat(), "balance": round(balance, 2)})
            day += timedelta(days=1)

    return {
        "currency": currency,
        "account_id": account_id,
        "days": days,
        "date_from": today,
        "date_to": end,
        "start_balance": round(start_balance, 2),
        "end_balance": round(balance, 2),
        "min_balance": round(lowest, 2),
        "incoming": round(incoming, 2),
        "outgoing": round(outgoing, 2),
        "budget_outgoing": round(budget_outgoing, 2),
        "budgets_applied": budgets_applied,
        "count": count,
        "series": downsample(series, FORECAST_MAX_POINTS),
    }


@app.put("/api/accounts/{account_id}")
async def update_account(account_id: int, payload: AccountUpdate) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Compte introuvable")

        data = dict(existing)
        raw = payload.model_dump(exclude_unset=True)
        loan_keys = (
            "loan_counterparty",
            "loan_principal",
            "loan_due_date",
            "loan_annual_rate",
            "loan_duration_months",
            "loan_insurance_monthly",
            "loan_monthly_payment",
            "loan_first_payment",
            "loan_start_date",
            "loan_payment_account_id",
        )
        loan_fields = {key: raw.pop(key) for key in loan_keys if key in raw}
        card_keys = ("credit_mode", "card_payment_account_id", "card_settle_day")
        card_fields = {key: raw.pop(key) for key in card_keys if key in raw}
        # Legacy crypto_chain / crypto_address on the account are ignored.
        raw.pop("crypto_chain", None)
        raw.pop("crypto_address", None)
        # Only ``max_balance`` may be explicitly set to null (no cap); for the
        # other fields a null means "leave unchanged".
        updates = {
            key: value
            for key, value in raw.items()
            if value is not None or key == "max_balance"
        }
        for key in ("name", "bank_name", "notes"):
            if key in updates:
                updates[key] = updates[key].strip()
        if "currency" in updates:
            updates["currency"] = updates["currency"].strip().upper()
        for key in ("excluded", "archived"):
            if key in updates:
                updates[key] = int(updates[key])
        if "loan_principal" in loan_fields and loan_fields["loan_principal"] is not None:
            updates["initial_balance"] = -abs(float(loan_fields["loan_principal"]))
        data.update(updates)
        was_crypto = existing["type"] == "crypto"
        if data["type"] == "crypto":
            data["initial_balance"] = 0
            data["credit_mode"] = "renouvelable"
            data["card_payment_account_id"] = None
            data["card_settle_day"] = None
            data["crypto_chain"] = None
            data["crypto_address"] = None
        else:
            data["crypto_chain"] = None
            data["crypto_address"] = None
            data["crypto_holdings"] = "[]"
            data["crypto_balance"] = 0
            data["crypto_synced_at"] = None
            if was_crypto:
                await conn.execute(
                    "DELETE FROM crypto_addresses WHERE account_id = ?",
                    (account_id,),
                )
        if "credit_mode" in card_fields and card_fields["credit_mode"] is not None:
            data["credit_mode"] = card_fields["credit_mode"]
        if "card_payment_account_id" in card_fields:
            data["card_payment_account_id"] = card_fields["card_payment_account_id"]
        if "card_settle_day" in card_fields:
            data["card_settle_day"] = card_fields["card_settle_day"]
        if data["type"] != "credit":
            data["credit_mode"] = "renouvelable"
            data["card_payment_account_id"] = None
            data["card_settle_day"] = None
        elif data.get("credit_mode") == "differe":
            if data.get("card_payment_account_id") is None:
                raise HTTPException(
                    status_code=400, detail="Indiquez le compte de prélèvement"
                )
            if data.get("card_settle_day") is None:
                raise HTTPException(
                    status_code=400, detail="Indiquez le jour de débit (1–28)"
                )
            await get_account_row(
                conn,
                data["card_payment_account_id"],
                "Compte de prélèvement introuvable",
            )
        else:
            data["credit_mode"] = "renouvelable"
            if data.get("max_balance") is None:
                raise HTTPException(
                    status_code=400, detail="Indiquez le plafond de la carte"
                )
            if data.get("card_payment_account_id") is None:
                raise HTTPException(
                    status_code=400, detail="Indiquez le compte de prélèvement"
                )
            await get_account_row(
                conn,
                data["card_payment_account_id"],
                "Compte de prélèvement introuvable",
            )
            monthly = loan_fields.get("loan_monthly_payment")
            if "loan_monthly_payment" not in loan_fields:
                cursor = await conn.execute(
                    """
                    SELECT monthly_payment FROM debts
                    WHERE account_id = ? ORDER BY id ASC LIMIT 1
                    """,
                    (account_id,),
                )
                existing_debt = await cursor.fetchone()
                monthly = (
                    existing_debt["monthly_payment"] if existing_debt else None
                )
            if monthly is None:
                raise HTTPException(
                    status_code=400, detail="Indiquez la mensualité"
                )
            start = loan_fields.get("loan_start_date")
            if "loan_start_date" not in loan_fields:
                cursor = await conn.execute(
                    """
                    SELECT start_date FROM debts
                    WHERE account_id = ? ORDER BY id ASC LIMIT 1
                    """,
                    (account_id,),
                )
                existing_debt = await cursor.fetchone()
                start = existing_debt["start_date"] if existing_debt else None
            if not start:
                raise HTTPException(
                    status_code=400, detail="Indiquez la 1ʳᵉ échéance"
                )
            if data.get("card_settle_day") is None:
                day = int(str(start).split("-")[2])
                data["card_settle_day"] = min(28, max(1, day))

        holdings_raw = data.get("crypto_holdings")
        if not isinstance(holdings_raw, str):
            holdings_raw = crypto.holdings_to_json(
                holdings_raw if isinstance(holdings_raw, list) else []
            )
        await conn.execute(
            """
            UPDATE accounts
            SET name = ?, bank_name = ?, type = ?, currency = ?, initial_balance = ?,
                overdraft_limit = ?, max_balance = ?, excluded = ?, archived = ?,
                color = ?, notes = ?, credit_mode = ?, card_payment_account_id = ?,
                card_settle_day = ?, crypto_chain = ?, crypto_address = ?,
                crypto_holdings = ?, crypto_balance = ?, crypto_synced_at = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                data["name"],
                data["bank_name"],
                data["type"],
                data["currency"],
                data["initial_balance"],
                data["overdraft_limit"],
                data["max_balance"],
                data["excluded"],
                data["archived"],
                data["color"],
                data["notes"],
                data.get("credit_mode") or "renouvelable",
                data.get("card_payment_account_id"),
                data.get("card_settle_day"),
                data.get("crypto_chain"),
                data.get("crypto_address"),
                holdings_raw,
                float(data.get("crypto_balance") or 0),
                data.get("crypto_synced_at"),
                account_id,
            ),
        )
        if data["type"] == "pret" and loan_fields:
            if (
                "loan_payment_account_id" in loan_fields
                and loan_fields["loan_payment_account_id"] is not None
            ):
                await get_account_row(
                    conn,
                    loan_fields["loan_payment_account_id"],
                    "Compte de prélèvement introuvable",
                )
            await sync_single_linked_loan_debt(
                conn,
                account_id=account_id,
                name=data["name"],
                currency=data["currency"],
                principal=loan_fields.get("loan_principal"),
                counterparty=loan_fields.get("loan_counterparty"),
                due_date=loan_fields.get("loan_due_date"),
                due_date_set="loan_due_date" in loan_fields,
                annual_rate=loan_fields.get("loan_annual_rate"),
                annual_rate_set="loan_annual_rate" in loan_fields,
                duration_months=loan_fields.get("loan_duration_months"),
                duration_months_set="loan_duration_months" in loan_fields,
                insurance_monthly=loan_fields.get("loan_insurance_monthly"),
                insurance_monthly_set="loan_insurance_monthly" in loan_fields,
                monthly_payment=loan_fields.get("loan_monthly_payment"),
                monthly_payment_set="loan_monthly_payment" in loan_fields,
                first_payment=loan_fields.get("loan_first_payment"),
                first_payment_set="loan_first_payment" in loan_fields,
                start_date=loan_fields.get("loan_start_date"),
                start_date_set="loan_start_date" in loan_fields,
                payment_account_id=loan_fields.get("loan_payment_account_id"),
                payment_account_id_set="loan_payment_account_id" in loan_fields,
            )
        if (
            data["type"] == "credit"
            and data.get("credit_mode") == "renouvelable"
            and (loan_fields or "card_payment_account_id" in card_fields or "max_balance" in updates)
        ):
            balance = await account_balance(
                conn, account_id, data["initial_balance"]
            )
            encours = max(0.0, -float(balance))
            await sync_linked_revolving_debt(
                conn,
                account_id=account_id,
                name=data["name"],
                currency=data["currency"],
                plafond=float(data["max_balance"]) if data.get("max_balance") is not None else None,
                encours=encours,
                annual_rate=loan_fields.get("loan_annual_rate"),
                annual_rate_set="loan_annual_rate" in loan_fields,
                insurance_monthly=loan_fields.get("loan_insurance_monthly"),
                insurance_monthly_set="loan_insurance_monthly" in loan_fields,
                monthly_payment=loan_fields.get("loan_monthly_payment"),
                monthly_payment_set="loan_monthly_payment" in loan_fields,
                first_payment=loan_fields.get("loan_first_payment"),
                first_payment_set="loan_first_payment" in loan_fields,
                start_date=loan_fields.get("loan_start_date"),
                start_date_set="loan_start_date" in loan_fields,
                payment_account_id=data.get("card_payment_account_id"),
                payment_account_id_set=(
                    "card_payment_account_id" in card_fields
                    or data.get("card_payment_account_id") is not None
                ),
            )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        )
        row = await cursor.fetchone()
        return await enrich_account(conn, row)


@app.delete(
    "/api/accounts/{account_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_account(account_id: int) -> Response:
    async with db.get_connection() as conn:
        # The other leg of a transfer survives as a plain income/expense so that
        # the balance of the remaining account is preserved.
        await conn.execute(
            """
            UPDATE transactions SET transfer_id = NULL
            WHERE account_id <> ?
              AND transfer_id IN (
                  SELECT transfer_id FROM transactions
                  WHERE account_id = ? AND transfer_id IS NOT NULL
              )
            """,
            (account_id, account_id),
        )
        cursor = await conn.execute(
            "DELETE FROM accounts WHERE id = ?", (account_id,)
        )
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Compte introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #

CATEGORY_SELECT = """
SELECT c.id, c.name, c.type, c.color, c.parent_id,
       p.name AS parent_name,
       (SELECT COUNT(*) FROM transactions t WHERE t.category_id = c.id) AS usage_count,
       (SELECT COUNT(*) FROM categories k WHERE k.parent_id = c.id) AS children_count
FROM categories c
LEFT JOIN categories p ON p.id = c.parent_id
"""


async def fetch_category(conn: Any, category_id: int) -> dict[str, Any]:
    cursor = await conn.execute(CATEGORY_SELECT + " WHERE c.id = ?", (category_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    result = db.row_to_dict(row)
    assert result is not None
    return result


async def validate_category_payload(
    conn: Any, payload: CategoryIn, category_id: int | None
) -> None:
    if payload.parent_id is None:
        return
    if category_id is not None and payload.parent_id == category_id:
        raise HTTPException(
            status_code=400, detail="Une catégorie ne peut pas être sa propre parente"
        )
    cursor = await conn.execute(
        "SELECT id, type, parent_id FROM categories WHERE id = ?",
        (payload.parent_id,),
    )
    parent = await cursor.fetchone()
    if parent is None:
        raise HTTPException(status_code=400, detail="Catégorie parente introuvable")
    if parent["parent_id"] is not None:
        raise HTTPException(
            status_code=400,
            detail="Les sous-catégories ne peuvent pas avoir de sous-catégories",
        )
    if parent["type"] != payload.type:
        raise HTTPException(
            status_code=400,
            detail="La catégorie parente doit être du même type",
        )
    if category_id is not None:
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM categories WHERE parent_id = ?", (category_id,)
        )
        if (await cursor.fetchone())["n"]:
            raise HTTPException(
                status_code=400,
                detail="Une catégorie qui a des sous-catégories ne peut pas devenir une sous-catégorie",
            )


@app.get("/api/categories")
async def list_categories(
    type: Literal["expense", "income"] | None = None,
) -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        query = CATEGORY_SELECT
        params: tuple[Any, ...] = ()
        if type:
            query += " WHERE c.type = ?"
            params = (type,)
        query += " ORDER BY c.type ASC, c.name COLLATE NOCASE ASC"
        cursor = await conn.execute(query, params)
        return [db.row_to_dict(row) for row in await cursor.fetchall()]  # type: ignore[misc]


@app.post("/api/categories", status_code=201)
async def create_category(payload: CategoryIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await validate_category_payload(conn, payload, None)
        try:
            cursor = await conn.execute(
                "INSERT INTO categories (name, type, color, parent_id) VALUES (?, ?, ?, ?)",
                (payload.name, payload.type, payload.color, payload.parent_id),
            )
            await conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Une catégorie du même nom existe déjà"
            ) from exc
        return await fetch_category(conn, cursor.lastrowid)


@app.put("/api/categories/{category_id}")
async def update_category(category_id: int, payload: CategoryIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        existing = await fetch_category(conn, category_id)
        if payload.type != existing["type"] and (
            existing["usage_count"] or existing["children_count"]
        ):
            raise HTTPException(
                status_code=400,
                detail="Le type ne peut pas être modifié : la catégorie est utilisée ou a des sous-catégories",
            )
        await validate_category_payload(conn, payload, category_id)
        try:
            await conn.execute(
                "UPDATE categories SET name = ?, type = ?, color = ?, parent_id = ? WHERE id = ?",
                (payload.name, payload.type, payload.color, payload.parent_id, category_id),
            )
            await conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Une catégorie du même nom existe déjà"
            ) from exc
        return await fetch_category(conn, category_id)


@app.delete(
    "/api/categories/{category_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_category(category_id: int) -> Response:
    async with db.get_connection() as conn:
        try:
            cursor = await conn.execute(
                "DELETE FROM categories WHERE id = ?", (category_id,)
            )
            await conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="Impossible de supprimer : une sous-catégorie porte le même nom qu'une catégorie existante",
            ) from exc
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Catégorie introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Labels
# --------------------------------------------------------------------------- #

LABEL_SELECT = """
SELECT l.id, l.name, l.color,
       (SELECT COUNT(*) FROM transaction_labels tl WHERE tl.label_id = l.id) AS usage_count
FROM labels l
"""


async def fetch_label(conn: Any, label_id: int) -> dict[str, Any]:
    cursor = await conn.execute(LABEL_SELECT + " WHERE l.id = ?", (label_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Étiquette introuvable")
    result = db.row_to_dict(row)
    assert result is not None
    return result


@app.get("/api/labels")
async def list_labels() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(LABEL_SELECT + " ORDER BY l.name COLLATE NOCASE ASC")
        return [db.row_to_dict(row) for row in await cursor.fetchall()]  # type: ignore[misc]


@app.post("/api/labels", status_code=201)
async def create_label(payload: LabelIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        try:
            cursor = await conn.execute(
                "INSERT INTO labels (name, color) VALUES (?, ?)",
                (payload.name, payload.color),
            )
            await conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Une étiquette du même nom existe déjà"
            ) from exc
        return await fetch_label(conn, cursor.lastrowid)


@app.put("/api/labels/{label_id}")
async def update_label(label_id: int, payload: LabelIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await fetch_label(conn, label_id)
        try:
            await conn.execute(
                "UPDATE labels SET name = ?, color = ? WHERE id = ?",
                (payload.name, payload.color, label_id),
            )
            await conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Une étiquette du même nom existe déjà"
            ) from exc
        return await fetch_label(conn, label_id)


@app.delete(
    "/api/labels/{label_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_label(label_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute("DELETE FROM labels WHERE id = ?", (label_id,))
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Étiquette introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Transactions
# --------------------------------------------------------------------------- #

TRANSACTION_SELECT = """
SELECT t.id, t.account_id, t.amount, t.description, t.notes, t.date, t.category_id,
       t.transfer_id, t.reconciled, t.scheduled_payment_id,
       t.created_at, t.updated_at,
       a.name AS account_name, a.currency AS account_currency,
       c.name AS category_name, c.color AS category_color,
       pc.name AS category_parent_name,
       peer.account_id AS peer_account_id, pa.name AS peer_account_name,
       sp.name AS scheduled_name
FROM transactions t
JOIN accounts a ON a.id = t.account_id
LEFT JOIN categories c ON c.id = t.category_id
LEFT JOIN categories pc ON pc.id = c.parent_id
LEFT JOIN transactions peer
       ON t.transfer_id IS NOT NULL
      AND peer.transfer_id = t.transfer_id
      AND peer.id <> t.id
LEFT JOIN accounts pa ON pa.id = peer.account_id
LEFT JOIN scheduled_payments sp ON sp.id = t.scheduled_payment_id
"""

TRANSACTION_COUNT = """
SELECT COUNT(*) AS n
FROM transactions t
JOIN accounts a ON a.id = t.account_id
LEFT JOIN categories c ON c.id = t.category_id
"""


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_transaction_filters(
    *,
    account_id: int | None,
    type: str | None,
    category_id: int | None,
    label_id: int | None,
    q: str | None,
    date_from: str | None,
    date_to: str | None,
    reconciled: bool | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if reconciled is not None:
        clauses.append("t.reconciled = ?")
        params.append(int(reconciled))
    if account_id is not None:
        clauses.append("t.account_id = ?")
        params.append(account_id)
    if type == "transfer":
        clauses.append("t.transfer_id IS NOT NULL")
    elif type == "income":
        clauses.append("t.transfer_id IS NULL AND t.amount >= 0")
    elif type == "expense":
        clauses.append("t.transfer_id IS NULL AND t.amount < 0")
    if category_id is not None:
        clauses.append("(t.category_id = ? OR c.parent_id = ?)")
        params.extend([category_id, category_id])
    if label_id is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM transaction_labels tl "
            "WHERE tl.transaction_id = t.id AND tl.label_id = ?)"
        )
        params.append(label_id)
    if q and q.strip():
        like = f"%{escape_like(q.strip())}%"
        clauses.append(
            "(t.description LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')"
        )
        params.extend([like, like])
    if date_from:
        clauses.append("t.date >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("t.date <= ?")
        params.append(date_to)

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


async def attach_labels(
    conn: Any, transactions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    labels_by_tx: dict[int, list[dict[str, Any]]] = {}
    ids = [tx["id"] for tx in transactions]
    if ids:
        placeholders = ",".join("?" for _ in ids)
        cursor = await conn.execute(
            f"""
            SELECT tl.transaction_id, l.id, l.name, l.color
            FROM transaction_labels tl
            JOIN labels l ON l.id = tl.label_id
            WHERE tl.transaction_id IN ({placeholders})
            ORDER BY l.name COLLATE NOCASE ASC
            """,
            ids,
        )
        for row in await cursor.fetchall():
            labels_by_tx.setdefault(row["transaction_id"], []).append(
                {"id": row["id"], "name": row["name"], "color": row["color"]}
            )
    for tx in transactions:
        tx["labels"] = labels_by_tx.get(tx["id"], [])
    return transactions


def shape_transaction(row: Any) -> dict[str, Any]:
    tx = dict(row)
    tx["reconciled"] = bool(tx["reconciled"])
    tx["scheduled_payment_id"] = tx.get("scheduled_payment_id")
    tx["scheduled_name"] = tx.get("scheduled_name") or None
    amount = float(tx["amount"])
    if tx["transfer_id"]:
        tx["type"] = "transfer"
        if amount < 0:
            tx["transfer_from_account_id"] = tx["account_id"]
            tx["transfer_to_account_id"] = tx["peer_account_id"]
        else:
            tx["transfer_from_account_id"] = tx["peer_account_id"]
            tx["transfer_to_account_id"] = tx["account_id"]
    else:
        tx["type"] = "income" if amount >= 0 else "expense"
        tx["transfer_from_account_id"] = None
        tx["transfer_to_account_id"] = None
    if tx["category_name"]:
        tx["category"] = (
            f"{tx['category_parent_name']} › {tx['category_name']}"
            if tx["category_parent_name"]
            else tx["category_name"]
        )
    else:
        tx["category"] = ""
    return tx


async def query_transactions(
    conn: Any,
    *,
    limit: int,
    offset: int = 0,
    **filters: Any,
) -> tuple[list[dict[str, Any]], int]:
    where, params = build_transaction_filters(**filters)
    cursor = await conn.execute(TRANSACTION_COUNT + where, params)
    total = int((await cursor.fetchone())["n"])
    cursor = await conn.execute(
        TRANSACTION_SELECT
        + where
        + " ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    items = [shape_transaction(row) for row in await cursor.fetchall()]
    return await attach_labels(conn, items), total


async def fetch_transaction(conn: Any, transaction_id: int) -> dict[str, Any]:
    cursor = await conn.execute(
        TRANSACTION_SELECT + " WHERE t.id = ?", (transaction_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction introuvable")
    items = await attach_labels(conn, [shape_transaction(row)])
    return items[0]


async def account_day_end_balances(
    conn: Any, account_id: int, dates: list[str]
) -> dict[str, float]:
    """End-of-day balances for the given dates (initial + SUM of amounts up to date)."""
    if not dates:
        return {}
    cursor = await conn.execute(
        "SELECT initial_balance FROM accounts WHERE id = ?", (account_id,)
    )
    account = await cursor.fetchone()
    if account is None:
        return {}
    wanted = set(dates)
    max_date = max(dates)
    cursor = await conn.execute(
        """
        SELECT date, SUM(amount) AS total
        FROM transactions
        WHERE account_id = ? AND date <= ?
        GROUP BY date
        ORDER BY date ASC
        """,
        (account_id, max_date),
    )
    balance = float(account["initial_balance"])
    result: dict[str, float] = {}
    for row in await cursor.fetchall():
        balance += float(row["total"])
        day = row["date"]
        if day in wanted:
            result[day] = round(balance, 2)
    return result


@app.get("/api/transactions")
async def list_transactions(
    account_id: int | None = None,
    type: Literal["expense", "income", "transfer"] | None = None,
    category_id: int | None = None,
    label_id: int | None = None,
    q: str | None = Query(default=None, max_length=200),
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    reconciled: bool | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        items, total = await query_transactions(
            conn,
            limit=limit,
            offset=offset,
            reconciled=reconciled,
            account_id=account_id,
            type=type,
            category_id=category_id,
            label_id=label_id,
            q=q,
            date_from=date_from,
            date_to=date_to,
        )
        day_balances: dict[str, float] = {}
        if account_id is not None and items:
            dates = sorted({str(tx["date"]) for tx in items})
            day_balances = await account_day_end_balances(conn, account_id, dates)
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
        "day_balances": day_balances,
    }


async def get_account_row(conn: Any, account_id: int, detail: str) -> Any:
    cursor = await conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=400, detail=detail)
    return row


async def validate_budget_account(conn: Any, account_id: int | None) -> int | None:
    """Budgets may only be linked to a checking (courant) account."""
    if account_id is None:
        return None
    account = await get_account_row(conn, account_id, "Compte introuvable")
    if account["type"] != "courant":
        raise HTTPException(
            status_code=400,
            detail="Un budget ne peut être lié qu’à un compte courant",
        )
    return account_id


def ensure_account_open(account: Any, allowed_archived: set[int]) -> None:
    if account["archived"] and account["id"] not in allowed_archived:
        raise HTTPException(
            status_code=400,
            detail=f"Le compte « {account['name']} » est clôturé : réactivez-le pour y ajouter des transactions",
        )


async def validate_transaction_payload(
    conn: Any, payload: TransactionIn, allowed_archived: set[int] | None = None
) -> list[int]:
    """Validate references and return the de-duplicated label ids to attach.

    ``allowed_archived`` lists closed accounts that may still be used because
    the transaction being edited already belongs to them.
    """
    allowed = allowed_archived or set()
    source = await get_account_row(conn, payload.account_id, "Compte associé introuvable")
    ensure_account_open(source, allowed)
    if source["type"] == "crypto":
        raise HTTPException(
            status_code=400,
            detail="Les comptes crypto sont en lecture seule (solde chaîne)",
        )

    if payload.type == "transfer":
        if payload.to_account_id is None:
            raise HTTPException(
                status_code=400, detail="Le compte de destination est obligatoire"
            )
        if payload.to_account_id == payload.account_id:
            raise HTTPException(
                status_code=400,
                detail="Le compte source et le compte de destination doivent être différents",
            )
        target = await get_account_row(
            conn, payload.to_account_id, "Compte de destination introuvable"
        )
        ensure_account_open(target, allowed)
        if target["type"] == "crypto":
            raise HTTPException(
                status_code=400,
                detail="Les comptes crypto sont en lecture seule (solde chaîne)",
            )
        if target["currency"] != source["currency"]:
            raise HTTPException(
                status_code=400,
                detail="Les virements entre comptes de devises différentes ne sont pas encore pris en charge",
            )
        return []

    if payload.category_id is not None:
        cursor = await conn.execute(
            "SELECT type FROM categories WHERE id = ?", (payload.category_id,)
        )
        category = await cursor.fetchone()
        if category is None:
            raise HTTPException(status_code=400, detail="Catégorie introuvable")
        if category["type"] != payload.type:
            raise HTTPException(
                status_code=400,
                detail="Le type de la catégorie ne correspond pas à la transaction",
            )

    label_ids = list(dict.fromkeys(payload.label_ids))
    if len(label_ids) > MAX_LABELS_PER_TRANSACTION:
        raise HTTPException(
            status_code=400,
            detail=f"Une transaction peut avoir au maximum {MAX_LABELS_PER_TRANSACTION} étiquettes",
        )
    if label_ids:
        placeholders = ",".join("?" for _ in label_ids)
        cursor = await conn.execute(
            f"SELECT COUNT(*) AS n FROM labels WHERE id IN ({placeholders})", label_ids
        )
        if (await cursor.fetchone())["n"] != len(label_ids):
            raise HTTPException(status_code=400, detail="Étiquette introuvable")
    return label_ids


async def set_transaction_labels(conn: Any, tx_id: int, label_ids: list[int]) -> None:
    await conn.execute(
        "DELETE FROM transaction_labels WHERE transaction_id = ?", (tx_id,)
    )
    for label_id in label_ids:
        await conn.execute(
            "INSERT INTO transaction_labels (transaction_id, label_id) VALUES (?, ?)",
            (tx_id, label_id),
        )


async def insert_transfer_destination_leg(
    conn: Any, payload: TransactionIn, transfer_id: str, reconciled: bool = False
) -> None:
    await conn.execute(
        """
        INSERT INTO transactions
            (account_id, amount, description, notes, date, transfer_id, reconciled)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload.to_account_id,
            payload.amount,
            payload.description.strip(),
            payload.notes.strip(),
            payload.date,
            transfer_id,
            int(reconciled),
        ),
    )


async def find_linkable_peer_cash(
    conn: Any,
    account_id: int,
    expected_amount: float,
    on_date: str,
    day_slack: int = 1,
) -> int | None:
    """Find a non-transfer row on ``account_id`` matching amount near ``on_date``.

    Used when importing a savings CSV as transfers so we reuse the peer account's
    already-imported bank line instead of creating a duplicate leg.
    """
    center = date_type.fromisoformat(on_date)
    start = (center - timedelta(days=day_slack)).isoformat()
    end = (center + timedelta(days=day_slack)).isoformat()
    cursor = await conn.execute(
        """
        SELECT id, date, amount FROM transactions
        WHERE account_id = ?
          AND transfer_id IS NULL
          AND date >= ? AND date <= ?
          AND ABS(amount - ?) < 0.005
        ORDER BY ABS(julianday(date) - julianday(?)), id
        LIMIT 1
        """,
        (account_id, start, end, expected_amount, on_date),
    )
    row = await cursor.fetchone()
    return int(row["id"]) if row else None


async def link_cash_as_transfer_leg(
    conn: Any,
    tx_id: int,
    transfer_id: str,
    description: str,
) -> None:
    await conn.execute(
        """
        UPDATE transactions
        SET transfer_id = ?, category_id = NULL,
            description = CASE
              WHEN TRIM(COALESCE(description, '')) = '' THEN ?
              ELSE description
            END
        WHERE id = ?
        """,
        (transfer_id, description, tx_id),
    )
    await conn.execute(
        "DELETE FROM transaction_labels WHERE transaction_id = ?", (tx_id,)
    )


async def insert_csv_transfer(
    conn: Any, payload: TransactionIn, import_account_id: int
) -> int:
    """Insert a CSV transfer, linking an existing peer cash row when possible.

    The import account always gets a new leg (the CSV line). The other account
    reuses a matching cash movement (same signed amount, date ±1 day) when found.
    """
    assert payload.type == "transfer" and payload.to_account_id is not None
    transfer_id = uuid.uuid4().hex
    description = payload.description.strip()
    notes = payload.notes.strip()
    amount = float(payload.amount)
    source_id = int(payload.account_id)
    dest_id = int(payload.to_account_id)

    async def ensure_leg(account_id: int, signed_amount: float) -> int:
        if account_id != import_account_id:
            existing = await find_linkable_peer_cash(
                conn, account_id, signed_amount, payload.date
            )
            if existing is not None:
                await link_cash_as_transfer_leg(
                    conn, existing, transfer_id, description
                )
                return existing
        cursor = await conn.execute(
            """
            INSERT INTO transactions
                (account_id, amount, description, notes, date, transfer_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (account_id, signed_amount, description, notes, payload.date, transfer_id),
        )
        return int(cursor.lastrowid)

    source_tx_id = await ensure_leg(source_id, -amount)
    await ensure_leg(dest_id, amount)
    # Prefer returning the leg on the imported account for API consistency.
    if source_id == import_account_id:
        return source_tx_id
    cursor = await conn.execute(
        """
        SELECT id FROM transactions
        WHERE transfer_id = ? AND account_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (transfer_id, import_account_id),
    )
    row = await cursor.fetchone()
    return int(row["id"]) if row else source_tx_id


async def insert_transaction(
    conn: Any, payload: TransactionIn, label_ids: list[int]
) -> int:
    """Insert a validated transaction (both legs for a transfer), no commit."""
    notes = payload.notes.strip()
    if payload.type == "transfer":
        transfer_id = uuid.uuid4().hex
        cursor = await conn.execute(
            """
            INSERT INTO transactions
                (account_id, amount, description, notes, date, transfer_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                payload.account_id,
                -payload.amount,
                payload.description.strip(),
                notes,
                payload.date,
                transfer_id,
            ),
        )
        tx_id = cursor.lastrowid
        await insert_transfer_destination_leg(conn, payload, transfer_id)
        return tx_id

    amount = -payload.amount if payload.type == "expense" else payload.amount
    cursor = await conn.execute(
        """
        INSERT INTO transactions
            (account_id, amount, description, notes, category_id, date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            payload.account_id,
            amount,
            payload.description.strip(),
            notes,
            payload.category_id,
            payload.date,
        ),
    )
    tx_id = cursor.lastrowid
    await set_transaction_labels(conn, tx_id, label_ids)
    return tx_id


@app.post("/api/transactions", status_code=201)
async def create_transaction(payload: TransactionIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        label_ids = await validate_transaction_payload(conn, payload)
        tx_id = await insert_transaction(conn, payload, label_ids)
        await conn.commit()
        return await fetch_transaction(conn, tx_id)


SUGGEST_LIMIT = 8
SUGGEST_SCAN = 2000


@app.get("/api/transactions/suggest")
async def suggest_descriptions(
    type: Literal["expense", "income"] = "expense",
    q: str = Query(default="", max_length=200),
) -> list[dict[str, Any]]:
    """Descriptions already used, with the category and labels of their latest use.

    Prefix matches come first, then the ones that merely contain the text.
    Transfers and empty descriptions are ignored.
    """
    needle = q.strip().casefold()
    sign = "t.amount < 0" if type == "expense" else "t.amount >= 0"
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            f"""
            SELECT t.id, t.description, t.category_id, t.date
            FROM transactions t
            WHERE t.transfer_id IS NULL AND TRIM(t.description) <> '' AND {sign}
            ORDER BY t.date DESC, t.id DESC
            LIMIT ?
            """,
            (SUGGEST_SCAN,),
        )
        seen: set[str] = set()
        starts: list[Any] = []
        contains: list[Any] = []
        for row in await cursor.fetchall():
            text = row["description"].strip()
            key = text.casefold()
            if key in seen or (needle and needle not in key):
                continue
            seen.add(key)
            (starts if key.startswith(needle) else contains).append(row)
        picked = (starts + contains)[:SUGGEST_LIMIT]

        labels: dict[int, list[int]] = {}
        if picked:
            placeholders = ",".join("?" for _ in picked)
            cursor = await conn.execute(
                f"SELECT transaction_id, label_id FROM transaction_labels "
                f"WHERE transaction_id IN ({placeholders}) ORDER BY label_id",
                [row["id"] for row in picked],
            )
            for link in await cursor.fetchall():
                labels.setdefault(link["transaction_id"], []).append(link["label_id"])

    return [
        {
            "description": row["description"].strip(),
            "category_id": row["category_id"],
            "label_ids": labels.get(row["id"], []),
            "last_date": row["date"],
        }
        for row in picked
    ]


class CsvImportMappingIn(BaseModel):
    date: str = Field(min_length=1)
    description: str = Field(min_length=1)
    amount: str | None = None
    debit: str | None = None
    credit: str | None = None
    category: str | None = None
    type: str | None = None
    to_account: str | None = None

    @model_validator(mode="after")
    def _amount_or_split(self) -> CsvImportMappingIn:
        has_amount = bool(self.amount)
        has_split = bool(self.debit or self.credit)
        if has_amount == has_split:
            raise ValueError("Indiquez soit amount, soit débit/crédit")
        if self.debit and self.credit and self.debit == self.credit:
            raise ValueError("Colonnes débit et crédit identiques")
        return self


class CsvImportOptionsIn(BaseModel):
    delimiter: str | None = Field(default=None, max_length=1)
    decimal: Literal[",", "."] = ","
    date_format: Literal["YYYY-MM-DD", "DD/MM/YYYY"] = "DD/MM/YYYY"


class CsvImportInspectIn(BaseModel):
    content: str = Field(min_length=1)
    delimiter: str | None = Field(default=None, max_length=1)


class CsvImportRowOverride(BaseModel):
    index: int
    to_account_id: int | None = None
    as_transfer: bool | None = None


class CsvImportPreviewIn(BaseModel):
    content: str = Field(min_length=1)
    account_id: int
    mapping: CsvImportMappingIn
    options: CsvImportOptionsIn = Field(default_factory=CsvImportOptionsIn)
    import_indexes: list[int] | None = None
    default_transfer_account_id: int | None = None
    row_overrides: list[CsvImportRowOverride] | None = None


def _csv_mapping(payload: CsvImportMappingIn) -> csv_io.ColumnMapping:
    return csv_io.ColumnMapping(
        date=payload.date,
        description=payload.description,
        amount=payload.amount,
        debit=payload.debit,
        credit=payload.credit,
        category=payload.category,
        type=payload.type,
        to_account=payload.to_account,
    )


def _csv_options(payload: CsvImportOptionsIn) -> csv_io.ParseOptions:
    return csv_io.ParseOptions(
        delimiter=payload.delimiter,
        decimal=payload.decimal,
        date_format=payload.date_format,
    )


async def _category_id_by_name(
    conn: Any, name: str | None, tx_type: str
) -> int | None:
    if not name:
        return None
    cursor = await conn.execute(
        """
        SELECT id FROM categories
        WHERE name = ? AND type = ?
        ORDER BY id
        LIMIT 1
        """,
        (name, tx_type),
    )
    row = await cursor.fetchone()
    return int(row["id"]) if row else None


async def _existing_tx_map(
    conn: Any, account_id: int
) -> dict[tuple[str, float, str], int]:
    cursor = await conn.execute(
        """
        SELECT id, date, amount, description FROM transactions
        WHERE account_id = ? AND transfer_id IS NULL
        ORDER BY id
        """,
        (account_id,),
    )
    keys: dict[tuple[str, float, str], int] = {}
    for row in await cursor.fetchall():
        key = (
            str(row["date"]),
            round(float(row["amount"]), 2),
            str(row["description"] or ""),
        )
        # Keep the first matching id for display.
        keys.setdefault(key, int(row["id"]))
    return keys


def _csv_row_base(
    index: int,
    status: str,
    message: str,
    normalized: dict[str, Any] | None = None,
    category_id: int | None = None,
    existing_id: int | None = None,
    *,
    transfer_suggested: bool = False,
    transfer_role: str | None = None,
    to_account_id: int | None = None,
    to_account_name: str | None = None,
    peer_hint: str | None = None,
    transfer_source_id: int | None = None,
    transfer_dest_id: int | None = None,
) -> dict[str, Any]:
    cash_type = None if normalized is None else normalized["type"]
    row_type = cash_type
    if transfer_suggested:
        row_type = "transfer"
    return {
        "index": index,
        "status": status,
        "message": message,
        "date": None if normalized is None else normalized["date"],
        "type": row_type,
        "cash_type": cash_type,
        "amount": None if normalized is None else normalized["amount"],
        "description": None if normalized is None else normalized["description"],
        "category": None if normalized is None else normalized["category"],
        "category_id": category_id,
        "existing_id": existing_id,
        "transfer_suggested": transfer_suggested,
        "transfer_role": transfer_role,
        "to_account_id": to_account_id,
        "to_account_name": to_account_name,
        "peer_hint": peer_hint,
        "transfer_source_id": transfer_source_id,
        "transfer_dest_id": transfer_dest_id,
    }


def _match_account_by_hint(
    accounts: list[Any], hint: str | None, *, exclude_id: int
) -> Any | None:
    if not hint:
        return None
    needle = hint.strip().lower()
    if not needle:
        return None
    exact = [
        account
        for account in accounts
        if int(account["id"]) != exclude_id
        and str(account["name"]).strip().lower() == needle
    ]
    if len(exact) == 1:
        return exact[0]
    partial = [
        account
        for account in accounts
        if int(account["id"]) != exclude_id
        and (
            needle in str(account["name"]).strip().lower()
            or str(account["name"]).strip().lower() in needle
        )
    ]
    if len(partial) == 1:
        return partial[0]
    return None


async def _preview_csv_rows(
    conn: Any, payload: CsvImportPreviewIn
) -> dict[str, Any]:
    import_account = await get_account_row(
        conn, payload.account_id, "Compte associé introuvable"
    )
    try:
        delimiter, headers, raw_rows = csv_io.read_csv_rows(
            payload.content, payload.options.delimiter
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    mapping = _csv_mapping(payload.mapping)
    options = _csv_options(payload.options)
    for field_name in (
        mapping.date,
        mapping.description,
        mapping.amount,
        mapping.debit,
        mapping.credit,
        mapping.category,
        mapping.type,
        mapping.to_account,
    ):
        if field_name and field_name not in headers:
            raise HTTPException(
                status_code=400, detail=f"Colonne introuvable: {field_name}"
            )

    cursor = await conn.execute(
        "SELECT id, name, currency, archived FROM accounts ORDER BY name COLLATE NOCASE"
    )
    all_accounts = [dict(row) for row in await cursor.fetchall()]
    open_accounts = [account for account in all_accounts if not account["archived"]]

    overrides = {
        item.index: item for item in (payload.row_overrides or [])
    }
    default_peer = None
    if payload.default_transfer_account_id is not None:
        default_peer = next(
            (
                account
                for account in open_accounts
                if int(account["id"]) == payload.default_transfer_account_id
            ),
            None,
        )
        if default_peer is None:
            raise HTTPException(
                status_code=400, detail="Compte virement par défaut introuvable"
            )
        if int(default_peer["id"]) == payload.account_id:
            raise HTTPException(
                status_code=400,
                detail="Le compte virement par défaut doit être différent",
            )
        if default_peer["currency"] != import_account["currency"]:
            raise HTTPException(
                status_code=400,
                detail="Le compte virement par défaut doit avoir la même devise",
            )

    existing = await _existing_tx_map(conn, payload.account_id)
    seen_batch: set[tuple[str, float, str]] = set()
    rows_out: list[dict[str, Any]] = []
    summary = {
        "ok": 0,
        "duplicate": 0,
        "duplicate_in_file": 0,
        "duplicate_in_db": 0,
        "error": 0,
        "transfer": 0,
    }

    for index, raw in enumerate(raw_rows, start=1):
        try:
            normalized = csv_io.normalize_row(raw, mapping, options)
        except ValueError as exc:
            rows_out.append(_csv_row_base(index, "error", str(exc)))
            summary["error"] += 1
            continue

        override = overrides.get(index)
        as_transfer = bool(normalized.get("transfer_suggested"))
        if override and override.as_transfer is not None:
            as_transfer = bool(override.as_transfer)

        key = (
            normalized["date"],
            normalized["signed_amount"],
            normalized["description"],
        )
        if key in seen_batch:
            rows_out.append(
                _csv_row_base(
                    index,
                    "duplicate_in_file",
                    "Doublon dans le fichier",
                    normalized,
                    transfer_suggested=as_transfer,
                    transfer_role=normalized.get("transfer_role"),
                    peer_hint=normalized.get("peer_hint"),
                )
            )
            summary["duplicate"] += 1
            summary["duplicate_in_file"] += 1
            continue
        if key in existing:
            rows_out.append(
                _csv_row_base(
                    index,
                    "duplicate_in_db",
                    "Déjà présent sur le compte",
                    normalized,
                    existing_id=existing[key],
                    transfer_suggested=as_transfer,
                    transfer_role=normalized.get("transfer_role"),
                    peer_hint=normalized.get("peer_hint"),
                )
            )
            summary["duplicate"] += 1
            summary["duplicate_in_db"] += 1
            continue

        transfer_role = normalized.get("transfer_role")
        peer_hint = normalized.get("peer_hint")
        peer = None
        if as_transfer:
            if override and override.to_account_id is not None:
                peer = next(
                    (
                        account
                        for account in open_accounts
                        if int(account["id"]) == override.to_account_id
                    ),
                    None,
                )
                if peer is None:
                    rows_out.append(
                        _csv_row_base(
                            index,
                            "error",
                            "Compte de virement introuvable",
                            normalized,
                            transfer_suggested=True,
                            transfer_role=transfer_role,
                            peer_hint=peer_hint,
                        )
                    )
                    summary["error"] += 1
                    continue
            else:
                peer = _match_account_by_hint(
                    open_accounts, peer_hint, exclude_id=payload.account_id
                )
                if peer is None:
                    peer = default_peer

            if peer is not None:
                if int(peer["id"]) == payload.account_id:
                    rows_out.append(
                        _csv_row_base(
                            index,
                            "error",
                            "Compte de virement identique au compte importé",
                            normalized,
                            transfer_suggested=True,
                            transfer_role=transfer_role,
                            peer_hint=peer_hint,
                        )
                    )
                    summary["error"] += 1
                    continue
                if peer["currency"] != import_account["currency"]:
                    rows_out.append(
                        _csv_row_base(
                            index,
                            "error",
                            "Devise différente pour le compte de virement",
                            normalized,
                            transfer_suggested=True,
                            transfer_role=transfer_role,
                            peer_hint=peer_hint,
                        )
                    )
                    summary["error"] += 1
                    continue

            if transfer_role == "out":
                source_id = payload.account_id
                dest_id = int(peer["id"]) if peer else None
            else:
                source_id = int(peer["id"]) if peer else None
                dest_id = payload.account_id

            message = (
                "Virement détecté"
                if peer is not None
                else "Vir — import en opération (sans contrepartie)"
            )
            seen_batch.add(key)
            rows_out.append(
                _csv_row_base(
                    index,
                    "ok",
                    message,
                    normalized,
                    category_id=None,
                    transfer_suggested=True,
                    transfer_role=transfer_role,
                    to_account_id=int(peer["id"]) if peer else None,
                    to_account_name=str(peer["name"]) if peer else None,
                    peer_hint=peer_hint,
                    transfer_source_id=source_id,
                    transfer_dest_id=dest_id,
                )
            )
            summary["ok"] += 1
            summary["transfer"] += 1
            continue

        category_type = normalized["type"]
        if category_type == "transfer":
            category_type = "expense"
        category_id = await _category_id_by_name(
            conn, normalized["category"], category_type
        )
        seen_batch.add(key)
        rows_out.append(
            _csv_row_base(index, "ok", "", normalized, category_id=category_id)
        )
        summary["ok"] += 1

    return {
        "delimiter": delimiter,
        "headers": headers,
        "rows": rows_out,
        "summary": summary,
    }


@app.post("/api/transactions/import/csv/inspect")
async def csv_import_inspect(payload: CsvImportInspectIn) -> dict[str, Any]:
    try:
        delimiter, headers, rows = csv_io.read_csv_rows(
            payload.content, payload.delimiter
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    suggested, suggested_options = csv_io.suggest_mapping(headers)
    return {
        "delimiter": delimiter,
        "headers": headers,
        "row_count": len(rows),
        "suggested_mapping": (
            {
                "date": suggested.date,
                "description": suggested.description,
                "amount": suggested.amount,
                "debit": suggested.debit,
                "credit": suggested.credit,
                "category": suggested.category,
                "type": suggested.type,
                "to_account": suggested.to_account,
            }
            if suggested
            else None
        ),
        "suggested_options": suggested_options,
    }


@app.post("/api/transactions/import/csv/preview")
async def csv_import_preview(payload: CsvImportPreviewIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await _preview_csv_rows(conn, payload)


@app.post("/api/transactions/import/csv")
async def csv_import_commit(payload: CsvImportPreviewIn) -> dict[str, Any]:
    if payload.import_indexes is None:
        raise HTTPException(
            status_code=400,
            detail="Sélectionnez les lignes à importer (import_indexes)",
        )
    selected = set(payload.import_indexes)
    if not selected:
        raise HTTPException(status_code=400, detail="Aucune ligne sélectionnée")

    async with db.get_connection() as conn:
        preview = await _preview_csv_rows(conn, payload)
        account = await get_account_row(
            conn, payload.account_id, "Compte associé introuvable"
        )
        ensure_account_open(account, set())
        by_index = {row["index"]: row for row in preview["rows"]}
        imported = 0
        skipped = 0
        for index in sorted(selected):
            row = by_index.get(index)
            if row is None:
                raise HTTPException(
                    status_code=400, detail=f"Ligne inconnue: {index}"
                )
            if row["status"] == "error":
                raise HTTPException(
                    status_code=400,
                    detail=f"Ligne {index} invalide: {row['message']}",
                )
            if row["status"] not in {
                "ok",
                "duplicate_in_file",
                "duplicate_in_db",
            }:
                skipped += 1
                continue
            if row.get("transfer_suggested"):
                source_id = row.get("transfer_source_id")
                dest_id = row.get("transfer_dest_id")
                if source_id and dest_id:
                    tx_payload = TransactionIn(
                        type="transfer",
                        account_id=int(source_id),
                        to_account_id=int(dest_id),
                        amount=row["amount"],
                        description=row["description"] or "",
                        category_id=None,
                        date=row["date"],
                    )
                    label_ids = await validate_transaction_payload(conn, tx_payload)
                    await insert_csv_transfer(
                        conn, tx_payload, import_account_id=payload.account_id
                    )
                    imported += 1
                    continue
                if row.get("cash_type") == "transfer":
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Ligne {index}: choisissez le compte du virement"
                        ),
                    )
                # Heuristic Vir without peer → plain expense/income.
                fallback_type = row.get("cash_type")
                if fallback_type not in {"expense", "income"}:
                    fallback_type = (
                        "expense"
                        if row.get("transfer_role") == "out"
                        else "income"
                    )
                category_id = row.get("category_id")
                if category_id is None and row.get("category"):
                    category_id = await _category_id_by_name(
                        conn, row["category"], fallback_type
                    )
                tx_payload = TransactionIn(
                    type=fallback_type,
                    account_id=payload.account_id,
                    amount=row["amount"],
                    description=row["description"] or "",
                    category_id=category_id,
                    date=row["date"],
                )
            else:
                # Force-import may re-resolve category for duplicate rows.
                category_id = row["category_id"]
                tx_type = row["type"]
                if category_id is None and row.get("category"):
                    category_id = await _category_id_by_name(
                        conn, row["category"], tx_type
                    )
                tx_payload = TransactionIn(
                    type=tx_type,
                    account_id=payload.account_id,
                    amount=row["amount"],
                    description=row["description"] or "",
                    category_id=category_id,
                    date=row["date"],
                )
            label_ids = await validate_transaction_payload(conn, tx_payload)
            await insert_transaction(conn, tx_payload, label_ids)
            imported += 1
        await conn.commit()
    return {
        "imported": imported,
        "skipped": skipped,
        "summary": preview["summary"],
        "rows": preview["rows"],
    }


@app.post("/api/maintenance/dedupe-transfer-peers")
async def dedupe_transfer_peers() -> dict[str, Any]:
    """Remove cash rows that duplicate an existing transfer leg on the same account.

    Typical case: savings CSV imported as transfers (creating peer legs) while the
    checking CSV cash lines for the same movements were left in place.
    """
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            """
            SELECT id, account_id, date, amount
            FROM transactions
            WHERE transfer_id IS NOT NULL
            ORDER BY id
            """
        )
        legs = [db.row_to_dict(row) for row in await cursor.fetchall()]
        removed_ids: list[int] = []
        seen_cash: set[int] = set()
        for leg in legs:
            assert leg is not None
            cash_id = await find_linkable_peer_cash(
                conn,
                int(leg["account_id"]),
                float(leg["amount"]),
                str(leg["date"]),
                day_slack=1,
            )
            if cash_id is None or cash_id in seen_cash:
                continue
            seen_cash.add(cash_id)
            await conn.execute(
                "DELETE FROM transaction_labels WHERE transaction_id = ?",
                (cash_id,),
            )
            await conn.execute("DELETE FROM transactions WHERE id = ?", (cash_id,))
            removed_ids.append(cash_id)
        await conn.commit()
    return {"removed": len(removed_ids), "ids": removed_ids}


@app.get("/api/transactions/export/csv")
async def csv_export(
    account_id: int | None = Query(default=None),
) -> Response:
    async with db.get_connection() as conn:
        if account_id is not None:
            await get_account_row(conn, account_id, "Compte associé introuvable")
        sql = """
            SELECT t.date, t.amount, t.description, c.name AS category_name
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE t.transfer_id IS NULL
        """
        params: list[Any] = []
        if account_id is not None:
            sql += " AND t.account_id = ?"
            params.append(account_id)
        sql += " ORDER BY t.date ASC, t.id ASC"
        cursor = await conn.execute(sql, params)
        export_rows: list[dict[str, Any]] = []
        for row in await cursor.fetchall():
            amount = float(row["amount"])
            export_rows.append(
                {
                    "date": row["date"],
                    "type": "income" if amount >= 0 else "expense",
                    "amount": abs(amount),
                    "description": row["description"] or "",
                    "category": row["category_name"] or "",
                }
            )
    content = csv_io.build_native_csv(export_rows)
    filename = "ha-finances-transactions.csv"
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/transactions/{transaction_id}")
async def get_transaction(transaction_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await fetch_transaction(conn, transaction_id)


@app.put("/api/transactions/{transaction_id}")
async def update_transaction(
    transaction_id: int, payload: TransactionIn
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT id, transfer_id FROM transactions WHERE id = ?", (transaction_id,)
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Transaction introuvable")

        # Closed accounts stay usable for the accounts this transaction (or its
        # transfer counterpart) already belongs to, so history remains editable.
        cursor = await conn.execute(
            """
            SELECT account_id FROM transactions
            WHERE id = ? OR (transfer_id IS NOT NULL AND transfer_id = ?)
            """,
            (transaction_id, existing["transfer_id"]),
        )
        current_accounts = {row["account_id"] for row in await cursor.fetchall()}
        label_ids = await validate_transaction_payload(
            conn, payload, allowed_archived=current_accounts
        )

        # Drop the other leg of an existing transfer; it is re-created below if
        # the transaction is still a transfer. Its reconciliation state is kept
        # when the destination account does not change.
        other_leg_reconciled = False
        if existing["transfer_id"]:
            cursor = await conn.execute(
                "SELECT account_id, reconciled FROM transactions "
                "WHERE transfer_id = ? AND id <> ?",
                (existing["transfer_id"], transaction_id),
            )
            other = await cursor.fetchone()
            if other is not None and other["account_id"] == payload.to_account_id:
                other_leg_reconciled = bool(other["reconciled"])
            await conn.execute(
                "DELETE FROM transactions WHERE transfer_id = ? AND id <> ?",
                (existing["transfer_id"], transaction_id),
            )

        if payload.type == "transfer":
            transfer_id = existing["transfer_id"] or uuid.uuid4().hex
            amount = -payload.amount
            category_id = None
        else:
            transfer_id = None
            amount = -payload.amount if payload.type == "expense" else payload.amount
            category_id = payload.category_id

        await conn.execute(
            """
            UPDATE transactions
            SET account_id = ?, amount = ?, description = ?, notes = ?,
                category_id = ?, date = ?, transfer_id = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.account_id,
                amount,
                payload.description.strip(),
                payload.notes.strip(),
                category_id,
                payload.date,
                transfer_id,
                transaction_id,
            ),
        )
        await set_transaction_labels(conn, transaction_id, label_ids)
        if payload.type == "transfer":
            await insert_transfer_destination_leg(
                conn, payload, transfer_id, other_leg_reconciled
            )
        await conn.commit()
        return await fetch_transaction(conn, transaction_id)


@app.put("/api/transactions/{transaction_id}/reconciled")
async def set_transaction_reconciled(
    transaction_id: int, payload: ReconcileIn
) -> dict[str, Any]:
    """Tick or untick one transaction (each leg of a transfer is independent)."""
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "UPDATE transactions SET reconciled = ? WHERE id = ?",
            (int(payload.reconciled), transaction_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Transaction introuvable")
        await conn.commit()
        return await fetch_transaction(conn, transaction_id)


@app.delete(
    "/api/transactions/{transaction_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_transaction(transaction_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT transfer_id FROM transactions WHERE id = ?", (transaction_id,)
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Transaction introuvable")
        if existing["transfer_id"]:
            await conn.execute(
                "DELETE FROM transactions WHERE transfer_id = ?",
                (existing["transfer_id"],),
            )
        else:
            await conn.execute(
                "DELETE FROM transactions WHERE id = ?", (transaction_id,)
            )
        await conn.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Budgets
# --------------------------------------------------------------------------- #

WARNING_THRESHOLD = 80.0
MAX_ROLLOVER_MONTHS = 120


def month_bounds(month: str) -> tuple[str, str]:
    """Return (first day, first day of next month) for a ``YYYY-MM`` calendar month."""
    year, mon = int(month[:4]), int(month[5:7])
    next_year, next_mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return f"{year:04d}-{mon:02d}-01", f"{next_year:04d}-{next_mon:02d}-01"


def next_month(month: str) -> str:
    return month_bounds(month)[1][:7]


def previous_month(month: str) -> str:
    year, mon = int(month[:4]), int(month[5:7])
    return f"{year - 1:04d}-12" if mon == 1 else f"{year:04d}-{mon - 1:02d}"


def month_last_day(month: str) -> str:
    first_next = date_type.fromisoformat(month_bounds(month)[1])
    return (first_next - date_type.resolution).isoformat()


def clamp_period_start_day(start_day: int) -> int:
    return max(
        auth.MIN_PERIOD_START_DAY, min(auth.MAX_PERIOD_START_DAY, int(start_day))
    )


def period_bounds(month: str, start_day: int = 1) -> tuple[str, str]:
    """Inclusive start and exclusive end for a reporting period key ``YYYY-MM``.

    The period begins on ``start_day`` of that month and ends the day before
    ``start_day`` of the next month (``start_day=1`` = calendar month).
    """
    start_day = clamp_period_start_day(start_day)
    year, mon = int(month[:4]), int(month[5:7])
    start = date_type(year, mon, start_day)
    next_year, next_mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    end_exclusive = date_type(next_year, next_mon, start_day)
    return start.isoformat(), end_exclusive.isoformat()


def period_last_day(month: str, start_day: int = 1) -> str:
    end_exclusive = date_type.fromisoformat(period_bounds(month, start_day)[1])
    return (end_exclusive - timedelta(days=1)).isoformat()


def period_for_date(day: date_type, start_day: int = 1) -> str:
    """Reporting period key that contains ``day``."""
    start_day = clamp_period_start_day(start_day)
    key = f"{day.year:04d}-{day.month:02d}"
    if day.day >= start_day:
        return key
    return previous_month(key)


def current_period(start_day: int = 1, today: date_type | None = None) -> str:
    return period_for_date(today or date_type.today(), start_day)


class BudgetIn(BaseModel):
    name: Name120
    amount: float = Field(gt=0)
    currency: Annotated[
        str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=8)
    ]
    period_type: Literal["monthly", "custom"]
    start_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    end_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    rollover: bool = False
    account_id: int | None = None
    category_ids: list[int] = Field(default_factory=list)

    @field_validator("start_date", "end_date")
    @classmethod
    def _valid_date(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                date_type.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Date invalide") from exc
        return value

    @model_validator(mode="after")
    def _check_period(self) -> "BudgetIn":
        if self.period_type == "custom":
            if not self.start_date or not self.end_date:
                raise ValueError("Les dates de début et de fin sont obligatoires")
            if self.start_date > self.end_date:
                raise ValueError("La date de début doit précéder la date de fin")
            # Rolling over only makes sense for recurring monthly budgets.
            self.rollover = False
        else:
            self.start_date = None
            self.end_date = None
        return self


async def expand_category_ids(conn: Any, category_ids: list[int]) -> list[int]:
    """Selected categories plus their subcategories."""
    if not category_ids:
        return []
    placeholders = ",".join("?" for _ in category_ids)
    cursor = await conn.execute(
        f"SELECT id FROM categories WHERE id IN ({placeholders}) "
        f"OR parent_id IN ({placeholders})",
        [*category_ids, *category_ids],
    )
    return [row["id"] for row in await cursor.fetchall()]


async def budget_spent_by_month(
    conn: Any,
    *,
    currency: str,
    start: str,
    end: str,
    category_ids: list[int],
    restrict_categories: bool,
    account_id: int | None = None,
) -> dict[str, float]:
    """Expenses (transfers excluded) per calendar ``YYYY-MM`` between inclusive dates."""
    query = """
        SELECT strftime('%Y-%m', t.date) AS month, SUM(-t.amount) AS total
        FROM transactions t
        JOIN accounts a ON a.id = t.account_id
        WHERE t.transfer_id IS NULL AND t.amount < 0 AND a.currency = ?
          AND a.excluded = 0
          AND t.date >= ? AND t.date <= ?
    """
    params: list[Any] = [currency, start, end]
    if account_id is not None:
        query += " AND t.account_id = ?"
        params.append(account_id)
    if restrict_categories:
        if not category_ids:
            return {}
        placeholders = ",".join("?" for _ in category_ids)
        query += f" AND t.category_id IN ({placeholders})"
        params.extend(category_ids)
    query += " GROUP BY month"
    cursor = await conn.execute(query, params)
    return {row["month"]: float(row["total"]) for row in await cursor.fetchall()}


async def budget_spent_in_range(
    conn: Any,
    *,
    currency: str,
    start: str,
    end: str,
    category_ids: list[int],
    restrict_categories: bool,
    account_id: int | None = None,
) -> float:
    """Total expenses (transfers excluded) on an inclusive date range."""
    query = """
        SELECT COALESCE(SUM(-t.amount), 0) AS total
        FROM transactions t
        JOIN accounts a ON a.id = t.account_id
        WHERE t.transfer_id IS NULL AND t.amount < 0 AND a.currency = ?
          AND a.excluded = 0
          AND t.date >= ? AND t.date <= ?
    """
    params: list[Any] = [currency, start, end]
    if account_id is not None:
        query += " AND t.account_id = ?"
        params.append(account_id)
    if restrict_categories:
        if not category_ids:
            return 0.0
        placeholders = ",".join("?" for _ in category_ids)
        query += f" AND t.category_id IN ({placeholders})"
        params.extend(category_ids)
    cursor = await conn.execute(query, params)
    row = await cursor.fetchone()
    return float(row["total"] or 0)


async def fetch_budget_categories(conn: Any, budget_id: int) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        """
        SELECT c.id, c.name, c.color
        FROM budget_categories bc
        JOIN categories c ON c.id = bc.category_id
        WHERE bc.budget_id = ?
        ORDER BY c.name COLLATE NOCASE ASC
        """,
        (budget_id,),
    )
    return [dict(row) for row in await cursor.fetchall()]


def budget_status(spent: float, available: float) -> tuple[float, str]:
    if available <= 0:
        return (100.0, "over") if spent > 0 else (0.0, "ok")
    percent = spent / available * 100
    if percent > 100:
        status = "over"
    elif percent >= WARNING_THRESHOLD:
        status = "warning"
    else:
        status = "ok"
    return round(percent, 1), status


async def compute_budget(
    conn: Any, row: Any, month: str, start_day: int = 1
) -> dict[str, Any]:
    budget = dict(row)
    budget["rollover"] = bool(budget["rollover"])
    categories = await fetch_budget_categories(conn, budget["id"])
    selected_ids = [category["id"] for category in categories]
    expanded = await expand_category_ids(conn, selected_ids)
    restrict = bool(selected_ids)
    amount = float(budget["amount"])
    carry_in = 0.0
    account_id = budget.get("account_id")
    if account_id is not None:
        account_id = int(account_id)
    account_name = None
    if account_id is not None:
        cursor = await conn.execute(
            "SELECT name FROM accounts WHERE id = ?", (account_id,)
        )
        account_row = await cursor.fetchone()
        account_name = account_row["name"] if account_row else None

    if budget["period_type"] == "custom":
        spent = await budget_spent_in_range(
            conn,
            currency=budget["currency"],
            start=budget["start_date"],
            end=budget["end_date"],
            category_ids=expanded,
            restrict_categories=restrict,
            account_id=account_id,
        )
        period_start, period_end = budget["start_date"], budget["end_date"]
    else:
        period_start = period_bounds(month, start_day)[0]
        period_end = period_last_day(month, start_day)
        first_month = (budget["created_at"] or "")[:7] or month
        if budget["rollover"] and first_month < month:
            # Walk back at most MAX_ROLLOVER_MONTHS periods.
            months: list[str] = []
            cursor_month = month
            while cursor_month > first_month and len(months) < MAX_ROLLOVER_MONTHS:
                cursor_month = previous_month(cursor_month)
                months.append(cursor_month)
            months.reverse()
            for past_month in months:
                past_start = period_bounds(past_month, start_day)[0]
                past_end = period_last_day(past_month, start_day)
                spent_then = await budget_spent_in_range(
                    conn,
                    currency=budget["currency"],
                    start=past_start,
                    end=past_end,
                    category_ids=expanded,
                    restrict_categories=restrict,
                    account_id=account_id,
                )
                available_then = amount + carry_in
                carry_in = max(0.0, available_then - spent_then)
            spent = await budget_spent_in_range(
                conn,
                currency=budget["currency"],
                start=period_start,
                end=period_end,
                category_ids=expanded,
                restrict_categories=restrict,
                account_id=account_id,
            )
        else:
            spent = await budget_spent_in_range(
                conn,
                currency=budget["currency"],
                start=period_start,
                end=period_end,
                category_ids=expanded,
                restrict_categories=restrict,
                account_id=account_id,
            )

    available = amount + carry_in
    percent, status = budget_status(spent, available)
    return {
        "id": budget["id"],
        "name": budget["name"],
        "amount": amount,
        "currency": budget["currency"],
        "period_type": budget["period_type"],
        "start_date": budget["start_date"],
        "end_date": budget["end_date"],
        "rollover": budget["rollover"],
        "account_id": account_id,
        "account_name": account_name,
        "categories": categories,
        "category_ids": selected_ids,
        "month": month,
        "period_start": period_start,
        "period_end": period_end,
        "carry_in": carry_in,
        "available": available,
        "spent": spent,
        "remaining": available - spent,
        "overspent": max(0.0, spent - available),
        "percent": percent,
        "status": status,
    }


def budget_overlaps_month(row: Any, month: str, start_day: int = 1) -> bool:
    if row["period_type"] == "monthly":
        return True
    first, first_next = period_bounds(month, start_day)
    return row["start_date"] < first_next and row["end_date"] >= first


async def compute_budgets(
    conn: Any, month: str, start_day: int | None = None
) -> list[dict[str, Any]]:
    if start_day is None:
        start_day = await auth.get_period_start_day(conn)
    cursor = await conn.execute(
        "SELECT * FROM budgets ORDER BY name COLLATE NOCASE ASC"
    )
    rows = [
        row
        for row in await cursor.fetchall()
        if budget_overlaps_month(row, month, start_day)
    ]
    return [await compute_budget(conn, row, month, start_day) for row in rows]


async def validate_budget_categories(conn: Any, category_ids: list[int]) -> list[int]:
    unique_ids = list(dict.fromkeys(category_ids))
    if not unique_ids:
        return []
    placeholders = ",".join("?" for _ in unique_ids)
    cursor = await conn.execute(
        f"SELECT id, type FROM categories WHERE id IN ({placeholders})", unique_ids
    )
    found = {row["id"]: row["type"] for row in await cursor.fetchall()}
    if len(found) != len(unique_ids):
        raise HTTPException(status_code=400, detail="Catégorie introuvable")
    if any(cat_type != "expense" for cat_type in found.values()):
        raise HTTPException(
            status_code=400,
            detail="Un budget ne peut concerner que des catégories de dépenses",
        )
    return unique_ids


async def save_budget_categories(
    conn: Any, budget_id: int, category_ids: list[int]
) -> None:
    await conn.execute(
        "DELETE FROM budget_categories WHERE budget_id = ?", (budget_id,)
    )
    for category_id in category_ids:
        await conn.execute(
            "INSERT INTO budget_categories (budget_id, category_id) VALUES (?, ?)",
            (budget_id, category_id),
        )


async def fetch_budget_view(
    conn: Any, budget_id: int, month: str, start_day: int | None = None
) -> dict[str, Any]:
    if start_day is None:
        start_day = await auth.get_period_start_day(conn)
    cursor = await conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Budget introuvable")
    return await compute_budget(conn, row, month, start_day)


@app.get("/api/budgets")
async def list_budgets(
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
) -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        month = month or current_period(start_day)
        return await compute_budgets(conn, month, start_day)


@app.post("/api/budgets", status_code=201)
async def create_budget(
    payload: BudgetIn,
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        month = month or current_period(start_day)
        category_ids = await validate_budget_categories(conn, payload.category_ids)
        account_id = await validate_budget_account(conn, payload.account_id)
        try:
            cursor = await conn.execute(
                """
                INSERT INTO budgets
                    (name, amount, currency, period_type, start_date, end_date,
                     rollover, account_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.name,
                    payload.amount,
                    payload.currency,
                    payload.period_type,
                    payload.start_date,
                    payload.end_date,
                    int(payload.rollover),
                    account_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Un budget du même nom existe déjà"
            ) from exc
        budget_id = cursor.lastrowid
        await save_budget_categories(conn, budget_id, category_ids)
        await conn.commit()
        return await fetch_budget_view(conn, budget_id, month, start_day)


@app.get("/api/budgets/{budget_id}")
async def get_budget(
    budget_id: int,
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        month = month or current_period(start_day)
        return await fetch_budget_view(conn, budget_id, month, start_day)


@app.put("/api/budgets/{budget_id}")
async def update_budget(
    budget_id: int,
    payload: BudgetIn,
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        month = month or current_period(start_day)
        cursor = await conn.execute("SELECT id FROM budgets WHERE id = ?", (budget_id,))
        if await cursor.fetchone() is None:
            raise HTTPException(status_code=404, detail="Budget introuvable")
        category_ids = await validate_budget_categories(conn, payload.category_ids)
        account_id = await validate_budget_account(conn, payload.account_id)
        try:
            await conn.execute(
                """
                UPDATE budgets
                SET name = ?, amount = ?, currency = ?, period_type = ?,
                    start_date = ?, end_date = ?, rollover = ?, account_id = ?
                WHERE id = ?
                """,
                (
                    payload.name,
                    payload.amount,
                    payload.currency,
                    payload.period_type,
                    payload.start_date,
                    payload.end_date,
                    int(payload.rollover),
                    account_id,
                    budget_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Un budget du même nom existe déjà"
            ) from exc
        await save_budget_categories(conn, budget_id, category_ids)
        await conn.commit()
        return await fetch_budget_view(conn, budget_id, month, start_day)


@app.delete(
    "/api/budgets/{budget_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_budget(budget_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute("DELETE FROM budgets WHERE id = ?", (budget_id,))
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Budget introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #


@app.get("/api/dashboard")
async def dashboard(
    month: str | None = Query(default=None, pattern=MONTH_PATTERN),
    currency: str | None = Query(default=None, max_length=8),
) -> dict[str, Any]:
    async with db.get_connection() as conn:
        start_day = await auth.get_period_start_day(conn)
        if month is None:
            month = current_period(start_day)
        start, end = period_bounds(month, start_day)

        accounts = await fetch_accounts(conn)

        # Closed accounts are hidden everywhere; accounts flagged "hors analyse"
        # are ignored by totals, income/expense statistics and budgets.
        active_accounts = [a for a in accounts if not a["archived"]]
        counted_accounts = [a for a in active_accounts if not a["excluded"]]

        balances: dict[str, float] = {}
        counts: dict[str, int] = {}
        for account in counted_accounts:
            balances[account["currency"]] = (
                balances.get(account["currency"], 0.0) + account["balance"]
            )
            counts[account["currency"]] = counts.get(account["currency"], 0) + 1
        if not counts:
            for account in active_accounts:
                counts[account["currency"]] = counts.get(account["currency"], 0) + 1

        if currency:
            currency = currency.strip().upper()
        if not currency or currency not in balances:
            currency = max(counts, key=counts.get) if counts else "EUR"

        cursor = await conn.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN t.amount > 0 THEN t.amount END), 0) AS income,
                   COALESCE(SUM(CASE WHEN t.amount < 0 THEN -t.amount END), 0) AS expense
            FROM transactions t
            JOIN accounts a ON a.id = t.account_id
            WHERE t.transfer_id IS NULL AND a.currency = ? AND a.excluded = 0
              AND t.date >= ? AND t.date < ?
            """,
            (currency, start, end),
        )
        totals = await cursor.fetchone()
        income, expense = float(totals["income"]), float(totals["expense"])

        cursor = await conn.execute(
            """
            SELECT COALESCE(p.id, c.id) AS category_id,
                   COALESCE(p.name, c.name) AS name,
                   COALESCE(p.color, c.color) AS color,
                   SUM(-t.amount) AS total
            FROM transactions t
            JOIN accounts a ON a.id = t.account_id
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN categories p ON p.id = c.parent_id
            WHERE t.transfer_id IS NULL AND t.amount < 0 AND a.currency = ?
              AND a.excluded = 0
              AND t.date >= ? AND t.date < ?
            GROUP BY COALESCE(p.id, c.id)
            ORDER BY total DESC
            """,
            (currency, start, end),
        )
        breakdown = []
        for row in await cursor.fetchall():
            share = (float(row["total"]) / expense * 100) if expense else 0.0
            breakdown.append(
                {
                    "category_id": row["category_id"],
                    "name": row["name"] or "Sans catégorie",
                    "color": row["color"] or db.DEFAULT_COLOR,
                    "total": float(row["total"]),
                    "percent": round(share, 1),
                }
            )

        recent, _ = await query_transactions(
            conn,
            limit=8,
            account_id=None,
            type=None,
            category_id=None,
            label_id=None,
            q=None,
            date_from=None,
            date_to=None,
        )

        month_budgets = await compute_budgets(conn, month, start_day)
        goals = await list_shaped_goals(conn)
        debts = await list_shaped_debts(conn)

    month_budgets.sort(key=lambda entry: entry["percent"], reverse=True)
    open_goals = [goal for goal in goals if not goal["reached"]]
    open_goals.sort(key=lambda entry: entry["percent"], reverse=True)
    i_owe = sum(d["remaining_amount"] for d in debts if d["direction"] == "i_owe")
    owed_to_me = sum(
        d["remaining_amount"] for d in debts if d["direction"] == "owed_to_me"
    )

    return {
        "budgets": {
            "total": len(month_budgets),
            "alert_count": sum(
                1 for entry in month_budgets if entry["status"] != "ok"
            ),
            "items": month_budgets[:4],
        },
        "goals": {
            "total": len(goals),
            "reached_count": sum(1 for goal in goals if goal["reached"]),
            "items": open_goals[:3] or goals[:3],
        },
        "debts": {
            "total": len(debts),
            "i_owe": i_owe,
            "owed_to_me": owed_to_me,
            "currency": currency,
            "items": debts[:4],
        },
        "month": month,
        "period_start_day": start_day,
        "period_start": start,
        "period_end": period_last_day(month, start_day),
        "currency": currency,
        "currencies": sorted(balances),
        "balances": [
            {"currency": cur, "balance": balances[cur]} for cur in sorted(balances)
        ],
        "income": income,
        "expense": expense,
        "net": income - expense,
        "spending_by_category": breakdown,
        "recent_transactions": recent,
        "account_count": len(active_accounts),
    }

# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #

STATS_MAX_POINTS = 60
STATS_MAX_DAYS = 3660
STATS_DEFAULT_MONTHS = 6


def select_scope(
    accounts: list[dict[str, Any]], account_id: int | None, currency: str | None
) -> tuple[list[dict[str, Any]], list[str], str]:
    """Accounts analysed by statistics and forecasts, with their currencies.

    Same rules as the dashboard: closed and "hors analyse" accounts are
    ignored, unless one account is requested explicitly.
    """
    if account_id is not None:
        chosen = next((a for a in accounts if a["id"] == account_id), None)
        if chosen is None:
            raise HTTPException(status_code=404, detail="Compte introuvable")
        return [chosen], [chosen["currency"]], chosen["currency"]

    scope = [a for a in accounts if not a["archived"] and not a["excluded"]]
    counts: dict[str, int] = {}
    for account in scope:
        counts[account["currency"]] = counts.get(account["currency"], 0) + 1
    currencies = sorted(counts)
    currency = currency.strip().upper() if currency else None
    if not currency or currency not in counts:
        currency = max(counts, key=counts.get) if counts else "EUR"
    return [a for a in scope if a["currency"] == currency], currencies, currency


def months_between(first: str, last: str) -> list[str]:
    """Every ``YYYY-MM`` month from ``first`` to ``last`` inclusive."""
    months: list[str] = []
    current = first
    while current <= last:
        months.append(current)
        current = next_month(current)
    return months


def downsample(points: list[Any], limit: int) -> list[Any]:
    """Keep at most ``limit`` evenly spaced points, always the first and last."""
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    indexes = sorted({round(i * step) for i in range(limit)} | {len(points) - 1})
    return [points[i] for i in indexes]


async def stats_category_breakdown(
    conn: Any, ids: list[int], start: str, end: str, expense: bool
) -> list[dict[str, Any]]:
    """Totals per top-level category with their sub-categories."""
    placeholders = ",".join("?" for _ in ids)
    sign = "t.amount < 0" if expense else "t.amount > 0"
    cursor = await conn.execute(
        f"""
        SELECT t.category_id AS category_id,
               c.name AS name, c.color AS color, c.parent_id AS parent_id,
               p.name AS parent_name, p.color AS parent_color,
               SUM(ABS(t.amount)) AS total
        FROM transactions t
        LEFT JOIN categories c ON c.id = t.category_id
        LEFT JOIN categories p ON p.id = c.parent_id
        WHERE t.transfer_id IS NULL AND {sign}
          AND t.account_id IN ({placeholders})
          AND t.date >= ? AND t.date <= ?
        GROUP BY t.category_id
        """,
        [*ids, start, end],
    )
    groups: dict[Any, dict[str, Any]] = {}
    for row in await cursor.fetchall():
        total = float(row["total"])
        if row["category_id"] is None:
            key, name, color = None, "Sans catégorie", db.DEFAULT_COLOR
        elif row["parent_id"] is not None:
            key, name, color = row["parent_id"], row["parent_name"], row["parent_color"]
        else:
            key, name, color = row["category_id"], row["name"], row["color"]
        group = groups.setdefault(
            key,
            {
                "category_id": key,
                "name": name or "Sans catégorie",
                "color": color or db.DEFAULT_COLOR,
                "total": 0.0,
                "direct": 0.0,
                "children": [],
            },
        )
        group["total"] += total
        if row["parent_id"] is not None:
            group["children"].append(
                {
                    "category_id": row["category_id"],
                    "name": row["name"],
                    "color": row["color"] or group["color"],
                    "total": total,
                }
            )
        else:
            group["direct"] += total

    grand_total = sum(group["total"] for group in groups.values())
    result = []
    for group in sorted(groups.values(), key=lambda g: g["total"], reverse=True):
        children = sorted(group["children"], key=lambda c: c["total"], reverse=True)
        if children and group["direct"] > 0:
            children.append(
                {
                    "category_id": group["category_id"],
                    "name": "Sans sous-catégorie",
                    "color": group["color"],
                    "total": group["direct"],
                }
            )
        for child in children:
            child["percent"] = round(child["total"] / group["total"] * 100, 1)
        result.append(
            {
                "category_id": group["category_id"],
                "name": group["name"],
                "color": group["color"],
                "total": group["total"],
                "percent": round(group["total"] / grand_total * 100, 1)
                if grand_total
                else 0.0,
                "children": children,
            }
        )
    return result


@app.get("/api/stats")
async def stats(
    date_from: str | None = Query(default=None, pattern=DATE_PATTERN),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
    account_id: int | None = None,
    currency: str | None = Query(default=None, max_length=8),
) -> dict[str, Any]:
    """Income, expenses, category split, monthly bars and balance curve."""
    try:
        end_day = date_type.fromisoformat(date_to) if date_to else date_type.today()
        if date_from:
            start_day = date_type.fromisoformat(date_from)
        else:
            async with db.get_connection() as pref_conn:
                period_day = await auth.get_period_start_day(pref_conn)
            first_month = current_period(period_day, end_day)
            for _ in range(STATS_DEFAULT_MONTHS - 1):
                first_month = previous_month(first_month)
            start_day = date_type.fromisoformat(
                period_bounds(first_month, period_day)[0]
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Date invalide") from exc
    if start_day > end_day:
        raise HTTPException(
            status_code=400, detail="La date de début doit précéder la date de fin"
        )
    if (end_day - start_day).days > STATS_MAX_DAYS:
        raise HTTPException(status_code=400, detail="Période trop longue (10 ans maximum)")
    start, end = start_day.isoformat(), end_day.isoformat()

    async with db.get_connection() as conn:
        accounts = await fetch_accounts(conn)
        scope, currencies, currency = select_scope(accounts, account_id, currency)

        months = months_between(start[:7], end[:7])
        ids = [a["id"] for a in scope]
        response: dict[str, Any] = {
            "currency": currency,
            "currencies": currencies,
            "date_from": start,
            "date_to": end,
            "account_id": account_id,
            "totals": {"income": 0.0, "expense": 0.0, "net": 0.0, "savings_rate": None},
            "expense_by_category": [],
            "income_by_category": [],
            "monthly": [
                {"month": m, "income": 0.0, "expense": 0.0, "net": 0.0} for m in months
            ],
            "balance_series": [],
        }
        if not ids:
            return response

        placeholders = ",".join("?" for _ in ids)
        cursor = await conn.execute(
            f"""
            SELECT strftime('%Y-%m', date) AS month,
                   COALESCE(SUM(CASE WHEN amount > 0 THEN amount END), 0) AS income,
                   COALESCE(SUM(CASE WHEN amount < 0 THEN -amount END), 0) AS expense
            FROM transactions
            WHERE transfer_id IS NULL AND account_id IN ({placeholders})
              AND date >= ? AND date <= ?
            GROUP BY month
            """,
            [*ids, start, end],
        )
        by_month = {row["month"]: row for row in await cursor.fetchall()}
        income = expense = 0.0
        for entry in response["monthly"]:
            row = by_month.get(entry["month"])
            if row is not None:
                entry["income"] = float(row["income"])
                entry["expense"] = float(row["expense"])
                entry["net"] = entry["income"] - entry["expense"]
            income += entry["income"]
            expense += entry["expense"]
        response["totals"] = {
            "income": income,
            "expense": expense,
            "net": income - expense,
            "savings_rate": round((income - expense) / income * 100, 1)
            if income
            else None,
        }

        response["expense_by_category"] = await stats_category_breakdown(
            conn, ids, start, end, expense=True
        )
        response["income_by_category"] = await stats_category_breakdown(
            conn, ids, start, end, expense=False
        )

        # Balance curve: opening balance + every entry (transfers included).
        cursor = await conn.execute(
            f"""
            SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
            WHERE account_id IN ({placeholders}) AND date < ?
            """,
            [*ids, start],
        )
        balance = sum(float(a["initial_balance"]) for a in scope) + float(
            (await cursor.fetchone())["total"]
        )
        cursor = await conn.execute(
            f"""
            SELECT date, SUM(amount) AS total FROM transactions
            WHERE account_id IN ({placeholders}) AND date >= ? AND date <= ?
            GROUP BY date
            """,
            [*ids, start, end],
        )
        deltas = {row["date"]: float(row["total"]) for row in await cursor.fetchall()}
        series = []
        day = start_day
        while day <= end_day:
            key = day.isoformat()
            balance += deltas.get(key, 0.0)
            series.append({"date": key, "balance": round(balance, 2)})
            day = date_type.fromordinal(day.toordinal() + 1)
        response["balance_series"] = downsample(series, STATS_MAX_POINTS)
    return response


# --------------------------------------------------------------------------- #
# Scheduled / recurring payments
# --------------------------------------------------------------------------- #

ScheduleFrequency = Literal["once", "daily", "weekly", "monthly", "quarterly", "yearly"]
OCCURRENCE_LIMIT = 500
OCCURRENCE_SCAN_LIMIT = 2500
OCCURRENCE_MAX_RANGE_DAYS = 400
FORECAST_MAX_POINTS = 60


class ScheduledIn(BaseModel):
    """A payment that repeats (or happens once) and is validated by the user."""

    name: Name120
    type: Literal["expense", "income", "transfer"]
    account_id: int
    to_account_id: int | None = None
    amount: float = Field(gt=0)
    category_id: int | None = None
    label_ids: list[int] = Field(default_factory=list)
    frequency: ScheduleFrequency
    interval_count: int = Field(default=1, ge=1, le=365)
    start_date: str = Field(pattern=DATE_PATTERN)
    end_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    max_occurrences: int | None = Field(default=None, ge=1, le=1000)
    active: bool = True
    debt_id: int | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _valid_dates(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value


class ScheduledConfirm(BaseModel):
    """Optional overrides when validating the next occurrence."""

    date: str | None = Field(default=None, pattern=DATE_PATTERN)
    amount: float | None = Field(default=None, gt=0)

    @field_validator("date")
    @classmethod
    def _valid_date(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                date_type.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Date invalide") from exc
        return value


class ScheduledMatch(BaseModel):
    """Attach an existing transaction to the next scheduled occurrence."""

    transaction_id: int


class ScheduledRestore(BaseModel):
    """Create the missing transaction for a past occurrence skipped by mistake."""

    due_date: str = Field(pattern=DATE_PATTERN)
    date: str | None = Field(default=None, pattern=DATE_PATTERN)
    amount: float | None = Field(default=None, gt=0)

    @field_validator("due_date", "date")
    @classmethod
    def _valid_restore_dates(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                date_type.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Date invalide") from exc
        return value


class ScheduledUnskip(BaseModel):
    """Roll back a mistaken skip so the due date becomes the next occurrence again."""

    due_date: str = Field(pattern=DATE_PATTERN)

    @field_validator("due_date")
    @classmethod
    def _valid_unskip_date(cls, value: str) -> str:
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value


def add_months(day: date_type, months: int) -> date_type:
    """Shift ``day`` by whole months, clamping to the end of short months."""
    total = day.year * 12 + (day.month - 1) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return date_type(year, month, min(day.day, last_day))


def occurrence_date(row: Any, index: int) -> date_type | None:
    """Date of the ``index``-th occurrence (0-based), or None once it is over."""
    max_occurrences = row["max_occurrences"]
    if max_occurrences is not None and index >= max_occurrences:
        return None
    frequency = row["frequency"]
    step = row["interval_count"] * index
    try:
        first = date_type.fromisoformat(row["start_date"])
        if frequency == "once":
            day = first if index == 0 else None
        elif frequency == "daily":
            day = first + timedelta(days=step)
        elif frequency == "weekly":
            day = first + timedelta(weeks=step)
        elif frequency == "monthly":
            day = add_months(first, step)
        elif frequency == "quarterly":
            day = add_months(first, 3 * step)
        else:
            day = add_months(first, 12 * step)
    except (ValueError, OverflowError):
        return None
    if day is None:
        return None
    if row["end_date"] and day.isoformat() > row["end_date"]:
        return None
    return day


def expand_occurrences(
    row: Any,
    date_from: str,
    date_to: str,
    today: str,
    include_late: bool,
) -> list[tuple[int, date_type]]:
    """Pending occurrences of a payment within a range (and overdue ones)."""
    found: list[tuple[int, date_type]] = []
    index = row["occurrences_done"]
    scanned = 0
    while scanned < OCCURRENCE_SCAN_LIMIT:
        day = occurrence_date(row, index)
        if day is None or day.isoformat() > date_to:
            break
        iso = day.isoformat()
        if iso >= date_from or (include_late and iso < today):
            found.append((index, day))
        index += 1
        scanned += 1
    return found


SCHEDULED_SELECT = """
SELECT s.*, a.name AS account_name, a.currency AS account_currency,
       ta.name AS to_account_name,
       c.name AS category_name, c.color AS category_color,
       pc.name AS category_parent_name
FROM scheduled_payments s
JOIN accounts a ON a.id = s.account_id
LEFT JOIN accounts ta ON ta.id = s.to_account_id
LEFT JOIN categories c ON c.id = s.category_id
LEFT JOIN categories pc ON pc.id = c.parent_id
"""


async def scheduled_label_ids(conn: Any, payment_id: int) -> list[int]:
    cursor = await conn.execute(
        "SELECT label_id FROM scheduled_payment_labels WHERE payment_id = ?",
        (payment_id,),
    )
    return [row["label_id"] for row in await cursor.fetchall()]


async def shape_scheduled(conn: Any, row: Any) -> dict[str, Any]:
    payment = dict(row)
    today = date_type.today().isoformat()
    payment["active"] = bool(payment["active"])
    pending = occurrence_date(row, row["occurrences_done"])
    payment["next_date"] = pending.isoformat() if pending else None
    payment["finished"] = pending is None
    payment["overdue"] = bool(pending and pending.isoformat() < today)
    payment["paused"] = not payment["active"]
    if payment["category_name"]:
        payment["category"] = (
            f"{payment['category_parent_name']} › {payment['category_name']}"
            if payment["category_parent_name"]
            else payment["category_name"]
        )
    else:
        payment["category"] = ""
    cursor = await conn.execute(
        """
        SELECT l.id, l.name, l.color
        FROM scheduled_payment_labels sl JOIN labels l ON l.id = sl.label_id
        WHERE sl.payment_id = ? ORDER BY l.name COLLATE NOCASE ASC
        """,
        (payment["id"],),
    )
    payment["labels"] = [dict(label) for label in await cursor.fetchall()]
    return payment


async def fetch_scheduled(conn: Any, payment_id: int) -> dict[str, Any]:
    cursor = await conn.execute(SCHEDULED_SELECT + " WHERE s.id = ?", (payment_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Paiement planifié introuvable")
    return await shape_scheduled(conn, row)


def scheduled_as_transaction(
    payload: ScheduledIn, date: str, amount: float | None = None
) -> TransactionIn:
    """The transaction an occurrence of this payment would create."""
    is_transfer = payload.type == "transfer"
    return TransactionIn(
        type=payload.type,
        account_id=payload.account_id,
        to_account_id=payload.to_account_id if is_transfer else None,
        amount=amount if amount is not None else payload.amount,
        description=payload.name,
        category_id=None if is_transfer else payload.category_id,
        label_ids=[] if is_transfer else payload.label_ids,
        date=date,
    )


def normalise_schedule(payload: ScheduledIn) -> dict[str, Any]:
    """Coerce schedule fields that do not apply to the chosen frequency."""
    if payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=400,
            detail="La date de fin doit être postérieure à la première échéance",
        )
    interval, end_date, max_occurrences = (
        payload.interval_count,
        payload.end_date,
        payload.max_occurrences,
    )
    if payload.frequency == "once":
        interval, end_date, max_occurrences = 1, None, 1
    return {
        "interval_count": interval,
        "end_date": end_date,
        "max_occurrences": max_occurrences,
    }


async def save_scheduled_labels(conn: Any, payment_id: int, label_ids: list[int]) -> None:
    await conn.execute(
        "DELETE FROM scheduled_payment_labels WHERE payment_id = ?", (payment_id,)
    )
    for label_id in label_ids:
        await conn.execute(
            "INSERT INTO scheduled_payment_labels (payment_id, label_id) VALUES (?, ?)",
            (payment_id, label_id),
        )


@app.get("/api/scheduled")
async def list_scheduled() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            SCHEDULED_SELECT + " ORDER BY s.name COLLATE NOCASE ASC, s.id ASC"
        )
        return [await shape_scheduled(conn, row) for row in await cursor.fetchall()]


@app.get("/api/scheduled/occurrences")
async def scheduled_occurrences(
    date_from: str = Query(pattern=DATE_PATTERN),
    date_to: str = Query(pattern=DATE_PATTERN),
    include_late: bool = False,
) -> dict[str, Any]:
    """Pending occurrences in a date range, optionally with the overdue ones."""
    try:
        start_day = date_type.fromisoformat(date_from)
        end_day = date_type.fromisoformat(date_to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Date invalide") from exc
    if start_day > end_day:
        raise HTTPException(
            status_code=400, detail="La date de début doit précéder la date de fin"
        )
    if (end_day - start_day).days > OCCURRENCE_MAX_RANGE_DAYS:
        raise HTTPException(status_code=400, detail="Période trop longue")
    today = date_type.today().isoformat()

    async with db.get_connection() as conn:
        cursor = await conn.execute(SCHEDULED_SELECT + " WHERE s.active = 1")
        items: list[dict[str, Any]] = []
        for row in await cursor.fetchall():
            for index, day in expand_occurrences(
                row, date_from, date_to, today, include_late
            ):
                amount = float(row["amount"])
                if row["type"] == "expense":
                    signed = -amount
                elif row["type"] == "income":
                    signed = amount
                else:
                    signed = 0.0
                iso = day.isoformat()
                items.append(
                    {
                        "payment_id": row["id"],
                        "index": index,
                        "date": iso,
                        "late": iso < today,
                        "is_next": index == row["occurrences_done"],
                        "name": row["name"],
                        "type": row["type"],
                        "amount": amount,
                        "signed_amount": signed,
                        "account_id": row["account_id"],
                        "account_name": row["account_name"],
                        "to_account_id": row["to_account_id"],
                        "to_account_name": row["to_account_name"],
                        "currency": row["account_currency"],
                        "category_id": row["category_id"],
                        "category_name": row["category_name"],
                        "category_color": row["category_color"],
                    }
                )
    items.sort(key=lambda item: (item["date"], item["payment_id"], item["index"]))
    return {
        "items": items[:OCCURRENCE_LIMIT],
        "total": len(items),
        "truncated": len(items) > OCCURRENCE_LIMIT,
    }


@app.get("/api/scheduled/forecast")
async def scheduled_forecast(
    days: int = Query(default=30, ge=7, le=365),
    account_id: int | None = None,
    currency: str | None = Query(default=None, max_length=8),
    date_to: str | None = Query(default=None, pattern=DATE_PATTERN),
) -> dict[str, Any]:
    """Projected balance: current balance plus the pending scheduled payments.

    The horizon is ``days`` from today, or up to ``date_to`` when given.
    """
    today_day = date_type.today()
    today = today_day.isoformat()
    if date_to is not None:
        try:
            end_day = date_type.fromisoformat(date_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Date invalide") from exc
        if end_day < today_day:
            raise HTTPException(
                status_code=400, detail="La date de fin doit être aujourd’hui ou plus tard"
            )
        if (end_day - today_day).days > 365:
            raise HTTPException(status_code=400, detail="Horizon trop lointain")
    else:
        end_day = today_day + timedelta(days=days)
    end = end_day.isoformat()
    days = (end_day - today_day).days

    async with db.get_connection() as conn:
        accounts = await fetch_accounts(conn)
        scope, currencies, currency = select_scope(accounts, account_id, currency)
        ids = {a["id"] for a in scope}
        start_balance = sum(float(a["balance"]) for a in scope)

        deltas: dict[str, float] = {}
        incoming = outgoing = 0.0
        count = 0
        cursor = await conn.execute(SCHEDULED_SELECT + " WHERE s.active = 1")
        for row in await cursor.fetchall():
            amount = float(row["amount"])
            net = 0.0
            if row["type"] == "expense" and row["account_id"] in ids:
                net = -amount
            elif row["type"] == "income" and row["account_id"] in ids:
                net = amount
            elif row["type"] == "transfer":
                if row["account_id"] in ids:
                    net -= amount
                if row["to_account_id"] in ids:
                    net += amount
            if net == 0:
                continue
            for _, day in expand_occurrences(row, today, end, today, True):
                key = max(day.isoformat(), today)
                deltas[key] = deltas.get(key, 0.0) + net
                count += 1
                if net > 0:
                    incoming += net
                else:
                    outgoing += -net

    series = []
    balance = start_balance
    lowest = start_balance
    day = today_day
    while day <= end_day:
        balance += deltas.get(day.isoformat(), 0.0)
        lowest = min(lowest, balance)
        series.append({"date": day.isoformat(), "balance": round(balance, 2)})
        day += timedelta(days=1)
    return {
        "currency": currency,
        "currencies": currencies,
        "account_id": account_id,
        "days": days,
        "date_from": today,
        "date_to": end,
        "start_balance": round(start_balance, 2),
        "end_balance": round(balance, 2),
        "min_balance": round(lowest, 2),
        "incoming": round(incoming, 2),
        "outgoing": round(outgoing, 2),
        "count": count,
        "series": downsample(series, FORECAST_MAX_POINTS),
    }


async def ensure_debt_exists(conn: Any, debt_id: int | None) -> None:
    if debt_id is None:
        return
    cursor = await conn.execute("SELECT id FROM debts WHERE id = ?", (debt_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=400, detail="Dette introuvable")


@app.post("/api/scheduled", status_code=201)
async def create_scheduled(payload: ScheduledIn) -> dict[str, Any]:
    schedule = normalise_schedule(payload)
    async with db.get_connection() as conn:
        await ensure_debt_exists(conn, payload.debt_id)
        label_ids = await validate_transaction_payload(
            conn, scheduled_as_transaction(payload, payload.start_date)
        )
        is_transfer = payload.type == "transfer"
        cursor = await conn.execute(
            """
            INSERT INTO scheduled_payments
                (name, type, account_id, to_account_id, amount, category_id,
                 frequency, interval_count, start_date, end_date, max_occurrences,
                 active, debt_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name,
                payload.type,
                payload.account_id,
                payload.to_account_id if is_transfer else None,
                payload.amount,
                None if is_transfer else payload.category_id,
                payload.frequency,
                schedule["interval_count"],
                payload.start_date,
                schedule["end_date"],
                schedule["max_occurrences"],
                int(payload.active),
                payload.debt_id,
            ),
        )
        payment_id = cursor.lastrowid
        await save_scheduled_labels(conn, payment_id, label_ids)
        await conn.commit()
        return await fetch_scheduled(conn, payment_id)


@app.get("/api/scheduled/{scheduled_id}")
async def get_scheduled(scheduled_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await fetch_scheduled(conn, scheduled_id)


@app.get("/api/scheduled/{scheduled_id}/history")
async def scheduled_history(scheduled_id: int) -> dict[str, Any]:
    """Past occurrences with linked transactions (confirmed vs skipped)."""
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM scheduled_payments WHERE id = ?", (scheduled_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Paiement planifié introuvable")

        payment = await fetch_scheduled(conn, scheduled_id)
        planned_amount = float(row["amount"])
        done = int(row["occurrences_done"] or 0)
        planned_dates: list[str] = []
        for index in range(done):
            day = occurrence_date(row, index)
            if day is not None:
                planned_dates.append(day.isoformat())

        cursor = await conn.execute(
            TRANSACTION_SELECT
            + " WHERE t.scheduled_payment_id = ? ORDER BY t.date ASC, t.id ASC",
            (scheduled_id,),
        )
        linked = [shape_transaction(tx_row) for tx_row in await cursor.fetchall()]
        # Match each linked tx to the nearest unused planned date (tx-first so a
        # later confirm after a skip lands on the right slot).
        unused_dates = list(planned_dates)
        items: list[dict[str, Any]] = []

        for tx in linked:
            tx_day = date_type.fromisoformat(str(tx["date"]))
            due_date: str | None = None
            if unused_dates:
                best_i = 0
                best_dist = abs(
                    (date_type.fromisoformat(unused_dates[0]) - tx_day).days
                )
                for i, planned_iso in enumerate(unused_dates[1:], start=1):
                    dist = abs(
                        (date_type.fromisoformat(planned_iso) - tx_day).days
                    )
                    if dist < best_dist:
                        best_dist = dist
                        best_i = i
                due_date = unused_dates.pop(best_i)
            items.append(
                {
                    "date": due_date or str(tx["date"]),
                    "due_date": due_date or str(tx["date"]),
                    "operation_date": str(tx["date"]),
                    "amount": abs(float(tx["amount"])),
                    "status": "confirmed",
                    "transaction_id": tx["id"],
                }
            )

        for planned_iso in unused_dates:
            items.append(
                {
                    "date": planned_iso,
                    "due_date": planned_iso,
                    "operation_date": None,
                    "amount": planned_amount,
                    "status": "skipped",
                    "transaction_id": None,
                }
            )

        items.sort(
            key=lambda entry: (entry["due_date"], entry["transaction_id"] or 0)
        )
        total = round(
            sum(
                float(entry["amount"])
                for entry in items
                if entry["status"] == "confirmed"
            ),
            2,
        )
        return {
            "payment": payment,
            "items": items,
            "total": total,
            "currency": payment.get("account_currency") or "EUR",
        }


@app.put("/api/scheduled/{scheduled_id}")
async def update_scheduled(scheduled_id: int, payload: ScheduledIn) -> dict[str, Any]:
    schedule = normalise_schedule(payload)
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM scheduled_payments WHERE id = ?", (scheduled_id,)
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Paiement planifié introuvable")
        await ensure_debt_exists(conn, payload.debt_id)

        # A closed account stays usable for a payment that already targets it.
        current_accounts = {
            account_id
            for account_id in (existing["account_id"], existing["to_account_id"])
            if account_id is not None
        }
        label_ids = await validate_transaction_payload(
            conn,
            scheduled_as_transaction(payload, payload.start_date),
            allowed_archived=current_accounts,
        )

        # A new rhythm restarts the count so the first occurrence is the start date.
        rhythm_changed = (
            existing["start_date"] != payload.start_date
            or existing["frequency"] != payload.frequency
            or existing["interval_count"] != schedule["interval_count"]
        )
        occurrences_done = 0 if rhythm_changed else existing["occurrences_done"]
        is_transfer = payload.type == "transfer"
        await conn.execute(
            """
            UPDATE scheduled_payments
            SET name = ?, type = ?, account_id = ?, to_account_id = ?, amount = ?,
                category_id = ?, frequency = ?, interval_count = ?, start_date = ?,
                end_date = ?, max_occurrences = ?, occurrences_done = ?, active = ?,
                debt_id = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.name,
                payload.type,
                payload.account_id,
                payload.to_account_id if is_transfer else None,
                payload.amount,
                None if is_transfer else payload.category_id,
                payload.frequency,
                schedule["interval_count"],
                payload.start_date,
                schedule["end_date"],
                schedule["max_occurrences"],
                occurrences_done,
                int(payload.active),
                payload.debt_id,
                scheduled_id,
            ),
        )
        await save_scheduled_labels(conn, scheduled_id, label_ids)
        await conn.commit()
        return await fetch_scheduled(conn, scheduled_id)


async def load_pending_occurrence(
    conn: Any, scheduled_id: int
) -> tuple[Any, date_type]:
    cursor = await conn.execute(
        "SELECT * FROM scheduled_payments WHERE id = ?", (scheduled_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Paiement planifié introuvable")
    if not row["active"]:
        raise HTTPException(status_code=400, detail="Ce paiement planifié est en pause")
    pending = occurrence_date(row, row["occurrences_done"])
    if pending is None:
        raise HTTPException(status_code=400, detail="Plus aucune échéance à venir")
    return row, pending


async def advance_scheduled_and_link(
    conn: Any, scheduled_id: int, transaction_id: int | None
) -> None:
    await conn.execute(
        """
        UPDATE scheduled_payments
        SET occurrences_done = occurrences_done + 1, updated_at = datetime('now')
        WHERE id = ?
        """,
        (scheduled_id,),
    )
    if transaction_id is not None:
        await conn.execute(
            "UPDATE transactions SET scheduled_payment_id = ? WHERE id = ?",
            (scheduled_id, transaction_id),
        )


@app.post("/api/scheduled/{scheduled_id}/confirm")
async def confirm_scheduled(
    scheduled_id: int, payload: ScheduledConfirm | None = None
) -> dict[str, Any]:
    """Turn the next occurrence into a real transaction and move on."""
    overrides = payload or ScheduledConfirm()
    async with db.get_connection() as conn:
        row, pending = await load_pending_occurrence(conn, scheduled_id)
        date = overrides.date or pending.isoformat()
        debt_id = row["debt_id"]
        if debt_id:
            debt = await fetch_debt(conn, int(debt_id))
            pay_account = debt.get("payment_account_id") or row["account_id"]
            debt_payload = debt_payment_from_next(
                debt.get("next_payment"),
                date=date,
                amount_override=overrides.amount,
                payment_account_id=pay_account,
                note=row["name"] or "",
            )
            result = await apply_debt_payment(conn, int(debt_id), debt_payload)
            link_tx_id = result["expense_tx_id"] or result["tx_id"]
            await advance_scheduled_and_link(conn, scheduled_id, link_tx_id)
            await conn.commit()
            response: dict[str, Any] = {
                "scheduled": await fetch_scheduled(conn, scheduled_id),
                "debt": await fetch_debt(conn, int(debt_id)),
                "payment": result["payment"],
                "debt_repayment": True,
            }
            if link_tx_id is not None:
                response["transaction"] = await fetch_transaction(conn, link_tx_id)
            return response

        tx_payload = TransactionIn(
            type=row["type"],
            account_id=row["account_id"],
            to_account_id=row["to_account_id"],
            amount=overrides.amount if overrides.amount is not None else row["amount"],
            description=row["name"],
            category_id=row["category_id"],
            label_ids=await scheduled_label_ids(conn, scheduled_id),
            date=date,
        )
        label_ids = await validate_transaction_payload(conn, tx_payload)
        tx_id = await insert_transaction(conn, tx_payload, label_ids)
        await advance_scheduled_and_link(conn, scheduled_id, tx_id)
        await conn.commit()
        return {
            "transaction": await fetch_transaction(conn, tx_id),
            "scheduled": await fetch_scheduled(conn, scheduled_id),
            "debt_repayment": False,
        }


@app.post("/api/scheduled/{scheduled_id}/match")
async def match_scheduled(
    scheduled_id: int, payload: ScheduledMatch
) -> dict[str, Any]:
    """Link an existing transaction to the next occurrence (no duplicate tx)."""
    async with db.get_connection() as conn:
        row, pending = await load_pending_occurrence(conn, scheduled_id)
        tx = await fetch_transaction(conn, payload.transaction_id)
        if tx.get("scheduled_payment_id"):
            raise HTTPException(
                status_code=400, detail="Cette opération est déjà rapprochée"
            )
        if tx["type"] != row["type"]:
            raise HTTPException(
                status_code=400,
                detail="Le type de l’opération ne correspond pas au paiement planifié",
            )
        debt_id = row["debt_id"]
        if debt_id:
            debt = await fetch_debt(conn, int(debt_id))
            pay_account = debt.get("payment_account_id") or row["account_id"]
            debt_payload = debt_payment_from_next(
                debt.get("next_payment"),
                date=tx["date"] or pending.isoformat(),
                amount_override=abs(float(tx["amount"])),
                payment_account_id=pay_account,
                note=row["name"] or "",
            )
            result = await apply_debt_payment(
                conn,
                int(debt_id),
                debt_payload,
                existing_expense_tx_id=payload.transaction_id,
            )
            await advance_scheduled_and_link(
                conn, scheduled_id, payload.transaction_id
            )
            await conn.commit()
            return {
                "transaction": await fetch_transaction(conn, payload.transaction_id),
                "scheduled": await fetch_scheduled(conn, scheduled_id),
                "debt": await fetch_debt(conn, int(debt_id)),
                "payment": result["payment"],
                "debt_repayment": True,
            }

        await advance_scheduled_and_link(conn, scheduled_id, payload.transaction_id)
        await conn.commit()
        return {
            "transaction": await fetch_transaction(conn, payload.transaction_id),
            "scheduled": await fetch_scheduled(conn, scheduled_id),
            "debt_repayment": False,
        }


@app.post("/api/scheduled/{scheduled_id}/skip")
async def skip_scheduled(scheduled_id: int) -> dict[str, Any]:
    """Pass the next occurrence without creating a transaction."""
    async with db.get_connection() as conn:
        await load_pending_occurrence(conn, scheduled_id)
        await conn.execute(
            """
            UPDATE scheduled_payments
            SET occurrences_done = occurrences_done + 1, updated_at = datetime('now')
            WHERE id = ?
            """,
            (scheduled_id,),
        )
        await conn.commit()
        return await fetch_scheduled(conn, scheduled_id)


@app.post("/api/scheduled/{scheduled_id}/restore")
async def restore_scheduled(
    scheduled_id: int, payload: ScheduledRestore
) -> dict[str, Any]:
    """Confirm a past skipped occurrence without advancing the counter again."""
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM scheduled_payments WHERE id = ?", (scheduled_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Paiement planifié introuvable")

        done = int(row["occurrences_done"] or 0)
        planned_dates: list[str] = []
        for index in range(done):
            day = occurrence_date(row, index)
            if day is not None:
                planned_dates.append(day.isoformat())
        if payload.due_date not in planned_dates:
            raise HTTPException(
                status_code=400,
                detail="Cette échéance n’appartient pas à l’historique du paiement",
            )

        cursor = await conn.execute(
            TRANSACTION_SELECT
            + " WHERE t.scheduled_payment_id = ? ORDER BY t.date ASC, t.id ASC",
            (scheduled_id,),
        )
        linked = [shape_transaction(tx_row) for tx_row in await cursor.fetchall()]
        unused_dates = list(planned_dates)
        for tx in linked:
            tx_day = date_type.fromisoformat(str(tx["date"]))
            if not unused_dates:
                break
            best_i = 0
            best_dist = abs(
                (date_type.fromisoformat(unused_dates[0]) - tx_day).days
            )
            for i, planned_iso in enumerate(unused_dates[1:], start=1):
                dist = abs(
                    (date_type.fromisoformat(planned_iso) - tx_day).days
                )
                if dist < best_dist:
                    best_dist = dist
                    best_i = i
            unused_dates.pop(best_i)
        if payload.due_date not in unused_dates:
            raise HTTPException(
                status_code=400,
                detail="Cette échéance est déjà confirmée",
            )

        op_date = payload.date or payload.due_date
        debt_id = row["debt_id"]
        if debt_id:
            debt = await fetch_debt(conn, int(debt_id))
            pay_account = debt.get("payment_account_id") or row["account_id"]
            debt_payload = debt_payment_from_next(
                debt.get("next_payment"),
                date=op_date,
                amount_override=payload.amount,
                payment_account_id=pay_account,
                note=row["name"] or "",
            )
            result = await apply_debt_payment(conn, int(debt_id), debt_payload)
            link_tx_id = result["expense_tx_id"] or result["tx_id"]
            if link_tx_id is not None:
                await conn.execute(
                    "UPDATE transactions SET scheduled_payment_id = ? WHERE id = ?",
                    (scheduled_id, link_tx_id),
                )
            await conn.commit()
            response: dict[str, Any] = {
                "scheduled": await fetch_scheduled(conn, scheduled_id),
                "debt": await fetch_debt(conn, int(debt_id)),
                "payment": result["payment"],
                "debt_repayment": True,
            }
            if link_tx_id is not None:
                response["transaction"] = await fetch_transaction(conn, link_tx_id)
            return response

        tx_payload = TransactionIn(
            type=row["type"],
            account_id=row["account_id"],
            to_account_id=row["to_account_id"],
            amount=payload.amount if payload.amount is not None else row["amount"],
            description=row["name"],
            category_id=row["category_id"],
            label_ids=await scheduled_label_ids(conn, scheduled_id),
            date=op_date,
        )
        label_ids = await validate_transaction_payload(conn, tx_payload)
        tx_id = await insert_transaction(conn, tx_payload, label_ids)
        await conn.execute(
            "UPDATE transactions SET scheduled_payment_id = ? WHERE id = ?",
            (scheduled_id, tx_id),
        )
        await conn.commit()
        return {
            "transaction": await fetch_transaction(conn, tx_id),
            "scheduled": await fetch_scheduled(conn, scheduled_id),
            "debt_repayment": False,
        }


@app.post("/api/scheduled/{scheduled_id}/unskip")
async def unskip_scheduled(
    scheduled_id: int, payload: ScheduledUnskip
) -> dict[str, Any]:
    """Undo a skip (and later trailing skips) so due_date is the next occurrence."""
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT * FROM scheduled_payments WHERE id = ?", (scheduled_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Paiement planifié introuvable")

        done = int(row["occurrences_done"] or 0)
        planned: list[tuple[int, str]] = []
        for index in range(done):
            day = occurrence_date(row, index)
            if day is not None:
                planned.append((index, day.isoformat()))
        target = next(
            (entry for entry in planned if entry[1] == payload.due_date), None
        )
        if target is None:
            raise HTTPException(
                status_code=400,
                detail="Cette échéance n’appartient pas à l’historique du paiement",
            )
        target_index, _ = target

        planned_dates = [date for _, date in planned]
        cursor = await conn.execute(
            TRANSACTION_SELECT
            + " WHERE t.scheduled_payment_id = ? ORDER BY t.date ASC, t.id ASC",
            (scheduled_id,),
        )
        linked = [shape_transaction(tx_row) for tx_row in await cursor.fetchall()]
        unused_dates = list(planned_dates)
        for tx in linked:
            tx_day = date_type.fromisoformat(str(tx["date"]))
            if not unused_dates:
                break
            best_i = 0
            best_dist = abs(
                (date_type.fromisoformat(unused_dates[0]) - tx_day).days
            )
            for i, planned_iso in enumerate(unused_dates[1:], start=1):
                dist = abs(
                    (date_type.fromisoformat(planned_iso) - tx_day).days
                )
                if dist < best_dist:
                    best_dist = dist
                    best_i = i
            unused_dates.pop(best_i)
        skipped = set(unused_dates)
        if payload.due_date not in skipped:
            raise HTTPException(
                status_code=400,
                detail="Cette échéance est déjà confirmée",
            )
        later = [date for idx, date in planned if idx >= target_index]
        if any(date not in skipped for date in later):
            raise HTTPException(
                status_code=400,
                detail="Impossible de reprogrammer : une échéance ultérieure est déjà confirmée",
            )

        await conn.execute(
            """
            UPDATE scheduled_payments
            SET occurrences_done = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (target_index, scheduled_id),
        )
        await conn.commit()
        return await fetch_scheduled(conn, scheduled_id)


@app.delete(
    "/api/scheduled/{scheduled_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_scheduled(scheduled_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "DELETE FROM scheduled_payments WHERE id = ?", (scheduled_id,)
        )
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Paiement planifié introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Transaction templates
# --------------------------------------------------------------------------- #


class TemplateIn(BaseModel):
    """A saved set of transaction fields; the amount is optional."""

    name: Name120
    type: Literal["expense", "income", "transfer"]
    account_id: int
    to_account_id: int | None = None
    amount: float | None = Field(default=None, gt=0)
    description: str = Field(default="", max_length=200)
    category_id: int | None = None
    label_ids: list[int] = Field(default_factory=list)


TEMPLATE_SELECT = """
SELECT m.*, a.name AS account_name, a.currency AS account_currency,
       ta.name AS to_account_name,
       c.name AS category_name, c.color AS category_color,
       pc.name AS category_parent_name
FROM transaction_templates m
JOIN accounts a ON a.id = m.account_id
LEFT JOIN accounts ta ON ta.id = m.to_account_id
LEFT JOIN categories c ON c.id = m.category_id
LEFT JOIN categories pc ON pc.id = c.parent_id
"""


async def shape_templates(conn: Any, rows: list[Any]) -> list[dict[str, Any]]:
    templates = [dict(row) for row in rows]
    labels: dict[int, list[dict[str, Any]]] = {}
    if templates:
        placeholders = ",".join("?" for _ in templates)
        cursor = await conn.execute(
            f"""
            SELECT tl.template_id, l.id, l.name, l.color
            FROM template_labels tl JOIN labels l ON l.id = tl.label_id
            WHERE tl.template_id IN ({placeholders})
            ORDER BY l.name COLLATE NOCASE ASC
            """,
            [template["id"] for template in templates],
        )
        for row in await cursor.fetchall():
            labels.setdefault(row["template_id"], []).append(
                {"id": row["id"], "name": row["name"], "color": row["color"]}
            )
    for template in templates:
        template["labels"] = labels.get(template["id"], [])
        template["label_ids"] = [label["id"] for label in template["labels"]]
        if template["category_name"]:
            template["category"] = (
                f"{template['category_parent_name']} › {template['category_name']}"
                if template["category_parent_name"]
                else template["category_name"]
            )
        else:
            template["category"] = ""
    return templates


async def fetch_template(conn: Any, template_id: int) -> dict[str, Any]:
    cursor = await conn.execute(TEMPLATE_SELECT + " WHERE m.id = ?", (template_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Modèle introuvable")
    return (await shape_templates(conn, [row]))[0]


async def validate_template(
    conn: Any, payload: TemplateIn, allowed_archived: set[int] | None = None
) -> list[int]:
    """Same rules as a real transaction; a missing amount is replaced by 1."""
    is_transfer = payload.type == "transfer"
    check = TransactionIn(
        type=payload.type,
        account_id=payload.account_id,
        to_account_id=payload.to_account_id if is_transfer else None,
        amount=payload.amount or 1,
        description=payload.description,
        category_id=None if is_transfer else payload.category_id,
        label_ids=[] if is_transfer else payload.label_ids,
        date=date_type.today().isoformat(),
    )
    return await validate_transaction_payload(conn, check, allowed_archived)


async def save_template_labels(conn: Any, template_id: int, label_ids: list[int]) -> None:
    await conn.execute("DELETE FROM template_labels WHERE template_id = ?", (template_id,))
    for label_id in label_ids:
        await conn.execute(
            "INSERT INTO template_labels (template_id, label_id) VALUES (?, ?)",
            (template_id, label_id),
        )


@app.get("/api/templates")
async def list_templates() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            TEMPLATE_SELECT + " ORDER BY m.name COLLATE NOCASE ASC, m.id ASC"
        )
        return await shape_templates(conn, await cursor.fetchall())


@app.post("/api/templates", status_code=201)
async def create_template(payload: TemplateIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        label_ids = await validate_template(conn, payload)
        is_transfer = payload.type == "transfer"
        cursor = await conn.execute(
            """
            INSERT INTO transaction_templates
                (name, type, account_id, to_account_id, amount, description,
                 category_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name,
                payload.type,
                payload.account_id,
                payload.to_account_id if is_transfer else None,
                payload.amount,
                payload.description.strip(),
                None if is_transfer else payload.category_id,
            ),
        )
        template_id = cursor.lastrowid
        await save_template_labels(conn, template_id, label_ids)
        await conn.commit()
        return await fetch_template(conn, template_id)


@app.get("/api/templates/{template_id}")
async def get_template(template_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await fetch_template(conn, template_id)


@app.put("/api/templates/{template_id}")
async def update_template(template_id: int, payload: TemplateIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT account_id, to_account_id FROM transaction_templates WHERE id = ?",
            (template_id,),
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Modèle introuvable")
        current = {
            account_id
            for account_id in (existing["account_id"], existing["to_account_id"])
            if account_id is not None
        }
        label_ids = await validate_template(conn, payload, current)
        is_transfer = payload.type == "transfer"
        await conn.execute(
            """
            UPDATE transaction_templates
            SET name = ?, type = ?, account_id = ?, to_account_id = ?, amount = ?,
                description = ?, category_id = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.name,
                payload.type,
                payload.account_id,
                payload.to_account_id if is_transfer else None,
                payload.amount,
                payload.description.strip(),
                None if is_transfer else payload.category_id,
                template_id,
            ),
        )
        await save_template_labels(conn, template_id, label_ids)
        await conn.commit()
        return await fetch_template(conn, template_id)


@app.delete(
    "/api/templates/{template_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_template(template_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "DELETE FROM transaction_templates WHERE id = ?", (template_id,)
        )
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Modèle introuvable")
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Goals & debts
# --------------------------------------------------------------------------- #


class GoalIn(BaseModel):
    name: Name120
    account_id: int
    target_amount: float = Field(gt=0)
    deadline: str | None = Field(default=None, pattern=DATE_PATTERN)
    color: str = Field(default=db.DEFAULT_ACCOUNT_COLOR, pattern=HEX_COLOR)

    @field_validator("deadline")
    @classmethod
    def _valid_deadline(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value


class DebtIn(BaseModel):
    name: Name120
    direction: Literal["i_owe", "owed_to_me"]
    counterparty: str = Field(default="", max_length=120)
    currency: str = Field(default="EUR", min_length=1, max_length=8)
    original_amount: float = Field(gt=0)
    remaining_amount: float | None = Field(default=None, ge=0)
    account_id: int | None = None
    due_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    annual_rate: float | None = Field(default=None, ge=0, le=100)
    duration_months: int | None = Field(default=None, gt=0, le=600)
    insurance_monthly: float | None = Field(default=None, ge=0)
    monthly_payment: float | None = Field(default=None, gt=0)
    first_payment: float | None = Field(default=None, gt=0)
    start_date: str | None = Field(default=None, pattern=DATE_PATTERN)
    payment_account_id: int | None = None

    @field_validator("due_date", "start_date")
    @classmethod
    def _valid_dates(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("counterparty")
    @classmethod
    def _counterparty(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _resolve_loan_terms(self) -> "DebtIn":
        rate, mensualite = loan_schedule.resolve_terms(
            principal=float(self.original_amount),
            months=self.duration_months,
            monthly_payment_ttc=self.monthly_payment,
            insurance_monthly=self.insurance_monthly,
            annual_rate_percent=self.annual_rate,
        )
        self.annual_rate = rate
        self.monthly_payment = mensualite
        return self


class DebtPaymentIn(BaseModel):
    amount: float | None = Field(default=None, gt=0)
    principal: float | None = Field(default=None, ge=0)
    interest: float | None = Field(default=None, ge=0)
    insurance: float | None = Field(default=None, ge=0)
    date: str = Field(pattern=DATE_PATTERN)
    note: str = Field(default="", max_length=200)
    create_transaction: bool = True
    payment_account_id: int | None = None

    @field_validator("date")
    @classmethod
    def _valid_date(cls, value: str) -> str:
        try:
            date_type.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date invalide") from exc
        return value

    @model_validator(mode="after")
    def _split_or_amount(self) -> "DebtPaymentIn":
        has_split = any(
            value is not None
            for value in (self.principal, self.interest, self.insurance)
        )
        if has_split:
            principal = float(self.principal or 0)
            interest = float(self.interest or 0)
            insurance = float(self.insurance or 0)
            total = loan_schedule.round_money(principal + interest + insurance)
            if total <= 0:
                raise ValueError("Indiquez un montant de remboursement")
            if self.amount is not None and abs(float(self.amount) - total) > 0.02:
                raise ValueError("Le total ne correspond pas au découpage")
            self.principal = loan_schedule.round_money(principal)
            self.interest = loan_schedule.round_money(interest)
            self.insurance = loan_schedule.round_money(insurance)
            self.amount = total
        elif self.amount is not None:
            # Legacy: whole payment reduces capital.
            self.principal = loan_schedule.round_money(float(self.amount))
            self.interest = 0.0
            self.insurance = 0.0
        else:
            raise ValueError("Indiquez un montant de remboursement")
        return self


class BackupImportIn(BaseModel):
    format: str
    format_version: int
    exported_at: str | None = None
    app_version: str | None = None
    data: dict[str, list[dict[str, Any]]]


async def shape_goal(conn: Any, row: Any) -> dict[str, Any]:
    goal = dict(row)
    account = await enrich_account(conn, await get_account_row(conn, goal["account_id"], "Compte introuvable"))
    current = max(0.0, float(account["balance"]))
    target = float(goal["target_amount"])
    percent = round(min(100.0, current / target * 100), 1) if target > 0 else 0.0
    reached = current >= target
    return {
        "id": goal["id"],
        "name": goal["name"],
        "account_id": goal["account_id"],
        "account_name": account["name"],
        "currency": account["currency"],
        "target_amount": target,
        "deadline": goal["deadline"],
        "color": goal["color"] or db.DEFAULT_ACCOUNT_COLOR,
        "current": current,
        "remaining": max(0.0, target - current),
        "percent": percent,
        "reached": reached,
        "status": "ok" if reached else ("warning" if percent >= WARNING_THRESHOLD else "ok"),
        "created_at": goal["created_at"],
        "updated_at": goal["updated_at"],
    }


async def list_shaped_goals(conn: Any) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        "SELECT * FROM goals ORDER BY name COLLATE NOCASE ASC, id ASC"
    )
    return [await shape_goal(conn, row) for row in await cursor.fetchall()]


async def fetch_goal(conn: Any, goal_id: int) -> dict[str, Any]:
    cursor = await conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Objectif introuvable")
    return await shape_goal(conn, row)


async def shape_debt(
    conn: Any, row: Any, *, include_schedule: bool = True
) -> dict[str, Any]:
    debt = dict(row)
    account_name = None
    account_type = None
    if debt["account_id"] is not None:
        cursor = await conn.execute(
            "SELECT name, type FROM accounts WHERE id = ?", (debt["account_id"],)
        )
        account = await cursor.fetchone()
        if account:
            account_name = account["name"]
            account_type = account["type"]
    payment_account_name = None
    payment_account_id = debt.get("payment_account_id")
    if payment_account_id is not None:
        cursor = await conn.execute(
            "SELECT name FROM accounts WHERE id = ?", (payment_account_id,)
        )
        pay_account = await cursor.fetchone()
        payment_account_name = pay_account["name"] if pay_account else None
    remaining = float(debt["remaining_amount"])
    original = float(debt["original_amount"])
    paid = max(0.0, original - remaining)
    percent = round(min(100.0, paid / original * 100), 1) if original > 0 else 0.0
    annual_rate = debt.get("annual_rate")
    duration_months = debt.get("duration_months")
    insurance_monthly = (
        float(debt["insurance_monthly"] or 0)
        if debt.get("insurance_monthly") is not None
        else None
    )
    monthly_payment = (
        float(debt["monthly_payment"])
        if debt.get("monthly_payment") is not None
        else None
    )
    first_payment = (
        float(debt["first_payment"])
        if debt.get("first_payment") is not None
        else None
    )
    start_date = debt.get("start_date")
    shaped: dict[str, Any] = {
        "id": debt["id"],
        "name": debt["name"],
        "direction": debt["direction"],
        "counterparty": debt["counterparty"],
        "currency": debt["currency"],
        "original_amount": original,
        "remaining_amount": remaining,
        "paid_amount": paid,
        "percent": percent,
        "settled": remaining <= 0,
        "account_id": debt["account_id"],
        "account_name": account_name,
        "account_type": account_type,
        "due_date": debt["due_date"],
        "annual_rate": float(annual_rate) if annual_rate is not None else None,
        "duration_months": int(duration_months) if duration_months is not None else None,
        "insurance_monthly": insurance_monthly,
        "monthly_payment": monthly_payment,
        "first_payment": first_payment,
        "start_date": start_date,
        "payment_account_id": payment_account_id,
        "payment_account_name": payment_account_name,
        "scheduled_payment_id": None,
        "next_payment": None,
        "schedule": [],
        "cost_estimate": None,
        "estimated_end_date": None,
        "estimated_months": None,
        "created_at": debt["created_at"],
        "updated_at": debt["updated_at"],
    }
    cursor = await conn.execute(
        """
        SELECT id FROM scheduled_payments
        WHERE debt_id = ? AND active = 1
        ORDER BY id DESC
        LIMIT 1
        """,
        (debt["id"],),
    )
    linked_scheduled = await cursor.fetchone()
    if linked_scheduled:
        shaped["scheduled_payment_id"] = linked_scheduled["id"]
    has_terms = bool(
        duration_months and remaining > 0 and (monthly_payment or annual_rate is not None)
    )
    if include_schedule and has_terms:
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM debt_payments WHERE debt_id = ?",
            (debt["id"],),
        )
        paid_count = int((await cursor.fetchone())["n"])
        months_left = max(1, int(duration_months) - paid_count)
        insurance = float(insurance_monthly or 0)
        shaped["next_payment"] = loan_schedule.next_installment(
            remaining,
            months_left=months_left,
            monthly_payment_ttc=monthly_payment,
            insurance_monthly=insurance,
            first_payment_ttc=first_payment,
            payments_made=paid_count,
            annual_rate_percent=float(annual_rate) if annual_rate is not None else None,
            original_principal=original,
            original_months=int(duration_months),
        )
        full = loan_schedule.build_schedule(
            original,
            int(duration_months),
            monthly_payment_ttc=monthly_payment,
            insurance_monthly=insurance,
            first_payment_ttc=first_payment,
            annual_rate_percent=float(annual_rate) if annual_rate is not None else None,
            start_date=start_date,
        )
        shaped["schedule"] = full[paid_count:]
        shaped["cost_estimate"] = loan_schedule.estimate_total_cost(
            original,
            int(duration_months),
            monthly_payment_ttc=monthly_payment,
            insurance_monthly=insurance,
            first_payment_ttc=first_payment,
            annual_rate_percent=float(annual_rate) if annual_rate is not None else None,
        )
    elif (
        include_schedule
        and account_type == "credit"
        and monthly_payment
        and remaining > 0
    ):
        # Renouvelable: indicative split (no amortization table).
        # Optional TAEG → interest ≈ encours × TAEG/12 (personal tracking approx).
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM debt_payments WHERE debt_id = ?",
            (debt["id"],),
        )
        paid_count = int((await cursor.fetchone())["n"])
        insurance = float(insurance_monthly or 0)
        total = float(monthly_payment)
        if paid_count == 0 and first_payment is not None:
            total = float(first_payment)
        insurance_part = min(insurance, total)
        leftover = max(0.0, total - insurance_part)
        interest = 0.0
        if annual_rate is not None and float(annual_rate) > 0:
            interest = loan_schedule.round_money(
                remaining * float(annual_rate) / 100.0 / 12.0
            )
            interest = min(interest, leftover)
        principal = loan_schedule.round_money(
            min(remaining, max(0.0, leftover - interest))
        )
        payoff = loan_schedule.estimate_revolving_payoff(
            remaining,
            monthly_payment_ttc=float(monthly_payment),
            insurance_monthly=insurance,
            annual_rate_percent=float(annual_rate)
            if annual_rate is not None
            else None,
        )
        shaped["next_payment"] = {
            "principal": principal,
            "interest": interest,
            "insurance": insurance_part,
            "total": loan_schedule.round_money(principal + interest + insurance_part),
            "months_left": payoff["months"] if payoff else None,
        }
        if payoff:
            shaped["estimated_end_date"] = payoff["estimated_end_date"]
            shaped["estimated_months"] = payoff["months"]
    return shaped


async def list_shaped_debts(conn: Any) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        """
        SELECT * FROM debts
        ORDER BY CASE WHEN remaining_amount > 0 THEN 0 ELSE 1 END,
                 name COLLATE NOCASE ASC, id ASC
        """
    )
    return [await shape_debt(conn, row) for row in await cursor.fetchall()]


async def fetch_debt(conn: Any, debt_id: int) -> dict[str, Any]:
    cursor = await conn.execute("SELECT * FROM debts WHERE id = ?", (debt_id,))
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Dette introuvable")
    return await shape_debt(conn, row)


@app.get("/api/goals")
async def list_goals() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        return await list_shaped_goals(conn)


@app.post("/api/goals", status_code=201)
async def create_goal(payload: GoalIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await get_account_row(conn, payload.account_id, "Compte introuvable")
        cursor = await conn.execute(
            """
            INSERT INTO goals (name, account_id, target_amount, deadline, color)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.name,
                payload.account_id,
                payload.target_amount,
                payload.deadline,
                payload.color,
            ),
        )
        await conn.commit()
        return await fetch_goal(conn, cursor.lastrowid)


@app.get("/api/goals/{goal_id}")
async def get_goal(goal_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await fetch_goal(conn, goal_id)


@app.put("/api/goals/{goal_id}")
async def update_goal(goal_id: int, payload: GoalIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        await get_account_row(conn, payload.account_id, "Compte introuvable")
        cursor = await conn.execute(
            """
            UPDATE goals
            SET name = ?, account_id = ?, target_amount = ?, deadline = ?,
                color = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.name,
                payload.account_id,
                payload.target_amount,
                payload.deadline,
                payload.color,
                goal_id,
            ),
        )
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Objectif introuvable")
        return await fetch_goal(conn, goal_id)


@app.delete(
    "/api/goals/{goal_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_goal(goal_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Objectif introuvable")
    return Response(status_code=204)


@app.get("/api/debts")
async def list_debts() -> list[dict[str, Any]]:
    async with db.get_connection() as conn:
        return await list_shaped_debts(conn)


@app.post("/api/debts", status_code=201)
async def create_debt(payload: DebtIn) -> dict[str, Any]:
    remaining = (
        payload.original_amount
        if payload.remaining_amount is None
        else payload.remaining_amount
    )
    if remaining > payload.original_amount:
        raise HTTPException(
            status_code=400,
            detail="Le reste dû ne peut pas dépasser le montant initial",
        )
    due_date = payload.due_date
    if due_date is None and payload.start_date and payload.duration_months:
        due_date = loan_schedule.due_date_from_start(
            payload.start_date, payload.duration_months
        )
    async with db.get_connection() as conn:
        if payload.account_id is not None:
            await get_account_row(conn, payload.account_id, "Compte introuvable")
        if payload.payment_account_id is not None:
            await get_account_row(
                conn, payload.payment_account_id, "Compte de prélèvement introuvable"
            )
        cursor = await conn.execute(
            """
            INSERT INTO debts
                (name, direction, counterparty, currency, original_amount,
                 remaining_amount, account_id, due_date, annual_rate,
                 duration_months, insurance_monthly, start_date, payment_account_id,
                 monthly_payment, first_payment)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name,
                payload.direction,
                payload.counterparty,
                payload.currency,
                payload.original_amount,
                remaining,
                payload.account_id,
                due_date,
                payload.annual_rate,
                payload.duration_months,
                payload.insurance_monthly,
                payload.start_date,
                payload.payment_account_id,
                payload.monthly_payment,
                payload.first_payment,
            ),
        )
        await conn.commit()
        return await fetch_debt(conn, cursor.lastrowid)


@app.get("/api/debts/{debt_id}")
async def get_debt(debt_id: int) -> dict[str, Any]:
    async with db.get_connection() as conn:
        return await fetch_debt(conn, debt_id)


@app.put("/api/debts/{debt_id}")
async def update_debt(debt_id: int, payload: DebtIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        cursor = await conn.execute(
            "SELECT remaining_amount FROM debts WHERE id = ?", (debt_id,)
        )
        existing = await cursor.fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Dette introuvable")
        remaining = (
            float(existing["remaining_amount"])
            if payload.remaining_amount is None
            else payload.remaining_amount
        )
        if remaining > payload.original_amount:
            raise HTTPException(
                status_code=400,
                detail="Le reste dû ne peut pas dépasser le montant initial",
            )
        if payload.account_id is not None:
            await get_account_row(conn, payload.account_id, "Compte introuvable")
        if payload.payment_account_id is not None:
            await get_account_row(
                conn, payload.payment_account_id, "Compte de prélèvement introuvable"
            )
        due_date = payload.due_date
        if due_date is None and payload.start_date and payload.duration_months:
            due_date = loan_schedule.due_date_from_start(
                payload.start_date, payload.duration_months
            )
        await conn.execute(
            """
            UPDATE debts
            SET name = ?, direction = ?, counterparty = ?, currency = ?,
                original_amount = ?, remaining_amount = ?, account_id = ?,
                due_date = ?, annual_rate = ?, duration_months = ?,
                insurance_monthly = ?, start_date = ?, payment_account_id = ?,
                monthly_payment = ?, first_payment = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.name,
                payload.direction,
                payload.counterparty,
                payload.currency,
                payload.original_amount,
                remaining,
                payload.account_id,
                due_date,
                payload.annual_rate,
                payload.duration_months,
                payload.insurance_monthly,
                payload.start_date,
                payload.payment_account_id,
                payload.monthly_payment,
                payload.first_payment,
                debt_id,
            ),
        )
        await conn.commit()
        return await fetch_debt(conn, debt_id)


@app.delete(
    "/api/debts/{debt_id}",
    status_code=204,
    response_class=Response,
    response_model=None,
)
async def delete_debt(debt_id: int) -> Response:
    async with db.get_connection() as conn:
        cursor = await conn.execute("DELETE FROM debts WHERE id = ?", (debt_id,))
        await conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Dette introuvable")
    return Response(status_code=204)


async def apply_debt_payment(
    conn: Any,
    debt_id: int,
    payload: DebtPaymentIn,
    *,
    existing_expense_tx_id: int | None = None,
) -> dict[str, Any]:
    """Record a debt repayment (optionally creating ledger txs). Does not commit.

    When ``existing_expense_tx_id`` is set (rapprochement), the prélèvement expense
    is not re-created; capital income on the loan/credit account still is.
    """
    cursor = await conn.execute("SELECT * FROM debts WHERE id = ?", (debt_id,))
    debt = await cursor.fetchone()
    if debt is None:
        raise HTTPException(status_code=404, detail="Dette introuvable")

    linked_account = None
    if debt["account_id"] is not None:
        linked_account = await get_account_row(
            conn, debt["account_id"], "Compte introuvable"
        )

    remaining = float(debt["remaining_amount"])
    # Crédit renouvelable: reste dû = encours du compte, pas le cache dette.
    if linked_account is not None and linked_account["type"] == "credit":
        balance = await account_balance(
            conn, linked_account["id"], linked_account["initial_balance"]
        )
        remaining = max(0.0, -float(balance))
    if remaining <= 0:
        raise HTTPException(status_code=400, detail="Cette dette est déjà soldée")

    principal = float(payload.principal or 0)
    interest = float(payload.interest or 0)
    insurance = float(payload.insurance or 0)
    total = float(payload.amount or 0)
    if principal > remaining + 1e-9:
        raise HTTPException(
            status_code=400,
            detail="Le capital remboursé dépasse le reste dû",
        )
    payment_account_id = payload.payment_account_id
    if payment_account_id is None:
        payment_account_id = debt["payment_account_id"]

    capital_tx_id: int | None = None
    expense_tx_id: int | None = existing_expense_tx_id
    tx_id: int | None = existing_expense_tx_id

    create_txs = payload.create_transaction or existing_expense_tx_id is not None
    if create_txs:
        base_label = (
            f"Remboursement {debt['name']}"
            + (f" ({debt['counterparty']})" if debt["counterparty"] else "")
        )
        if linked_account is not None and linked_account["type"] in (
            "pret",
            "credit",
        ):
            # Capital repayment raises the signed balance toward zero (loan or card).
            if principal > 0:
                income_payload = TransactionIn(
                    type="income",
                    account_id=debt["account_id"],
                    amount=principal,
                    description=f"{base_label} — capital"[:200],
                    date=payload.date,
                )
                label_ids = await validate_transaction_payload(conn, income_payload)
                capital_tx_id = await insert_transaction(
                    conn, income_payload, label_ids
                )
                if tx_id is None:
                    tx_id = capital_tx_id
            if (
                existing_expense_tx_id is None
                and payload.create_transaction
                and payment_account_id is not None
                and total > 0
            ):
                await get_account_row(
                    conn, payment_account_id, "Compte de prélèvement introuvable"
                )
                expense_payload = TransactionIn(
                    type="expense",
                    account_id=payment_account_id,
                    amount=total,
                    description=base_label[:200],
                    date=payload.date,
                )
                label_ids = await validate_transaction_payload(conn, expense_payload)
                expense_tx_id = await insert_transaction(
                    conn, expense_payload, label_ids
                )
                if tx_id is None:
                    tx_id = expense_tx_id
            elif existing_expense_tx_id is not None:
                expense_tx_id = existing_expense_tx_id
                tx_id = existing_expense_tx_id
        elif (
            existing_expense_tx_id is None
            and payload.create_transaction
            and debt["account_id"] is not None
            and total > 0
        ):
            tx_type = "expense" if debt["direction"] == "i_owe" else "income"
            description = base_label
            if interest or insurance:
                parts = [f"capital {principal:.2f}"]
                if interest:
                    parts.append(f"intérêts {interest:.2f}")
                if insurance:
                    parts.append(f"assurance {insurance:.2f}")
                description = f"{base_label} ({', '.join(parts)})"
            tx_payload = TransactionIn(
                type=tx_type,
                account_id=debt["account_id"],
                amount=total,
                description=description[:200],
                date=payload.date,
            )
            label_ids = await validate_transaction_payload(conn, tx_payload)
            tx_id = await insert_transaction(conn, tx_payload, label_ids)
            expense_tx_id = tx_id

    new_remaining = max(0.0, loan_schedule.round_money(remaining - principal))
    await conn.execute(
        """
        UPDATE debts
        SET remaining_amount = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (new_remaining, debt_id),
    )
    cursor = await conn.execute(
        """
        INSERT INTO debt_payments
            (debt_id, amount, date, transaction_id, note,
             principal_amount, interest_amount, insurance_amount)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            debt_id,
            total,
            payload.date,
            tx_id,
            payload.note.strip(),
            principal,
            interest,
            insurance,
        ),
    )
    payment_id = cursor.lastrowid
    return {
        "payment": {
            "id": payment_id,
            "amount": total,
            "principal": principal,
            "interest": interest,
            "insurance": insurance,
            "date": payload.date,
            "transaction_id": tx_id,
            "note": payload.note.strip(),
        },
        "tx_id": tx_id,
        "expense_tx_id": expense_tx_id,
        "capital_tx_id": capital_tx_id,
    }


@app.post("/api/debts/{debt_id}/payments", status_code=201)
async def create_debt_payment(debt_id: int, payload: DebtPaymentIn) -> dict[str, Any]:
    async with db.get_connection() as conn:
        result = await apply_debt_payment(conn, debt_id, payload)
        await conn.commit()
        shaped = await fetch_debt(conn, debt_id)
        shaped["payment"] = result["payment"]
        return shaped


def debt_payment_from_next(
    next_payment: dict[str, Any] | None,
    *,
    date: str,
    amount_override: float | None = None,
    payment_account_id: int | None = None,
    note: str = "",
) -> DebtPaymentIn:
    """Build a DebtPaymentIn from schedule next_payment, optionally scaling total."""
    if not next_payment:
        if amount_override is None or amount_override <= 0:
            raise HTTPException(
                status_code=400,
                detail="Impossible de calculer l’échéance de remboursement",
            )
        return DebtPaymentIn(
            amount=amount_override,
            date=date,
            payment_account_id=payment_account_id,
            note=note,
            create_transaction=True,
        )

    principal = float(next_payment.get("principal") or 0)
    interest = float(next_payment.get("interest") or 0)
    insurance = float(next_payment.get("insurance") or 0)
    total = float(
        next_payment.get("total")
        or loan_schedule.round_money(principal + interest + insurance)
    )
    if amount_override is not None and abs(amount_override - total) > 0.02 and total > 0:
        factor = amount_override / total
        principal = loan_schedule.round_money(principal * factor)
        interest = loan_schedule.round_money(interest * factor)
        insurance = loan_schedule.round_money(insurance * factor)
        diff = loan_schedule.round_money(
            amount_override - (principal + interest + insurance)
        )
        principal = loan_schedule.round_money(principal + diff)

    return DebtPaymentIn(
        principal=principal,
        interest=interest,
        insurance=insurance,
        date=date,
        payment_account_id=payment_account_id,
        note=note,
        create_transaction=True,
    )


async def _table_columns(conn: Any, table: str) -> list[str]:
    cursor = await conn.execute(f"PRAGMA table_info({table})")
    rows = await cursor.fetchall()
    return [str(row["name"]) for row in rows]


def _jsonable(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    return str(value)


@app.get("/api/backup/export")
async def backup_export() -> dict[str, Any]:
    async with db.get_connection() as conn:
        data: dict[str, list[dict[str, Any]]] = {}
        for table in BACKUP_TABLES:
            columns = await _table_columns(conn, table)
            if not columns:
                continue
            cursor = await conn.execute(f"SELECT * FROM {table}")
            rows = []
            for row in await cursor.fetchall():
                item = {column: _jsonable(row[column]) for column in columns}
                rows.append(item)
            data[table] = rows
    return {
        "format": "ha-finances-backup",
        "format_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "app_version": app.version,
        "data": data,
    }


@app.post("/api/backup/import")
async def backup_import(payload: BackupImportIn) -> dict[str, Any]:
    if payload.format != "ha-finances-backup":
        raise HTTPException(status_code=400, detail="Format de sauvegarde inconnu")
    if payload.format_version != 1:
        raise HTTPException(status_code=400, detail="Version de sauvegarde non supportée")
    if not isinstance(payload.data, dict):
        raise HTTPException(status_code=400, detail="Sauvegarde invalide")
    for table in BACKUP_TABLES:
        if table not in payload.data:
            raise HTTPException(
                status_code=400, detail=f"Sauvegarde incomplète: table {table} absente"
            )
        if not isinstance(payload.data[table], list):
            raise HTTPException(
                status_code=400, detail=f"Sauvegarde invalide: {table} doit être une liste"
            )

    async with db.get_connection() as conn:
        await conn.execute("PRAGMA foreign_keys = OFF")
        await conn.execute("BEGIN")
        try:
            for table in reversed(BACKUP_TABLES):
                await conn.execute(f"DELETE FROM {table}")
            for table in BACKUP_TABLES:
                rows = payload.data.get(table, [])
                if not rows:
                    continue
                columns = await _table_columns(conn, table)
                valid = set(columns)
                for row in rows:
                    if not isinstance(row, dict):
                        raise HTTPException(
                            status_code=400,
                            detail=f"Sauvegarde invalide: ligne {table} non objet",
                        )
                    filtered = {
                        key: row[key] for key in columns if key in row and key in valid
                    }
                    if not filtered:
                        continue
                    names = ", ".join(filtered.keys())
                    placeholders = ", ".join("?" for _ in filtered)
                    await conn.execute(
                        f"INSERT INTO {table} ({names}) VALUES ({placeholders})",
                        tuple(filtered.values()),
                    )
            seq_row = await (
                await conn.execute(
                    "SELECT name FROM sqlite_master WHERE name = 'sqlite_sequence'"
                )
            ).fetchone()
            if seq_row is not None:
                await conn.execute("DELETE FROM sqlite_sequence")
                for table in BACKUP_TABLES:
                    columns = await _table_columns(conn, table)
                    if "id" not in columns:
                        continue
                    await conn.execute(
                        f"""
                        INSERT OR REPLACE INTO sqlite_sequence(name, seq)
                        SELECT ?, COALESCE(MAX(id), 0) FROM {table}
                        """,
                        (table,),
                    )
            await conn.commit()
        except HTTPException:
            await conn.rollback()
            raise
        except sqlite3.Error as exc:
            await conn.rollback()
            raise HTTPException(
                status_code=400, detail=f"Sauvegarde invalide ou incomplète: {exc}"
            ) from exc
        finally:
            await conn.execute("PRAGMA foreign_keys = ON")
    return {"status": "ok"}


# --------------------------------------------------------------------------- #
# Static UI
# --------------------------------------------------------------------------- #


@app.get("/")
async def index() -> HTMLResponse:
    """Serve the UI with a versioned asset URL so HA ingress cannot keep a stale app.js."""
    html = (WWW_DIR / "index.html").read_text(encoding="utf-8")
    version = app.version
    html = html.replace(
        'href="static/styles.css"',
        f'href="static/styles.css?v={version}"',
    )
    html = html.replace(
        'src="static/app.js"',
        f'src="static/app.js?v={version}"',
    )
    return HTMLResponse(content=html, headers={"Cache-Control": "no-cache"})


class RevalidatedStaticFiles(StaticFiles):
    """Static files that browsers re-check on every load.

    Without it a browser may keep an old app.js after an add-on update,
    which then no longer matches the API.
    """

    async def get_response(self, path: str, scope: Any) -> Any:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", RevalidatedStaticFiles(directory=str(WWW_DIR)), name="static")
