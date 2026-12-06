"""Write the results CSV and summary JSON the AP clerk actually opens."""

import csv
import json
from decimal import Decimal
from pathlib import Path

RESULT_COLUMNS = [
    "row", "status", "invoice_number", "supplier_id", "supplier_name",
    "po_number", "invoice_date", "gross_amount", "issue_codes", "reasons",
]


def write_results_csv(results, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig so Excel on Windows opens it with the £ sign intact.
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=RESULT_COLUMNS)
        writer.writeheader()
        for r in results:
            inv = r.invoice
            writer.writerow({
                "row": inv.row_number,
                "status": r.status,
                # Show what was in the file, not the normalised version, so the
                # clerk can find the row with Ctrl+F.
                "invoice_number": (inv.raw.get("invoice_number") or "").strip(),
                "supplier_id": inv.supplier_id,
                "supplier_name": inv.supplier_name,
                "po_number": inv.po_number,
                "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else (inv.raw.get("invoice_date") or ""),
                "gross_amount": inv.gross_amount if inv.gross_amount is not None else (inv.raw.get("gross_amount") or ""),
                "issue_codes": " ".join(i.code for i in r.issues),
                "reasons": " | ".join(i.message for i in r.issues),
            })
    return path


def write_summary_json(summary, meta, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**meta, **summary}, indent=2), encoding="utf-8")
    return path


def format_summary_text(summary):
    c = summary["counts"]
    v = {k: f"{Decimal(x):,}" for k, x in summary["gross_value"].items()}
    lines = [
        f"Checked {summary['invoices_checked']} invoice(s)",
        f"  PASS   {c['PASS']:>4}   {'£' + v['PASS']:>13}",
        f"  REVIEW {c['REVIEW']:>4}   {'£' + v['REVIEW']:>13}",
        f"  FAIL   {c['FAIL']:>4}   {'£' + v['FAIL']:>13}",
    ]
    if summary["issues_by_type"]:
        lines.append("Most common problems:")
        for code, n in list(summary["issues_by_type"].items())[:5]:
            lines.append(f"  {code:<22} {n}")
    return "\n".join(lines)
