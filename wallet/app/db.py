"""SQLite persistence for accounts, transactions, categories and labels.

The schema is versioned with a ``schema_version`` table. Each migration is an
idempotent coroutine so that a partially applied migration can safely be
re-run and so that databases created by earlier add-on versions are upgraded
in place without losing data.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

import aiosqlite

DB_PATH = Path(os.environ.get("WALLET_DB_PATH", "/data/wallet.db"))

DEFAULT_COLOR = "#6b7280"

# (name, color) -- inserted on first migration if missing.
DEFAULT_EXPENSE_CATEGORIES: list[tuple[str, str]] = [
    ("Alimentation", "#e07a3f"),
    ("Transport", "#3b82c4"),
    ("Logement", "#8b5cf6"),
    ("Loisirs", "#d9488f"),
    ("Santé", "#0f9d8a"),
    ("Shopping", "#c9a227"),
    ("Abonnements", "#5b6fd6"),
    ("Éducation", "#4d8f3a"),
    ("Autres dépenses", "#6b7280"),
]
DEFAULT_INCOME_CATEGORIES: list[tuple[str, str]] = [
    ("Salaire", "#0f6b56"),
    ("Remboursements", "#2f9e6b"),
    ("Cadeaux", "#c47f2c"),
    ("Autres revenus", "#6b7280"),
]
LEGACY_COLORS = [
    "#e07a3f",
    "#3b82c4",
    "#8b5cf6",
    "#d9488f",
    "#0f9d8a",
    "#c9a227",
    "#5b6fd6",
    "#4d8f3a",
]


def active_db_path() -> Path:
    """Database for the current request (per-user space) or the shared default."""
    from . import spaces

    return spaces.current_db_path()


@asynccontextmanager
async def get_connection() -> AsyncIterator[aiosqlite.Connection]:
    path = active_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(path)
    conn.row_factory = aiosqlite.Row
    try:
        await conn.execute("PRAGMA foreign_keys = ON")
        yield conn
    finally:
        await conn.close()


async def _column_exists(conn: aiosqlite.Connection, table: str, column: str) -> bool:
    cursor = await conn.execute(f"PRAGMA table_info({table})")
    rows = await cursor.fetchall()
    return any(row["name"] == column for row in rows)


async def _migration_1_initial(conn: aiosqlite.Connection) -> None:
    """Accounts and transactions (schema shipped in add-on 1.0.x)."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'courant',
            currency TEXT NOT NULL DEFAULT 'EUR',
            initial_balance REAL NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_transactions_account
            ON transactions(account_id);
        CREATE INDEX IF NOT EXISTS idx_transactions_date
            ON transactions(date DESC);
        """
    )


async def _find_category(
    conn: aiosqlite.Connection, name: str, cat_type: str
) -> int | None:
    cursor = await conn.execute(
        """
        SELECT id FROM categories
        WHERE parent_id IS NULL AND type = ? AND name = ? COLLATE NOCASE
        """,
        (cat_type, name),
    )
    row = await cursor.fetchone()
    return int(row["id"]) if row else None


async def _migration_2_categories_labels_transfers(conn: aiosqlite.Connection) -> None:
    """Managed categories, labels, label links and transfer grouping."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL CHECK (type IN ('expense', 'income')),
            color TEXT NOT NULL DEFAULT '#6b7280',
            parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_unique
            ON categories(type, COALESCE(parent_id, 0), name COLLATE NOCASE);

        CREATE TABLE IF NOT EXISTS labels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '#6b7280',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_labels_unique
            ON labels(name COLLATE NOCASE);

        CREATE TABLE IF NOT EXISTS transaction_labels (
            transaction_id INTEGER NOT NULL
                REFERENCES transactions(id) ON DELETE CASCADE,
            label_id INTEGER NOT NULL
                REFERENCES labels(id) ON DELETE CASCADE,
            PRIMARY KEY (transaction_id, label_id)
        );

        CREATE INDEX IF NOT EXISTS idx_transaction_labels_label
            ON transaction_labels(label_id);
        """
    )

    if not await _column_exists(conn, "transactions", "category_id"):
        await conn.execute(
            "ALTER TABLE transactions ADD COLUMN category_id INTEGER "
            "REFERENCES categories(id) ON DELETE SET NULL"
        )
    if not await _column_exists(conn, "transactions", "transfer_id"):
        await conn.execute("ALTER TABLE transactions ADD COLUMN transfer_id TEXT")

    await conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_transactions_category
            ON transactions(category_id);
        CREATE INDEX IF NOT EXISTS idx_transactions_transfer
            ON transactions(transfer_id);
        """
    )

    # Default categories.
    for cat_type, defaults in (
        ("expense", DEFAULT_EXPENSE_CATEGORIES),
        ("income", DEFAULT_INCOME_CATEGORIES),
    ):
        for name, color in defaults:
            if await _find_category(conn, name, cat_type) is None:
                await conn.execute(
                    "INSERT INTO categories (name, type, color) VALUES (?, ?, ?)",
                    (name, cat_type, color),
                )

    # Legacy free-text categories -> managed categories.
    cursor = await conn.execute(
        """
        SELECT DISTINCT TRIM(category) AS name,
               CASE WHEN amount < 0 THEN 'expense' ELSE 'income' END AS type
        FROM transactions
        WHERE TRIM(category) <> '' AND category_id IS NULL
        """
    )
    legacy = await cursor.fetchall()
    for index, row in enumerate(legacy):
        name, cat_type = row["name"], row["type"]
        category_id = await _find_category(conn, name, cat_type)
        if category_id is None:
            cursor = await conn.execute(
                "INSERT INTO categories (name, type, color) VALUES (?, ?, ?)",
                (name, cat_type, LEGACY_COLORS[index % len(LEGACY_COLORS)]),
            )
            category_id = cursor.lastrowid
        await conn.execute(
            """
            UPDATE transactions SET category_id = ?
            WHERE category_id IS NULL
              AND TRIM(category) = ?
              AND (CASE WHEN amount < 0 THEN 'expense' ELSE 'income' END) = ?
            """,
            (category_id, name, cat_type),
        )


async def _migration_3_budgets(conn: aiosqlite.Connection) -> None:
    """Budgets (monthly or custom period) linked to expense categories."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            amount REAL NOT NULL CHECK (amount > 0),
            currency TEXT NOT NULL DEFAULT 'EUR',
            period_type TEXT NOT NULL CHECK (period_type IN ('monthly', 'custom')),
            start_date TEXT,
            end_date TEXT,
            rollover INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_budgets_name
            ON budgets(name COLLATE NOCASE);

        CREATE TABLE IF NOT EXISTS budget_categories (
            budget_id INTEGER NOT NULL
                REFERENCES budgets(id) ON DELETE CASCADE,
            category_id INTEGER NOT NULL
                REFERENCES categories(id) ON DELETE CASCADE,
            PRIMARY KEY (budget_id, category_id)
        );
        """
    )


DEFAULT_ACCOUNT_COLOR = "#0f6b56"


async def _migration_4_account_options(conn: aiosqlite.Connection) -> None:
    """Bank name, overdraft, max balance, excluded/archived flags and colour."""
    columns = [
        ("bank_name", "TEXT NOT NULL DEFAULT ''"),
        ("overdraft_limit", "REAL NOT NULL DEFAULT 0"),
        ("max_balance", "REAL"),
        ("excluded", "INTEGER NOT NULL DEFAULT 0"),
        ("archived", "INTEGER NOT NULL DEFAULT 0"),
        ("color", f"TEXT NOT NULL DEFAULT '{DEFAULT_ACCOUNT_COLOR}'"),
    ]
    for name, definition in columns:
        if not await _column_exists(conn, "accounts", name):
            await conn.execute(f"ALTER TABLE accounts ADD COLUMN {name} {definition}")


async def _migration_5_auth(conn: aiosqlite.Connection) -> None:
    """Application settings and unlock sessions (optional password lock)."""
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash TEXT PRIMARY KEY,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            last_seen REAL NOT NULL
        )
        """
    )


async def _migration_6_reconciliation(conn: aiosqlite.Connection) -> None:
    """Per-transaction reconciliation flag (checked against the bank statement)."""
    if not await _column_exists(conn, "transactions", "reconciled"):
        await conn.execute(
            "ALTER TABLE transactions ADD COLUMN reconciled INTEGER NOT NULL DEFAULT 0"
        )


async def _migration_7_scheduled_payments(conn: aiosqlite.Connection) -> None:
    """Scheduled / recurring payments, validated one occurrence at a time."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS scheduled_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            account_id INTEGER NOT NULL
                REFERENCES accounts(id) ON DELETE CASCADE,
            to_account_id INTEGER
                REFERENCES accounts(id) ON DELETE CASCADE,
            amount REAL NOT NULL,
            category_id INTEGER
                REFERENCES categories(id) ON DELETE SET NULL,
            frequency TEXT NOT NULL,
            interval_count INTEGER NOT NULL DEFAULT 1,
            start_date TEXT NOT NULL,
            end_date TEXT,
            max_occurrences INTEGER,
            occurrences_done INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS scheduled_payment_labels (
            payment_id INTEGER NOT NULL
                REFERENCES scheduled_payments(id) ON DELETE CASCADE,
            label_id INTEGER NOT NULL
                REFERENCES labels(id) ON DELETE CASCADE,
            PRIMARY KEY (payment_id, label_id)
        );
        """
    )


async def _migration_8_templates(conn: aiosqlite.Connection) -> None:
    """Saved transaction templates used to prefill the transaction form."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS transaction_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            account_id INTEGER NOT NULL
                REFERENCES accounts(id) ON DELETE CASCADE,
            to_account_id INTEGER
                REFERENCES accounts(id) ON DELETE CASCADE,
            amount REAL,
            description TEXT NOT NULL DEFAULT '',
            category_id INTEGER
                REFERENCES categories(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS template_labels (
            template_id INTEGER NOT NULL
                REFERENCES transaction_templates(id) ON DELETE CASCADE,
            label_id INTEGER NOT NULL
                REFERENCES labels(id) ON DELETE CASCADE,
            PRIMARY KEY (template_id, label_id)
        );
        """
    )


async def _migration_9_goals_debts(conn: aiosqlite.Connection) -> None:
    """Savings goals linked to accounts, and personal / credit debts."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            account_id INTEGER NOT NULL
                REFERENCES accounts(id) ON DELETE CASCADE,
            target_amount REAL NOT NULL,
            deadline TEXT,
            color TEXT NOT NULL DEFAULT '#0f6b56',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            direction TEXT NOT NULL,
            counterparty TEXT NOT NULL DEFAULT '',
            currency TEXT NOT NULL DEFAULT 'EUR',
            original_amount REAL NOT NULL,
            remaining_amount REAL NOT NULL,
            account_id INTEGER
                REFERENCES accounts(id) ON DELETE SET NULL,
            due_date TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS debt_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            debt_id INTEGER NOT NULL
                REFERENCES debts(id) ON DELETE CASCADE,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            transaction_id INTEGER
                REFERENCES transactions(id) ON DELETE SET NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )


async def _migration_10_loan_schedule(conn: aiosqlite.Connection) -> None:
    """Amortization terms on debts and payment principal/interest/insurance split."""
    await conn.executescript(
        """
        ALTER TABLE debts ADD COLUMN annual_rate REAL;
        ALTER TABLE debts ADD COLUMN duration_months INTEGER;
        ALTER TABLE debts ADD COLUMN insurance_monthly REAL;
        ALTER TABLE debts ADD COLUMN start_date TEXT;
        ALTER TABLE debts ADD COLUMN payment_account_id INTEGER
            REFERENCES accounts(id) ON DELETE SET NULL;

        ALTER TABLE debt_payments ADD COLUMN principal_amount REAL;
        ALTER TABLE debt_payments ADD COLUMN interest_amount REAL NOT NULL DEFAULT 0;
        ALTER TABLE debt_payments ADD COLUMN insurance_amount REAL NOT NULL DEFAULT 0;
        """
    )
    # Legacy rows: whole payment counted as principal.
    await conn.execute(
        """
        UPDATE debt_payments
        SET principal_amount = amount
        WHERE principal_amount IS NULL
        """
    )


async def _migration_11_loan_monthly_payment(conn: aiosqlite.Connection) -> None:
    """Contractual monthly payment (TTC) and optional different first installment."""
    await conn.executescript(
        """
        ALTER TABLE debts ADD COLUMN monthly_payment REAL;
        ALTER TABLE debts ADD COLUMN first_payment REAL;
        """
    )


async def _migration_12_scheduled_debt_link(conn: aiosqlite.Connection) -> None:
    """Optional link from a scheduled payment to a loan debt."""
    await conn.execute(
        """
        ALTER TABLE scheduled_payments ADD COLUMN debt_id INTEGER
            REFERENCES debts(id) ON DELETE SET NULL
        """
    )


async def _migration_13_drop_especes(conn: aiosqlite.Connection) -> None:
    """Merge legacy cash accounts into checking accounts."""
    await conn.execute("UPDATE accounts SET type = 'courant' WHERE type = 'especes'")


async def _migration_14_credit_card_modes(conn: aiosqlite.Connection) -> None:
    """Renewable vs deferred debit credit cards."""
    if not await _column_exists(conn, "accounts", "credit_mode"):
        await conn.execute(
            "ALTER TABLE accounts ADD COLUMN credit_mode TEXT NOT NULL DEFAULT 'renouvelable'"
        )
    if not await _column_exists(conn, "accounts", "card_payment_account_id"):
        await conn.execute(
            """
            ALTER TABLE accounts ADD COLUMN card_payment_account_id INTEGER
                REFERENCES accounts(id) ON DELETE SET NULL
            """
        )
    if not await _column_exists(conn, "accounts", "card_settle_day"):
        await conn.execute("ALTER TABLE accounts ADD COLUMN card_settle_day INTEGER")


async def _migration_15_tx_scheduled_match(conn: aiosqlite.Connection) -> None:
    """Link an existing transaction to a scheduled payment (rapprochement)."""
    if not await _column_exists(conn, "transactions", "scheduled_payment_id"):
        await conn.execute(
            """
            ALTER TABLE transactions ADD COLUMN scheduled_payment_id INTEGER
                REFERENCES scheduled_payments(id) ON DELETE SET NULL
            """
        )


async def _migration_16_tx_notes(conn: aiosqlite.Connection) -> None:
    """Optional free-text observation on transactions."""
    if not await _column_exists(conn, "transactions", "notes"):
        await conn.execute(
            "ALTER TABLE transactions ADD COLUMN notes TEXT NOT NULL DEFAULT ''"
        )


async def _migration_17_budget_account(conn: aiosqlite.Connection) -> None:
    """Optional account link so a budget only tracks one account's expenses."""
    if not await _column_exists(conn, "budgets", "account_id"):
        await conn.execute(
            """
            ALTER TABLE budgets ADD COLUMN account_id INTEGER
                REFERENCES accounts(id) ON DELETE SET NULL
            """
        )


async def _migration_18_crypto_watch(conn: aiosqlite.Connection) -> None:
    """Watch-only crypto accounts: public address + cached on-chain holdings."""
    columns = (
        ("crypto_chain", "TEXT"),
        ("crypto_address", "TEXT"),
        ("crypto_synced_at", "TEXT"),
        ("crypto_holdings", "TEXT NOT NULL DEFAULT '[]'"),
        ("crypto_balance", "REAL NOT NULL DEFAULT 0"),
    )
    for name, decl in columns:
        if not await _column_exists(conn, "accounts", name):
            await conn.execute(f"ALTER TABLE accounts ADD COLUMN {name} {decl}")


async def _migration_19_crypto_addresses(conn: aiosqlite.Connection) -> None:
    """Crypto portfolio: multiple public addresses per account (multi-chain)."""
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS crypto_addresses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER NOT NULL
                REFERENCES accounts(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            chain TEXT NOT NULL,
            address TEXT NOT NULL,
            holdings TEXT NOT NULL DEFAULT '[]',
            balance REAL NOT NULL DEFAULT 0,
            synced_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (account_id, chain, address)
        )
        """
    )
    await conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_crypto_addresses_account
            ON crypto_addresses(account_id)
        """
    )


Migration = Callable[[aiosqlite.Connection], Awaitable[None]]

MIGRATIONS: list[Migration] = [
    _migration_1_initial,
    _migration_2_categories_labels_transfers,
    _migration_3_budgets,
    _migration_4_account_options,
    _migration_5_auth,
    _migration_6_reconciliation,
    _migration_7_scheduled_payments,
    _migration_8_templates,
    _migration_9_goals_debts,
    _migration_10_loan_schedule,
    _migration_11_loan_monthly_payment,
    _migration_12_scheduled_debt_link,
    _migration_13_drop_especes,
    _migration_14_credit_card_modes,
    _migration_15_tx_scheduled_match,
    _migration_16_tx_notes,
    _migration_17_budget_account,
    _migration_18_crypto_watch,
    _migration_19_crypto_addresses,
]


async def init_db() -> None:
    async with get_connection() as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"
        )
        await conn.commit()
        cursor = await conn.execute("SELECT MAX(version) AS v FROM schema_version")
        row = await cursor.fetchone()
        current = int(row["v"] or 0)

        for version, migration in enumerate(MIGRATIONS, start=1):
            if version <= current:
                continue
            await migration(conn)
            await conn.execute(
                "INSERT INTO schema_version (version) VALUES (?)", (version,)
            )
            await conn.commit()


def row_to_dict(row: aiosqlite.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)
