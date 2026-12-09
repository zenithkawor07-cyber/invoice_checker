# Supplier Invoice Checker


**Author:** Zenith Kawor  
**Module:** System Automation (CYS403/BCO403) — December 2026  
**Repository:** https://github.com/zenithkawor07-cyber/invoice_checker  


Checks a batch of supplier invoices before the payment run and tells you which ones are fine, which need a second look, and which shouldn't be paid yet, with the reason in plain English.

It does the lookups you'd otherwise do by hand: approved supplier list, purchase orders, previously paid invoices, VAT and totals, and dates. It **does not** pay, approve or change anything. It only reads your files and writes a report.

---

## Contents

1. [What you need](#1-what-you-need)
2. [One-time setup](#2-one-time-setup)
3. [Running a check](#3-running-a-check)
4. [Reading the results](#4-reading-the-results)
5. [Preparing the invoice file](#5-preparing-the-invoice-file)
6. [Keeping the reference files up to date](#6-keeping-the-reference-files-up-to-date)
7. [Changing the settings](#7-changing-the-settings)
8. [Troubleshooting](#8-troubleshooting)
9. [For IT / developers](#9-for-it--developers)

---

## 1. What you need

- A Windows, Mac or Linux computer.
- **Python 3.10 or newer.** If you're not sure whether you have it, see step 2.1.
- This folder, unzipped somewhere you can find it, e.g. `Documents\invoice-checker`.
- About 10 minutes for the first-time setup. After that, a check takes under a minute.

You don't need internet access to run a check, only for the one-time setup.

## 2. One-time setup

### 2.1 Check Python is installed

Open a terminal:

- **Windows:** press the Windows key, type `cmd`, press Enter.
- **Mac:** press Cmd + Space, type `Terminal`, press Enter.

Type this and press Enter:

| Windows | Mac / Linux |
|---|---|
| `py --version` | `python3 --version` |

If you see something like `Python 3.12.4`, you're fine. If you get "not recognised" or "command not found", install Python from <https://www.python.org/downloads/>. On Windows, **tick "Add python.exe to PATH"** on the first screen of the installer, then close and reopen the terminal.

### 2.2 Go to the checker folder

In the terminal, type `cd ` (with a space after it), then drag the `invoice-checker` folder from File Explorer / Finder onto the terminal window and press Enter. Your prompt should now end in `invoice-checker`.

### 2.3 Install the two libraries it needs

| Windows | Mac / Linux |
|---|---|
| `py -m pip install -r requirements.txt` | `python3 -m pip install -r requirements.txt` |

*(Tip: on Mac/Linux, it is good practice to create a virtual environment first using `python3 -m venv venv && source venv/bin/activate` before installing.)*


You'll see a few lines of download messages ending in "Successfully installed…". You only do this once.

### 2.4 Try it on the sample data

| Windows | Mac / Linux |
|---|---|
| `py -m invoice_checker --as-of 2026-12-06` | `python3 -m invoice_checker --as-of 2026-12-06` |

You should see:

```
Checked 10 invoice(s)
  PASS      6       £6,950.94
  REVIEW    1       £8,220.00
  FAIL      3         £675.60
Most common problems:
  NEEDS_APPROVAL         1
  DUPLICATE_PAID         1
  ...
```

If you do, setup is done. (`--as-of 2026-12-06` makes it treat that date as "today" so the sample dates make sense. Leave it off for real runs.)

## 3. Running a check

Each payment run:

1. Export your invoice sheet from Excel as CSV (see [section 5](#5-preparing-the-invoice-file)) and save it into the `data` folder.
2. Open a terminal and `cd` into the checker folder (step 2.2).
3. Run, replacing the file name with yours:

   | Windows | Mac / Linux |
   |---|---|
   | `py -m invoice_checker --input data\invoices_2026-12-10.csv` | `python3 -m invoice_checker --input data/invoices_2026-12-10.csv` |

4. The summary appears on screen, followed by where the results were saved:

   ```
   Results: ...\output\invoice_check_20261210_091502.csv
   Log:     ...\logs\run_20261210_091502.log
   ```

5. Open the results file in Excel (it's in the `output` folder). Filter the `status` column to `FAIL` and `REVIEW`. Those are the only rows you need to deal with.

**Tip:** if you always save the export with the same name, put that name in `config.yaml` under `paths: invoices:` and you can drop the `--input` part.

### Optional extras

| Add this to the command | What it does |
|---|---|
| `--as-of 2026-12-10` | Pretend today is a different date. Useful for re-running last week's batch. |
| `-v` | Show every invoice's result on screen, not just the summary. |
| `--config other.yaml` | Use a different settings file. |

## 4. Reading the results

Each run creates three files with the date and time in the name, so nothing gets overwritten:

| File | Folder | What it's for |
|---|---|---|
| `invoice_check_<date>_<time>.csv` | `output` | One row per invoice: status and reasons. **This is the one you open.** |
| `invoice_check_<date>_<time>_summary.json` | `output` | Counts and totals, for anyone who wants to track numbers over time. |
| `run_<date>_<time>.log` | `logs` | Which files and settings were used, and what happened. Keep it as the audit trail. |

### Status

| Status | Meaning | What to do |
|---|---|---|
| **PASS** | Every check passed. | Include in the payment run as normal. |
| **REVIEW** | Nothing is definitely wrong, but a person needs to look. | Check it, or get sign-off, then pay as normal. |
| **FAIL** | Something is wrong. | Don't pay yet. Fix the data or chase the supplier/procurement, then re-run. |

The `row` column is the row number in your spreadsheet, counting the header as row 1, so you can jump straight to it.

### Problem codes

| Code | Status | What it means | Usual fix |
|---|---|---|---|
| `MISSING_FIELD` | FAIL | A required cell is blank. | Fill it in from the invoice. |
| `BAD_VALUE` | FAIL | An amount or date can't be read, e.g. `1,2O0.00` (letter O) or `31/11/2026`. | Retype the cell. |
| `UNKNOWN_SUPPLIER` | FAIL | Supplier ID isn't on the approved list. | Check the ID; if it's a new supplier, they need adding to `suppliers.csv` through the normal approval process. |
| `INACTIVE_SUPPLIER` | FAIL | Supplier is on the list but marked inactive. | Ask procurement before paying. |
| `DUPLICATE_PAID` | FAIL | This supplier + invoice number has already been processed. | Probably a reminder copy. Check before paying twice. |
| `DUPLICATE_IN_BATCH` | FAIL | The same invoice appears twice in this file. | Delete the extra row. The message says which row is the other copy. |
| `TOTAL_MISMATCH` | FAIL | Net + VAT doesn't equal gross. | Check against the invoice; it's either a typo or the supplier's maths. |
| `VAT_RATE` | FAIL | VAT isn't 20%, 5% or 0% of net. | Check the invoice; query with the supplier if it's their error. |
| `CURRENCY` | FAIL | Currency isn't GBP. | Foreign-currency invoices go through a separate process. |
| `NON_POSITIVE_AMOUNT` | FAIL | Amount is zero or negative. | Credit notes go through a separate process. |
| `UNKNOWN_PO` | FAIL | The PO number isn't in the PO list. | Check the number with procurement. |
| `PO_SUPPLIER_MISMATCH` | FAIL | The PO belongs to a different supplier. | Usually a typo in the PO number. |
| `PO_EXCEEDED` | FAIL | Invoice would take the PO over its approved value. Counts other invoices on the same PO in this file too. | Procurement needs to raise the PO or query the invoice. |
| `FUTURE_DATE` | FAIL | Invoice date is after today. | Check the date was keyed correctly. |
| `DUE_BEFORE_INVOICE` | FAIL | Due date is before the invoice date. | Check both dates. |
| `OLD_INVOICE` | REVIEW | Invoice is more than 90 days old. | Often a re-sent copy; check it hasn't been paid under another number. |
| `NEEDS_APPROVAL` | REVIEW | Gross is £5,000 or more. | Get finance manager sign-off. |
| `CHECK_ERROR` | FAIL | The checker itself hit a problem on this row. | Check the row by hand and pass the log file to IT. |

## 5. Preparing the invoice file

The file must be a CSV with this header row. Column order doesn't matter and capitals/spaces in the header are fine (`Invoice Number` works), but the names must match:

```
invoice_number,supplier_id,supplier_name,invoice_date,due_date,po_number,currency,net_amount,vat_amount,gross_amount
```

`supplier_name` is optional and only shown in the results to make them easier to read. Everything else is required.

**Saving from Excel:** File → Save As → choose **CSV UTF-8 (Comma delimited) (\*.csv)**. The older "CSV (Comma delimited)" option works too.

**Accepted formats:**

| Field | Accepted | Not accepted |
|---|---|---|
| Amounts | `1450.00`, `1,450.00`, `£1,450.00`, `(120.00)` for a negative | `1.450,00` or `1,45` (European style), commas in odd places, text. These are rejected as `BAD_VALUE` rather than guessed. |
| Dates | `2026-11-20`, `20/11/2026`, `20-11-2026` | `11/20/2026` (US style), `20 Nov 2026` |
| Invoice numbers | Anything. Case and extra spaces are ignored when looking for duplicates. | |

Fully blank rows at the bottom of the sheet are ignored.

## 6. Keeping the reference files up to date

The checker is only as good as these three files in the `data` folder. Whoever owns each one should update it before the payment run.

| File | Owner (suggested) | Columns | Update when |
|---|---|---|---|
| `suppliers.csv` | Procurement | `supplier_id, supplier_name, status` (`active` or `inactive`) | A supplier is added, removed or suspended |
| `purchase_orders.csv` | Procurement | `po_number, supplier_id, approved_net, invoiced_to_date` | Before each run, from the purchasing system export |
| `processed_history.csv` | AP | `supplier_id, invoice_number, processed_date` | After each payment run, add the invoices that were paid |

If `processed_history.csv` is missing, the checker still runs but can only spot duplicates **within** the current file. The log will say so.

## 7. Changing the settings

All settings are in `config.yaml`. Open it in Notepad (Windows) or TextEdit (Mac). Change the value after the colon only, keep the indentation exactly as it is, and save.

| Setting | Default | What it controls |
|---|---|---|
| `paths: invoices` | `data/invoices_sample.csv` | File checked when you don't use `--input` |
| `paths: suppliers` / `purchase_orders` / `history` | `data/...` | Where the reference files are |
| `paths: output_dir` / `log_dir` | `output` / `logs` | Where results and logs are saved |
| `rules: total_tolerance` | `0.01` | How far net + VAT can be from gross (in £) before it fails. Allows for penny rounding. |
| `rules: vat_rates` | `[0.20, 0.05, 0.0]` | Allowed VAT rates as fractions (0.20 = 20%) |
| `rules: vat_rate_tolerance` | `0.005` | How far the VAT % can drift from an allowed rate (0.005 = half a percent) |
| `rules: allowed_currencies` | `[GBP]` | Currencies that can go through |
| `rules: approval_threshold` | `5000.00` | Gross amount at or above which an invoice needs manager sign-off |
| `rules: po_overrun_tolerance_pct` | `2.0` | How far (in %) an invoice can go over the remaining PO value |
| `rules: max_invoice_age_days` | `90` | Invoices older than this are sent to REVIEW |
| `output: results_prefix` | `invoice_check` | Start of the results file name |

Paths are relative to the folder `config.yaml` is in. Every run records the settings it used in the log, so you can always tell which rules applied to a given batch.

`config.yaml` must never contain passwords or keys. The checker doesn't need any.

## 8. Troubleshooting

| You see | What it means | Fix |
|---|---|---|
| `'py' is not recognized…` or `python3: command not found` | Python isn't installed or isn't on the PATH. | Install Python (step 2.1). On Windows tick "Add python.exe to PATH". Reopen the terminal. |
| `No module named invoice_checker` | The terminal isn't in the checker folder. | Do step 2.2 again. The prompt should end in `invoice-checker`. |
| `No module named yaml` | Setup step 2.3 was skipped. | Run step 2.3. |
| `ERROR: Config file not found: config.yaml` | Same as above: wrong folder. | Step 2.2. |
| `ERROR: config.yaml is not valid YAML` | Usually broken indentation or a missing colon after editing. | Compare with the original layout; each setting is indented with 2 spaces, not tabs. |
| `ERROR: '…' in config.yaml should be a number` | A setting has text where a number should be, e.g. `5,000` or `£5000`. | Use plain numbers: `5000.00`. |
| `File not found: data\…csv` | Typo in the file name, or it's saved somewhere else. | Check the name in the `data` folder. Names with spaces need quotes: `--input "data\Dec invoices.csv"`. |
| `… is empty - there is no header row` | The CSV has nothing in it. | Re-export from Excel. |
| `… has a header row but no invoices` | Only the header was exported. | Check the right sheet/range was saved. |
| `… is missing column(s): …` | Header names don't match the template. | Fix the header row (section 5). The message lists exactly which ones. |
| `… is not UTF-8, read it as Windows-1252` (in the log) | Saved with the older Excel CSV option. | Nothing to do; it still worked. Use "CSV UTF-8" next time to avoid it. |
| Every invoice fails with `FUTURE_DATE` or `OLD_INVOICE` | The computer's date is wrong, or you left `--as-of` on with an old date. | Check the clock; remove `--as-of`. |
| A genuine invoice fails `PO_EXCEEDED` | `purchase_orders.csv` is out of date. | Ask procurement for a fresh export, then re-run. |
| `£` shows as `Â£` when opening results | Opened with an old program that doesn't detect the encoding. | Open with Excel (double-click), or use Data → From Text/CSV and choose UTF-8. |
| `Couldn't write results to …` | The `output` folder is read-only, on a disconnected network drive, or the disk is full. | Check you can save a file into that folder, or point `output_dir` in `config.yaml` somewhere else. |

**What the command's exit code means** (only matters if IT schedules the checker): `0` = all passed, `1` = ran fine but some invoices need attention, `2` = couldn't run (see the error message and log).

Still stuck? Send the `.log` file from the `logs` folder to whoever supports the tool. It contains the file names, settings, supplier IDs and invoice numbers, but no amounts or bank details.

## 9. For IT / developers

### Project layout

```
invoice-checker/
├── config.yaml                # all settings
├── requirements.txt
├── data/                      # synthetic sample data (no real suppliers or amounts)
│   ├── invoices_sample.csv
│   ├── invoices_bad_demo.csv  # one row per error type, for testing and demos
│   ├── suppliers.csv
│   ├── purchase_orders.csv
│   └── processed_history.csv
├── invoice_checker/
│   ├── __main__.py            # command line, logging, exit codes
│   ├── config.py              # load + validate config.yaml
│   ├── loader.py              # read CSVs, parse amounts/dates, handle Excel encodings
│   ├── rules.py               # one function per check
│   ├── checker.py             # run checks per invoice, decide status, summarise
│   └── report.py              # results CSV / summary JSON
├── tests/                     # pytest suite
└── docs/                      # problem definition, flow diagrams, bug log, sample run, test output
```

### Running the tests

```
python -m pip install -r requirements.txt
python -m pytest -v
```

93 tests, under a second. They cover each rule (including tolerance boundaries), file edge cases (empty, header-only, missing columns, malformed values, Excel encodings), and end-to-end runs that map to acceptance criteria AC1–AC5 in `docs/problem_definition.md`. To save the output as evidence:

```
python -m pytest -v > docs/test_results.txt
```

The last captured run is in `docs/test_results.txt`.

### Adding a check

Write a function in `rules.py` that takes `(invoice, ctx)` and returns a list of `Issue`, add it to `ALL_CHECKS`, add tests in `tests/test_rules.py`, and add the new code to the table in section 4 of this README.

### Known limits

- Reads CSV only. No PDF reading, no connection to the accounting system.
- Reference files are a snapshot; results are only as current as the last export.
- PO usage within a batch is claimed even by invoices that fail other checks. This is deliberately cautious, but it can cause a knock-on `PO_EXCEEDED` on a later row; fix the first failure and re-run.
- Duplicate detection matches supplier + invoice number exactly (after ignoring case and spaces). A supplier re-issuing the same invoice under a new number won't be caught.

### Developer Notes

Building this taught me that real spreadsheet exports rarely behave cleanly. Two edge cases caught me out during testing: Excel saving CSVs with a hidden UTF-8 BOM character (which broke column matching on `invoice_number`), and European-style decimal commas like `1,45` being misread as `145` when commas were stripped naively. Fixing both with explicit encoding fallbacks and a strict thousands-separator regex made the loader much safer than relying on automatic type guessing.

