# Bug log

Bugs found while building the checker, kept for the evaluation report.

---

## BUG-001: "missing column invoice_number" on a file that clearly has it

**Found:** 6 Dec 2026, during development, commit `86dfa7b` (CLI first working end to end).
**Fixed in:** `e837aa8` – *fix header lookup failing on Excel csv exports (BOM and cp1252)*
**Severity:** High. Every file saved from Excel's "CSV UTF-8" option would have been rejected outright, which is the format the AP team is most likely to use.

### What happened

The sample data in `data/` was written by hand, so the first end-to-end run passed. I then re-saved the same rows the two ways Excel offers on a Windows machine and ran the checker against each one.

**Run 1, "CSV UTF-8 (Comma delimited)":**

```
$ python -m invoice_checker --as-of 2026-12-06 --input /tmp/excel/utf8_bom.csv
ERROR: utf8_bom.csv is missing column(s): invoice_number. Check the header row matches the template.
exit=2
```

`invoice_number` is the first column and it's right there in the file. The error message was accurate from the code's point of view and completely misleading to a user, who'd look at the header row in Excel and see nothing wrong.

**Run 2, "CSV (Comma delimited)", with a £ typed into one amount cell:**

```
UnicodeDecodeError: 'utf-8' codec can't decode byte 0xa3 in position 210: invalid start byte
```

A raw Python traceback, which breaks acceptance criterion AC4.

### Why it happened

Both come from the same line in `loader._read_csv`:

```python
with path.open(newline="", encoding="utf-8") as fh:
```

1. Excel's "CSV UTF-8" save writes a byte-order mark (bytes `EF BB BF`) at the start of the file. Python's `utf-8` codec keeps it as the character `﻿`, so the first header became `"﻿invoice_number"`. `.strip()` doesn't remove it because it isn't whitespace, and so the required-column check couldn't find `invoice_number`.
2. Excel's older "CSV (Comma delimited)" save uses the Windows-1252 code page. There, `£` is the single byte `0xA3`, which isn't valid UTF-8 on its own, so decoding blew up before any of our error handling was reached.

My hand-written test data was plain UTF-8 with no BOM and no £ signs, so neither case came up until I tried a file the way a real user would produce it.

### Fix

```python
for encoding in ("utf-8-sig", "cp1252"):
    try:
        with path.open(newline="", encoding=encoding) as fh:
            ...
        if encoding != "utf-8-sig":
            log.warning("%s is not UTF-8, read it as Windows-1252 ...", path.name)
        return reader.fieldnames, rows
    except UnicodeDecodeError:
        continue
```

- `utf-8-sig` reads normal UTF-8 and strips a leading BOM if there is one, so it covers both cases without any special-casing.
- If that fails, retry as `cp1252` and log a warning so there's a record that the file wasn't UTF-8.
- `normalise_header` also strips any `﻿` it finds, for files stitched together from two exports where a BOM ends up mid-file.

The results CSV is written as `utf-8-sig` on purpose for the same reason in reverse: without the BOM, Excel on Windows shows `£` as `Â£`.

### Verified

Both Excel-style files now load and give the same 6 PASS / 1 REVIEW / 3 FAIL result as the original sample. The cp1252 run logs:

```
WARNING invoice_checker.loader: cp1252.csv is not UTF-8, read it as Windows-1252 (Excel 'CSV (Comma delimited)')
```

Regression tests for both encodings go in with the pytest suite (stage 3).

### Lesson

Test with files produced the way users actually produce them, not just files the developer typed. The sample data looked realistic but was created in an editor, which hid the most likely real-world failure.
