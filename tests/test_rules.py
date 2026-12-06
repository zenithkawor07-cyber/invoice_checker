from datetime import date, timedelta
from decimal import Decimal

import pytest

from invoice_checker.checker import PASS, check_invoice
from invoice_checker.rules import (FAIL, REVIEW, check_amounts, check_approval_threshold,
                                   check_currency, check_dates, check_duplicate,
                                   check_purchase_order, check_required_fields,
                                   check_supplier, check_vat_rate)

D = Decimal


def codes(issues):
    return [i.code for i in issues]


# --- the happy path -----------------------------------------------------------

def test_valid_invoice_passes_every_check(make_invoice, make_ctx):
    result = check_invoice(make_invoice(), make_ctx())
    assert result.status == PASS
    assert result.issues == []


# --- required fields / parse errors ---------------------------------------------

def test_blank_fields_fail(make_invoice, make_ctx):
    inv = make_invoice(po_number="", gross_amount=None)
    assert sorted(codes(check_required_fields(inv, make_ctx()))) == ["MISSING_FIELD", "MISSING_FIELD"]


def test_unparseable_value_reported_once_not_twice(make_invoice, make_ctx):
    inv = make_invoice(net_amount=None, parse_errors=["net_amount: '1,2O0.00' is not a number"])
    assert codes(check_required_fields(inv, make_ctx())) == ["BAD_VALUE"]


# --- supplier -------------------------------------------------------------------

def test_unknown_supplier_fails(make_invoice, make_ctx):
    assert codes(check_supplier(make_invoice(supplier_id="SUP-999"), make_ctx())) == ["UNKNOWN_SUPPLIER"]


def test_inactive_supplier_fails(make_invoice, make_ctx):
    assert codes(check_supplier(make_invoice(supplier_id="SUP-005"), make_ctx())) == ["INACTIVE_SUPPLIER"]


# --- duplicates -----------------------------------------------------------------

def test_duplicate_of_history_fails(make_invoice, make_ctx):
    assert codes(check_duplicate(make_invoice(invoice_number="OLD-1"), make_ctx())) == ["DUPLICATE_PAID"]


def test_duplicate_within_batch_flags_second_copy_only(make_invoice, make_ctx):
    ctx = make_ctx()
    assert check_duplicate(make_invoice(row_number=2), ctx) == []
    second = check_duplicate(make_invoice(row_number=7), ctx)
    assert codes(second) == ["DUPLICATE_IN_BATCH"]
    assert "row 2" in second[0].message


def test_same_invoice_number_different_supplier_is_not_duplicate(make_invoice, make_ctx):
    # Two suppliers can legitimately both use "INV-1".
    ctx = make_ctx()
    check_duplicate(make_invoice(), ctx)
    assert check_duplicate(make_invoice(supplier_id="SUP-002"), ctx) == []


def test_no_history_file_still_checks_batch(make_invoice, make_ctx):
    ctx = make_ctx()
    ctx.history = None
    check_duplicate(make_invoice(), ctx)
    assert codes(check_duplicate(make_invoice(), ctx)) == ["DUPLICATE_IN_BATCH"]


# --- totals (AC3: tolerance boundary) -----------------------------------------------

@pytest.mark.parametrize("gross, ok", [
    ("120.00", True),
    ("120.01", True),    # exactly at tolerance: rounding, let it through
    ("119.99", True),
    ("120.02", False),   # just over
    ("119.98", False),
    ("150.00", False),
])
def test_total_tolerance_boundary(make_invoice, make_ctx, gross, ok):
    issues = check_amounts(make_invoice(gross_amount=D(gross)), make_ctx())
    assert (issues == []) is ok


def test_tolerance_comes_from_config(make_invoice, make_ctx):
    inv = make_invoice(gross_amount=D("120.50"))
    assert codes(check_amounts(inv, make_ctx())) == ["TOTAL_MISMATCH"]
    assert check_amounts(inv, make_ctx(total_tolerance=D("1.00"))) == []


@pytest.mark.parametrize("net, gross", [("0", "0"), ("-100", "-120")])
def test_zero_or_negative_amounts_fail(make_invoice, make_ctx, net, gross):
    inv = make_invoice(net_amount=D(net), gross_amount=D(gross))
    assert codes(check_amounts(inv, make_ctx())) == ["NON_POSITIVE_AMOUNT"]


def test_missing_amount_skips_arithmetic(make_invoice, make_ctx):
    # Blank gross is reported by check_required_fields; don't pile on.
    assert check_amounts(make_invoice(gross_amount=None), make_ctx()) == []


# --- VAT rate -------------------------------------------------------------------

@pytest.mark.parametrize("net, vat", [
    ("100.00", "20.00"),   # standard
    ("100.00", "5.00"),    # reduced
    ("100.00", "0.00"),    # zero-rated
    ("33.33", "6.67"),     # 20.01% after rounding - must not fail
])
def test_allowed_vat_rates_pass(make_invoice, make_ctx, net, vat):
    assert check_vat_rate(make_invoice(net_amount=D(net), vat_amount=D(vat)), make_ctx()) == []


def test_wrong_vat_rate_fails(make_invoice, make_ctx):
    issues = check_vat_rate(make_invoice(vat_amount=D("15.00"), gross_amount=D("115.00")), make_ctx())
    assert codes(issues) == ["VAT_RATE"]
    assert "15.00%" in issues[0].message


# --- currency -------------------------------------------------------------------

def test_foreign_currency_fails(make_invoice, make_ctx):
    assert codes(check_currency(make_invoice(currency="USD"), make_ctx())) == ["CURRENCY"]


# --- purchase orders -------------------------------------------------------------

def test_unknown_po_fails(make_invoice, make_ctx):
    assert codes(check_purchase_order(make_invoice(po_number="PO-404"), make_ctx())) == ["UNKNOWN_PO"]


def test_po_for_other_supplier_fails(make_invoice, make_ctx):
    inv = make_invoice(supplier_id="SUP-002")
    assert codes(check_purchase_order(inv, make_ctx())) == ["PO_SUPPLIER_MISMATCH"]


def test_po_overrun_within_tolerance_passes(make_invoice, make_ctx):
    # 1000 left + 2% = 1020 allowed
    assert check_purchase_order(make_invoice(net_amount=D("1020.00")), make_ctx()) == []


def test_po_overrun_beyond_tolerance_fails(make_invoice, make_ctx):
    assert codes(check_purchase_order(make_invoice(net_amount=D("1020.01")), make_ctx())) == ["PO_EXCEEDED"]


def test_po_usage_accumulates_across_batch(make_invoice, make_ctx):
    # Each invoice fits the PO on its own; together they don't.
    ctx = make_ctx()
    assert check_purchase_order(make_invoice(net_amount=D("600")), ctx) == []
    issues = check_purchase_order(make_invoice(invoice_number="INV-2", net_amount=D("600")), ctx)
    assert codes(issues) == ["PO_EXCEEDED"]
    assert "already claimed" in issues[0].message


# --- dates ----------------------------------------------------------------------

def test_future_invoice_date_fails(make_invoice, make_ctx):
    inv = make_invoice(invoice_date=date(2026, 12, 7), due_date=date(2027, 1, 6))
    assert codes(check_dates(inv, make_ctx())) == ["FUTURE_DATE"]


def test_invoice_dated_today_passes(make_invoice, make_ctx):
    assert check_dates(make_invoice(invoice_date=date(2026, 12, 6)), make_ctx()) == []


def test_due_before_invoice_fails(make_invoice, make_ctx):
    assert codes(check_dates(make_invoice(due_date=date(2026, 11, 1)), make_ctx())) == ["DUE_BEFORE_INVOICE"]


def test_old_invoice_goes_to_review_not_fail(make_invoice, make_ctx):
    old = date(2026, 12, 6) - timedelta(days=91)
    issues = check_dates(make_invoice(invoice_date=old, due_date=old + timedelta(days=30)), make_ctx())
    assert codes(issues) == ["OLD_INVOICE"]
    assert issues[0].severity == REVIEW


def test_invoice_exactly_at_age_limit_passes(make_invoice, make_ctx):
    edge = date(2026, 12, 6) - timedelta(days=90)
    assert check_dates(make_invoice(invoice_date=edge, due_date=edge), make_ctx()) == []


# --- approval threshold ------------------------------------------------------------

def test_large_invoice_needs_review(make_invoice, make_ctx):
    inv = make_invoice(net_amount=D("4200"), vat_amount=D("840"), gross_amount=D("5040"))
    issues = check_approval_threshold(inv, make_ctx())
    assert codes(issues) == ["NEEDS_APPROVAL"]
    assert issues[0].severity == REVIEW


def test_threshold_is_inclusive(make_invoice, make_ctx):
    assert check_approval_threshold(make_invoice(gross_amount=D("5000.00")), make_ctx()) != []
    assert check_approval_threshold(make_invoice(gross_amount=D("4999.99")), make_ctx()) == []


# --- status decision ----------------------------------------------------------------

def test_fail_beats_review(make_invoice, make_ctx):
    inv = make_invoice(currency="USD", net_amount=D("5000"), vat_amount=D("1000"), gross_amount=D("6000"))
    ctx = make_ctx()
    ctx.purchase_orders["PO-1"]["remaining"] = D("10000")
    assert check_invoice(inv, ctx).status == FAIL


def test_crashing_check_fails_row_instead_of_stopping_batch(make_invoice, make_ctx):
    def broken(inv, ctx):
        raise RuntimeError("boom")
    result = check_invoice(make_invoice(), make_ctx(), checks=[broken])
    assert result.status == FAIL
    assert codes(result.issues) == ["CHECK_ERROR"]
