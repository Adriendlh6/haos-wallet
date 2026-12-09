from __future__ import annotations


def test_csv_export_native_round_trip(client, accounts):
    account = accounts("Courant")
    created = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": account["id"],
            "amount": 12.5,
            "description": "Café",
            "date": "2024-05-01",
        },
    )
    assert created.status_code == 201, created.text

    export = client.get("/api/transactions/export/csv")
    assert export.status_code == 200, export.text
    assert "text/csv" in export.headers["content-type"]
    body = export.text
    assert "date,type,amount,description,category" in body
    assert "Café" in body

    inspect = client.post(
        "/api/transactions/import/csv/inspect",
        json={"content": body},
    )
    assert inspect.status_code == 200, inspect.text
    suggested = inspect.json()["suggested_mapping"]
    assert suggested["amount"] == "amount"

    # Re-import into same account → duplicates skipped
    preview = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": body,
            "account_id": account["id"],
            "mapping": suggested,
            "options": {
                "delimiter": ",",
                "decimal": ".",
                "date_format": "YYYY-MM-DD",
            },
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["summary"]["duplicate"] == 1
    assert preview.json()["summary"]["ok"] == 0


def test_csv_import_french_bank_debit_credit(client, accounts):
    account = accounts("Banque")
    csv_text = (
        "Date;Libellé;Débit;Crédit\n"
        "01/03/2024;Courses;15,90;\n"
        "02/03/2024;Virement salaire;;1500,00\n"
        "01/03/2024;Courses;15,90;\n"
    )
    mapping = {
        "date": "Date",
        "description": "Libellé",
        "debit": "Débit",
        "credit": "Crédit",
    }
    options = {
        "delimiter": ";",
        "decimal": ",",
        "date_format": "DD/MM/YYYY",
    }
    preview = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": csv_text,
            "account_id": account["id"],
            "mapping": mapping,
            "options": options,
        },
    )
    assert preview.status_code == 200, preview.text
    summary = preview.json()["summary"]
    assert summary["ok"] == 2
    assert summary["duplicate"] == 1

    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": account["id"],
            "mapping": mapping,
            "options": options,
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 2

    listed = client.get(f"/api/transactions?account_id={account['id']}")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2


def test_csv_import_rejects_missing_account(client):
    response = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": "date,type,amount,description,category\n2024-01-01,expense,1,x,\n",
            "account_id": 9999,
            "mapping": {
                "date": "date",
                "description": "description",
                "amount": "amount",
                "type": "type",
            },
            "options": {
                "delimiter": ",",
                "decimal": ".",
                "date_format": "YYYY-MM-DD",
            },
        },
    )
    assert response.status_code == 400
