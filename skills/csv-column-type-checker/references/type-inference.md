# How the type inference works

This is the exact rule set used by `scripts/table_inspect.py`, in the order the
rules are applied. Nothing here is aspirational: if a rule is written down, the
code implements it, and if the code refuses a value, the refusal is explained.

## 1. Reading the file

1. The file is read as bytes. A file with no non-whitespace bytes is refused
   (`exit 4`); a file with a NUL byte in the first 4096 bytes is refused as
   binary, because real delimited text does not contain NUL.
2. It is decoded with **UTF-8 (BOM tolerated)**, then with **cp1252**. If neither
   works, undecodable bytes are replaced and a warning says so. The encoding
   that succeeded is printed in the report (`utf-8` or `cp1252`).
3. A UTF-8 BOM is stripped.

## 2. Delimiter sniffing

The first 30 non-empty lines are examined. The four candidates are comma, tab,
semicolon and pipe. For each candidate that appears at least once:

```
coverage    = lines containing the candidate / lines examined
consistency = the most common per-line count / number of lines containing it
score       = coverage * consistency + min(most common count, 8) * 0.01
```

The highest score wins; comma wins when nothing scores. `--delimiter` skips this
step entirely. Sniffing is a heuristic: a preamble of free text, or quoted
fields that contain the other delimiter, can mislead it.

## 3. Cleaning

- Every cell has whitespace runs collapsed to a single space and is trimmed.
  An empty result becomes a null.
- Rows with no content at all are skipped before anything else.
- Header names are cleaned the same way. An empty header becomes `column_N`.
  A repeated name gains a suffix: `Amount`, `Amount_2`, `Amount_3`.
- A data row shorter than the header is padded with nulls; a longer row is
  truncated. Either case increments one warning that reports how many rows were
  affected.
- Columns with no non-null cell anywhere are dropped, with a warning.
- Rows that are entirely null after normalisation are dropped.

## 4. Numbers

These are accepted, and the parsed value is shown:

| Cell | Value |
| --- | --- |
| `1200.50` | 1200.5 |
| `980` | 980 |
| `-12` | -12 |
| `12-` | -12 (trailing minus) |
| `(1,234.50)` | -1234.5 (accounting negative) |
| `$1,234.50` | 1234.5 (currency symbol either side) |
| `12%` | 12 (the percent sign is dropped, not divided) |
| `1,234,567` | 1234567 (groups of three) |
| `1 234` | 1234 (spaces removed) |

These are refused and stay text:

| Cell | Why |
| --- | --- |
| `1.234,56` | comma after dot: European decimal, ambiguous |
| `1,50` | only two digits after the comma: decimal comma, ambiguous |
| `0,50` | same: could be a decimal comma |
| `1.2.3` | more than one dot |
| `n/a`, `--`, `?` | not numeric at all |
| `1e6` | exponent notation is not accepted |
| `abc123` | mixed |

The rule for commas: a comma is a thousands separator only when **every** group
after the first has exactly three digits. So `45,00` in a spreadsheet export is
refused rather than read as 4500, and a column with comma decimals is reported
as text instead of being summed with a silent factor of 100. A single dot is
read as a decimal point (so a European `1.234` meaning one thousand two hundred
thirty-four is read as 1.234; this is a documented limitation, not a silent
conversion of a nearly-certain number).

Numbers are parsed and summed as Python binary floating point. `sum` is rounded
to 10 decimal places to hide representation noise such as
`0.25000000000000006`; it is not decimal arithmetic.

## 5. Dates

Accepted, with the value the column reports as `min`/`max`:

| Cell | Canonical value |
| --- | --- |
| `2024-03-01` | `2024-03-01` |
| `2024-03-01T10:30:00Z` | `2024-03-01` (date part only) |
| `2024/03/01` | `2024-03-01` |
| `2024.03.01` | `2024-03-01` |
| `5 Mar 2024` | `2024-03-05` |
| `March 6, 2024` | `2024-03-06` |
| `2024-03` | `2024-03` (month granularity) |
| `Mar 2024` | `2024-03` (month granularity) |

Refused on purpose:

| Cell | Why |
| --- | --- |
| `03/04/2024` | day/month order is ambiguous between locales |
| `03-04-2024` | same |
| `3/4/24` | same, and a two-digit year would need a guess |
| `2024-13-01` | not a real date |
| `31/02/2024` | not a real date |

A two-digit year, where a named month allows one (`5 Mar 24`), is read as
2000-2069 for 00-69 and 1900-1999 for 70-99. Month names are matched on their
first three letters, so `Sept`, `September` and `September.` all work.

A column whose dates mix day-level and month-level granularity (`2024-03` next
to `2024-03-05`) cannot produce one meaningful `min`/`max`, so it is classified
as `mixed` and a warning says exactly that.

## 6. Classification

For each column, over its non-empty cells:

```
numeric_ratio = cells that parse as numbers / non-empty cells
date_ratio    = cells that parse as dates  / non-empty cells
```

The first matching rule wins:

1. **No non-empty cells** → `empty`.
2. **`numeric_ratio == 1.0`** → `numeric`, values converted in the cleaned copy.
   Except: if any accepted value starts with `0` followed by a digit (`01234`,
   `007`, `00231`), the column becomes `text` and a warning explains that the
   values were kept so the leading zeros are not lost. `0` on its own and decimals
   such as `0.05` are not affected.
3. **`date_ratio == 1.0` and one granularity** → `date-like`, values left as
   written.
4. **`date_ratio == 1.0` with mixed granularity** → `mixed`, warning.
5. **Otherwise** → `mixed` when `max(numeric_ratio, date_ratio) >= 0.5`, else
   `text`.

So `mixed` means: more than half of the non-empty cells agree on being numeric
or on being dates, but not all of them do. The column is *not* coerced and its
`sum` is withheld. This is the rule that stops a `1200.50` / `980` / `n/a`
column from being summed as if `n/a` were zero.

The warning threshold has two levels:

- at 90% or more numeric: *"Column X is N% numeric but K value(s) did not parse
  as numbers, so the column was kept as text. Check those cells before summing."*
- between 0% and 90% numeric: *"Column X is only N% numeric; kept as text."*

A column that has no numeric cells but whose values look like dates with an
ambiguous day/month order is `text` with the ambiguity warning instead.

`unparsed` in the JSON output is the number of non-empty cells that fit neither
the numeric nor the date grammar.

## 7. Statistics and verdicts

Per column:

| Field | Meaning |
| --- | --- |
| `non_empty` | cells with content |
| `nulls` | empty cells |
| `distinct` | distinct non-empty values, compared as text |
| `min`, `max` | numeric range, or earliest/latest date in ISO form; null for text |
| `sum` | numeric total; null unless the column is `numeric` |
| `unparsed` | cells that parse as neither number nor date |
| `sample` | first three non-empty values, as written |
| `verdict` | one of the strings below |

| Verdict | When |
| --- | --- |
| `clean numeric column; safe to sum` | numeric, no empty cells |
| `numeric with N empty cell(s); decide how to treat them before summing` | numeric with gaps |
| `constant numeric value; not useful as a measure` | numeric, one distinct value |
| `date-like in one unambiguous format` | date-like, no gaps |
| `date-like with N empty cell(s); one unambiguous format` | date-like with gaps |
| `K of N non-empty cell(s) do not fit the dominant type; review before summing` | mixed |
| `all values distinct; looks like an identifier` | text, no gaps, every value distinct |
| `constant text value` | text, one distinct value |
| `text with N empty cell(s) and M distinct value(s)` | text with gaps |
| `text with M distinct value(s); categorical candidate` | text, at most `max(2, non_empty/5)` distinct values |
| `text with M distinct value(s); not arithmetic` | any other text column |
| `empty column; drop it or fill it before use` | no non-empty cells (such columns are dropped from the report) |

## 8. What a verdict is not

A verdict describes the shape of a column, not its meaning. `order_id` holding
`O-1001` is text and looks like an identifier; a column of year numbers is
numeric; a column of product codes made only of digits is numeric and would be
summed to a meaningless total. The report tells you what the file contains so
you can decide whether that is what you expected.
