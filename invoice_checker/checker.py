"""Run every rule over a batch and decide PASS / REVIEW / FAIL per invoice."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from .rules import ALL_CHECKS, FAIL, REVIEW, CheckContext, Issue

log = logging.getLogger(__name__)

PASS = "PASS"


@dataclass
class InvoiceResult:
    invoice: object
    status: str
    issues: list


def decide_status(issues):
    severities = {i.severity for i in issues}
    if FAIL in severities:
        return FAIL
    if REVIEW in severities:
        return REVIEW
    return PASS


def check_invoice(inv, ctx, checks=ALL_CHECKS):
    issues = []
    for check in checks:
        try:
            issues.extend(check(inv, ctx))
        except Exception as exc:  # noqa: BLE001
            # One weird row shouldn't stop the other 299 being checked.
            # Fail it loudly instead and keep going.
            log.exception("Check %s crashed on row %s", check.__name__, inv.row_number)
            issues.append(_crash_issue(check.__name__, exc))
    return InvoiceResult(invoice=inv, status=decide_status(issues), issues=issues)


def _crash_issue(name, exc):
    return Issue(FAIL, "CHECK_ERROR", f"internal error in {name}: {exc} - please report this")


def check_batch(invoices, ctx: CheckContext):
    results = []
    for inv in invoices:
        result = check_invoice(inv, ctx)
        level = logging.INFO if result.status == PASS else logging.WARNING
        log.log(level, "row %s %s/%s: %s%s", inv.row_number, inv.supplier_id or "?",
                inv.invoice_number or "?", result.status,
                "" if not result.issues else " - " + "; ".join(i.code for i in result.issues))
        results.append(result)
    return results


def summarise(results):
    counts = {PASS: 0, REVIEW: 0, FAIL: 0}
    value = {PASS: Decimal("0"), REVIEW: Decimal("0"), FAIL: Decimal("0")}
    by_code = {}
    for r in results:
        counts[r.status] += 1
        if r.invoice.gross_amount is not None:
            value[r.status] += r.invoice.gross_amount
        for issue in r.issues:
            by_code[issue.code] = by_code.get(issue.code, 0) + 1
    return {
        "invoices_checked": len(results),
        "counts": counts,
        "gross_value": {k: str(v.quantize(Decimal("0.01"))) for k, v in value.items()},
        "issues_by_type": dict(sorted(by_code.items(), key=lambda kv: -kv[1])),
    }
