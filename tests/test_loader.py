from datetime import date
from decimal import Decimal

import pytest

from invoice_checker.loader import (InputFileError, load_history, load_invoices,
                                    normalise_ref, parse_amount, parse_date)

from .conftest import INVOICE_HEADER

GOOD_ROW = "INV-1,SUP-001,Northfield,2026-11-20,2026-12-20,PO-1,GBP,100.00,20.00,120.00"


# --- value parsing -----------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("1450.00", Decimal("1450.00")),
    (" 1450 ", Decimal("1450")),
    ("£1,450.00", Decimal("1450.00")),
    ("(120.00)", Decimal("-120.00")),
    ("", None),
    ("   ", None),
    (None, None),
])
def test_parse_amount_accepts_real_world_formats(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text", ["1,2O0.00", "abc", "12.5.0", "NaN", "Infinity", "--5"])
def test_parse_amount_rejects_junk(text):
    with pytest.raises(ValueError):
        parse_amount(text)


@pytest.mark.parametrize("text", ["1.450,00", "1,45", "12,34,56", "1,4500.00", ",500"])
def test_parse_amount_rejects_misplaced_commas(text):
    # BUG-002 regression: these used to parse to plausible but wrong amounts
    # (e.g. '1,45' -> 145) because every comma was stripped.
    with pytest.raises(ValueError):
        parse_amount(text)


@pytest.mark.parametrize("text, expected", [
    ("12,500.00", Decimal("12500.00")),
    ("1,000,000", Decimal("1000000")),
    ("-1,450.50", Decimal("-1450.50")),
])
def test_parse_amount_accepts_proper_thousands(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("2026-11-20", date(2026, 11, 20)),
    ("20/11/2026", date(2026, 11, 20)),
    ("20-11-2026", date(2026, 11, 20)),
])
def test_parse_date_formats(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["31/11/2026", "2026-13-01", "11/20/2026", "next week"])
def test_parse_date_rejects_impossible_or_us_dates(text):
    # 11/20/2026 is a US-style date. We refuse it rather than guess.
    with pytest.raises(ValueError):
        parse_date(text)


def test_normalise_ref_makes_keying_variants_match():
    assert normalise_ref(" np-88402 ") == normalise_ref("NP-88402")
    assert normalise_ref("OCW  7791") == "OCW 7791"


# --- whole-file edge cases ----------------------------------------------------

def test_valid_file_loads(write_csv):
    invoices = load_invoices(write_csv("ok.csv", f"{INVOICE_HEADER}\n{GOOD_ROW}\n"))
    assert len(invoices) == 1
    inv = invoices[0]
    assert inv.gross_amount == Decimal("120.00")
    assert inv.row_number == 2
    assert inv.parse_errors == []


def test_empty_file_raises_clear_error(write_csv):
    with pytest.raises(InputFileError, match="empty"):
        load_invoices(write_csv("empty.csv", ""))


def test_header_only_file_returns_no_invoices(write_csv):
    assert load_invoices(write_csv("h.csv", INVOICE_HEADER + "\n")) == []


def test_missing_columns_named_in_error(write_csv):
    with pytest.raises(InputFileError, match="vat_amount"):
        load_invoices(write_csv("m.csv", "invoice_number,supplier_id,net_amount\nX,SUP-001,10\n"))


def test_missing_file_raises(tmp_path):
    with pytest.raises(InputFileError, match="not found"):
        load_invoices(tmp_path / "nope.csv")


def test_blank_trailing_rows_are_skipped(write_csv):
    text = f"{INVOICE_HEADER}\n{GOOD_ROW}\n,,,,,,,,,\n,,,,,,,,,\n"
    assert len(load_invoices(write_csv("t.csv", text))) == 1


def test_header_case_and_spacing_tolerated(write_csv):
    header = INVOICE_HEADER.replace("invoice_number", " Invoice Number ").replace("net_amount", "NET_AMOUNT")
    assert len(load_invoices(write_csv("c.csv", f"{header}\n{GOOD_ROW}\n"))) == 1


def test_malformed_values_reported_per_row_not_raised(write_csv):
    bad = "INV-2,SUP-001,N,31/11/2026,,PO-1,GBP,\"1,2O0.00\",20.00,120.00"
    inv = load_invoices(write_csv("bad.csv", f"{INVOICE_HEADER}\n{GOOD_ROW}\n{bad}\n"))[1]
    assert any(e.startswith("net_amount") for e in inv.parse_errors)
    assert any(e.startswith("invoice_date") for e in inv.parse_errors)
    assert inv.due_date is None  # blank, not an error at this stage


def test_short_row_does_not_crash(write_csv):
    inv = load_invoices(write_csv("s.csv", f"{INVOICE_HEADER}\nshort,row\n"))[0]
    assert inv.gross_amount is None


# --- BUG-001 regression: Excel encodings ---------------------------------------

def test_excel_utf8_bom_file_loads(write_csv):
    # Excel "CSV UTF-8" puts a BOM before the first header. Before the fix
    # this reported invoice_number as a missing column.
    path = write_csv("bom.csv", f"{INVOICE_HEADER}\r\n{GOOD_ROW}\r\n", encoding="utf-8-sig")
    assert load_invoices(path)[0].invoice_number == "INV-1"


def test_excel_cp1252_file_with_pound_sign_loads(write_csv):
    # Excel "CSV (Comma delimited)" on Windows: £ is byte 0xA3. Before the
    # fix this was a UnicodeDecodeError traceback.
    row = GOOD_ROW.replace(",120.00", ",£120.00")
    path = write_csv("win.csv", f"{INVOICE_HEADER}\r\n{row}\r\n", encoding="cp1252")
    assert load_invoices(path)[0].gross_amount == Decimal("120.00")


# --- history -----------------------------------------------------------------

def test_missing_history_file_is_not_fatal(tmp_path):
    assert load_history(tmp_path / "none.csv") is None


def test_history_keys_are_normalised(write_csv):
    path = write_csv("h.csv", "supplier_id,invoice_number,processed_date\nsup-001, np-1 ,2026-10-01\n")
    assert load_history(path) == {("SUP-001", "NP-1")}
