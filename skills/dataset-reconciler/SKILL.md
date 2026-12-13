---
name: dataset-reconciler
description: >-
  Find what really changed between two versions of the same table. Loads two
  delimited files, picks a key column, and reports the rows only in the old
  file, the rows only in the new file, and the rows present in both where a
  field really changed, with the old and the new value per field. Column order,
  header capitalisation, quoting, trailing whitespace, CRLF line endings,
  decimal commas and thousands separators are normalised before the comparison,
  and the differences that were only formatting are counted separately instead
  of being reported as changes. Emits JSON and a Markdown diff, and uses exit
  codes so a nightly job can fail when the tables disagree. Pure Python
  standard library: no install, no network, no credential, and the files never
  leave the machine.
summary: Local, standard-library diff for two versions of one table, with a key column
version: 1.0.0
tags:
  - data-reconciliation
  - csv
  - tsv
  - diff
  - data-ops
  - bookkeeping
  - cli
keywords:
  - dataset reconciliation
  - compare two csv files
  - what changed between two exports
  - reconcile bank export against ledger
  - table diff tool
  - decimal comma vs decimal point
  - csv diff on a key column
  - which rows disappeared
  - standard library only
  - offline csv comparison
use_cases:
  - Find which rows disappeared, appeared or changed between two exports
  - Reconcile a bank export against a ledger export on a shared reference column
  - Prove that a re-export only reformatted its numbers and changed nothing real
  - Fail a nightly job when two tables disagree, using the exit code
  - Produce a Markdown diff for a ticket without uploading financial data
support: Reply to the purchase email; correctness or security issues get a patched version
---

# dataset reconciler

Two command line tools for the moment you receive a second version of the same
table and have to say what actually changed. Each tool is a single
self-contained Python file that imports nothing but the standard library:
nothing is installed, nothing is uploaded, no credential is needed and no
request leaves the machine.

That matters when the table is a bank export, a ledger extract or a payroll
file, because comparing it is exactly when the data must not travel.

## What it does

| Script | What it does |
| --- | --- |
| `scripts/reconcile.py` | compare two files on a key column: rows only in the old file, rows only in the new file, and rows where a field really changed |
| `scripts/reconcile_report.py` | render the JSON report as a Markdown diff for a ticket, an email or a commit message |

`reconcile.py` answers "what changed?". `reconcile_report.py` turns that answer
into something a colleague can read without opening a terminal.

## Requirements

Python 3.8 or newer. Nothing else: no `pip install`, no dependency file, no
virtualenv, no service, no background process, no network access.

## Usage

### 1. Compare two files

```
python scripts/reconcile.py old-export.csv new-export.csv
```

Each file gets its own delimiter sniff (comma, tab, semicolon or pipe), its own
encoding guess (UTF-8, then cp1252) and its own header cleanup, so a
semicolon-separated export can be compared with a comma-separated one. The
report has four sections:

- `ONLY IN OLD` - keys that no longer exist in the new file, with the old values
- `ONLY IN NEW` - keys that did not exist in the old file, with the new values
- `CHANGED` - keys present in both where at least one field genuinely differs,
  listed field by field as `old -> new`
- `FORMATTING ONLY` - cells whose text differs but whose value does not, for
  example `1200.50` against `1.200,50`; these are **not** counted as changes

The summary block says `RESULT: IDENTICAL` only when nothing was added, removed
or changed and the two files have the same columns.

### 2. Machine-readable output and a Markdown diff

```
python scripts/reconcile.py old-export.csv new-export.csv --json > report.json
python scripts/reconcile_report.py report.json > diff.md
```

`--json` prints the whole report: both file headers, the key column, the
compared columns, the four buckets and the warnings. `reconcile_report.py` reads
that JSON (a file or `-` for stdin) and writes a Markdown document with one
table per bucket, so the diff can go into a ticket or a pull request. Use
`--output diff.md` instead of a redirect if you prefer.

### 3. Exit codes for a pipeline

| Exit code | Meaning |
| --- | --- |
| 0 | the two files agree: no row added, removed or changed, no column added or removed |
| 1 | differences were found, including a column that exists on only one side |
| 2 | usage error: no usable key column, an unknown `--key`, an unknown option |
| 3 | a file could not be read, or is not usable delimited text (empty, NUL bytes, no data rows) |

A non-zero exit code always comes with a plain English message on stderr and
never a Python traceback. Warnings go to stderr, the report to stdout, so stdout
stays pipeable and `--json` output stays valid JSON.

### Options

| Option | What it does |
| --- | --- |
| `--key COLUMN` | the column that identifies a row; matched ignoring case and punctuation |
| `--delimiter D` | force a delimiter for both files instead of sniffing it |
| `--ignore COLUMN` | skip a column in the comparison; repeatable |
| `--thousands` | read one comma followed by exactly three digits as a thousands separator |
| `--json` | print the machine-readable report |

## Example, captured from a real run

Two versions of the same bookkeeping export. The old file is
semicolon-separated with a trailing delimiter; the new file is
comma-separated, has its columns in a different order, uses different header
capitalisation, pads one key with spaces, quotes one amount and writes it with a
decimal comma.

`references/sample-old.csv`:

```
Entry ID;Value Date;Counterparty;Amount;Currency;Reference;
E-1001;2024-10-01;Northwind Ltd;1200.50;EUR;INV-8801;
E-1002;2024-10-02;Café Rouge;980.00;EUR;INV-8802;
E-1003;2024-10-04;Acme Corp;n/a;EUR;INV-8803;
E-1004;2024-10-05;Delta Tools;1440.75;EUR;INV-8804;
E-1005;2024-10-07;Eastline;310.20;EUR;INV-8805;
```

`references/sample-new.csv`:

```
Currency,Entry ID,Value Date,Counterparty,Amount,Reference
EUR, E-1001 ,2024-10-01,Northwind Ltd,"1.200,50",INV-8801
EUR,E-1002,2024-10-02,Cafe Rouge,980.00,INV-8802
EUR,E-1004,5 Oct 2024,Delta Tools,1440.75,INV-8804
EUR,E-1005,2024-10-07,Eastline,320.20,INV-8805
EUR,E-1006,2024-10-09,Newline Co,88.00,INV-8806
```

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-new.csv
==========================================================================
dataset reconcile
  key        : Entry ID
  old        : references/sample-old.csv  (5 rows, delimiter ';')
  new        : references/sample-new.csv  (5 rows, delimiter ',')
  compared   : Value Date, Counterparty, Amount, Currency, Reference
==========================================================================
RESULT: DIFFERENT
  only in old : 1
  only in new : 1
  changed     : 2  (2 field(s))
  unchanged   : 2
  formatting-only differences ignored: 2

ONLY IN OLD (1)
  E-1003   Value Date=2024-10-04, Counterparty=Acme Corp, Amount=n/a, Currency=EUR, Reference=INV-8803

ONLY IN NEW (1)
  E-1006   Currency=EUR, Value Date=2024-10-09, Counterparty=Newline Co, Amount=88.00, Reference=INV-8806

CHANGED (2)
  E-1002
      Counterparty: 'Café Rouge' -> 'Cafe Rouge'
  E-1005
      Amount: '310.20' -> '320.20'

FORMATTING ONLY - same value, not counted as a change (2)
  E-1001  Amount: '1200.50' vs '1.200,50'  [number]
  E-1004  Value Date: '2024-10-05' vs '5 Oct 2024'  [date]
reconcile: warning: 0 cell(s) in the old file and 1 in the new file had extra whitespace, removed before comparing
```

The last line is stderr, not stdout: it is the one cell in the new file whose
surrounding whitespace was trimmed before comparing (` E-1001 ` in the key
column), so the report and the JSON stay clean.

Read the report twice. The second read is the point: `E-1001`'s amount changed
from `1200.50` to `1.200,50`, and `E-1004`'s date changed from `2024-10-05` to
`5 Oct 2024`. Both are the same values written differently, so they land under
`FORMATTING ONLY` and the row still counts as `unchanged`. The two rows that
really changed are `E-1002` (the counterparty lost its accent) and `E-1005` (the
amount moved from `310.20` to `320.20`). Exit code 1, because something did
change.

The same file against itself:

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-old.csv
==========================================================================
dataset reconcile
  key        : Entry ID
  old        : references/sample-old.csv  (5 rows, delimiter ';')
  new        : references/sample-old.csv  (5 rows, delimiter ';')
  compared   : Value Date, Counterparty, Amount, Currency, Reference
==========================================================================
RESULT: IDENTICAL - no row was added, removed or changed
  only in old : 0
  only in new : 0
  changed     : 0  (0 field(s))
  unchanged   : 5
  formatting-only differences ignored: 0
```

Exit code 0. Run on the two sample files, `--json` produces the full report and
`reconcile_report.py` renders it; the complete transcript of all four commands,
including the JSON and the Markdown, is in `references/sample-run.md`.

## What counts as a change

| The two cells | Reported as |
| --- | --- |
| different text, different value | a change |
| `1200.50` vs `1.200,50`, `1.5` vs `1,50` | formatting only (number) |
| `2024-10-05` vs `5 Oct 2024`, `2024/10/05` | formatting only (date) |
| `Acme Corp` vs `  Acme   Corp  ` | formatting only (whitespace) |
| a column in a different position, or `Order ID` vs `order_id` | matched, not a change |
| `n/a` vs empty | a change: nothing is assumed about blanks |
| `1,500` vs `1500` | a change unless you pass `--thousands` |
| `03/04/2024` vs `2024-04-03` | a change: the day/month order is not guessed |
| `Y` vs `y` | a change: text case is not ignored in values |

The full rule set, with worked examples and the exact numbers, is in
`references/change-vs-formatting.md`.

## The key column

Without `--key`, the tool looks for a column that is non-empty and unique in
both files, and among those prefers a name that looks like a key (`id`, `key`,
`ref`, `number`, `code`, `account`, `invoice`, `order`, `sku`, ...). If no
column qualifies it exits 2 and tells you to pass `--key`; it never invents a
composite key.

A key that differs only in number formatting is still paired (`6` with `6.0`),
but a key whose text starts with a zero is matched by text only, so an account
code `001` is never paired with `1`. If the key column repeats inside one file,
the tool says so on stderr, pairs the first row for each value and exits 1,
because the comparison is then lossy.

## Known limitations

Read these before relying on the report. They are real constraints.

- **No Excel binary support.** `.xlsx` and `.xls` are not read. Export to CSV or
  TSV first, and check what the export did to dates and numbers.
- **The whole file is read into memory.** There is no streaming mode; a
  multi-gigabyte export needs to be split or sampled first.
- **One comma followed by exactly three digits is ambiguous.** `1,500` is either
  fifteen hundred or one and a half, so it is left un-normalised and reported as
  a change. Pass `--thousands` when you know your exports use comma thousands
  separators, and accept that it also reads a European `1.500` (one and a half)
  as fifteen hundred.
- **Numbers must be numbers on their own.** A currency sign, a percent sign or
  an unusual digit grouping makes the cell text, so `€9.50` against `9.50` is a
  change. Parentheses around a value are read as a negative, which is what
  accounting exports mean by them.
- **Numeric equality uses floating point.** Two numbers count as equal within a
  relative tolerance of 1e-9, which is far below a cent on realistic amounts,
  but this is not decimal arithmetic. For a cent-exact audit, compare the JSON
  values in a decimal type.
- **Day-first and month-first dates are never guessed.** `03/04/2024` stays text
  and is compared as text, because either reading could be right.
- **Only unambiguous date layouts are normalised.** ISO date and datetime,
  year-first slash and dot forms, `5 Oct 2024`, `Oct 5, 2024`. Times are
  compared as part of the text; no time zone conversion happens.
- **Whitespace inside a cell is collapsed.** `Acme  Corp` and `Acme Corp` are the
  same value, so a real change in spacing is not reported. Leading and trailing
  whitespace is stripped before comparing and counted in a warning.
- **Text case is compared exactly.** `RED` and `red` are a change; header names
  are the exception and are matched ignoring case and punctuation.
- **A column on one side only is a schema difference, not a field change.** It is
  listed, warned about, and makes the exit code 1.
- **Columns that are completely empty are dropped.** A file that gained or lost
  an all-empty column (a trailing delimiter, for example) is therefore not a
  schema change.
- **Key auto-detection is a heuristic.** When several columns are unique, pass
  `--key`; otherwise the choice is made by name and column order and it can be
  the wrong column.
- **Duplicate keys are lossy.** Only one row per key value can be paired; the
  rest is reported as a warning and the exit code is 1.
- **Encoding support is two-step.** UTF-8 (with or without BOM) is tried first,
  then cp1252. UTF-16 and other encodings are rejected as NUL bytes; convert the
  file first.
- **Only two files at a time.** There is no three-way merge and no "last common
  ancestor"; each run compares one old version against one new version.

## Files

```
SKILL.md
scripts/reconcile.py
scripts/reconcile_report.py
references/change-vs-formatting.md
references/sample-run.md
references/sample-old.csv
references/sample-new.csv
```
