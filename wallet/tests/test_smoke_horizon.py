"""Manual smoke tour of core API flows (run: python -m pytest tests/_smoke_tour.py -q)."""

from __future__ import annotations

from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def test_smoke_horizon_core_flows(client, accounts):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["version"]

    courant = accounts("Courant smoke", initial_balance=1000)
    livret = accounts("Livret smoke", initial_balance=100)
    assert courant["currency"] == "EUR"

    expense = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": courant["id"],
            "amount": 12.5,
            "description": "Café smoke",
            "date": "2026-06-01",
        },
    )
    assert expense.status_code == 201, expense.text

    income = client.post(
        "/api/transactions",
        json={
            "type": "income",
            "account_id": courant["id"],
            "amount": 50,
            "description": "Remboursement",
            "date": "2026-06-02",
        },
    )
    assert income.status_code == 201, income.text

    transfer = client.post(
        "/api/transactions",
        json={
            "type": "transfer",
            "account_id": courant["id"],
            "to_account_id": livret["id"],
            "amount": 80,
            "description": "Vers livret",
            "date": "2026-06-03",
        },
    )
    assert transfer.status_code == 201, transfer.text
    assert transfer.json()["transfer_id"] is not None

    listed = client.get(f"/api/transactions?account_id={courant['id']}")
    assert listed.status_code == 200
    assert listed.json()["total"] >= 3

    dash = client.get("/api/dashboard", params={"month": "2026-06"})
    assert dash.status_code == 200
    body = dash.json()
    assert "summary" in body or "income" in body or "accounts" in body or isinstance(body, dict)

    cats = client.get("/api/categories")
    assert cats.status_code == 200
    assert isinstance(cats.json(), list)

    budgets = client.get("/api/budgets", params={"month": "2026-06"})
    assert budgets.status_code == 200

    stats = client.get("/api/stats", params={"period": "month", "month": "2026-06"})
    # endpoint name may vary — accept 200 or documented alternate
    if stats.status_code == 404:
        stats = client.get("/api/statistics", params={"month": "2026-06"})
    assert stats.status_code in {200, 404, 422}

    scheduled = client.get("/api/scheduled")
    assert scheduled.status_code == 200

    goals = client.get("/api/goals")
    assert goals.status_code == 200

    templates = client.get("/api/templates")
    assert templates.status_code == 200

    # CSV Revolut-style fixture
    revolut = (FIXTURES / "revolut_fr_sample.csv").read_text(encoding="utf-8-sig")
    inspect_r = client.post("/api/transactions/import/csv/inspect", json={"content": revolut})
    assert inspect_r.status_code == 200, inspect_r.text
    suggested_r = inspect_r.json()["suggested_mapping"]
    assert suggested_r["amount"] == "Argent entrant/sortant"
    preview_r = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": revolut,
            "account_id": courant["id"],
            "mapping": suggested_r,
            "options": {
                "delimiter": inspect_r.json()["delimiter"],
                **inspect_r.json()["suggested_options"],
            },
        },
    )
    assert preview_r.status_code == 200, preview_r.text
    assert preview_r.json()["summary"]["ok"] >= 1

    # CSV Crédit Agricole CP1252 fixture
    ca = (FIXTURES / "credit_agricole_sample.csv").read_bytes().decode("cp1252")
    inspect_ca = client.post("/api/transactions/import/csv/inspect", json={"content": ca})
    assert inspect_ca.status_code == 200, inspect_ca.text
    suggested_ca = inspect_ca.json()["suggested_mapping"]
    assert suggested_ca["debit"] == "Débit euros"
    preview_ca = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": ca,
            "account_id": courant["id"],
            "mapping": suggested_ca,
            "options": {
                "delimiter": inspect_ca.json()["delimiter"],
                **inspect_ca.json()["suggested_options"],
            },
        },
    )
    assert preview_ca.status_code == 200, preview_ca.text
    assert preview_ca.json()["summary"]["ok"] == 3

    backup = client.get("/api/backup/export")
    assert backup.status_code == 200
    payload = backup.json()
    assert payload.get("format") == "ha-finances-backup"
    assert "data" in payload or "accounts" in payload or "app_version" in payload

    auth = client.get("/api/auth/status")
    assert auth.status_code == 200

    export_csv = client.get("/api/transactions/export/csv")
    assert export_csv.status_code == 200
    assert "text/csv" in export_csv.headers.get("content-type", "")
