# What counts as a change, and what is only formatting

A reconciliation is only useful if you know what the tool calls a change. This
document is the full rule set. Every output block below was captured from a real
run by the capture script; nothing is typed by hand.

## The short version

A cell is a **change** only when both cells hold a value and the two values are
different after normalisation. Everything the tool normalises is listed here,
and every normalised difference is counted on its own line in the report
(`formatting-only differences ignored: N`) so the normalisation is never
invisible.

A cell that is empty on one side and has content on the other is always a
change. The tool does not guess that blank means zero, or that `n/a` means
blank.

## Normalisation rules, in the order they are tried

### 1. Whitespace (applied while loading)

Every cell is trimmed and internal runs of whitespace are collapsed to one
space, on both sides, before anything else happens. So `  Acme   Corp  ` and
`Acme Corp` are the same value.

The number of cells that were trimmed is reported as a warning, never silently:
the sample run in `references/sample-run.md` prints
`1 cell(s) ... had extra whitespace, removed before comparing`.

*Consequence:* a real change in spacing is not reported. If spacing carries
meaning in your data (fixed-width codes, for example), compare that column with
`--ignore` and read it by hand.

### 2. Numbers

A cell is treated as one number only when the whole cell is a number, optionally
surrounded by spaces, optionally with a leading or trailing sign, optionally in
accounting parentheses for a negative, and optionally with a thousands separator
or a decimal comma. Currency signs and percent signs are **not** stripped: a
cell with a symbol stays text.

| Old cell | New cell | Result |
| --- | --- | --- |
| `1200.50` | `1.200,50` | same number, formatting only |
| `1.5` | `1,50` | same number, formatting only |
| `1,234,567.89` | `1.234.567,89` | same number, formatting only |
| `(1,200.00)` | `-1200` | same number: parentheses mean negative |
| `310.20` | `320.20` | a change |
| `€9.50` | `9.50` | a change: the symbol makes the cell text |
| `5%` | `5` | a change: the percent sign makes the cell text |
| `1,500` | `1500` | a change by default, see below |

Which separator is the decimal mark:

- both a comma and a dot are present: the **last** one is the decimal mark, the
  other is a thousands separator (`1.234,56` = 1234.56 and `1,234.56` = 1234.56);
- only a dot, once: it is a decimal point (`12.500` = 12.5);
- only a dot, repeated in groups of three: thousands separators
  (`1.234.567` = 1234567);
- only a comma, followed by one or two digits: a decimal comma (`1,50` = 1.5);
- only a comma, repeated in groups of three: thousands separators
  (`1,234,567` = 1234567);
- only a comma, followed by exactly three digits: **ambiguous**, see below.

### 3. The ambiguous `1,500`

`1,500` is either fifteen hundred or one and a half. Guessing would either hide
a real difference or invent one, so by default the cell is left un-normalised and
compared as text. A real run:

`amounts_old.csv`:

```
id,amount
A-1,1500
A-2,250
```

`amounts_new.csv` (the same amount written with a comma thousands separator):

```
id,amount
A-1,"1,500"
A-2,250
```

```
$ python scripts/reconcile.py amounts_old.csv amounts_new.csv
==========================================================================
dataset reconcile
  key        : id
  old        : amounts_old.csv  (2 rows, delimiter ',')
  new        : amounts_new.csv  (2 rows, delimiter ',')
  compared   : amount
==========================================================================
RESULT: DIFFERENT
  only in old : 0
  only in new : 0
  changed     : 1  (1 field(s))
  unchanged   : 1
  formatting-only differences ignored: 0

CHANGED (1)
  A-1
      amount: '1500' -> '1,500'
```

That is a change, exit code 1, and it is a false positive: the two amounts are
the same. When your exports are known to use comma thousands separators, say so:

```
$ python scripts/reconcile.py amounts_old.csv amounts_new.csv --thousands
==========================================================================
dataset reconcile
  key        : id
  old        : amounts_old.csv  (2 rows, delimiter ',')
  new        : amounts_new.csv  (2 rows, delimiter ',')
  compared   : amount
==========================================================================
RESULT: IDENTICAL - no row was added, removed or changed
  only in old : 0
  only in new : 0
  changed     : 0  (0 field(s))
  unchanged   : 2
  formatting-only differences ignored: 1

FORMATTING ONLY - same value, not counted as a change (1)
  A-1  amount: '1500' vs '1,500'  [number]
```

Now the cell counts as formatting only, exit code 0. The trade-off is explicit:
`--thousands` also reads a European `1.500` (one and a half) as fifteen hundred,
which is why it is a flag and not the default.

### 4. Dates

Only unambiguous date layouts are normalised. The date is reduced to
`YYYY-MM-DD`, so a re-layout is not a change:

| Old cell | New cell | Result |
| --- | --- | --- |
| `2024-10-05` | `5 Oct 2024` | same date, formatting only |
| `2024/10/05` | `2024.10.05` | same date, formatting only |
| `2024-10-05T14:03:00Z` | `2024-10-05` | same date, formatting only |
| `03/04/2024` | `2024-04-03` | a change: the day/month order is not guessed |

A real run of the last row:

`dates_old.csv`:

```
id,booked
A-1,03/04/2024
A-2,2024-04-03
```

`dates_new.csv`:

```
id,booked
A-1,2024-04-03
A-2,2024-04-03
```

```
$ python scripts/reconcile.py dates_old.csv dates_new.csv
==========================================================================
dataset reconcile
  key        : id
  old        : dates_old.csv  (2 rows, delimiter ',')
  new        : dates_new.csv  (2 rows, delimiter ',')
  compared   : booked
==========================================================================
RESULT: DIFFERENT
  only in old : 0
  only in new : 0
  changed     : 1  (1 field(s))
  unchanged   : 1
  formatting-only differences ignored: 0

CHANGED (1)
  A-1
      booked: '03/04/2024' -> '2024-04-03'
```

`A-2` is unchanged because both sides are the same unambiguous ISO date. `A-1`
is a change only because `03/04/2024` could be 3 April or 4 March, and the tool
refuses to pick. Text that happens to look like an ambiguous date is compared as
text, which is the only safe reading.

Times are not compared as times: a value carrying a time is reduced to its date
only when it is in one of the ISO datetime layouts above, and time zones are
never converted.

### 5. Header names and column positions

Header names are matched after lower-casing and dropping everything that is not
a letter or a digit, so all of these are the same column:

```
Order ID      order_id      ORDER-ID      OrderID      order id
```

Column position never matters. A header that is spelled differently is matched,
and the difference is reported as a warning so you know the export changed.
Fields are compared by name, so a column that moved left or right does not
produce a change.

A column that exists on only one side is a **schema difference**: it is listed in
the report, warned about on stderr, and makes the exit code 1. It is not a field
change, because there is nothing to compare it with.

A column that holds no value at all in one file is dropped from that file before
comparing, so a re-export that gained or lost an all-empty column (the usual
result of a trailing delimiter) is not a schema difference.

### 6. Keys

The key column decides which rows are paired. Key text is trimmed like every
other cell. A key that differs only in number formatting is still paired, so
`6` finds `6.0`; a key whose text starts with a zero is matched by text only, so
an account code `001` is never paired with `1`, because that merge would hide a
real identifier change.

If a key value repeats inside one file, only one row per value can be paired.
The tool says so on stderr, lists the repeated values, and exits 1, because the
rest of the comparison for those rows cannot be trusted.

## Worked example: four differences, two of them real

The package sample compares a semicolon export against a comma export with
reordered and recased headers, a padded key, a quoted decimal-comma amount, a
rewritten date, one removed row, one added row and one changed amount. Both input
files and the exact transcript are in `references/sample-run.md`. The summary:

| Key | What happened | Bucket |
| --- | --- | --- |
| `E-1001` | `1200.50` became `1.200,50`; key padded with spaces | formatting only, unchanged |
| `E-1002` | `Café Rouge` became `Cafe Rouge` | changed |
| `E-1003` | row gone from the new file | only in old |
| `E-1004` | `2024-10-05` became `5 Oct 2024` | formatting only, unchanged |
| `E-1005` | `310.20` became `320.20` | changed |
| `E-1006` | row new in the new file | only in new |

## Quoting, line endings and delimiters

Quoted values, embedded delimiters, doubled quotes, CRLF line endings and a
different delimiter per file are all handled by the `csv` module of the standard
library before the comparison. A real run with CRLF endings, quoted fields,
reordered columns and recased headers:

`plain_old.csv`:

```
Order ID,Qty,Note
P-1,2,"bolt, long"
P-2,3,washer
```

`plain_new.csv` (the same two rows, other column order, other header case; the
file itself used CRLF line endings):

```
note  ,  qty ,order_id
washer,3,P-2
"bolt, long",2,P-1
```

```
$ python scripts/reconcile.py plain_old.csv plain_new.csv
==========================================================================
dataset reconcile
  key        : Order ID
  old        : plain_old.csv  (2 rows, delimiter ',')
  new        : plain_new.csv  (2 rows, delimiter ',')
  compared   : Qty, Note
==========================================================================
RESULT: IDENTICAL - no row was added, removed or changed
  only in old : 0
  only in new : 0
  changed     : 0  (0 field(s))
  unchanged   : 2
  formatting-only differences ignored: 0
reconcile: warning: column 'Order ID' is spelled 'order_id' in the new file; matched by name
reconcile: warning: column 'Qty' is spelled 'qty' in the new file; matched by name
reconcile: warning: column 'Note' is spelled 'note' in the new file; matched by name
```

Exit code 0 with three header warnings: the values `bolt, long` and `washer`
survive the quoting, and the column order is irrelevant.

## What is never normalised

- text case in a value (`Y` against `y` is a change);
- blank against `n/a`, `0`, `-` or `NULL`;
- a currency sign or percent sign;
- an ambiguous day/month order;
- a number written in a way the rules above do not cover, for example with a
  space as a thousands separator and no decimal mark;
- a value moved from one column to another: that is reported as two field
  changes, one removal and one addition, because the tool compares by column
  name and not by meaning;
- a number with anything else attached, for example `1.234,56 EUR` or
  `approx. 1200`, which stays text and is compared as text.
