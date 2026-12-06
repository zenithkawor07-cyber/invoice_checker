"""Command-line entry point:  python -m invoice_checker [options]

Exit codes (useful if this is ever run from a scheduled task):
  0  ran fine, every invoice passed
  1  ran fine, but some invoices need REVIEW or FAILED
  2  couldn't run at all (bad config, missing/empty file, wrong columns)
"""

import argparse
import logging
import sys
from datetime import date, datetime
from pathlib import Path

from . import __version__
from .checker import check_batch, summarise
from .config import ConfigError, load_config
from .loader import (InputFileError, load_history, load_invoices,
                     load_purchase_orders, load_suppliers)
from .report import format_summary_text, write_results_csv, write_summary_json
from .rules import CheckContext

log = logging.getLogger("invoice_checker")


def setup_logging(log_dir, stamp, verbose=False):
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"run_{stamp}.log"

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.handlers.clear()

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root.addHandler(fh)

    # Console stays quiet unless asked: the clerk wants the summary, not 300 lines.
    ch = logging.StreamHandler(sys.stderr)
    ch.setLevel(logging.INFO if verbose else logging.ERROR)
    ch.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    root.addHandler(ch)
    return log_file


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="invoice_checker",
                                 description="Check a batch of supplier invoices before the payment run.")
    ap.add_argument("--config", default="config.yaml", help="path to config file (default: config.yaml)")
    ap.add_argument("--input", help="invoice CSV to check (overrides paths.invoices in the config)")
    ap.add_argument("--as-of", help="treat this date (YYYY-MM-DD) as today, e.g. to re-run last week's batch")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every row's result to the screen")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        # Logging isn't set up yet (log_dir comes from the config), so print.
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = setup_logging(cfg.log_dir, stamp, args.verbose)

    try:
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    except ValueError:
        log.error("--as-of should look like 2026-12-06, got %r", args.as_of)
        return 2

    invoice_path = Path(args.input) if args.input else cfg.invoices
    log.info("invoice_checker %s starting", __version__)
    log.info("config=%s input=%s as_of=%s", cfg.source, invoice_path, as_of)
    r = cfg.rules
    log.info("rules: total_tolerance=%s vat_rates=%s vat_rate_tolerance=%s currencies=%s "
             "approval_threshold=%s po_overrun_pct=%s max_age_days=%s",
             r.total_tolerance, [str(v) for v in r.vat_rates], r.vat_rate_tolerance,
             r.allowed_currencies, r.approval_threshold, r.po_overrun_tolerance_pct,
             r.max_invoice_age_days)

    try:
        suppliers = load_suppliers(cfg.suppliers)
        pos = load_purchase_orders(cfg.purchase_orders)
        history = load_history(cfg.history)
        invoices = load_invoices(invoice_path)
    except InputFileError as exc:
        log.error("%s", exc)
        print(f"See log: {log_file}", file=sys.stderr)
        return 2

    if history is None:
        log.warning("No history file at %s - duplicates are only checked within this batch", cfg.history)
    log.info("loaded %d suppliers, %d POs, %d history entries, %d invoices",
             len(suppliers), len(pos), len(history or ()), len(invoices))

    if not invoices:
        log.error("%s has a header row but no invoices", invoice_path.name)
        print(f"See log: {log_file}", file=sys.stderr)
        return 2

    ctx = CheckContext(rules=cfg.rules, suppliers=suppliers, purchase_orders=pos,
                       history=history, as_of=as_of)
    results = check_batch(invoices, ctx)
    summary = summarise(results)

    try:
        results_path = write_results_csv(results, cfg.output_dir / f"{cfg.results_prefix}_{stamp}.csv")
        summary_path = write_summary_json(
            summary,
            {"run_at": stamp, "as_of": as_of.isoformat(), "input_file": str(invoice_path)},
            cfg.output_dir / f"{cfg.results_prefix}_{stamp}_summary.json",
        )
    except OSError as exc:
        # Read-only folder, network drive dropped, disk full: say where, not a traceback.
        log.error("Couldn't write results to %s: %s", cfg.output_dir, exc)
        print(f"See log: {log_file}", file=sys.stderr)
        return 2
    log.info("results written to %s and %s", results_path, summary_path)

    print(format_summary_text(summary))
    print(f"\nResults: {results_path}\nLog:     {log_file}")

    return 0 if summary["counts"]["PASS"] == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
