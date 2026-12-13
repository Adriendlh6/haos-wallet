from __future__ import annotations

from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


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
    data = preview.json()
    assert data["summary"]["duplicate_in_db"] == 1
    assert data["summary"]["ok"] == 0
    assert data["rows"][0]["status"] == "duplicate_in_db"
    assert data["rows"][0]["existing_id"] is not None


def test_csv_import_french_bank_debit_credit(client, accounts):
    account = accounts("Banque")
    csv_text = (
        "Date;Libellé;Débit;Crédit\n"
        "01/03/2024;Courses;15,90;\n"
        "02/03/2024;Salaire;;1500,00\n"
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
    assert summary["duplicate_in_file"] == 1
    assert summary["duplicate"] == 1
    rows = preview.json()["rows"]
    assert rows[0]["status"] == "ok"
    assert rows[1]["status"] == "ok"
    assert rows[2]["status"] == "duplicate_in_file"

    # Default: import only OK lines
    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": account["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1, 2],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 2

    listed = client.get(f"/api/transactions?account_id={account['id']}")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2


def test_csv_force_import_duplicate_in_file(client, accounts):
    account = accounts("Vide")
    csv_text = (
        "Date;Libellé;Débit;Crédit\n"
        "01/03/2024;Courses;15,90;\n"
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
    data = preview.json()
    assert data["summary"]["ok"] == 1
    assert data["summary"]["duplicate_in_file"] == 1
    assert data["summary"]["duplicate_in_db"] == 0

    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": account["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1, 2],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 2
    listed = client.get(f"/api/transactions?account_id={account['id']}")
    assert listed.json()["total"] == 2


def test_csv_import_requires_indexes(client, accounts):
    account = accounts("Banque")
    response = client.post(
        "/api/transactions/import/csv",
        json={
            "content": "date,type,amount,description,category\n2024-01-01,expense,1,x,\n",
            "account_id": account["id"],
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


def test_csv_credit_agricole_inspect_preview_commit(client, accounts):
    account = accounts("CA")
    content = (FIXTURES / "credit_agricole_sample.csv").read_bytes().decode("cp1252")
    inspect = client.post(
        "/api/transactions/import/csv/inspect",
        json={"content": content},
    )
    assert inspect.status_code == 200, inspect.text
    payload = inspect.json()
    assert payload["headers"] == [
        "Date d'opération",
        "Libellé",
        "Débit euros",
        "Crédit euros",
    ]
    suggested = payload["suggested_mapping"]
    assert suggested["debit"] == "Débit euros"
    assert suggested["credit"] == "Crédit euros"
    assert payload["suggested_options"]["decimal"] == ","

    preview = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": content,
            "account_id": account["id"],
            "mapping": suggested,
            "options": {
                "delimiter": payload["delimiter"],
                **payload["suggested_options"],
            },
        },
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["summary"]["ok"] == 3
    assert data["rows"][1]["amount"] == 1000.0
    assert "\n" not in (data["rows"][0]["description"] or "")

    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": content,
            "account_id": account["id"],
            "mapping": suggested,
            "options": {
                "delimiter": payload["delimiter"],
                **payload["suggested_options"],
            },
            "import_indexes": [1, 2, 3],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 3


def test_csv_revolut_fr_inspect_preview_commit(client, accounts):
    account = accounts("Revolut")
    content = (FIXTURES / "revolut_fr_sample.csv").read_text(encoding="utf-8-sig")
    inspect = client.post(
        "/api/transactions/import/csv/inspect",
        json={"content": content},
    )
    assert inspect.status_code == 200, inspect.text
    payload = inspect.json()
    assert payload["headers"][0] == "Date"
    assert payload["row_count"] == 3
    suggested = payload["suggested_mapping"]
    assert suggested["amount"] == "Argent entrant/sortant"
    assert payload["suggested_options"]["decimal"] == ","
    assert payload["suggested_options"]["date_format"] == "DD/MM/YYYY"

    preview = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": content,
            "account_id": account["id"],
            "mapping": suggested,
            "options": {
                "delimiter": payload["delimiter"],
                **payload["suggested_options"],
            },
        },
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["summary"]["ok"] == 3
    assert data["rows"][0]["date"] == "2026-08-31"
    assert data["rows"][1]["date"] == "2026-09-04"
    assert data["rows"][2]["amount"] == 1200.0

    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": content,
            "account_id": account["id"],
            "mapping": suggested,
            "options": {
                "delimiter": payload["delimiter"],
                **payload["suggested_options"],
            },
            "import_indexes": [1, 2, 3],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 3
    listed = client.get(f"/api/transactions?account_id={account['id']}")
    assert listed.json()["total"] == 3


def test_csv_transfer_detection_and_commit_two_legs(client, accounts):
    courant = accounts("Courant", initial_balance=1000)
    livret = accounts("Livret", initial_balance=100)
    csv_text = (
        "Date;Libellé;Montant\n"
        "01/04/2024;VIR SEPA vers Livret;-150,00\n"
        "02/04/2024;Virement depuis Courant;80,00\n"
    )
    mapping = {
        "date": "Date",
        "description": "Libellé",
        "amount": "Montant",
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
            "account_id": courant["id"],
            "mapping": mapping,
            "options": options,
        },
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["summary"]["transfer"] == 2
    assert data["summary"]["ok"] == 2
    out_row, in_row = data["rows"]
    assert out_row["transfer_suggested"] is True
    assert out_row["transfer_role"] == "out"
    assert out_row["to_account_id"] == livret["id"]
    assert out_row["to_account_name"] == "Livret"
    assert in_row["transfer_suggested"] is True
    assert in_row["transfer_role"] == "in"
    # Peer « Courant » is the import account → falls back to missing peer.
    assert in_row["to_account_id"] is None

    # Import outgoing on Courant; incoming on Livret with peer Courant.
    commit_out = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": courant["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1],
        },
    )
    assert commit_out.status_code == 200, commit_out.text
    assert commit_out.json()["imported"] == 1

    listed_courant = client.get(f"/api/transactions?account_id={courant['id']}")
    assert listed_courant.status_code == 200
    txs_c = listed_courant.json()["items"]
    assert len(txs_c) == 1
    assert txs_c[0]["type"] == "transfer"
    assert txs_c[0]["transfer_id"] is not None
    assert txs_c[0]["transfer_to_account_id"] == livret["id"]

    listed_livret = client.get(f"/api/transactions?account_id={livret['id']}")
    txs_l = listed_livret.json()["items"]
    assert len(txs_l) == 1
    assert txs_l[0]["transfer_id"] == txs_c[0]["transfer_id"]
    assert txs_l[0]["type"] == "transfer"

    # Credit on Livret: peer resolved from « depuis Courant »
    csv_in = (
        "Date;Libellé;Montant\n"
        "02/04/2024;Virement depuis Courant;80,00\n"
    )
    preview_in = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": csv_in,
            "account_id": livret["id"],
            "mapping": mapping,
            "options": options,
        },
    )
    assert preview_in.status_code == 200, preview_in.text
    row = preview_in.json()["rows"][0]
    assert row["transfer_role"] == "in"
    assert row["to_account_id"] == courant["id"]
    assert row["transfer_source_id"] == courant["id"]
    assert row["transfer_dest_id"] == livret["id"]

    commit_in = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_in,
            "account_id": livret["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1],
        },
    )
    assert commit_in.status_code == 200, commit_in.text
    assert commit_in.json()["imported"] == 1


def test_csv_transfer_rejects_same_account_and_currency(client, accounts):
    eur = accounts("Euro A")
    usd = accounts("Dollar", currency="USD")
    csv_text = "Date;Libellé;Montant\n01/04/2024;VIR vers Dollar;-10,00\n"
    mapping = {"date": "Date", "description": "Libellé", "amount": "Montant"}
    options = {
        "delimiter": ";",
        "decimal": ",",
        "date_format": "DD/MM/YYYY",
    }

    same = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": "Date;Libellé;Montant\n01/04/2024;VIR vers Euro A;-10,00\n",
            "account_id": eur["id"],
            "mapping": mapping,
            "options": options,
            "default_transfer_account_id": eur["id"],
        },
    )
    assert same.status_code == 400

    currency = client.post(
        "/api/transactions/import/csv/preview",
        json={
            "content": csv_text,
            "account_id": eur["id"],
            "mapping": mapping,
            "options": options,
            "default_transfer_account_id": usd["id"],
        },
    )
    assert currency.status_code == 400

    # Heuristic Vir without peer → imported as expense (not blocked).
    missing_peer_commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": "Date;Libellé;Montant\n01/04/2024;VIR interne;-10,00\n",
            "account_id": eur["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1],
        },
    )
    assert missing_peer_commit.status_code == 200, missing_peer_commit.text
    assert missing_peer_commit.json()["imported"] == 1
    listed = client.get(f"/api/transactions?account_id={eur['id']}")
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["type"] == "expense"
    assert listed.json()["items"][0]["transfer_id"] is None


def test_csv_explicit_transfer_without_peer_rejected(client, accounts):
    account = accounts("Seul")
    response = client.post(
        "/api/transactions/import/csv",
        json={
            "content": (
                "date,type,amount,description\n"
                "2024-04-01,virement,10.00,Epargne\n"
            ),
            "account_id": account["id"],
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
            "import_indexes": [1],
        },
    )
    assert response.status_code == 400


def test_csv_vir_without_peer_preview_and_commit(client, accounts):
    account = accounts("Banque")
    csv_text = "Date;Libellé;Montant\n01/04/2024;VIR SEPA salaire;-10,00\n"
    mapping = {"date": "Date", "description": "Libellé", "amount": "Montant"}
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
    row = preview.json()["rows"][0]
    assert row["status"] == "ok"
    assert row["transfer_suggested"] is True
    assert row["to_account_id"] is None
    assert row["cash_type"] == "expense"

    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": account["id"],
            "mapping": mapping,
            "options": options,
            "import_indexes": [1],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 1
    listed = client.get(f"/api/transactions?account_id={account['id']}")
    item = listed.json()["items"][0]
    assert item["type"] == "expense"
    assert item["transfer_id"] is None


def test_csv_transfer_links_existing_peer_cash(client, accounts):
    """Importing LEP as transfer must reuse the courant bank line, not double it."""
    courant = accounts("Courant", initial_balance=0)
    lep = accounts("LEP", initial_balance=0)
    cash = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": courant["id"],
            "amount": 1220,
            "description": "Virement émis WEB M. DELAHOCHE",
            "date": "2026-08-08",
        },
    )
    assert cash.status_code == 201, cash.text
    assert client.get(f"/api/accounts/{courant['id']}").json()["balance"] == -1220

    csv_text = (
        "Date;Libellé;Montant\n"
        "08/08/2026;Virement en votre faveur DE M. DELAHOCHE ADRIEN;1220,00\n"
    )
    mapping = {"date": "Date", "description": "Libellé", "amount": "Montant"}
    options = {
        "delimiter": ";",
        "decimal": ",",
        "date_format": "DD/MM/YYYY",
    }
    commit = client.post(
        "/api/transactions/import/csv",
        json={
            "content": csv_text,
            "account_id": lep["id"],
            "mapping": mapping,
            "options": options,
            "default_transfer_account_id": courant["id"],
            "import_indexes": [1],
        },
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 1

    courant_txs = client.get(f"/api/transactions?account_id={courant['id']}").json()
    assert courant_txs["total"] == 1
    assert courant_txs["items"][0]["type"] == "transfer"
    assert courant_txs["items"][0]["amount"] == -1220
    assert client.get(f"/api/accounts/{courant['id']}").json()["balance"] == -1220
    assert client.get(f"/api/accounts/{lep['id']}").json()["balance"] == 1220


def test_dedupe_transfer_peers_removes_duplicate_cash(client, accounts):
    courant = accounts("Courant", initial_balance=0)
    lep = accounts("LEP", initial_balance=0)
    # Existing cash (from courant CSV) + a full two-leg transfer (LEP import).
    cash = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": courant["id"],
            "amount": 1220,
            "description": "Virement émis WEB",
            "date": "2026-08-08",
        },
    )
    assert cash.status_code == 201
    transfer = client.post(
        "/api/transactions",
        json={
            "type": "transfer",
            "account_id": courant["id"],
            "to_account_id": lep["id"],
            "amount": 1220,
            "description": "Virement en votre faveur",
            "date": "2026-08-08",
        },
    )
    assert transfer.status_code == 201
    assert client.get(f"/api/accounts/{courant['id']}").json()["balance"] == -2440

    repaired = client.post("/api/maintenance/dedupe-transfer-peers")
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["removed"] == 1
    assert client.get(f"/api/accounts/{courant['id']}").json()["balance"] == -1220
    assert client.get(f"/api/accounts/{lep['id']}").json()["balance"] == 1220
    assert (
        client.get(f"/api/transactions?account_id={courant['id']}").json()["total"]
        == 1
    )
