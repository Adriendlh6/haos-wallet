"""Watch-only crypto balances from public addresses (multi-chain)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

TIMEOUT = 12.0

BTC_MEMPOOL_URL = "https://mempool.space/api/address/{address}"
COINGECKO_PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"
COINGECKO_TOKEN_PRICE_URL = (
    "https://api.coingecko.com/api/v3/simple/token_price/{platform}"
)

# Classic SPL Token + Token-2022 program IDs.
SOLANA_TOKEN_PROGRAM_IDS = (
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
)

# Known mint → display symbol (auto-discovery still finds any priced mint).
SOLANA_KNOWN_MINTS: dict[str, str] = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
    "EPeUFDgHRxs9xxEPVaL6kfGQvCon7jmAWKVUHuux1Tpz": "BAT",
}

_TOKEN_PRICE_CHUNK = 80

# Ethereum mainnet ERC-20 contracts tracked since v1 (kept for Ethereum only).
ETH_ERC20_TOKENS: list[dict[str, Any]] = [
    {
        "symbol": "USDT",
        "coingecko_id": "tether",
        "contract": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
        "decimals": 6,
    },
    {
        "symbol": "USDC",
        "coingecko_id": "usd-coin",
        "contract": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        "decimals": 6,
    },
    {
        "symbol": "DAI",
        "coingecko_id": "dai",
        "contract": "0x6B175474E89094C44Da98b954EedeAC495271d0F",
        "decimals": 18,
    },
    {
        "symbol": "WETH",
        "coingecko_id": "weth",
        "contract": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
        "decimals": 18,
    },
]

# Backward-compatible alias used by older tests / callers.
ERC20_TOKENS = ETH_ERC20_TOKENS
ETH_RPC_URLS = (
    "https://cloudflare-eth.com",
    "https://rpc.ankr.com/eth",
    "https://eth.llamarpc.com",
)

CHAINS: dict[str, dict[str, Any]] = {
    "bitcoin": {
        "family": "bitcoin",
        "label": "Bitcoin",
        "native_symbol": "BTC",
        "native_id": "bitcoin",
        "native_decimals": 8,
    },
    "ethereum": {
        "family": "evm",
        "label": "Ethereum",
        "native_symbol": "ETH",
        "native_id": "ethereum",
        "native_decimals": 18,
        "rpc_urls": ETH_RPC_URLS,
        "tokens": ETH_ERC20_TOKENS,
    },
    "base": {
        "family": "evm",
        "label": "Base",
        "native_symbol": "ETH",
        "native_id": "ethereum",
        "native_decimals": 18,
        "rpc_urls": (
            "https://mainnet.base.org",
            "https://base.llamarpc.com",
            "https://1rpc.io/base",
        ),
        "tokens": [
            {
                "symbol": "USDC",
                "coingecko_id": "usd-coin",
                "contract": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                "decimals": 6,
            },
            {
                "symbol": "USDT",
                "coingecko_id": "tether",
                "contract": "0xfde4C96c8593536E31F229EA8f37b2ADa2699bb2",
                "decimals": 6,
            },
        ],
    },
    "arbitrum": {
        "family": "evm",
        "label": "Arbitrum",
        "native_symbol": "ETH",
        "native_id": "ethereum",
        "native_decimals": 18,
        "rpc_urls": (
            "https://arb1.arbitrum.io/rpc",
            "https://arbitrum.llamarpc.com",
            "https://1rpc.io/arb",
        ),
        "tokens": [
            {
                "symbol": "USDC",
                "coingecko_id": "usd-coin",
                "contract": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
                "decimals": 6,
            },
            {
                "symbol": "USDT",
                "coingecko_id": "tether",
                "contract": "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9",
                "decimals": 6,
            },
        ],
    },
    "optimism": {
        "family": "evm",
        "label": "Optimism",
        "native_symbol": "ETH",
        "native_id": "ethereum",
        "native_decimals": 18,
        "rpc_urls": (
            "https://mainnet.optimism.io",
            "https://optimism.llamarpc.com",
            "https://1rpc.io/op",
        ),
        "tokens": [
            {
                "symbol": "USDC",
                "coingecko_id": "usd-coin",
                "contract": "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85",
                "decimals": 6,
            },
            {
                "symbol": "USDT",
                "coingecko_id": "tether",
                "contract": "0x94b008aA00579c1307B0EF2c499aD98a8ce58e58",
                "decimals": 6,
            },
        ],
    },
    "polygon": {
        "family": "evm",
        "label": "Polygon",
        "native_symbol": "POL",
        "native_id": "polygon-ecosystem-token",
        "native_decimals": 18,
        "rpc_urls": (
            "https://polygon-rpc.com",
            "https://polygon.llamarpc.com",
            "https://1rpc.io/matic",
        ),
        "tokens": [
            {
                "symbol": "USDC",
                "coingecko_id": "usd-coin",
                "contract": "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",
                "decimals": 6,
            },
            {
                "symbol": "USDT",
                "coingecko_id": "tether",
                "contract": "0xc2132D05D31c914a87C6611C10748AEb04B58e8F",
                "decimals": 6,
            },
        ],
    },
    "bsc": {
        "family": "evm",
        "label": "BNB Chain",
        "native_symbol": "BNB",
        "native_id": "binancecoin",
        "native_decimals": 18,
        "rpc_urls": (
            "https://bsc-dataseed.binance.org",
            "https://bsc.llamarpc.com",
            "https://1rpc.io/bnb",
        ),
        "tokens": [
            {
                "symbol": "USDC",
                "coingecko_id": "usd-coin",
                "contract": "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d",
                "decimals": 18,
            },
            {
                "symbol": "USDT",
                "coingecko_id": "tether",
                "contract": "0x55d398326f99059fF775485246999027B3197955",
                "decimals": 18,
            },
        ],
    },
    "solana": {
        "family": "solana",
        "label": "Solana",
        "native_symbol": "SOL",
        "native_id": "solana",
        "native_decimals": 9,
        "rpc_urls": (
            "https://api.mainnet-beta.solana.com",
            "https://solana-rpc.publicnode.com",
            "https://rpc.ankr.com/solana",
        ),
    },
}

SUPPORTED_CHAINS = tuple(CHAINS.keys())

_BTC_BECH32 = re.compile(r"^bc1[a-z0-9]{25,62}$")
_BTC_BASE58 = re.compile(r"^[13][a-km-zA-HJ-NP-Z1-9]{25,34}$")
_ETH_ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
_SOL_ADDR = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


class CryptoError(Exception):
    """User-facing fetch/validation error."""


def chain_config(chain: str) -> dict[str, Any]:
    return CHAINS[normalize_chain(chain)]


def normalize_chain(chain: str | None) -> str:
    value = (chain or "").strip().lower()
    if value not in CHAINS:
        raise CryptoError(
            "Chaîne invalide (" + ", ".join(SUPPORTED_CHAINS) + ")"
        )
    return value


def validate_address(chain: str, address: str) -> str:
    chain = normalize_chain(chain)
    family = CHAINS[chain]["family"]
    addr = (address or "").strip()
    if not addr:
        raise CryptoError("Adresse publique obligatoire")
    if family == "bitcoin":
        if _BTC_BECH32.match(addr) or _BTC_BASE58.match(addr):
            return addr
        raise CryptoError("Adresse Bitcoin invalide")
    if family == "solana":
        if _SOL_ADDR.match(addr):
            return addr
        raise CryptoError("Adresse Solana invalide")
    if not _ETH_ADDR.match(addr):
        raise CryptoError("Adresse EVM invalide (attendu 0x…)")
    return "0x" + addr[2:].lower()


def _price_currency(currency: str) -> str:
    code = (currency or "EUR").strip().lower()
    return code or "eur"


def fetch_prices(ids: list[str], vs_currency: str) -> dict[str, float]:
    if not ids:
        return {}
    params = {
        "ids": ",".join(dict.fromkeys(ids)),
        "vs_currencies": vs_currency,
    }
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.get(COINGECKO_PRICE_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:  # noqa: BLE001 — surface as CryptoError
        raise CryptoError("Prix indisponibles (CoinGecko)") from exc
    out: dict[str, float] = {}
    for coin_id in ids:
        row = data.get(coin_id) or {}
        price = row.get(vs_currency)
        if price is not None:
            out[coin_id] = float(price)
    return out


def fetch_token_prices_by_mint(
    platform: str,
    mints: list[str],
    vs_currency: str,
) -> dict[str, float]:
    """CoinGecko prices keyed by original mint (case-preserving)."""
    unique = list(dict.fromkeys(m for m in mints if m))
    if not unique:
        return {}
    url = COINGECKO_TOKEN_PRICE_URL.format(platform=platform)
    by_lower: dict[str, float] = {}
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            for start in range(0, len(unique), _TOKEN_PRICE_CHUNK):
                chunk = unique[start : start + _TOKEN_PRICE_CHUNK]
                params = {
                    "contract_addresses": ",".join(chunk),
                    "vs_currencies": vs_currency,
                }
                response = client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    continue
                for key, row in data.items():
                    if not isinstance(row, dict):
                        continue
                    price = row.get(vs_currency)
                    if price is not None:
                        by_lower[str(key).lower()] = float(price)
    except Exception as exc:  # noqa: BLE001
        raise CryptoError("Prix tokens indisponibles (CoinGecko)") from exc
    out: dict[str, float] = {}
    for mint in unique:
        price = by_lower.get(mint.lower())
        if price is not None:
            out[mint] = price
    return out


def solana_mint_symbol(mint: str) -> str:
    known = SOLANA_KNOWN_MINTS.get(mint)
    if known:
        return known
    if len(mint) <= 11:
        return mint
    return f"{mint[:4]}…{mint[-4:]}"


def fetch_btc_balance(address: str) -> float:
    url = BTC_MEMPOOL_URL.format(address=address)
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.get(url)
            if response.status_code == 400:
                raise CryptoError("Adresse Bitcoin invalide")
            response.raise_for_status()
            data = response.json()
    except CryptoError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CryptoError("Impossible de lire le solde Bitcoin (mempool.space)") from exc
    chain_stats = data.get("chain_stats") or {}
    mempool_stats = data.get("mempool_stats") or {}
    funded = int(chain_stats.get("funded_txo_sum") or 0) + int(
        mempool_stats.get("funded_txo_sum") or 0
    )
    spent = int(chain_stats.get("spent_txo_sum") or 0) + int(
        mempool_stats.get("spent_txo_sum") or 0
    )
    sats = funded - spent
    return sats / 1e8


def _json_rpc(
    urls: tuple[str, ...] | list[str],
    method: str,
    params: list[Any],
    *,
    label: str,
) -> Any:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    last_error: Exception | None = None
    with httpx.Client(timeout=TIMEOUT) as client:
        for url in urls:
            try:
                response = client.post(url, json=payload)
                response.raise_for_status()
                body = response.json()
                if "error" in body and body["error"]:
                    err = body["error"]
                    message = err.get("message") if isinstance(err, dict) else str(err)
                    raise CryptoError(str(message or f"Erreur RPC {label}"))
                return body.get("result")
            except CryptoError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
    raise CryptoError(f"RPC {label} indisponible") from last_error


def _eth_rpc(method: str, params: list[Any]) -> Any:
    """Ethereum mainnet RPC (kept for compatibility)."""
    return _json_rpc(ETH_RPC_URLS, method, params, label="Ethereum")


def fetch_evm_native_balance(chain: str, address: str) -> float:
    cfg = chain_config(chain)
    result = _json_rpc(
        cfg["rpc_urls"], "eth_getBalance", [address, "latest"], label=cfg["label"]
    )
    if result is None:
        raise CryptoError(f"Solde {cfg['native_symbol']} introuvable")
    return int(result, 16) / (10 ** int(cfg["native_decimals"]))


def fetch_eth_balance(address: str) -> float:
    return fetch_evm_native_balance("ethereum", address)


def _balance_of_calldata(holder: str) -> str:
    # balanceOf(address) selector 0x70a08231 + padded address
    return "0x70a08231" + holder[2:].lower().zfill(64)


def fetch_erc20_balance(
    contract: str,
    holder: str,
    decimals: int,
    *,
    rpc_urls: tuple[str, ...] | list[str] | None = None,
    label: str = "Ethereum",
) -> float:
    urls = rpc_urls or ETH_RPC_URLS
    result = _json_rpc(
        urls,
        "eth_call",
        [{"to": contract, "data": _balance_of_calldata(holder)}, "latest"],
        label=label,
    )
    if not result or result == "0x":
        return 0.0
    raw = int(result, 16)
    return raw / (10**decimals)


def fetch_sol_balance(address: str) -> float:
    cfg = CHAINS["solana"]
    result = _json_rpc(cfg["rpc_urls"], "getBalance", [address], label="Solana")
    if result is None:
        raise CryptoError("Solde SOL introuvable")
    lamports = result.get("value") if isinstance(result, dict) else result
    return int(lamports or 0) / 1e9


def _parse_spl_token_amount(info: dict[str, Any]) -> float:
    token_amount = info.get("tokenAmount") or {}
    if token_amount.get("uiAmount") is not None:
        return float(token_amount["uiAmount"])
    if token_amount.get("amount") is not None:
        dec = int(token_amount.get("decimals") or 0)
        return int(token_amount["amount"]) / (10**dec) if dec >= 0 else 0.0
    return 0.0


def fetch_all_spl_balances(owner: str) -> dict[str, float]:
    """Aggregate non-zero SPL balances by mint (Token + Token-2022)."""
    cfg = CHAINS["solana"]
    totals: dict[str, float] = {}
    for program_id in SOLANA_TOKEN_PROGRAM_IDS:
        result = _json_rpc(
            cfg["rpc_urls"],
            "getTokenAccountsByOwner",
            [owner, {"programId": program_id}, {"encoding": "jsonParsed"}],
            label="Solana",
        )
        if not result:
            continue
        for entry in result.get("value") or []:
            info = (
                ((entry.get("account") or {}).get("data") or {}).get("parsed") or {}
            ).get("info") or {}
            mint = info.get("mint")
            if not mint:
                continue
            amount = _parse_spl_token_amount(info)
            if amount <= 0:
                continue
            totals[mint] = float(totals.get(mint) or 0) + amount
    return totals


def _holding(
    *,
    symbol: str,
    amount: float,
    price: float | None,
    coingecko_id: str,
) -> dict[str, Any]:
    value = round(amount * price, 2) if price is not None else None
    return {
        "symbol": symbol,
        "amount": amount,
        "price": price,
        "value": value,
        "coingecko_id": coingecko_id,
    }


def fetch_holdings(chain: str, address: str, currency: str = "EUR") -> dict[str, Any]:
    """Return holdings list and fiat total for a public address."""
    chain = normalize_chain(chain)
    address = validate_address(chain, address)
    cfg = CHAINS[chain]
    vs = _price_currency(currency)
    holdings: list[dict[str, Any]] = []
    family = cfg["family"]

    if family == "bitcoin":
        amount = fetch_btc_balance(address)
        prices = fetch_prices([cfg["native_id"]], vs)
        holdings.append(
            _holding(
                symbol=cfg["native_symbol"],
                amount=amount,
                price=prices.get(cfg["native_id"]),
                coingecko_id=cfg["native_id"],
            )
        )
    elif family == "evm":
        native_amount = fetch_evm_native_balance(chain, address)
        tokens = list(cfg.get("tokens") or [])
        ids = [cfg["native_id"]] + [t["coingecko_id"] for t in tokens]
        prices = fetch_prices(ids, vs)
        holdings.append(
            _holding(
                symbol=cfg["native_symbol"],
                amount=native_amount,
                price=prices.get(cfg["native_id"]),
                coingecko_id=cfg["native_id"],
            )
        )
        for token in tokens:
            amount = fetch_erc20_balance(
                token["contract"],
                address,
                int(token["decimals"]),
                rpc_urls=cfg["rpc_urls"],
                label=cfg["label"],
            )
            if amount <= 0:
                continue
            holdings.append(
                _holding(
                    symbol=token["symbol"],
                    amount=amount,
                    price=prices.get(token["coingecko_id"]),
                    coingecko_id=token["coingecko_id"],
                )
            )
    else:
        native_amount = fetch_sol_balance(address)
        spl_balances = fetch_all_spl_balances(address)
        prices = fetch_prices([cfg["native_id"]], vs)
        holdings.append(
            _holding(
                symbol=cfg["native_symbol"],
                amount=native_amount,
                price=prices.get(cfg["native_id"]),
                coingecko_id=cfg["native_id"],
            )
        )
        mint_prices = fetch_token_prices_by_mint("solana", list(spl_balances), vs)
        for mint, amount in spl_balances.items():
            price = mint_prices.get(mint)
            if price is None:
                # Skip unpriced mints (spam / dust without CoinGecko coverage).
                continue
            holdings.append(
                _holding(
                    symbol=solana_mint_symbol(mint),
                    amount=amount,
                    price=price,
                    coingecko_id=f"solana:{mint}",
                )
            )

    total = 0.0
    priced = False
    for row in holdings:
        if row["value"] is not None:
            total += float(row["value"])
            priced = True
    return {
        "chain": chain,
        "address": address,
        "currency": vs.upper(),
        "holdings": holdings,
        "fiat_balance": round(total, 2) if priced else 0.0,
    }


def holdings_to_json(holdings: list[dict[str, Any]] | None) -> str:
    return json.dumps(holdings or [], ensure_ascii=False)


def holdings_from_json(raw: str | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def aggregate_holdings(
    holdings_lists: list[list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], float]:
    """Merge per-address holdings by symbol; return aggregated rows + fiat total."""
    by_symbol: dict[str, dict[str, Any]] = {}
    for holdings in holdings_lists:
        for row in holdings:
            symbol = str(row.get("symbol") or "?")
            entry = by_symbol.get(symbol)
            if entry is None:
                entry = {
                    "symbol": symbol,
                    "amount": 0.0,
                    "price": row.get("price"),
                    "value": 0.0,
                    "coingecko_id": row.get("coingecko_id"),
                }
                by_symbol[symbol] = entry
            entry["amount"] = float(entry["amount"]) + float(row.get("amount") or 0)
            if row.get("value") is not None:
                entry["value"] = float(entry["value"] or 0) + float(row["value"])
            if row.get("price") is not None:
                entry["price"] = row["price"]
            if row.get("coingecko_id") and not entry.get("coingecko_id"):
                entry["coingecko_id"] = row["coingecko_id"]
    merged: list[dict[str, Any]] = []
    total = 0.0
    priced = False
    for entry in by_symbol.values():
        amount = float(entry["amount"])
        if amount <= 0 and float(entry.get("value") or 0) <= 0:
            continue
        value = round(float(entry.get("value") or 0), 2)
        entry["amount"] = amount
        entry["value"] = value
        merged.append(entry)
        total += value
        priced = True
    merged.sort(key=lambda row: (-float(row.get("value") or 0), row["symbol"]))
    return merged, (round(total, 2) if priced else 0.0)
