"""Shared fixtures.

Most rule tests build an Invoice in code rather than reading a CSV, so each
test says exactly which field it's poking at. The CSV-level tests use
tmp_path so nothing in data/ gets touched.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from invoice_checker.config import load_config
from invoice_checker.loader import Invoice
from invoice_checker.rules import CheckContext

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AS_OF = date(2026, 12, 6)

INVOICE_HEADER = ("invoice_number,supplier_id,supplier_name,invoice_date,due_date,"
                  "po_number,currency,net_amount,vat_amount,gross_amount")


@pytest.fixture
def config():
    return load_config(PROJECT_ROOT / "config.yaml")


@pytest.fixture
def make_ctx(config):
    """Fresh context per call - the batch state (duplicates, PO usage) must
    not leak between tests."""
    def _make(history=None, **rule_overrides):
        rules = config.rules
        for k, v in rule_overrides.items():
            setattr(rules, k, v)
        return CheckContext(
            rules=rules,
            suppliers={
                "SUP-001": {"name": "Northfield Packaging Ltd", "active": True},
                "SUP-005": {"name": "Marlow Print & Label", "active": False},
            },
            purchase_orders={
                "PO-1": {"supplier_id": "SUP-001", "remaining": Decimal("1000.00")},
            },
            history=history if history is not None else {("SUP-001", "OLD-1")},
            as_of=AS_OF,
        )
    return _make


@pytest.fixture
def make_invoice():
    """A clean invoice; override any field to break it."""
    def _make(**overrides):
        fields = dict(
            row_number=2, raw={"invoice_number": "INV-1"},
            invoice_number="INV-1", supplier_id="SUP-001", supplier_name="Northfield Packaging Ltd",
            po_number="PO-1", currency="GBP",
            invoice_date=date(2026, 11, 20), due_date=date(2026, 12, 20),
            net_amount=Decimal("100.00"), vat_amount=Decimal("20.00"), gross_amount=Decimal("120.00"),
        )
        fields.update(overrides)
        return Invoice(**fields)
    return _make


@pytest.fixture
def write_csv(tmp_path):
    def _write(name, text, encoding="utf-8"):
        path = tmp_path / name
        path.write_bytes(text.encode(encoding))
        return path
    return _write
