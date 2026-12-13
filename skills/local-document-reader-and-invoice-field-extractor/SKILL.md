---
name: local-document-reader-and-invoice-field-extractor
description: >-
  Read DOCX, PDF, TXT, JSON and CSV files locally and pull invoice fields
  (vendor, invoice number, date, currency, total, tax, tax rate, line items)
  with a per-field confidence score and the exact source line as evidence.
  Pure Python standard library: no install, no network, no API key, no
  document ever leaves the machine.
summary: Local document and invoice field extraction with per-field evidence
version: 1.0.0
tags:
  - document-processing
  - invoices
  - pdf
  - docx
  - data-extraction
  - finance
  - accounting
  - cli
keywords:
  - extract text from docx
  - extract text from pdf
  - read pdf without libraries
  - invoice field extraction
  - parse invoice total
  - csv column types
  - offline document parser
  - standard library only
use_cases:
  - Read the text out of a DOCX or PDF file without installing a PDF library
  - Pull vendor, invoice number, date, currency, total and tax out of invoice text
  - Find out whether a CSV column really holds numbers before summing it
  - Feed clean text into your own pipeline instead of paying per-page OCR
  - Audit a folder of invoices where the numbers must be traceable to a source line
support: GitHub issue on the public repository, or reply to the purchase email
---

# doc reader

Five small command line tools for reading documents and pulling the fields out
of invoices. Every tool is a single self-contained Python file that imports
nothing but the Python standard library. Nothing is installed, nothing is
uploaded, no API key is needed and no request is ever made over the network.

This matters if you handle invoices, receipts or contracts: the documents can
stay on the machine that runs the tool.

## What it does

| Script | What it does |
| --- | --- |
| `scripts/docsmith_read.py` | DOCX, TXT, MD, LOG, RST, JSON, CSV, TSV to text |
| `scripts/docsmith_read_pdf.py` | PDF text layer to text (no third-party library) |
| `scripts/docsmith_table.py` | delimited file to typed columns plus column statistics |
| `scripts/docsmith_invoice.py` | vendor, invoice number, date, currency |
| `scripts/docsmith_totals.py` | total, tax, tax rate, line item count |

The invoice tools work on plain text, so the usual flow is: read the document
with one of the read tools, then run the invoice tools over the text. That
keeps each step inspectable.

## Requirements

Python 3.8 or newer. Nothing else. There is no `pip install` step, no
virtualenv, no dependency file.

## Usage

### 1. Read a DOCX or a text file

```
python scripts/docsmith_read.py invoice.docx
```

Prints the paragraphs and the table cells as newline separated text. Add
`--json` to get an object with `format`, `chars`, `text` and `warnings` instead.

### 2. Read a PDF

```
python scripts/docsmith_read_pdf.py invoice.pdf --json > invoice.json
python scripts/docsmith_read_pdf.py invoice.pdf > invoice.txt
```

The tool decodes the PDF content streams itself and collects the text that the
document actually draws. It reports the number of pages as an approximation.

### 3. Pull the identity fields out of an invoice

```
python scripts/docsmith_invoice.py invoice.txt
```

```json
{
  "fields": {
    "vendor":     {"value": "ACME SUPPLIES LTD", "confidence": 0.5,
                   "evidence": "ACME SUPPLIES LTD",
                   "note": "no vendor label found; used the first non-label line"},
    "invoice_no": {"value": "INV-2024-0188", "confidence": 0.9,
                   "evidence": "Invoice Number: INV-2024-0188", "note": ""},
    "date":       {"value": "2024-03-15", "confidence": 0.95,
                   "evidence": "Invoice Date: 2024-03-15", "note": ""}
  },
  "needs_review": true,
  "warnings": ["currency was not found"]
}
```

Every field carries `evidence`: the exact line of the document it came from.
Nothing is invented. A field that is not in the document comes back with
`value: null` and a warning, so a missing value never looks like a found one.

### 4. Pull the money fields out of an invoice

```
python scripts/docsmith_totals.py invoice.txt
```

Returns `total`, `tax`, `tax_rate` and `line_items`. The total is taken from a
totalling label (`Total Due`, `Amount Due`, `Grand Total`, ...), never computed
by summing other numbers. If a tax rate is present but the tax amount is not,
the tool says so instead of multiplying, because it does not know the taxable
base.

### 5. Normalise a delimited file

```
python scripts/docsmith_table.py rows.csv --json
python scripts/docsmith_table.py rows.csv --csv-out cleaned.csv
```

It sniffs the delimiter (comma, tab, semicolon, pipe), cleans the header names,
drops columns that are entirely empty, and decides for each column whether it
holds numbers or text. A column that is only *mostly* numeric is deliberately
left as text, with a warning, so no value is silently rewritten. Statistics
per column: non-empty count, null count, distinct count, min, max, sum.

## Output and exit codes

Every script prints to stdout and writes warnings to stderr, so stdout stays
pipeable.

| Exit code | Meaning |
| --- | --- |
| 0 | success (possibly with warnings) |
| 3 | the file could not be read |
| 4 | the file type or content is not supported |

A non-zero exit code always comes with a plain English message on stderr and
never a Python traceback.

## Known limitations

Read these before you rely on the output. They are real constraints, not
caveats.

- **No OCR.** If a PDF is a scan, a photo or an image-only export, it has no
  text layer and this tool cannot read it. It says so instead of returning
  garbage. Run OCR (for example OCRmyPDF or Tesseract) first and pass the text.
- **No layout reconstruction.** `docsmith_read_pdf.py` reads the text
  operators in the order the content stream lists them. Multi-column pages and
  tables come out in reading order, not visual order. Word spacing is
  approximate.
- **No font mapping.** Text drawn with a custom font encoding may come out as
  the wrong characters or as nothing.
- **Encrypted PDFs are not decrypted.** The tool refuses them rather than
  producing partial output.
- **Legacy `.doc` is not supported.** Convert it to `.docx` first.
- **`confidence` is a rule-strength score, not a probability.** `0.9` means
  "matched an explicit label" and `0.5` means "fell back to a heuristic".
  It is not calibrated against a labelled test set and must not be read as
  "90% likely correct". Treat anything below `0.6` as needing a human check;
  that is exactly what `needs_review: true` flags.
- **The invoice rules are label driven and English first.** German, French and
  Spanish labels are recognised where they are unambiguous, but a document that
  uses neither a label nor a recognisable total line will come back empty.
- **Currency detection needs a code or a symbol.** A document that writes
  amounts without any currency indication returns `null`.
- **Line item counting is a row count.** It counts non-empty rows between the
  item header and the first totalling line. It does not parse quantities or
  unit prices.

## Why the evidence field is the point

Extraction tools usually give you a number and no way to check it. Here every
value comes with the source line and a score, and every step is a separate
readable file you can inspect, so a wrong value is cheap to find and cheap to
explain to whoever audits the books.

## Files

```
SKILL.md
scripts/docsmith_read.py
scripts/docsmith_read_pdf.py
scripts/docsmith_table.py
scripts/docsmith_invoice.py
scripts/docsmith_totals.py
references/confidence.md
references/supported-formats.md
```
