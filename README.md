# docsmith-skills

Four small, offline command line tools that read documents, check data types,
reconcile two versions of a table, and redact personal data. They are packaged
as **agent skills**: each one is a folder with a `SKILL.md` that an AI agent
loads on demand, plus the scripts it runs and the reference documents that
explain the rules.

Every tool is a single self-contained Python file that imports **nothing but the
Python standard library**. There is no `pip install`, no virtualenv, no
dependency file, no service and no background process. Nothing is uploaded, no
network request is ever made, and no API key or credential is needed. The file
you point a tool at stays on the machine that runs it.

That matters when the file is an invoice, a bank export, a customer list or a
support transcript. Comparing it, or reading it, is exactly the moment when the
data must not travel.

```
skills/
  local-document-reader-and-invoice-field-extractor/     read documents, pull invoice fields
  csv-column-type-checker/                               check what a CSV column really holds
  dataset-reconciler/                                    find what really changed between two tables
  checksum-verified-pii-redactor-for-logs-and-transcripts/  take personal data out of a log
```

Each skill folder is self-contained and can be copied into an agent's own
skills directory on its own.

---

## Requirements

Python 3.8 or newer. That is the whole list.

## Install

```bash
git clone https://github.com/oleenwang/docsmith-skills.git
cd docsmith-skills
```

Nothing else to install. If you want one skill and not the others, copy its
folder out of `skills/` and you are done.

---

## The four skills

### 1. Local Document Reader and Invoice Field Extractor — $7

Read DOCX, PDF, TXT, JSON and CSV files locally, and pull the fields out of an
invoice: vendor, invoice number, date, currency, total, tax, tax rate and line
item count. Every field comes back with a per-field confidence score **and the
exact source line it came from**, so a wrong number is cheap to find and cheap
to explain to whoever audits the books.

**What it is for.** An agent that has to answer "what is the total on this
invoice?" or "pull the vendor and the invoice number out of this folder of PDFs"
without sending the documents to an extraction API.

```bash
# read a document into text
python skills/local-document-reader-and-invoice-field-extractor/scripts/docsmith_read.py invoice.docx
python skills/local-document-reader-and-invoice-field-extractor/scripts/docsmith_read_pdf.py invoice.pdf --json > invoice.json

# pull the identity fields out of an invoice
python skills/local-document-reader-and-invoice-field-extractor/scripts/docsmith_invoice.py examples/invoice.txt
```

```json
{
  "fields": {
    "invoice_no": {"value": "INV-2024-0188", "confidence": 0.9,
                   "evidence": "Invoice Number: INV-2024-0188", "note": "matched an explicit invoice number label"},
    "date":       {"value": "2024-03-15", "confidence": 0.95,
                   "evidence": "Invoice Date: 2024-03-15", "note": ""},
    "currency":   {"value": "USD", "confidence": 0.95,
                   "evidence": "explicit code USD", "note": ""}
  },
  "needs_review": true,
  "warnings": []
}
```

```bash
# pull the money fields out, and normalise a delimited file
python skills/local-document-reader-and-invoice-field-extractor/scripts/docsmith_totals.py examples/invoice.txt
python skills/local-document-reader-and-invoice-field-extractor/scripts/docsmith_table.py examples/sales.csv --json
```

**No OCR.** A scanned or image-only PDF has no text layer and the tool says so
instead of returning garbage. The full list of constraints is in the skill's
`## Known limitations` section.

**Buy it:** <https://www.agensi.io/skills/local-document-reader-and-invoice-field-extractor> — $7

---

### 2. CSV Column Type Checker — $5

Find out what a delimited file's columns **actually** hold before you compute
with them. The tool sniffs the delimiter, cleans the header names, drops
all-empty columns, and classifies every column as `numeric`, `date-like`, `text`
or `mixed`, with per-column counts, distinct values, min, max, sum and a
plain-English verdict.

**What it is for.** Finding out why a total is wrong before it reaches a
spreadsheet. A column that is only *mostly* numeric stays text with a warning
instead of being silently coerced, and the sum for it is withheld, so the bad
cell cannot disappear into a number.

```bash
python skills/csv-column-type-checker/scripts/table_inspect.py \
    skills/csv-column-type-checker/references/sample-sales.csv
```

```
columns: Order ID, Order Date, Region, Amount, Discount, Notes
rows: 5   delimiter: ';'   encoding: utf-8
  - Order ID: text  non_empty=5 nulls=0 distinct=5 min=- max=- sum=-
      verdict: all values distinct; looks like an identifier
  - Amount: mixed  non_empty=5 nulls=0 distinct=5 min=- max=- sum=-
      verdict: 1 of 5 non-empty cell(s) do not fit the dominant type; review before summing
  - Discount: numeric  non_empty=5 nulls=0 distinct=3 min=0 max=0.1 sum=0.25
      verdict: clean numeric column; safe to sum
```

The `Amount` block is the point: four of five values are numbers, one is `n/a`.

Gate a pipeline on the types you expect. Exit code 0 means every requirement
held, exit code 1 means the next step must not run:

```bash
python skills/csv-column-type-checker/scripts/table_gate.py \
    skills/csv-column-type-checker/references/sample-sales.csv \
    --require "Discount=numeric" --require "Order Date=date"
```

**Buy it:** <https://www.agensi.io/skills/csv-column-type-checker> — $5

---

### 3. Dataset Reconciler — $5

Find what really changed between two versions of the same table. It loads two
delimited files, picks a key column, and reports the rows only in the old file,
the rows only in the new file, and the rows present in both where a field
genuinely changed, with the old and the new value per field.

Column order, header capitalisation, quoting, trailing whitespace, CRLF line
endings, decimal commas and thousands separators are normalised **before** the
comparison, and the differences that were only formatting are counted
separately instead of being reported as changes.

**What it is for.** Reconciling a bank export against a ledger export, or
proving that a re-export only reformatted its numbers and changed nothing real.

```bash
python skills/dataset-reconciler/scripts/reconcile.py \
    skills/dataset-reconciler/references/sample-old.csv \
    skills/dataset-reconciler/references/sample-new.csv
```

```
RESULT: DIFFERENT
  only in old : 1
  only in new : 1
  changed     : 2  (2 field(s))
  unchanged   : 2
  formatting-only differences ignored: 2

CHANGED (2)
  E-1002
      Counterparty: 'Café Rouge' -> 'Cafe Rouge'
  E-1005
      Amount: '310.20' -> '320.20'

FORMATTING ONLY - same value, not counted as a change (2)
  E-1001  Amount: '1200.50' vs '1.200,50'  [number]
  E-1004  Value Date: '2024-10-05' vs '5 Oct 2024'  [date]
```

Exit code 0 means the two files agree, so a nightly job can fail when they do
not. The JSON report renders as a Markdown diff for a ticket:

```bash
python skills/dataset-reconciler/scripts/reconcile.py old.csv new.csv --json > report.json
python skills/dataset-reconciler/scripts/reconcile_report.py report.json > diff.md
```

**Buy it:** <https://www.agensi.io/skills/dataset-reconciler> — $5

---

### 4. Checksum-Verified PII Redactor for Logs and Transcripts — $5

Take the personal data out of a log, a support transcript or a document before
you send it to anybody. It redacts email addresses, phone numbers, card
numbers, IP addresses, mainland China identity numbers, IBANs, US tax ids and
dense credentials, in a `label`, `mask` or stable `pseudonym` style.

**What it is for.** Sending a production log to a vendor without handing them
your customers' email addresses and card numbers.

The part that makes it different from a find-and-replace is that the risky
categories are **checksum-verified**. A card-shaped number is redacted only when
the Luhn checksum passes; an IBAN only when MOD 97 holds; a mainland China
identity number only when its ISO 7064 MOD 11-2 check character and its
embedded birth date both check out. So `9999 8888 7777 6669` and
`ORDER-2026-0001234567` come out the other side untouched, and the sentence you
sent still reads like a sentence.

```bash
python skills/checksum-verified-pii-redactor-for-logs-and-transcripts/scripts/redact.py \
    skills/checksum-verified-pii-redactor-for-logs-and-transcripts/references/sample-support-log.txt \
    --report
```

```
customer     [EMAIL]
callback     [PHONE]  in the 555-01xx range reserved for fiction
card on file [CARD]  synthetic 9999 issuer range
previous card 9999 8888 7777 6669  same shape, fails the checksum, must survive
identity     [CN_ID]
route id     ORDER-2026-0001234567  must survive
```

The report gives a per-category count and an offset list and **never prints the
removed value**. Exit code 1 means at least one redaction was made, so a build
step that must not publish raw text can fail on it.

```bash
python skills/checksum-verified-pii-redactor-for-logs-and-transcripts/scripts/redact.py log.txt --style pseudonym --map restore-map.jsonl
python skills/checksum-verified-pii-redactor-for-logs-and-transcripts/scripts/redact.py --list-categories
```

**Buy it:** <https://www.agensi.io/skills/checksum-verified-pii-redactor-for-logs-and-transcripts> — $5

---

## Buying them

All four skills are also sold as **paid skills on Agensi**, the agent skill
marketplace, as a one-off purchase:

| Skill | Price | Agensi |
| --- | --- | --- |
| Local Document Reader and Invoice Field Extractor | $7 | <https://www.agensi.io/skills/local-document-reader-and-invoice-field-extractor> |
| CSV Column Type Checker | $5 | <https://www.agensi.io/skills/csv-column-type-checker> |
| Dataset Reconciler | $5 | <https://www.agensi.io/skills/dataset-reconciler> |
| Checksum-Verified PII Redactor for Logs and Transcripts | $5 | <https://www.agensi.io/skills/checksum-verified-pii-redactor-for-logs-and-transcripts> |

**What the paid version gives you on top of this repository.** The same working
code, delivered as a ready-to-install packaged ZIP, together with the test
suite and the ongoing updates to each skill. The code in this repository is
MIT licensed and free to use, modify and redistribute; paying on Agensi buys
the packaged delivery, the test suite and the updates.

If you are just going to read a couple of invoices or audit one CSV, clone this
repository and you are done. If you want the packaged ZIP and the updates that
follow, buy the skill on Agensi.

---

## Using a skill with an agent

Every skill folder contains a `SKILL.md` with a YAML frontmatter block
(`name`, `description`, `summary`, `version`, `tags`, `keywords`, `use_cases`,
`support`) followed by the instructions and reference material.

Copy the folder you want into your agent's skills directory, for example:

```
~/.claude/skills/csv-column-type-checker/
```

or point the agent at it directly. The `description` frontmatter field is what
an agent matches against a request, so it is written to say what the skill is
for, not what it is called.

---

## Tests

The PII redactor ships with a full test harness that runs the shipped script
as a subprocess against fixtures and asserts on the bytes that come back.
Nothing is mocked and no assertion is skipped:

```bash
python tests/test_redact.py
```

It covers 24 groups of assertions, including the checksum near-misses (values
that look like a card number but must survive), the restore-map safety rules
and the "the report never echoes a matched value" rule. All fixture values are
synthetic: the card numbers use the impossible `9999` issuer range, the identity
number uses the unused area code `990000`, the IBAN uses the non-existent
country code `ZZ`, and the hosts are in the documentation address blocks.

The harness lives next to the package rather than inside it, on purpose: it
contains credential-shaped fixtures, and shipping strings that look like live
credentials inside a package is exactly what a security review flags.

---

## Repository layout

```
README.md                                        this file
LICENSE                                          MIT
examples/                                        synthetic inputs used by the README commands
skills/<slug>/SKILL.md                           the skill: frontmatter, instructions, limitations
skills/<slug>/scripts/*.py                       the tools themselves
skills/<slug>/references/*.md                    the rules, in detail
skills/<slug>/references/*.csv|.txt              sample inputs
tests/test_redact.py                             the PII redactor test harness
tests/pii_samples.json                           the captured runs the harness compares against
```

## Known limitations

These are real constraints of the tools, not disclaimers. Each skill's
`SKILL.md` carries the full list; the short version is here.

- **No OCR.** A scanned or image-only PDF has no text layer and cannot be read.
- **No Excel binary support.** `.xlsx` and `.xls` are not read anywhere. Export
  to CSV or TSV first, and check what the export did to dates and numbers.
- **No network, no streaming.** Every tool reads the whole file into memory and
  never makes a request. A multi-gigabyte file needs to be split or sampled
  first.
- **Confidence is a rule-strength score, not a probability.** `0.9` means
  "matched an explicit label"; it is not calibrated and must not be read as
  "90% likely correct". Treat anything below `0.6` as needing a human check.
- **Type inference is strict, not majority rule.** One non-numeric cell in a
  thousand keeps the whole column as text. That is deliberate, but a single
  typo hides the numeric statistics of an otherwise numeric column.
- **Numbers are binary floating point.** The sums are rounded to hide
  representation noise; they are not decimal arithmetic. For money that must
  balance to the cent, compute in a decimal type after the type check.
- **Ambiguous input is refused, not guessed.** `03/04/2024` is left as text
  because either reading could be right, and `1,500` is left alone unless you
  pass `--thousands`.
- **The redactor is pattern matching, not named-entity recognition.** Names,
  street addresses, dates of birth and job titles are not categories and are
  not redacted. A transcript can be redacted by the tool and still identify
  somebody.
- **The redactor's checksums cut both ways.** A real card number with a
  transposed digit fails Luhn and is left in the text, and any 16-digit value
  that happens to satisfy Luhn is redacted as a card. Passing a scan is not
  proof of compliance.
- **A credential needs a marker.** A random dense string with no `Bearer`,
  `Basic`, `key=`, `sig=`, `eyJ...` or `sk-`/`pk-` marker is not redacted.

## License

MIT. See [LICENSE](LICENSE).
