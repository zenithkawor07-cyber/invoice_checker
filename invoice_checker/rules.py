"""Individual invoice checks.

Each check takes an Invoice and the shared CheckContext and returns a list of
Issue objects (empty list = nothing wrong). Keeping them separate means a
test can hit one rule at a time, and adding a rule is one function plus one
line in ALL_CHECKS.

FAIL   = don't pay until someone fixes it.
REVIEW = probably fine, but a person has to look (or sign off) first.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

FAIL = "FAIL"
REVIEW = "REVIEW"

PENNY = Decimal("0.01")


def money(value):
    """5000.0 -> '5,000.00'. Messages get read by finance staff, so amounts
    should look like amounts, whatever precision the input had."""
    return f"{value.quantize(PENNY):,}"


@dataclass
class Issue:
    severity: str
    code: str
    message: str


@dataclass
class CheckContext:
    rules: object                  # config.Rules
    suppliers: dict
    purchase_orders: dict
    history: set                   # None if no history file was found
    as_of: date
    # Running state across the batch. Two invoices can each be fine on their
    # own but together blow through a PO, or be the same invoice keyed twice.
    seen_in_batch: dict = field(default_factory=dict)   # (supplier, inv no) -> row number
    po_used_in_batch: dict = field(default_factory=dict)  # po -> Decimal net already claimed


def check_required_fields(inv, ctx):
    issues = [Issue(FAIL, "BAD_VALUE", msg) for msg in inv.parse_errors]
    for name in ("invoice_number", "supplier_id", "po_number", "currency"):
        if not getattr(inv, name):
            issues.append(Issue(FAIL, "MISSING_FIELD", f"{name} is blank"))
    for name in ("invoice_date", "due_date", "net_amount", "vat_amount", "gross_amount"):
        # Only complain about blanks here; unparseable values were already
        # reported above and we don't want two messages for one problem.
        if getattr(inv, name) is None and not any(e.startswith(name) for e in inv.parse_errors):
            issues.append(Issue(FAIL, "MISSING_FIELD", f"{name} is blank"))
    return issues


def check_supplier(inv, ctx):
    if not inv.supplier_id:
        return []
    supplier = ctx.suppliers.get(inv.supplier_id)
    if supplier is None:
        return [Issue(FAIL, "UNKNOWN_SUPPLIER", f"supplier {inv.supplier_id} is not on the approved supplier list")]
    if not supplier["active"]:
        return [Issue(FAIL, "INACTIVE_SUPPLIER", f"supplier {inv.supplier_id} ({supplier['name']}) is marked inactive")]
    return []


def check_duplicate(inv, ctx):
    if not inv.invoice_number or not inv.supplier_id:
        return []
    key = (inv.supplier_id, inv.invoice_number)
    issues = []
    if ctx.history is not None and key in ctx.history:
        issues.append(Issue(FAIL, "DUPLICATE_PAID",
                            f"invoice {inv.invoice_number} from {inv.supplier_id} has already been processed"))
    if key in ctx.seen_in_batch:
        issues.append(Issue(FAIL, "DUPLICATE_IN_BATCH",
                            f"same invoice number also appears on row {ctx.seen_in_batch[key]} of this file"))
    else:
        ctx.seen_in_batch[key] = inv.row_number
    return issues


def check_amounts(inv, ctx):
    net, vat, gross = inv.net_amount, inv.vat_amount, inv.gross_amount
    if None in (net, vat, gross):
        return []  # already reported by check_required_fields

    issues = []
    if net <= 0 or gross <= 0:
        # Credit notes go through a different process; one in the invoice
        # batch is almost always a keying mistake.
        issues.append(Issue(FAIL, "NON_POSITIVE_AMOUNT", "net and gross must be greater than zero (credit notes are handled separately)"))
        return issues
    if vat < 0:
        issues.append(Issue(FAIL, "NEGATIVE_VAT", "VAT amount is negative"))
        return issues

    diff = abs((net + vat) - gross)
    if diff > ctx.rules.total_tolerance:
        issues.append(Issue(FAIL, "TOTAL_MISMATCH",
                            f"net {money(net)} + VAT {money(vat)} = {money(net + vat)}, but gross is {money(gross)} (off by {money(diff)})"))
    return issues


def check_vat_rate(inv, ctx):
    net, vat = inv.net_amount, inv.vat_amount
    if net is None or vat is None or net <= 0 or vat < 0:
        return []
    effective = vat / net
    if any(abs(effective - r) <= ctx.rules.vat_rate_tolerance for r in ctx.rules.vat_rates):
        return []
    allowed = ", ".join(f"{r * 100:g}%" for r in ctx.rules.vat_rates)
    return [Issue(FAIL, "VAT_RATE",
                  f"VAT works out at {effective * 100:.2f}% of net, expected one of {allowed}")]


def check_currency(inv, ctx):
    if inv.currency and inv.currency not in ctx.rules.allowed_currencies:
        return [Issue(FAIL, "CURRENCY", f"currency {inv.currency} is not accepted "
                                        f"(allowed: {', '.join(ctx.rules.allowed_currencies)})")]
    return []


def check_purchase_order(inv, ctx):
    if not inv.po_number:
        return []
    po = ctx.purchase_orders.get(inv.po_number)
    if po is None:
        return [Issue(FAIL, "UNKNOWN_PO", f"PO {inv.po_number} not found in the purchase order list")]
    if inv.supplier_id and po["supplier_id"] != inv.supplier_id:
        return [Issue(FAIL, "PO_SUPPLIER_MISMATCH",
                      f"PO {inv.po_number} belongs to {po['supplier_id']}, not {inv.supplier_id}")]
    if inv.net_amount is None or inv.net_amount <= 0:
        return []

    already = ctx.po_used_in_batch.get(inv.po_number, Decimal("0"))
    remaining = po["remaining"] - already
    allowance = po["remaining"] * ctx.rules.po_overrun_tolerance_pct / Decimal("100")
    # Claim the amount whether or not it passes: if row 5 is over the PO,
    # row 9 on the same PO is over it too, and should say so.
    ctx.po_used_in_batch[inv.po_number] = already + inv.net_amount

    if inv.net_amount > remaining + allowance:
        note = f" ({money(already)} already claimed earlier in this file)" if already else ""
        return [Issue(FAIL, "PO_EXCEEDED",
                      f"net {money(inv.net_amount)} is more than the {money(remaining)} left on PO {inv.po_number}{note}")]
    return []


def check_dates(inv, ctx):
    issues = []
    if inv.invoice_date:
        if inv.invoice_date > ctx.as_of:
            issues.append(Issue(FAIL, "FUTURE_DATE", f"invoice date {inv.invoice_date} is in the future"))
        age = (ctx.as_of - inv.invoice_date).days
        if age > ctx.rules.max_invoice_age_days:
            # Old isn't automatically wrong - a supplier can be slow to bill -
            # but it's the classic sign of a reminder copy, so a human looks.
            issues.append(Issue(REVIEW, "OLD_INVOICE",
                                f"invoice is {age} days old (limit {ctx.rules.max_invoice_age_days})"))
    if inv.invoice_date and inv.due_date and inv.due_date < inv.invoice_date:
        issues.append(Issue(FAIL, "DUE_BEFORE_INVOICE",
                            f"due date {inv.due_date} is before invoice date {inv.invoice_date}"))
    return issues


def check_approval_threshold(inv, ctx):
    if inv.gross_amount is not None and inv.gross_amount >= ctx.rules.approval_threshold:
        return [Issue(REVIEW, "NEEDS_APPROVAL",
                      f"gross {money(inv.gross_amount)} is at or over the {money(ctx.rules.approval_threshold)} sign-off limit")]
    return []


# Order matters only for how reasons read in the output: field problems first,
# then who it's from, then the money, then dates and approval.
ALL_CHECKS = [
    check_required_fields,
    check_supplier,
    check_duplicate,
    check_currency,
    check_amounts,
    check_vat_rate,
    check_purchase_order,
    check_dates,
    check_approval_threshold,
]
