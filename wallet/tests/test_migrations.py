from __future__ import annotations

import asyncio
import sqlite3

from app import db

OLD_SCHEMA = """
CREATE TABLE accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'courant',
    currency TEXT NOT NULL DEFAULT 'EUR',
    initial_balance REAL NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE transactions (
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
"""


def make_legacy_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.execute("INSERT INTO accounts (name, initial_balance) VALUES ('Courant', 100)")
    rows = [
        (1, -20.0, "Courses", "Alimentation", "2026-01-05"),
        (1, -5.0, "Café", "Cafés", "2026-01-06"),
        (1, 1000.0, "Paie", "Salaire", "2026-01-07"),
        (1, 12.0, "Remb", "Cafés", "2026-01-08"),
        (1, -3.0, "Rien", "", "2026-01-09"),
    ]
    conn.executemany(
        "INSERT INTO transactions (account_id, amount, description, category, date) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def test_legacy_database_is_migrated_without_data_loss(db_path):
    make_legacy_db(db_path)

    asyncio.run(db.init_db())
    asyncio.run(db.init_db())  # idempotent

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(
        db.MIGRATIONS
    )
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 5
    assert conn.execute("SELECT SUM(amount) FROM transactions").fetchone()[0] == 984.0

    rows = conn.execute(
        """
        SELECT t.description, c.name AS cat, c.type AS cat_type
        FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
        ORDER BY t.id
        """
    ).fetchall()
    by_desc = {row["description"]: (row["cat"], row["cat_type"]) for row in rows}
    assert by_desc["Courses"] == ("Alimentation", "expense")
    assert by_desc["Café"] == ("Cafés", "expense")
    assert by_desc["Paie"] == ("Salaire", "income")
    # Same legacy text used with a positive amount becomes an income category.
    assert by_desc["Remb"] == ("Cafés", "income")
    assert by_desc["Rien"] == (None, None)

    # Existing default categories are reused, not duplicated.
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM categories WHERE name = 'Alimentation'"
        ).fetchone()[0]
        == 1
    )
    conn.close()


def test_budget_tables_are_added_to_existing_v2_database(db_path, monkeypatch):
    original = list(db.MIGRATIONS)
    monkeypatch.setattr(db, "MIGRATIONS", original[:2])
    asyncio.run(db.init_db())

    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO accounts (name) VALUES ('Courant')")
    conn.commit()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "budgets" not in tables
    conn.close()

    monkeypatch.setattr(db, "MIGRATIONS", original)
    asyncio.run(db.init_db())
    asyncio.run(db.init_db())  # idempotent

    conn = sqlite3.connect(db_path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"budgets", "budget_categories"} <= tables
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(original)
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
    conn.close()


def test_fresh_database_gets_default_categories(db_path):
    asyncio.run(db.init_db())
    conn = sqlite3.connect(db_path)
    count = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    conn.close()
    assert count == len(db.DEFAULT_EXPENSE_CATEGORIES) + len(db.DEFAULT_INCOME_CATEGORIES)
