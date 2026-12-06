"""Read the invoice batch and the reference files (suppliers, POs, history).

Everything coming out of a spreadsheet export is a string, and people type
amounts in all sorts of ways. Parsing happens here so the rule functions can
work with real Decimals and dates and don't each re-implement cleanup.
"""

import csv
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

log = logging.getLogger(__name__)

REQUIRED_INVOICE_COLUMNS = [
    "invoice_number",
    "supplier_id",
    "invoice_date",
    "due_date",
    "po_number",
    "currency",
    "net_amount",
    "vat_amount",
    "gross_amount",
]

# Dates as they actually turn up in the AP sheet. ISO first because that's what
# the export template uses; UK day-first as a fallback for hand-typed rows.
# Deliberately no US month-first format: 03/04/2026 must not silently become
# 4 March.
# 1,450 / 12,500.00 / -1,000,000.5 - groups of exactly three after the first.
AMOUNT_WITH_THOUSANDS = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


class InputFileError(Exception):
    """The file as a whole can't be used (missing, empty, wrong columns)."""


@dataclass
class Invoice:
    row_number: int  # spreadsheet row, counting the header as row 1
    raw: dict
    invoice_number: str = ""
    supplier_id: str = ""
    supplier_name: str = ""
    po_number: str = ""
    currency: str = ""
    invoice_date: date = None
    due_date: date = None
    net_amount: Decimal = None
    vat_amount: Decimal = None
    gross_amount: Decimal = None
    parse_errors: list = field(default_factory=list)


def normalise_header(name):
    # Strip a stray BOM too, in case a file was concatenated from two exports.
    return name.replace("\ufeff", "").strip().lower().replace(" ", "_")


def normalise_ref(value):
    """Invoice numbers get keyed as 'np-88402', 'NP-88402 ', 'NP 88402'.
    Upper-case and squash whitespace so duplicates still match."""
    return re.sub(r"\s+", " ", (value or "").strip()).upper()


def parse_amount(text):
    """Turn '£1,450.00' or ' 1450 ' into Decimal('1450.00').

    Returns None for blanks; raises ValueError for anything else that isn't
    a number, so the caller can report which column was bad.
    """
    if text is None:
        return None
    cleaned = text.strip().replace("£", "").strip()
    if cleaned == "":
        return None
    # Accounting-style negatives: (120.00)
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    # Commas are only allowed as thousands separators in the right places.
    # Stripping them blindly turned '1,45' (European 1.45) into 145 and
    # '1.450,00' into 1.45 - wrong amounts that looked valid. See BUG-002.
    if "," in cleaned:
        if not AMOUNT_WITH_THOUSANDS.match(cleaned):
            raise ValueError(f"'{text.strip()}' is not a number (use 1,450.00 or 1450.00)")
        cleaned = cleaned.replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"'{text.strip()}' is not a number")
    if not value.is_finite():
        # Decimal happily accepts 'NaN' and 'Infinity'. Neither is a price.
        raise ValueError(f"'{text.strip()}' is not a number")
    return value


def parse_date(text):
    if text is None or text.strip() == "":
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{text.strip()}' is not a date (expected YYYY-MM-DD)")


def _read_csv(path):
    path = Path(path)
    if not path.is_file():
        raise InputFileError(f"File not found: {path}")
    # utf-8-sig, not utf-8: Excel's "CSV UTF-8" option writes a byte-order mark
    # at the start of the file. With plain utf-8 it ends up glued to the first
    # header ("\ufeffinvoice_number") and the column looks missing.
    # cp1252 is the fallback for Excel's older "CSV (Comma delimited)" save on
    # Windows, which writes a typed £ as byte 0xA3.
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            with path.open(newline="", encoding=encoding) as fh:
                reader = csv.DictReader(fh)
                if reader.fieldnames is None:
                    raise InputFileError(f"{path.name} is empty - there is no header row")
                reader.fieldnames = [normalise_header(h) for h in reader.fieldnames]
                rows = list(reader)
            if encoding != "utf-8-sig":
                log.warning("%s is not UTF-8, read it as Windows-1252 (Excel 'CSV (Comma delimited)')", path.name)
            return reader.fieldnames, rows
        except UnicodeDecodeError:
            continue
    # cp1252 can decode almost anything, so this is close to unreachable.
    raise InputFileError(f"Can't read {path.name} - save it from Excel as 'CSV UTF-8'")


def load_invoices(path):
    headers, rows = _read_csv(path)

    missing = [c for c in REQUIRED_INVOICE_COLUMNS if c not in headers]
    if missing:
        raise InputFileError(
            f"{Path(path).name} is missing column(s): {', '.join(missing)}. "
            "Check the header row matches the template."
        )

    invoices = []
    for i, row in enumerate(rows, start=2):
        # Excel likes to leave trailing rows of commas after a deleted block.
        if all((v or "").strip() == "" for v in row.values() if isinstance(v, str)):
            continue
        invoices.append(_parse_invoice(i, row))
    return invoices


def _parse_invoice(row_number, row):
    inv = Invoice(row_number=row_number, raw=dict(row))
    inv.invoice_number = normalise_ref(row.get("invoice_number"))
    inv.supplier_id = (row.get("supplier_id") or "").strip().upper()
    inv.supplier_name = (row.get("supplier_name") or "").strip()
    inv.po_number = (row.get("po_number") or "").strip().upper()
    inv.currency = (row.get("currency") or "").strip().upper()

    for col in ("net_amount", "vat_amount", "gross_amount"):
        try:
            setattr(inv, col, parse_amount(row.get(col)))
        except ValueError as exc:
            inv.parse_errors.append(f"{col}: {exc}")

    for col in ("invoice_date", "due_date"):
        try:
            setattr(inv, col, parse_date(row.get(col)))
        except ValueError as exc:
            inv.parse_errors.append(f"{col}: {exc}")

    return inv


def load_suppliers(path):
    """Return {supplier_id: {'name': ..., 'active': bool}}."""
    headers, rows = _read_csv(path)
    for col in ("supplier_id", "status"):
        if col not in headers:
            raise InputFileError(f"Supplier list {Path(path).name} has no '{col}' column")
    return {
        r["supplier_id"].strip().upper(): {
            "name": (r.get("supplier_name") or "").strip(),
            "active": (r.get("status") or "").strip().lower() == "active",
        }
        for r in rows
        if (r.get("supplier_id") or "").strip()
    }


def load_purchase_orders(path):
    """Return {po_number: {'supplier_id': ..., 'remaining': Decimal}}."""
    headers, rows = _read_csv(path)
    for col in ("po_number", "supplier_id", "approved_net", "invoiced_to_date"):
        if col not in headers:
            raise InputFileError(f"PO list {Path(path).name} has no '{col}' column")
    pos = {}
    for i, r in enumerate(rows, start=2):
        po = (r.get("po_number") or "").strip().upper()
        if not po:
            continue
        try:
            approved = parse_amount(r["approved_net"]) or Decimal("0")
            used = parse_amount(r["invoiced_to_date"]) or Decimal("0")
        except ValueError as exc:
            # A broken PO file affects every invoice against it, so stop
            # rather than guess.
            raise InputFileError(f"PO list row {i} ({po}): {exc}")
        pos[po] = {
            "supplier_id": r["supplier_id"].strip().upper(),
            "remaining": approved - used,
        }
    return pos


def load_history(path):
    """Return a set of (supplier_id, normalised invoice_number) already processed.

    A missing history file isn't fatal - first run of the tool won't have one -
    so the caller decides whether to warn.
    """
    if not Path(path).is_file():
        return None
    headers, rows = _read_csv(path)
    for col in ("supplier_id", "invoice_number"):
        if col not in headers:
            raise InputFileError(f"History file {Path(path).name} has no '{col}' column")
    return {
        (r["supplier_id"].strip().upper(), normalise_ref(r["invoice_number"]))
        for r in rows
        if (r.get("invoice_number") or "").strip()
    }
