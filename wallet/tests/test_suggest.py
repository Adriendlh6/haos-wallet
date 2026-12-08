from __future__ import annotations


def category(client, name, kind="expense"):
    response = client.post("/api/categories", json={"name": name, "type": kind})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add(client, account_id, description, *, kind="expense", amount=10, date="2026-03-01", **extra):
    body = {
        "type": kind,
        "account_id": account_id,
        "amount": amount,
        "description": description,
        "date": date,
        **extra,
    }
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def suggest(client, **params):
    response = client.get("/api/transactions/suggest", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_returns_latest_category_and_labels(client, accounts):
    account = accounts("Courant")
    old = category(client, "Divertissement test")
    new = category(client, "Abonnements test")
    label = client.post("/api/labels", json={"name": "Fixe"}).json()["id"]
    add(client, account["id"], "Netflix", category_id=old, date="2026-01-05")
    add(client, account["id"], "netflix ", category_id=new, label_ids=[label], date="2026-02-05")

    items = suggest(client, q="NETFLIX")
    assert len(items) == 1
    assert items[0]["description"] == "netflix"
    assert items[0]["category_id"] == new
    assert items[0]["label_ids"] == [label]
    assert items[0]["last_date"] == "2026-02-05"


def test_prefix_matches_come_before_contains_and_recent_first(client, accounts):
    account = accounts("Courant")
    add(client, account["id"], "Cafe du coin", date="2026-01-01")
    add(client, account["id"], "Le cafe", date="2026-03-01")
    add(client, account["id"], "Cafeteria", date="2026-02-01")

    assert [i["description"] for i in suggest(client, q="caf")] == [
        "Cafeteria",
        "Cafe du coin",
        "Le cafe",
    ]


def test_type_filter_and_transfers_are_ignored(client, accounts):
    source = accounts("Courant", initial_balance=500)
    target = accounts("Epargne")
    add(client, source["id"], "Depense", kind="expense")
    add(client, source["id"], "Salaire", kind="income", amount=100)
    add(
        client,
        source["id"],
        "Virement interne",
        kind="transfer",
        to_account_id=target["id"],
    )
    add(client, source["id"], "", kind="expense")

    assert [i["description"] for i in suggest(client, type="expense")] == ["Depense"]
    assert [i["description"] for i in suggest(client, type="income")] == ["Salaire"]
    assert client.get("/api/transactions/suggest", params={"type": "transfer"}).status_code == 422


def test_limit_and_empty_query(client, accounts):
    account = accounts("Courant")
    for index in range(12):
        add(client, account["id"], f"Achat {index:02d}", date=f"2026-03-{index + 1:02d}")
    items = suggest(client)
    assert len(items) == 8
    assert items[0]["description"] == "Achat 11"
    assert suggest(client, q="zzz") == []
