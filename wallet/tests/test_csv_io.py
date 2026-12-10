from __future__ import annotations

from pathlib import Path

import pytest

from app import csv_io

FIXTURES = Path(__file__).parent / "fixtures"


def test_detect_delimiter_semicolon():
    text = "Date;Libellé;Débit;Crédit\n01/01/2024;A;10,00;\n"
    assert csv_io.detect_delimiter(text) == ";"


def test_parse_amount_french_decimal():
    assert csv_io.parse_amount("1.234,56", ",") == pytest.approx(1234.56)
    assert csv_io.parse_amount("-12,50", ",") == pytest.approx(-12.5)
    assert csv_io.parse_amount("(9,99)", ",") == pytest.approx(-9.99)


def test_parse_date_dd_mm_yyyy():
    assert csv_io.parse_date("08/03/2024", "DD/MM/YYYY") == "2024-03-08"


def test_normalize_debit_credit_rows():
    mapping = csv_io.ColumnMapping(
        date="Date",
        description="Libellé",
        debit="Débit",
        credit="Crédit",
    )
    options = csv_io.ParseOptions(decimal=",", date_format="DD/MM/YYYY")
    expense = csv_io.normalize_row(
        {"Date": "01/02/2024", "Libellé": "Courses", "Débit": "12,50", "Crédit": ""},
        mapping,
        options,
    )
    assert expense["type"] == "expense"
    assert expense["amount"] == 12.5
    assert expense["signed_amount"] == -12.5

    income = csv_io.normalize_row(
        {"Date": "02/02/2024", "Libellé": "Salaire", "Débit": "", "Crédit": "2000,00"},
        mapping,
        options,
    )
    assert income["type"] == "income"
    assert income["amount"] == 2000.0


def test_read_csv_and_native_roundtrip_helpers():
    text = "date,type,amount,description,category\n2024-01-01,expense,10.00,Pain,Alimentation\n"
    delim, headers, rows = csv_io.read_csv_rows(text)
    assert delim == ","
    assert headers == list(csv_io.NATIVE_HEADERS)
    assert len(rows) == 1
    suggested = csv_io.suggest_native_mapping(headers)
    assert suggested is not None
    assert suggested.amount == "amount"

    built = csv_io.build_native_csv(
        [
            {
                "date": "2024-01-01",
                "type": "expense",
                "amount": 10,
                "description": "Pain",
                "category": "Alimentation",
            }
        ]
    )
    assert "date,type,amount,description,category" in built
    assert "Pain" in built


def test_read_csv_skips_preamble_blank_lines():
    text = "\n\nDate;Libellé;Montant\n01/02/2024;Pain;10,00\n"
    delim, headers, rows = csv_io.read_csv_rows(text)
    assert delim == ";"
    assert headers[0] == "Date"
    assert len(rows) == 1


def test_type_alias_virement_is_transfer():
    mapping = csv_io.ColumnMapping(
        date="date",
        description="description",
        amount="amount",
        type="type",
    )
    options = csv_io.ParseOptions(decimal=".", date_format="YYYY-MM-DD")
    row = csv_io.normalize_row(
        {
            "date": "2024-03-01",
            "description": "Epargne",
            "amount": "-50.00",
            "type": "virement",
        },
        mapping,
        options,
    )
    assert row["type"] == "transfer"
    assert row["transfer_suggested"] is True
    assert row["transfer_role"] == "out"


def test_transfer_heuristic_vir_and_peer_hints():
    mapping = csv_io.ColumnMapping(
        date="date",
        description="description",
        amount="amount",
    )
    options = csv_io.ParseOptions(decimal=".", date_format="YYYY-MM-DD")

    outgoing = csv_io.normalize_row(
        {
            "date": "2024-03-01",
            "description": "VIR SEPA vers Livret",
            "amount": "-200.00",
        },
        mapping,
        options,
    )
    assert outgoing["transfer_suggested"] is True
    assert outgoing["type"] == "expense"
    assert outgoing["transfer_role"] == "out"
    assert outgoing["peer_hint"] == "Livret"
    assert outgoing["peer_direction"] == "vers"

    incoming = csv_io.normalize_row(
        {
            "date": "2024-03-02",
            "description": "Virement depuis Courant",
            "amount": "200.00",
        },
        mapping,
        options,
    )
    assert incoming["transfer_suggested"] is True
    assert incoming["type"] == "income"
    assert incoming["transfer_role"] == "in"
    assert incoming["peer_hint"] == "Courant"
    assert incoming["peer_direction"] == "depuis"


def test_looks_like_transfer_helpers():
    assert csv_io.looks_like_transfer("VIR Instantané")
    assert csv_io.looks_like_transfer("Virement interne")
    assert not csv_io.looks_like_transfer("Courses Carrefour")
    hint, direction = csv_io.extract_peer_hint("VIR SEPA vers Livret A")
    assert hint == "Livret A"
    assert direction == "vers"


def test_parse_french_long_dates_and_thin_space_amounts():
    assert csv_io.parse_date("31 août 2026", "DD/MM/YYYY") == "2026-08-31"
    assert csv_io.parse_date("4 sept. 2026", "DD/MM/YYYY") == "2026-09-04"
    assert csv_io.parse_amount("-7,99€", ",") == pytest.approx(-7.99)
    assert csv_io.parse_amount("1\u202f200,00€", ",") == pytest.approx(1200.0)
    assert csv_io.parse_amount("144,15€", ",") == pytest.approx(144.15)


def test_revolut_fr_preamble_header_and_mapping():
    text = (FIXTURES / "revolut_fr_sample.csv").read_text(encoding="utf-8-sig")
    delim, headers, rows = csv_io.read_csv_rows(text)
    assert delim == ","
    assert headers[0] == "Date"
    assert "Description" in headers
    assert "Argent entrant/sortant" in headers
    assert len(rows) == 3
    assert rows[0]["Date"] == "31 août 2026"

    mapping, options = csv_io.suggest_mapping(headers)
    assert mapping is not None
    assert options == {"decimal": ",", "date_format": "DD/MM/YYYY"}
    assert mapping.date == "Date"
    assert mapping.description == "Description"
    assert mapping.amount == "Argent entrant/sortant"
    assert mapping.category == "Catégorie"

    parse_opts = csv_io.ParseOptions(
        decimal=options["decimal"], date_format=options["date_format"]
    )
    first = csv_io.normalize_row(rows[0], mapping, parse_opts)
    assert first["date"] == "2026-08-31"
    assert first["type"] == "income"
    assert first["amount"] == 144.15

    fee = csv_io.normalize_row(rows[1], mapping, parse_opts)
    assert fee["date"] == "2026-09-04"
    assert fee["type"] == "expense"
    assert fee["amount"] == 7.99

    big = csv_io.normalize_row(rows[2], mapping, parse_opts)
    assert big["date"] == "2026-11-29"
    assert big["amount"] == 1200.0
    assert big["signed_amount"] == -1200.0


def test_credit_agricole_cp1252_debit_credit_euros():
    raw = (FIXTURES / "credit_agricole_sample.csv").read_bytes()
    text = raw.decode("cp1252")
    delim, headers, rows = csv_io.read_csv_rows(text)
    assert delim == ";"
    assert headers == [
        "Date d'opération",
        "Libellé",
        "Débit euros",
        "Crédit euros",
    ]
    assert len(rows) == 3

    mapping, options = csv_io.suggest_mapping(headers)
    assert mapping is not None
    assert mapping.date == "Date d'opération"
    assert mapping.description == "Libellé"
    assert mapping.debit == "Débit euros"
    assert mapping.credit == "Crédit euros"
    assert options == {"decimal": ",", "date_format": "DD/MM/YYYY"}

    parse_opts = csv_io.ParseOptions(
        decimal=options["decimal"], date_format=options["date_format"]
    )
    income = csv_io.normalize_row(rows[0], mapping, parse_opts)
    assert income["date"] == "2026-12-08"
    assert income["type"] == "income"
    assert income["amount"] == 22.5
    assert "\n" not in income["description"]
    assert "CPAM TEST" in income["description"]

    big = csv_io.normalize_row(rows[1], mapping, parse_opts)
    assert big["type"] == "expense"
    assert big["amount"] == 1000.0
    assert big["transfer_suggested"] is True
