# Problem definition: supplier invoice checker

Draft 1, 6 Dec 2026. Items marked **[ASSUMPTION]** are my best guess at the business context and need confirming before the report is written.

## Who this is for

**Primary user: an accounts payable (AP) clerk in a small finance team.** [ASSUMPTION] The working picture is a mid-sized wholesaler with one or two AP staff, around 250–300 supplier invoices a month, and a weekly payment run every Thursday. Invoices arrive by email as PDFs, and the clerk already keys the header details into a shared spreadsheet before anything gets paid. That spreadsheet, exported as CSV, is the input this tool reads.

The clerk isn't a developer. They're comfortable with Excel, can follow written steps, and can open a folder and double-click or paste a command if someone shows them once.

**Secondary users:**
- **Finance manager.** Signs off the payment run, so they care about the exceptions list and the approval threshold rather than the checking itself.
- **Procurement / purchasing.** Owns the purchase order (PO) list. They get pulled in when an invoice doesn't match a PO.

## How it works today (As-Is)

Before each payment run the clerk works down the spreadsheet one row at a time:

1. Opens the approved supplier list (another spreadsheet) and checks the supplier is on it and still active.
2. Searches last month's tabs and the current tab for the same invoice number to catch duplicates.
3. Adds net + VAT on a calculator and compares it with the gross figure on the invoice.
4. Looks up the PO number in the purchasing system export and checks the supplier matches and the amount hasn't gone over what was ordered.
5. Eyeballs the dates: invoice date not in the future, due date after invoice date.
6. Highlights problem rows in yellow and emails procurement or the supplier.
7. Sends the clean rows to the finance manager for approval, flagging anything large.

[ASSUMPTION] Roughly 3–4 minutes per invoice when it's clean, longer when something needs chasing. At ~280 invoices a month that's somewhere around 15–18 hours of checking.

### Bottlenecks

- **Lookups across three files.** Supplier list, PO export and the invoice sheet are separate. Most of the time goes on switching between them, not on judgement.
- **Duplicate search only covers what's open.** Searching last month means opening another file. Older duplicates mostly get missed.
- **Batches arrive late.** Invoices bunch up the day before the payment run, so the checking gets rushed when it matters most.
- **No record of what was checked.** The yellow highlighting is the only audit trail. If someone asks why invoice X was held, the answer lives in somebody's inbox.

### Error modes we actually need to catch

| # | Error | Why it slips through by hand |
|---|---|---|
| E1 | Duplicate invoice (same supplier, same invoice number) | Supplier re-sends a reminder copy; it gets keyed twice, sometimes weeks apart |
| E2 | Net + tax ≠ gross | Keying typo, or supplier's own arithmetic is wrong |
| E3 | Wrong VAT rate applied | Hard to spot without working out the percentage on each row |
| E4 | Supplier not on the approved list, or deactivated | List isn't checked every time once a supplier "looks familiar" |
| E5 | PO missing, belongs to another supplier, or invoice exceeds the PO | Needs a lookup in a separate export; skipped under time pressure |
| E6 | Bad dates: future invoice date, due date before invoice date, very old invoice | Easy to read past when scanning a column of dates |
| E7 | Malformed values: blank amount, "1,2O0.00" with a letter O, missing columns | Spreadsheet accepts it; nobody notices until the bank file fails |
| E8 | Large invoice paid without manager sign-off | Relies on the clerk remembering the threshold |

## What changes (To-Be)

The clerk exports the invoice sheet to CSV, drops it in the `data/` folder and runs one command. The script checks every row against the supplier list, the PO list and a history of already-processed invoices, then writes:

- a results CSV with one row per invoice: `PASS`, `REVIEW` (needs a human, e.g. over the approval threshold) or `FAIL`, with the reasons in plain English,
- a short summary (counts, total value held back),
- a log file recording when it ran, against which files, and with which settings.

The clerk then deals only with the `FAIL` and `REVIEW` rows. Passed invoices go straight into the approval pack.

What it deliberately does **not** do: read PDFs, talk to the accounting system, or approve payments. A person still decides. The script just does the lookups and arithmetic and leaves a record.

## Acceptance criteria

Each of these can be checked with a test or a timed run.

| ID | Criterion | How we'll measure it |
|---|---|---|
| AC1 | **Speed.** A batch of 300 invoices is checked in under 10 seconds on a normal office laptop. | Time a run against a generated 300-row file. |
| AC2 | **Detection.** Every seeded error type E1–E8 in the sample "bad" file is flagged with the right status, with no false `FAIL` on the 10 known-good invoices. | pytest: 100% of seeded errors caught, 0 false failures. |
| AC3 | **Arithmetic tolerance.** Totals that differ by 0.01 or less (rounding) pass; anything above the configured tolerance fails. | Unit tests either side of the boundary. |
| AC4 | **Bad input doesn't crash it.** An empty file, a file with missing columns, or a row with non-numeric amounts produces a clear error or a `FAIL` row, never a Python traceback, and the rest of the batch is still checked. | pytest edge-case tests; exit code is non-zero only for file-level problems. |
| AC5 | **Traceable and configurable.** Every run writes a timestamped log and results file, and tolerance, VAT rates, approval threshold and file paths can be changed in `config.yaml` without touching code. | Change a value in config, rerun, confirm the change in output and log. |

## Open questions

1. Is the target organisation right (mid-sized wholesaler, UK-style VAT at 0/5/20%)? If you have a different setting in mind, the VAT rates and currency in the config change, the logic doesn't.
2. Approval threshold of £5,000 for manager sign-off: a placeholder figure.
3. The 15–18 hours/month baseline is an estimate. If you can time yourself (or a colleague) checking 10 invoices by hand, the "time saved" figure in the presentation gets much stronger.

## Flow diagrams

Rendered images: `diagrams/as_is.png` and `diagrams/to_be.png`. Mermaid source is below and in `diagrams/*.mmd`.

### As-Is: manual check

```mermaid
flowchart TD
    A([Invoice PDF arrives by email]) --> B[Clerk keys header details into invoice spreadsheet]
    B --> C{Payment run this week?}
    C -- No --> A
    C -- Yes --> D[Open next row]
    D --> E[Open supplier list<br/>search for supplier]
    E --> F{Approved and active?}
    F -- No --> X[Highlight yellow<br/>email procurement]
    F -- Yes --> G[Search current + last month tabs<br/>for same invoice number]
    G --> H{Duplicate found?}
    H -- Yes --> X
    H -- No --> I[Calculator: net + VAT = gross?<br/>VAT rate looks right?]
    I --> J{Totals OK?}
    J -- No --> X
    J -- Yes --> K[Open PO export<br/>find PO, compare supplier and amount]
    K --> L{PO matches?}
    L -- No --> X
    L -- Yes --> M[Eyeball invoice and due dates]
    M --> N{Dates OK?}
    N -- No --> X
    N -- Yes --> O[Leave row unhighlighted]
    X --> P{More rows?}
    O --> P
    P -- Yes --> D
    P -- No --> Q[Email clean rows to finance manager<br/>clerk remembers to mention large ones]
    Q --> R([Manager approves payment run])
```

### To-Be: automated check

```mermaid
flowchart TD
    A([Invoice PDF arrives by email]) --> B[Clerk keys header details into invoice spreadsheet]
    B --> C[Export sheet to CSV into data folder]
    C --> D[Run: python -m invoice_checker]
    D --> E[Load config.yaml<br/>supplier list, PO list, history]
    E --> F{Input file readable<br/>and has required columns?}
    F -- No --> G[Stop with plain-English error<br/>written to log]
    F -- Yes --> H[For each invoice row]
    H --> I[Run checks:<br/>fields, supplier, duplicate,<br/>totals, VAT rate, PO, dates, threshold]
    I --> J{Result}
    J -- FAIL --> K[Record reasons]
    J -- REVIEW --> K
    J -- PASS --> L[Record pass]
    K --> M[Write results CSV,<br/>summary and log]
    L --> M
    M --> N[Clerk works only the FAIL / REVIEW rows]
    N --> O[Passed rows + reviewed rows<br/>go to finance manager]
    O --> P([Manager approves payment run])
```
