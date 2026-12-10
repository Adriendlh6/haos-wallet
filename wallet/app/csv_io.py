"""CSV import/export helpers for HA Finances transactions."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime
from typing import Any, Literal

NATIVE_HEADERS = ("date", "type", "amount", "description", "category")
DATE_FORMATS = ("YYYY-MM-DD", "DD/MM/YYYY")
DecimalSep = Literal[",", "."]
DateFormat = Literal["YYYY-MM-DD", "DD/MM/YYYY"]

_CURRENCY_RE = re.compile(r"[€$£]")
_THOUSANDS_RE = re.compile(r"[\s\u00a0\u202f\u2009]")
_VIR_RE = re.compile(r"\bvir(?:ement)?\b", re.IGNORECASE)
_VERS_RE = re.compile(r"\bvers\s+(.+)$", re.IGNORECASE)
_DEPUIS_RE = re.compile(r"\bdepuis\s+(.+)$", re.IGNORECASE)
_FR_DATE_RE = re.compile(
    r"^(\d{1,2})\s+([A-Za-zÀ-ÿ.]+)\s+(\d{4})$",
    re.IGNORECASE,
)
_FR_MONTHS = {
    "janvier": 1,
    "janv": 1,
    "février": 2,
    "fevrier": 2,
    "févr": 2,
    "fevr": 2,
    "mars": 3,
    "avril": 4,
    "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "juil": 7,
    "août": 8,
    "aout": 8,
    "septembre": 9,
    "sept": 9,
    "octobre": 10,
    "oct": 10,
    "novembre": 11,
    "nov": 11,
    "décembre": 12,
    "decembre": 12,
    "déc": 12,
    "dec": 12,
}
_PREAMBLE_PENALTY = (
    "information",
    "institution",
    "ouverture",
    "fermeture",
    "récapitulatif",
    "recapitulatif",
    "solde d'ouverture",
    "solde de clôture",
    "solde de cloture",
    "valeur des dépôts",
    "valeur des depots",
    "iban",
    "---------",
)
_TYPE_ALIASES = {
    "expense": "expense",
    "dépense": "expense",
    "depense": "expense",
    "debit": "expense",
    "débit": "expense",
    "income": "income",
    "recette": "income",
    "crédit": "income",
    "credit": "income",
    "transfer": "transfer",
    "virement": "transfer",
    "vir": "transfer",
}


@dataclass(frozen=True)
class ColumnMapping:
    date: str
    description: str
    amount: str | None = None
    debit: str | None = None
    credit: str | None = None
    category: str | None = None
    type: str | None = None
    to_account: str | None = None


@dataclass(frozen=True)
class ParseOptions:
    delimiter: str | None = None
    decimal: DecimalSep = ","
    date_format: DateFormat = "DD/MM/YYYY"


def detect_delimiter(text: str) -> str:
    """Pick `;`, `,` or tab from the first meaningful line."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        semis = stripped.count(";")
        commas = stripped.count(",")
        tabs = stripped.count("\t")
        best = max(semis, commas, tabs)
        if best == 0:
            continue
        if tabs == best:
            return "\t"
        if semis == best:
            return ";"
        return ","
    return ";"


def _fold(text: str) -> str:
    """Lowercase ASCII fold for accent-insensitive header matching."""
    normalized = unicodedata.normalize("NFKD", text or "")
    without_marks = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return without_marks.lower().strip()


def _clean_header_names(raw_headers: list[str]) -> list[str]:
    # Drop trailing empty header cells (Crédit Agricole adds a spare ';').
    trimmed = list(raw_headers)
    while trimmed and not str(trimmed[-1]).strip():
        trimmed.pop()
    clean_names: list[str] = []
    seen: dict[str, int] = {}
    for raw in trimmed:
        name = str(raw).strip() if raw is not None else ""
        if not name:
            name = "colonne"
        count = seen.get(name, 0)
        seen[name] = count + 1
        clean_names.append(name if count == 0 else f"{name}_{count + 1}")
    return clean_names


def _header_score(cells: list[str]) -> int:
    """Score how likely a row is a transaction-table header (not preamble)."""
    nonempty = [str(cell).strip() for cell in cells if str(cell).strip()]
    if len(nonempty) < 2:
        return 0
    joined = _fold(" ".join(nonempty))
    if any(_fold(token) in joined for token in _PREAMBLE_PENALTY):
        return -5
    if all(cell.strip("-–— ") == "" or set(cell) <= {"-"} for cell in nonempty):
        return -10

    score = 0
    # Exact-ish column roles (count distinct roles, not substring spam).
    roles = {
        "date": ("date", "date d'operation", "date operation"),
        "description": (
            "description",
            "libelle",
            "label",
            "intitule",
        ),
        "amount": (
            "montant",
            "amount",
            "somme",
            "argent entrant",
            "argent sortant",
            "argent entrant/sortant",
        ),
        "debit": ("debit", "debit euros"),
        "credit": ("credit", "credit euros"),
        "category": ("categorie", "category"),
        "type": ("type",),
        "balance": ("solde", "balance"),
    }
    for role, keys in roles.items():
        if any(key in joined for key in keys):
            score += 3 if role in {"date", "description", "amount"} else 2

    # Prefer denser header rows (transaction tables have several columns).
    if len(nonempty) >= 4:
        score += 2
    elif len(nonempty) == 2:
        score -= 1

    # Data-looking cells (amounts/dates as values) are weak headers.
    dataish = sum(
        1
        for cell in nonempty
        if re.fullmatch(r"-?\d+[.,]\d{2}€?", cell.replace("\u202f", "").replace(" ", ""))
        or re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", cell)
    )
    score -= dataish * 2
    return score


def read_csv_rows(
    text: str, delimiter: str | None = None
) -> tuple[str, list[str], list[dict[str, str]]]:
    """Parse CSV text into headers and row dicts (all values as strings)."""
    if text.startswith("\ufeff"):
        text = text[1:]
    # Strip UTF-16 null bytes sometimes present in bank exports
    if "\x00" in text[:64]:
        text = text.replace("\x00", "")
    delim = delimiter or detect_delimiter(text)
    all_rows = [
        [str(cell) if cell is not None else "" for cell in row]
        for row in csv.reader(io.StringIO(text), delimiter=delim)
    ]
    nonempty_indexes = [
        index
        for index, row in enumerate(all_rows)
        if any(cell.strip() for cell in row)
    ]
    if not nonempty_indexes:
        raise ValueError(
            "CSV vide ou illisible (vérifiez l’encodage UTF-8 / Windows-1252)"
        )

    best_index = nonempty_indexes[0]
    best_score = _header_score(all_rows[best_index])
    for index in nonempty_indexes[:40]:
        score = _header_score(all_rows[index])
        if score > best_score:
            best_score = score
            best_index = index
    if best_score < 4:
        # Fallback: first nonempty row (legacy behaviour for tiny/odd files).
        best_index = nonempty_indexes[0]

    raw_headers = all_rows[best_index]
    if not any(cell.strip() for cell in raw_headers):
        raise ValueError("CSV sans en-têtes")

    clean_names = _clean_header_names(raw_headers)
    rows: list[dict[str, str]] = []
    for raw_row in all_rows[best_index + 1 :]:
        if not any(cell.strip() for cell in raw_row):
            continue
        item: dict[str, str] = {}
        for col_index, header in enumerate(clean_names):
            value = raw_row[col_index] if col_index < len(raw_row) else ""
            item[header] = value.strip()
        rows.append(item)
    return delim, clean_names, rows


def parse_amount(raw: str, decimal: DecimalSep) -> float:
    text = _CURRENCY_RE.sub("", (raw or "").strip())
    text = _THOUSANDS_RE.sub("", text)
    if not text or text in {"-", "+", "."}:
        raise ValueError("Montant vide")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    if text.endswith("-"):
        negative = True
        text = text[:-1]
    if text.startswith("+"):
        text = text[1:]
    elif text.startswith("-"):
        negative = True
        text = text[1:]
    text = text.strip()
    if decimal == ",":
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"Montant invalide: {raw}") from exc
    return -value if negative else value


def _parse_french_long_date(text: str) -> str | None:
    match = _FR_DATE_RE.match(text.strip())
    if not match:
        return None
    day = int(match.group(1))
    month_raw = match.group(2).lower().rstrip(".")
    year = int(match.group(3))
    month = _FR_MONTHS.get(month_raw)
    if month is None:
        return None
    try:
        return date_type(year, month, day).isoformat()
    except ValueError:
        return None


def parse_date(raw: str, date_format: DateFormat) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError("Date vide")
    if date_format == "YYYY-MM-DD":
        try:
            return date_type.fromisoformat(text).isoformat()
        except ValueError:
            french = _parse_french_long_date(text)
            if french:
                return french
            raise ValueError(f"Date invalide: {raw}") from None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    french = _parse_french_long_date(text)
    if french:
        return french
    raise ValueError(f"Date invalide: {raw}")


def _cell(row: dict[str, str], column: str | None) -> str:
    if not column:
        return ""
    return (row.get(column) or "").strip()


def _normalize_type(raw: str) -> str | None:
    key = raw.strip().lower()
    return _TYPE_ALIASES.get(key)


def looks_like_transfer(description: str) -> bool:
    return bool(_VIR_RE.search(description or ""))


def extract_peer_hint(description: str) -> tuple[str | None, str | None]:
    """Return (hint, direction) where direction is ``vers`` or ``depuis``."""
    text = (description or "").strip()
    if not text:
        return None, None
    match = _VERS_RE.search(text)
    if match:
        return match.group(1).strip()[:120] or None, "vers"
    match = _DEPUIS_RE.search(text)
    if match:
        return match.group(1).strip()[:120] or None, "depuis"
    return None, None


def normalize_row(
    row: dict[str, str], mapping: ColumnMapping, options: ParseOptions
) -> dict[str, Any]:
    """Return a normalized transaction dict or raise ValueError."""
    if not mapping.date or not mapping.description:
        raise ValueError("Mapping date/description obligatoire")
    has_amount = bool(mapping.amount)
    has_split = bool(mapping.debit or mapping.credit)
    if has_amount == has_split:
        raise ValueError("Indiquez soit amount, soit débit/crédit")
    if mapping.debit and mapping.credit and mapping.debit == mapping.credit:
        raise ValueError("Colonnes débit et crédit identiques")

    date_value = parse_date(_cell(row, mapping.date), options.date_format)
    description = re.sub(r"\s+", " ", _cell(row, mapping.description)).strip()[:200]
    category_name = _cell(row, mapping.category) if mapping.category else ""
    to_account_raw = _cell(row, mapping.to_account) if mapping.to_account else ""

    tx_type: str | None = None
    amount_abs: float
    explicit_transfer = False

    if mapping.amount:
        signed = parse_amount(_cell(row, mapping.amount), options.decimal)
        if mapping.type:
            raw_type = _cell(row, mapping.type)
            if raw_type:
                tx_type = _normalize_type(raw_type)
                if tx_type is None:
                    raise ValueError(f"Type invalide: {raw_type}")
                amount_abs = abs(signed)
                if tx_type == "transfer":
                    explicit_transfer = True
                    # Keep cash direction from the signed amount for peer role.
                    if signed == 0:
                        raise ValueError("Montant nul")
            else:
                if signed < 0:
                    tx_type = "expense"
                    amount_abs = -signed
                elif signed > 0:
                    tx_type = "income"
                    amount_abs = signed
                else:
                    raise ValueError("Montant nul")
        else:
            if signed < 0:
                tx_type = "expense"
                amount_abs = -signed
            elif signed > 0:
                tx_type = "income"
                amount_abs = signed
            else:
                raise ValueError("Montant nul")
        flow_signed = signed if explicit_transfer else (
            -amount_abs if tx_type == "expense" else amount_abs
        )
    else:
        debit_raw = _cell(row, mapping.debit) if mapping.debit else ""
        credit_raw = _cell(row, mapping.credit) if mapping.credit else ""
        if debit_raw and credit_raw:
            raise ValueError("Débit et crédit tous deux renseignés")
        if debit_raw:
            tx_type = "expense"
            amount_abs = abs(parse_amount(debit_raw, options.decimal))
            flow_signed = -amount_abs
        elif credit_raw:
            tx_type = "income"
            amount_abs = abs(parse_amount(credit_raw, options.decimal))
            flow_signed = amount_abs
        else:
            raise ValueError("Ni débit ni crédit")
        if mapping.type:
            raw_type = _cell(row, mapping.type)
            if raw_type:
                mapped = _normalize_type(raw_type)
                if mapped is None:
                    raise ValueError(f"Type invalide: {raw_type}")
                if mapped == "transfer":
                    explicit_transfer = True
                    tx_type = "transfer"

    if amount_abs <= 0:
        raise ValueError("Montant doit être positif")
    assert tx_type is not None

    if explicit_transfer:
        tx_type = "transfer"

    transfer_suggested = explicit_transfer or looks_like_transfer(description)

    peer_hint, peer_direction = extract_peer_hint(description)
    if to_account_raw:
        peer_hint = to_account_raw
        if peer_direction is None:
            peer_direction = "vers" if flow_signed < 0 else "depuis"

    transfer_role = "out" if flow_signed < 0 else "in"
    signed_amount = round(
        -amount_abs if transfer_role == "out" else amount_abs,
        2,
    )

    return {
        "date": date_value,
        # Keep expense/income when only heuristically suggested (cash direction).
        "type": tx_type,
        "amount": round(amount_abs, 2),
        "description": description,
        "category": None if transfer_suggested else (category_name or None),
        "signed_amount": signed_amount,
        "transfer_suggested": transfer_suggested,
        "transfer_role": transfer_role,
        "peer_hint": peer_hint,
        "peer_direction": peer_direction,
        "to_account_raw": to_account_raw or None,
    }


def _pick_header(headers: list[str], candidates: tuple[str, ...]) -> str | None:
    folded = [(header, _fold(header)) for header in headers]
    folded_candidates = tuple(_fold(candidate) for candidate in candidates)
    for candidate in folded_candidates:
        for header, key in folded:
            if key == candidate:
                return header
    for candidate in folded_candidates:
        for header, key in folded:
            if candidate in key:
                return header
    return None


def suggest_native_mapping(headers: list[str]) -> ColumnMapping | None:
    folded = {_fold(header): header for header in headers}
    if all(name in folded for name in ("date", "type", "amount", "description")):
        to_account = None
        for key in (
            "to_account",
            "compte destination",
            "compte_destination",
            "contrepartie",
            "destinataire",
        ):
            if _fold(key) in folded:
                to_account = folded[_fold(key)]
                break
        return ColumnMapping(
            date=folded["date"],
            description=folded["description"],
            amount=folded["amount"],
            category=folded.get("category") or folded.get("categorie"),
            type=folded["type"],
            to_account=to_account,
        )
    return None


def suggest_mapping(headers: list[str]) -> tuple[ColumnMapping | None, dict[str, str] | None]:
    """Return (mapping, suggested parse options) for native or bank-style CSVs."""
    native = suggest_native_mapping(headers)
    if native is not None:
        return native, {"decimal": ".", "date_format": "YYYY-MM-DD"}

    date_col = _pick_header(
        headers,
        (
            "date d'operation",
            "date operation",
            "date comptable",
            "completed date",
            "date",
        ),
    )
    description_col = _pick_header(
        headers,
        (
            "description",
            "libelle",
            "label",
            "intitule",
            "detail",
        ),
    )
    amount_col = _pick_header(
        headers,
        (
            "argent entrant/sortant",
            "montant",
            "amount",
            "somme",
            "money in/out",
            "argent entrant",
        ),
    )
    debit_col = _pick_header(headers, ("debit euros", "debit"))
    credit_col = _pick_header(headers, ("credit euros", "credit"))
    category_col = _pick_header(headers, ("categorie", "category"))
    type_col = _pick_header(headers, ("type",))

    if not date_col or not description_col:
        return None, None

    # Prefer a single signed amount column when both amount and debit/credit exist.
    if amount_col and amount_col not in {debit_col, credit_col}:
        return (
            ColumnMapping(
                date=date_col,
                description=description_col,
                amount=amount_col,
                category=category_col,
                type=type_col,
            ),
            {"decimal": ",", "date_format": "DD/MM/YYYY"},
        )
    if debit_col or credit_col:
        return (
            ColumnMapping(
                date=date_col,
                description=description_col,
                debit=debit_col,
                credit=credit_col,
                category=category_col,
                type=type_col,
            ),
            {"decimal": ",", "date_format": "DD/MM/YYYY"},
        )
    return None, None


def build_native_csv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(NATIVE_HEADERS), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                "date": row["date"],
                "type": row["type"],
                "amount": f"{float(row['amount']):.2f}",
                "description": row.get("description") or "",
                "category": row.get("category") or "",
            }
        )
    return buffer.getvalue()
