---
name: csv-column-type-checker
description: >-
  Check what a delimited file's columns actually hold before you compute with
  them. Sniffs the delimiter, cleans header names, drops all-empty columns, and
  classifies every column as numeric, date-like, text or mixed, with per-column
  counts, distinct values, min, max, sum and a plain-English verdict. A column
  that is only mostly numeric stays text with a warning instead of being
  silently coerced. Pure Python standard library: no install, no network, no
  credential, and the file never leaves the machine.
summary: Local CSV and TSV column type audit with per-column quality verdicts
version: 1.0.0
tags:
  - data-quality
  - csv
  - tsv
  - analytics
  - data-ops
  - type-inference
  - cli
keywords:
  - csv column type checker
  - why is my sum wrong
  - check column is numeric
  - detect mixed types in csv
  - csv data quality report
  - spreadsheet column types
  - leading zeros lost in excel
  - csv delimiter detection
  - standard library only
  - offline csv audit
use_cases:
  - Find out whether a column really holds numbers before you sum it
  - Catch a column that is 95% numeric and one text cell before it breaks a total
  - Stop Excel from turning an identifier like 01234 into 1234
  - Gate a data pipeline so it fails when a promised numeric column arrives as text
  - Audit a supplier or export CSV without uploading it to a web tool
support: Reply to the purchase email; correctness or security issues get a patched version
---

# csv column type checker

Two small command line tools for people who have to trust a CSV. Every tool is a
single self-contained Python file that imports nothing but the Python standard
library. Nothing is installed, nothing is uploaded, no credential is needed and
no request is ever made over the network.

This matters when the file is a supplier export, a finance extract or a
customer list: it stays on the machine that runs the tool.

## What it does

| Script | What it does |
| --- | --- |
| `scripts/table_inspect.py` | delimiter sniff, header cleanup, per-column type, statistics and verdict |
| `scripts/table_gate.py` | declare the types you expect; exits non-zero when the file disagrees |

`table_inspect.py` answers "what is in this file?". `table_gate.py` answers "is
this file still safe to load?" and can be dropped into a pipeline step.

## Requirements

Python 3.8 or newer. Nothing else. There is no `pip install` step, no
virtualenv, no dependency file. The file is read from disk into memory; there is
no service, no background process and no network access.

## Usage

### 1. Inspect a file

```
python scripts/table_inspect.py sales.csv
```

It sniffs the delimiter (comma, tab, semicolon, pipe), trims and de-duplicates
header names, drops columns that are entirely empty, and reports one block per
column:

- `kind` - `numeric`, `date-like`, `text`, `mixed` or `empty`
- `non_empty` - cells with content
- `nulls` - empty cells
- `distinct` - number of distinct non-empty values
- `min`, `max` - numeric range, or the earliest and latest date (ISO form)
- `sum` - numeric total; withheld for anything that is not fully numeric
- `verdict` - one line saying whether the column is safe to compute with

A column that is only *mostly* numeric is deliberately kept as text with a
warning, so the odd bad cell cannot disappear into a total. Numeric-looking
values with a leading zero (for example `01234`) also stay text, so an
identifier is never turned into a number.

### 2. Machine-readable output and a cleaned copy

```
python scripts/table_inspect.py sales.csv --json > report.json
python scripts/table_inspect.py sales.csv --csv-out cleaned.csv
```

`--json` returns the header, the cleaned rows, every column object with the same
fields as above, and the warnings. `--csv-out` writes the cleaned rows, with
numeric columns coerced in that copy only. Add `--delimiter ";"` if the sniffer
cannot work it out, and `--no-header` when the first row is data.

### 3. Gate a pipeline

```
python scripts/table_gate.py sales.csv --require "Discount=numeric" \
    --require "Order Date=date"
```

Prints `PASS: ...` and exits 0 when every requirement holds. Otherwise it names
the column, the kind it found and the kind you asked for, and exits 1, so the
next pipeline step does not run. Accepted kinds: `numeric` (alias `number`),
`date` (alias `date-like`), `text`, `mixed`, `empty`, `any`.

## Example, captured from a real run

Input (`references/sample-sales.csv`, included in this package):

```
Order ID;Order Date;Region;Amount;Discount;Notes;
O-1001;2024-10-01;North;1200.50;0.05;repeat buyer;
O-1002;2024-10-02;North;980;0.10;;
O-1003;2024-10-04;South;n/a;0.00;refund enquiry;
O-1004;2024-10-05;South;1440.75;0.10;;
O-1005;2024-10-07;East;310.20;0.00;;
```

```
$ python scripts/table_inspect.py references/sample-sales.csv
columns: Order ID, Order Date, Region, Amount, Discount, Notes
rows: 5   delimiter: ';'   encoding: utf-8
  - Order ID: text  non_empty=5 nulls=0 distinct=5 min=- max=- sum=-
      verdict: all values distinct; looks like an identifier
  - Order Date: date-like  non_empty=5 nulls=0 distinct=5 min=2024-10-01 max=2024-10-07 sum=-
      verdict: date-like in one unambiguous format
  - Region: text  non_empty=5 nulls=0 distinct=3 min=- max=- sum=-
      verdict: text with 3 distinct value(s); not arithmetic
  - Amount: mixed  non_empty=5 nulls=0 distinct=5 min=- max=- sum=-
      verdict: 1 of 5 non-empty cell(s) do not fit the dominant type; review before summing
  - Discount: numeric  non_empty=5 nulls=0 distinct=3 min=0 max=0.1 sum=0.25
      verdict: clean numeric column; safe to sum
  - Notes: text  non_empty=2 nulls=3 distinct=2 min=- max=- sum=-
      verdict: text with 3 empty cell(s) and 2 distinct value(s)
table_inspect: warning: Dropped 1 column(s) that were completely empty.
table_inspect: warning: Column 'Amount' is only 80% numeric; kept as text.
```

The point of the report is the `Amount` block: four of five values are numbers,
one is `n/a`. The tool refuses to coerce the column and withholds the sum, so a
total computed elsewhere from this file is a known risk rather than a surprise.
Warnings go to stderr, report lines to stdout, so stdout stays pipeable. The
full transcript, including the same file passed through `table_gate.py` once
passing and once failing on `Amount`, is in `references/sample-run.md`.

## Type vocabulary

| Kind | Meaning | Values in the cleaned copy |
| --- | --- | --- |
| `numeric` | every non-empty cell parsed as a number | converted to numbers |
| `date-like` | every non-empty cell parsed as a date in an unambiguous format | left as the original strings |
| `text` | the majority of cells are not numbers or dates | left as the original strings |
| `mixed` | one type dominates but at least one cell does not fit it | left as the original strings |
| `empty` | no non-empty cell | dropped |

`mixed` is the important one. It means "this column is not one thing, so do not
compute with it blindly": the values are kept exactly as written, the sum is
withheld and a warning names the column. The full rules, including which date
formats are accepted and why `03/04/2024` is refused, are in
`references/type-inference.md`.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | success (possibly with warnings) |
| 1 | `table_gate.py` only: at least one requirement was not met |
| 2 | `table_gate.py` only: bad arguments, for example an unknown kind |
| 3 | the file could not be read |
| 4 | the content is not usable delimited text, or it has no data rows |

A non-zero exit code always comes with a plain English message on stderr and
never a Python traceback.

## Known limitations

Read these before relying on the verdicts. They are real constraints.

- **No Excel binary support.** `.xlsx` and `.xls` are not read. Export to CSV or
  TSV first. Formulas are not evaluated by the export, so check what your
  spreadsheet wrote.
- **The whole file is read into memory.** There is no streaming mode; a
  multi-gigabyte file needs to be split or sampled first.
- **Delimiter sniffing is a heuristic.** It scores the first 30 non-empty lines
  for comma, tab, semicolon and pipe. A file that uses something else, or that
  has a long free-text preamble, needs `--delimiter`. A quoted field that
  contains a comma can also fool the score.
- **Broken quoting is not repaired.** Unbalanced quotes produce either a parse
  error (exit 4) or shifted columns. Fix the export; do not expect this tool to
  guess the intended table.
- **Type inference is strict, not majority rule.** One non-numeric cell in a
  thousand keeps the whole column as text. That is deliberate, but it means a
  single typo hides the numeric statistics of an otherwise numeric column.
- **Numbers are binary floating point.** `sum` is computed with Python floats
  and rounded to 10 decimal places to hide representation noise. It is not
  decimal arithmetic; for money that must balance to the cent, compute in a
  decimal type after the type check.
- **Comma decimals are refused.** `1,50` is not read as one and a half and not
  as 150; it stays text. A comma is only accepted as a thousands separator when
  every group after it has exactly three digits. A single dot is read as a
  decimal point.
- **Date inference is a closed list, not a locale engine.** Only unambiguous
  formats are accepted (ISO date and datetime, year-first slash and dot forms,
  `YYYY-MM`, `5 Mar 2024`, `March 6, 2024`, `Mar 2024`). `03/04/2024` is
  reported as ambiguous and left as text. Times are read but only the date part
  is used; no time zone conversion happens.
- **Date-like columns stay strings.** They are classified and ordered, not
  rewritten into dates.
- **Encoding support is two-step.** UTF-8 (with or without BOM) is tried first,
  then cp1252. UTF-16 and other encodings are rejected as NUL bytes; convert the
  file first.
- **Verdicts are heuristics, not guarantees.** They describe shape, not
  meaning: a column of product codes can look like text identifiers and a column
  of year numbers can look numeric. The report is a prompt to look, not a
  substitute for reading the data.
- **Header row assumed.** Without `--no-header` the first row is treated as
  header names; with it, columns are named `column_1`, `column_2`, ...

## Files

```
SKILL.md
scripts/table_inspect.py
scripts/table_gate.py
references/type-inference.md
references/sample-run.md
references/sample-sales.csv
```
