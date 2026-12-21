from __future__ import annotations

from unittest.mock import patch

import pytest

from app import crypto


def test_validate_bitcoin_address():
    assert crypto.validate_address(
        "bitcoin", "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    ).startswith("bc1")
    assert crypto.validate_address(
        "bitcoin", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    ).startswith("1")
    with pytest.raises(crypto.CryptoError):
        crypto.validate_address("bitcoin", "not-an-address")


def test_validate_ethereum_address():
    addr = crypto.validate_address(
        "ethereum", "0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb0"
    )
    assert addr.startswith("0x")
    assert len(addr) == 42
    with pytest.raises(crypto.CryptoError):
        crypto.validate_address("ethereum", "0x123")


def test_validate_evm_l2_and_solana_addresses():
    evm = "0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb0"
    for chain in ("base", "arbitrum", "optimism", "polygon", "bsc"):
        assert crypto.validate_address(chain, evm).startswith("0x")
        with pytest.raises(crypto.CryptoError):
            crypto.validate_address(chain, "not-evm")
    sol = "11111111111111111111111111111111"
    assert crypto.validate_address("solana", sol) == sol
    with pytest.raises(crypto.CryptoError):
        crypto.validate_address(
            "solana", "0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb0"
        )


def test_holdings_json_roundtrip():
    rows = [{"symbol": "BTC", "amount": 0.5, "price": 100.0, "value": 50.0}]
    raw = crypto.holdings_to_json(rows)
    assert crypto.holdings_from_json(raw) == rows
    assert crypto.holdings_from_json(None) == []
    assert crypto.holdings_from_json("{bad") == []


def test_solana_mint_symbol():
    bat = "EPeUFDgHRxs9xxEPVaL6kfGQvCon7jmAWKVUHuux1Tpz"
    assert crypto.solana_mint_symbol(bat) == "BAT"
    assert crypto.solana_mint_symbol(
        "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    ) == "USDC"
    unknown = "So11111111111111111111111111111111111111112"
    assert "…" in crypto.solana_mint_symbol(unknown)


def test_fetch_holdings_solana_discovers_priced_spl():
    owner = "11111111111111111111111111111111"
    bat = "EPeUFDgHRxs9xxEPVaL6kfGQvCon7jmAWKVUHuux1Tpz"
    spam = "SpamMint1111111111111111111111111111111111"

    def fake_rpc(urls, method, params, *, label):
        if method == "getBalance":
            return {"value": 1_500_000_000}
        if method == "getTokenAccountsByOwner":
            program = (params[1] or {}).get("programId")
            if program == crypto.SOLANA_TOKEN_PROGRAM_IDS[0]:
                return {
                    "value": [
                        {
                            "account": {
                                "data": {
                                    "parsed": {
                                        "info": {
                                            "mint": bat,
                                            "tokenAmount": {
                                                "uiAmount": 42.5,
                                                "decimals": 8,
                                            },
                                        }
                                    }
                                }
                            }
                        },
                        {
                            "account": {
                                "data": {
                                    "parsed": {
                                        "info": {
                                            "mint": spam,
                                            "tokenAmount": {
                                                "uiAmount": 999.0,
                                                "decimals": 6,
                                            },
                                        }
                                    }
                                }
                            }
                        },
                    ]
                }
            return {"value": []}
        raise AssertionError(method)

    with (
        patch("app.crypto._json_rpc", side_effect=fake_rpc),
        patch(
            "app.crypto.fetch_prices",
            return_value={"solana": 100.0},
        ),
        patch(
            "app.crypto.fetch_token_prices_by_mint",
            return_value={bat: 0.2},
        ) as mint_prices,
    ):
        snap = crypto.fetch_holdings("solana", owner, "EUR")

    mint_prices.assert_called_once()
    called_mints = set(mint_prices.call_args.args[1])
    assert bat in called_mints
    assert spam in called_mints

    by_symbol = {row["symbol"]: row for row in snap["holdings"]}
    assert by_symbol["SOL"]["amount"] == 1.5
    assert by_symbol["BAT"]["amount"] == 42.5
    assert by_symbol["BAT"]["value"] == 8.5
    assert spam not in by_symbol
    assert "Spam" not in "".join(by_symbol)
    assert snap["fiat_balance"] == 158.5


def test_aggregate_holdings():
    merged, total = crypto.aggregate_holdings(
        [
            [
                {
                    "symbol": "ETH",
                    "amount": 1.0,
                    "price": 100.0,
                    "value": 100.0,
                    "coingecko_id": "ethereum",
                },
                {
                    "symbol": "USDC",
                    "amount": 10.0,
                    "price": 1.0,
                    "value": 10.0,
                    "coingecko_id": "usd-coin",
                },
            ],
            [
                {
                    "symbol": "ETH",
                    "amount": 0.5,
                    "price": 100.0,
                    "value": 50.0,
                    "coingecko_id": "ethereum",
                }
            ],
        ]
    )
    by_symbol = {row["symbol"]: row for row in merged}
    assert by_symbol["ETH"]["amount"] == 1.5
    assert by_symbol["ETH"]["value"] == 150.0
    assert by_symbol["USDC"]["amount"] == 10.0
    assert total == 160.0


def test_create_crypto_portfolio_without_address(client):
    response = client.post(
        "/api/accounts",
        json={"name": "Trust", "type": "crypto", "currency": "EUR"},
    )
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["type"] == "crypto"
    assert account["balance"] == 0
    assert account["crypto_addresses"] == []
    assert account["crypto_holdings"] == []


def test_crypto_address_crud_and_refresh(client):
    portfolio = client.post(
        "/api/accounts",
        json={"name": "Wallet", "type": "crypto"},
    ).json()

    snap_btc = {
        "chain": "bitcoin",
        "address": "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
        "currency": "EUR",
        "holdings": [
            {
                "symbol": "BTC",
                "amount": 0.25,
                "price": 40000.0,
                "value": 10000.0,
                "coingecko_id": "bitcoin",
            }
        ],
        "fiat_balance": 10000.0,
    }
    with patch("app.crypto.fetch_holdings", return_value=snap_btc):
        created = client.post(
            f"/api/accounts/{portfolio['id']}/crypto/addresses",
            json={
                "chain": "bitcoin",
                "address": "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
                "label": "Cold",
            },
        )
    assert created.status_code == 201, created.text
    addr = created.json()
    assert addr["label"] == "Cold"
    assert addr["balance"] == 10000.0

    account = client.get(f"/api/accounts/{portfolio['id']}").json()
    assert len(account["crypto_addresses"]) == 1
    assert account["balance"] == 10000.0
    assert account["crypto_holdings"][0]["symbol"] == "BTC"

    snap_eth = {
        "chain": "ethereum",
        "address": "0x742d35cc6634c0532925a3b844bc9e7595f0beb0",
        "currency": "EUR",
        "holdings": [
            {
                "symbol": "ETH",
                "amount": 1.0,
                "price": 2000.0,
                "value": 2000.0,
                "coingecko_id": "ethereum",
            }
        ],
        "fiat_balance": 2000.0,
    }
    with patch("app.crypto.fetch_holdings", return_value=snap_eth):
        second = client.post(
            f"/api/accounts/{portfolio['id']}/crypto/addresses",
            json={
                "chain": "ethereum",
                "address": "0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb0",
            },
        )
    assert second.status_code == 201, second.text

    account = client.get(f"/api/accounts/{portfolio['id']}").json()
    assert len(account["crypto_addresses"]) == 2
    assert account["balance"] == 12000.0
    symbols = {row["symbol"] for row in account["crypto_holdings"]}
    assert symbols == {"BTC", "ETH"}

    refreshed = {
        "chain": "bitcoin",
        "address": "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
        "currency": "EUR",
        "holdings": [
            {
                "symbol": "BTC",
                "amount": 1.0,
                "price": 50.0,
                "value": 50.0,
                "coingecko_id": "bitcoin",
            }
        ],
        "fiat_balance": 50.0,
    }

    def fake_fetch(chain, address, currency="EUR"):
        if chain == "bitcoin":
            return refreshed
        return snap_eth

    with patch("app.crypto.fetch_holdings", side_effect=fake_fetch):
        response = client.post(f"/api/accounts/{portfolio['id']}/crypto/refresh")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["balance"] == 2050.0

    delete = client.delete(
        f"/api/accounts/{portfolio['id']}/crypto/addresses/{addr['id']}"
    )
    assert delete.status_code == 204
    account = client.get(f"/api/accounts/{portfolio['id']}").json()
    assert len(account["crypto_addresses"]) == 1
    assert account["balance"] == 2000.0


def test_crypto_rejects_transactions(client):
    account = client.post(
        "/api/accounts",
        json={"name": "ETH", "type": "crypto"},
    ).json()
    response = client.post(
        "/api/transactions",
        json={
            "type": "income",
            "account_id": account["id"],
            "amount": 10,
            "date": "2026-03-01",
            "description": "nope",
        },
    )
    assert response.status_code == 400
    assert "lecture seule" in response.json()["detail"].lower()


def test_refresh_non_crypto_rejected(client):
    account = client.post("/api/accounts", json={"name": "Courant"}).json()
    response = client.post(f"/api/accounts/{account['id']}/crypto/refresh")
    assert response.status_code == 400


def test_duplicate_address_rejected(client):
    portfolio = client.post(
        "/api/accounts", json={"name": "Dup", "type": "crypto"}
    ).json()
    payload = {
        "chain": "bitcoin",
        "address": "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",
    }
    with patch(
        "app.crypto.fetch_holdings",
        return_value={
            "chain": "bitcoin",
            "address": payload["address"],
            "currency": "EUR",
            "holdings": [],
            "fiat_balance": 0.0,
        },
    ):
        first = client.post(
            f"/api/accounts/{portfolio['id']}/crypto/addresses", json=payload
        )
        second = client.post(
            f"/api/accounts/{portfolio['id']}/crypto/addresses", json=payload
        )
    assert first.status_code == 201
    assert second.status_code == 400
