"""Run the real CLI against real files, the way the AP clerk would.

Each test writes its own config into tmp_path pointing at the project's data
files, so output and logs land in tmp_path, not in the repo.
"""

import csv
import json
import time

import pytest
import yaml

from invoice_checker.__main__ import main

from .conftest import INVOICE_HEADER, PROJECT_ROOT

DATA = PROJECT_ROOT / "data"

# What every row of the seeded demo file should come out as. Keyed by the
# invoice number exactly as written in the file.
EXPECTED_BAD_DEMO = {
    # 10 known-good invoices (incl. £ signs, thousands commas, UK dates, 1p rounding)
    "NP-90001": ("PASS", ""), "NP-90002": ("PASS", ""), "BW/2026/0601": ("PASS", ""),
    "HOF-2301": ("PASS", ""), "KFS-51400": ("PASS", ""), "OCW 7801": ("PASS", ""),
    "OCW 7802": ("PASS", ""), "PIT-30101": ("PASS", ""), "PIT-30102": ("PASS", ""),
    "NP-90003": ("PASS", ""),
    # seeded errors, E1-E8 from the problem definition
    "NP-88310": ("FAIL", "DUPLICATE_PAID"),          # E1
    "np-90001": ("FAIL", "DUPLICATE_IN_BATCH"),      # E1
    "HOF-2302": ("FAIL", "TOTAL_MISMATCH"),          # E2
    "BW/2026/0602": ("FAIL", "VAT_RATE"),            # E3
    "ZX-0042": ("FAIL", "UNKNOWN_SUPPLIER"),         # E4
    "MPL-1120": ("FAIL", "INACTIVE_SUPPLIER"),       # E4
    "KFS-51401": ("FAIL", "UNKNOWN_PO"),             # E5
    "PIT-30103": ("FAIL", "PO_SUPPLIER_MISMATCH"),   # E5
    "KFS-51402": ("FAIL", "PO_EXCEEDED"),            # E5
    "HOF-2303": ("FAIL", "FUTURE_DATE"),             # E6
    "HOF-2304": ("FAIL", "DUE_BEFORE_INVOICE"),      # E6
    "NP-87950": ("REVIEW", "OLD_INVOICE"),           # E6
    "NP-90004": ("FAIL", "BAD_VALUE"),               # E7
    "NP-90005": ("FAIL", "MISSING_FIELD"),           # E7
    "NP-90006": ("FAIL", "BAD_VALUE"),               # E7
    "PIT-30104": ("FAIL", "CURRENCY"),               # E7
    "HOF-2305": ("REVIEW", "NEEDS_APPROVAL"),        # E8
}


@pytest.fixture
def run(tmp_path):
    """Write a config into tmp_path and run the CLI. Returns (exit_code, rows, summary)."""
    def _run(invoices, rule_overrides=None, extra_args=()):
        cfg = yaml.safe_load((PROJECT_ROOT / "config.yaml").read_text())
        cfg["paths"] = {
            "invoices": str(invoices),
            "suppliers": str(DATA / "suppliers.csv"),
            "purchase_orders": str(DATA / "purchase_orders.csv"),
            "history": str(DATA / "processed_history.csv"),
            "output_dir": str(tmp_path / "output"),
            "log_dir": str(tmp_path / "logs"),
        }
        cfg["rules"].update(rule_overrides or {})
        cfg_path = tmp_path / "config.yaml"
        cfg_path.write_text(yaml.safe_dump(cfg))

        code = main(["--config", str(cfg_path), "--as-of", "2026-12-06", *extra_args])

        results = sorted((tmp_path / "output").glob("*.csv")) if (tmp_path / "output").exists() else []
        rows, summary = [], None
        if results:
            with results[-1].open(encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
            summary = json.loads(sorted((tmp_path / "output").glob("*_summary.json"))[-1].read_text())
        return code, rows, summary
    return _run


def test_sample_batch(run):
    code, rows, summary = run(DATA / "invoices_sample.csv")
    assert code == 1  # some invoices need attention
    assert summary["counts"] == {"PASS": 6, "REVIEW": 1, "FAIL": 3}
    assert len(rows) == 10


def test_ac2_every_seeded_error_caught_and_no_false_fails(run):
    code, rows, _ = run(DATA / "invoices_bad_demo.csv")
    got = {r["invoice_number"]: (r["status"], r["issue_codes"]) for r in rows}
    assert set(got) == set(EXPECTED_BAD_DEMO)
    for number, (status, code_) in EXPECTED_BAD_DEMO.items():
        assert got[number][0] == status, f"{number}: {got[number]}"
        if code_:
            assert code_ in got[number][1].split(), f"{number}: {got[number]}"
        else:
            assert got[number][1] == "", f"{number} should be clean: {got[number]}"


def test_all_clean_batch_exits_zero(run, tmp_path):
    path = tmp_path / "clean.csv"
    path.write_text(INVOICE_HEADER + "\n"
                    "NEW-1,SUP-001,Northfield,2026-11-20,2026-12-20,PO-24101,GBP,100.00,20.00,120.00\n")
    code, rows, _ = run(path)
    assert code == 0
    assert rows[0]["status"] == "PASS"


@pytest.mark.parametrize("content", ["", INVOICE_HEADER + "\n", "a,b,c\n1,2,3\n"])
def test_unusable_files_exit_2_without_traceback(run, tmp_path, content, capsys):
    path = tmp_path / "bad.csv"
    path.write_text(content)
    code, rows, _ = run(path)
    assert code == 2
    assert rows == []
    assert "Traceback" not in capsys.readouterr().err


def test_missing_input_file_exits_2(run, tmp_path):
    code, _, _ = run(tmp_path / "does_not_exist.csv")
    assert code == 2


def test_bad_config_exits_2(tmp_path, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("rules:\n  total_tolerance: lots\n")
    assert main(["--config", str(cfg)]) == 2
    assert "ERROR" in capsys.readouterr().err


def test_bad_as_of_date_exits_2(run):
    code, _, _ = run(DATA / "invoices_sample.csv", extra_args=["--as-of", "06/12/2026"])
    assert code == 2


def test_ac5_config_change_takes_effect_and_is_logged(run, tmp_path):
    # Raise the sign-off limit above the largest sample invoice (8,220.00):
    # the REVIEW row should become a PASS, and the log should show the new limit.
    _, _, summary = run(DATA / "invoices_sample.csv", rule_overrides={"approval_threshold": 10000})
    assert summary["counts"] == {"PASS": 7, "REVIEW": 0, "FAIL": 3}
    log_text = next((tmp_path / "logs").glob("*.log")).read_text()
    assert "approval_threshold=10000" in log_text


def test_ac1_300_invoices_under_10_seconds(run, tmp_path):
    lines = [INVOICE_HEADER]
    for i in range(300):
        lines.append(f"PERF-{i},SUP-003,Halden,2026-11-20,2026-12-20,PO-24103,GBP,10.00,2.00,12.00")
    path = tmp_path / "big.csv"
    path.write_text("\n".join(lines) + "\n")
    start = time.perf_counter()
    _, rows, _ = run(path)
    assert time.perf_counter() - start < 10
    assert len(rows) == 300


def test_unwritable_output_folder_exits_2(run, tmp_path, capsys):
    # A file sitting where the output folder should be makes mkdir fail,
    # same as a read-only share would.
    (tmp_path / "output").write_text("not a folder")
    code, _, _ = run(DATA / "invoices_sample.csv")
    assert code == 2
    assert "Traceback" not in capsys.readouterr().err
