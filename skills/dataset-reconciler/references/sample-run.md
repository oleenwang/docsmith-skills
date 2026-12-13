# Captured sample run

Every byte of output below came from a real run of the scripts in this package.
The package builder reads the capture data file, which is
written by the capture script, and substitutes the captured
bytes into this file. Nothing here is typed by hand, and the test harness fails
if this file and the capture ever disagree.

## Input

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

The old file is semicolon-separated with a trailing delimiter. The new file is
comma-separated, its columns are in a different order, its header is spelled
differently, one key is padded with spaces, one amount is quoted and written
with a decimal comma, and one date is rewritten as `5 Oct 2024`.

## 1. Text report

Command, run from the package directory:

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-new.csv
```

Exit code: 1

stdout:

```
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
```

stderr:

```
reconcile: warning: 0 cell(s) in the old file and 1 in the new file had extra whitespace, removed before comparing
```

## 2. The same file against itself

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-old.csv
```

Exit code: 0

stdout:

```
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

## 3. The machine-readable report

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-new.csv --json
```

Exit code: 1. The complete JSON printed on stdout:

```
{
  "old": {
    "path": "references/sample-old.csv",
    "rows": 5,
    "delimiter": ";",
    "encoding": "utf-8",
    "columns": [
      "Entry ID",
      "Value Date",
      "Counterparty",
      "Amount",
      "Currency",
      "Reference"
    ]
  },
  "new": {
    "path": "references/sample-new.csv",
    "rows": 5,
    "delimiter": ",",
    "encoding": "utf-8",
    "columns": [
      "Currency",
      "Entry ID",
      "Value Date",
      "Counterparty",
      "Amount",
      "Reference"
    ]
  },
  "key": "Entry ID",
  "compare_columns": [
    "Value Date",
    "Counterparty",
    "Amount",
    "Currency",
    "Reference"
  ],
  "columns_only_in_old": [],
  "columns_only_in_new": [],
  "summary": {
    "only_in_old": 1,
    "only_in_new": 1,
    "changed": 2,
    "unchanged": 2,
    "fields_changed": 2,
    "formatting_only": 2,
    "identical": false
  },
  "only_in_old": [
    {
      "key": "E-1003",
      "values": {
        "Entry ID": "E-1003",
        "Value Date": "2024-10-04",
        "Counterparty": "Acme Corp",
        "Amount": "n/a",
        "Currency": "EUR",
        "Reference": "INV-8803"
      }
    }
  ],
  "only_in_new": [
    {
      "key": "E-1006",
      "values": {
        "Currency": "EUR",
        "Entry ID": "E-1006",
        "Value Date": "2024-10-09",
        "Counterparty": "Newline Co",
        "Amount": "88.00",
        "Reference": "INV-8806"
      }
    }
  ],
  "changed": [
    {
      "key": "E-1002",
      "fields": [
        {
          "column": "Counterparty",
          "old": "Café Rouge",
          "new": "Cafe Rouge"
        }
      ]
    },
    {
      "key": "E-1005",
      "fields": [
        {
          "column": "Amount",
          "old": "310.20",
          "new": "320.20"
        }
      ]
    }
  ],
  "formatting_only": [
    {
      "key": "E-1001",
      "column": "Amount",
      "old": "1200.50",
      "new": "1.200,50",
      "rule": "number"
    },
    {
      "key": "E-1004",
      "column": "Value Date",
      "old": "2024-10-05",
      "new": "5 Oct 2024",
      "rule": "date"
    }
  ],
  "duplicate_keys": {
    "old": [],
    "new": []
  },
  "warnings": [
    "0 cell(s) in the old file and 1 in the new file had extra whitespace, removed before comparing"
  ]
}
```

## 4. The Markdown renderer

```
$ python scripts/reconcile.py references/sample-old.csv references/sample-new.csv --json > report.json
$ python scripts/reconcile_report.py report.json
```

Exit code: 0

stdout:

```
# Dataset reconciliation: references/sample-old.csv vs references/sample-new.csv

**DIFFERENT.** Key column `Entry ID`. 5 row(s) in the old file, 5 in the new file.

| bucket | count |
| --- | --- |
| only in old | 1 |
| only in new | 1 |
| changed | 2 |
| field(s) changed | 2 |
| unchanged | 2 |
| formatting-only differences ignored | 2 |

|  | old file | new file |
| --- | --- | --- |
| path | references/sample-old.csv | references/sample-new.csv |
| rows | 5 | 5 |
| delimiter | ';' | ',' |
| encoding | utf-8 | utf-8 |

Compared columns: `Value Date`, `Counterparty`, `Amount`, `Currency`, `Reference`.

## Rows only in the old file (1)

| Entry ID | Value Date | Counterparty | Amount | Currency | Reference |
| --- | --- | --- | --- | --- | --- |
| E-1003 | 2024-10-04 | Acme Corp | n/a | EUR | INV-8803 |

## Rows only in the new file (1)

| Entry ID | Value Date | Counterparty | Amount | Currency | Reference |
| --- | --- | --- | --- | --- | --- |
| E-1006 | 2024-10-09 | Newline Co | 88.00 | EUR | INV-8806 |

## Changed rows (2)

| Entry ID | column | old | new |
| --- | --- | --- | --- |
| E-1002 | Counterparty | Café Rouge | Cafe Rouge |
| E-1005 | Amount | 310.20 | 320.20 |

## Formatting-only differences (2, not counted as changes)

| Entry ID | column | old | new | rule |
| --- | --- | --- | --- | --- |
| E-1001 | Amount | 1200.50 | 1.200,50 | number |
| E-1004 | Value Date | 2024-10-05 | 5 Oct 2024 | date |

## Notes

- 0 cell(s) in the old file and 1 in the new file had extra whitespace, removed before comparing

```
