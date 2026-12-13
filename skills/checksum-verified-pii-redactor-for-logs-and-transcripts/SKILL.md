---
name: checksum-verified-pii-redactor-for-logs-and-transcripts
description: >-
  Take the personal data out of a log, a support transcript or a document before
  you send it to anybody. One standard-library Python file redacts email
  addresses, phone numbers, card numbers, IP addresses, mainland China identity
  numbers, IBANs, US tax ids and dense credentials, in a label, mask or stable
  pseudonym style. Card numbers are only redacted when the Luhn checksum
  passes, IBANs only when MOD 97 holds and identity numbers only when MOD 11-2
  holds, so invoice numbers, order references and other digit runs survive and
  the text still means something. Reports a per-category count and an offset
  list that never prints the removed value, and can write a pseudonym map so the
  redaction can be undone. No install, no network, no account, nothing uploaded.
summary: Offline text redaction with checksum-verified card, IBAN and identity number detection
version: 1.0.0
tags:
  - privacy
  - pii
  - redaction
  - logs
  - compliance
  - gdpr
  - cli
keywords:
  - pii redactor
  - redact a log before sharing it
  - scrub a support transcript
  - remove email and phone from text
  - mask personal data offline
  - luhn card number check
  - iban mod 97 validation
  - pseudonymize text and restore it
  - gdpr log redaction
  - standard library only, no upload
use_cases:
  - Send a support transcript to a vendor with every customer email, phone number and card number replaced
  - Redact a production log before attaching it to a bug report or a ticket
  - Replace personal data with stable pseudonyms so a conversation stays readable, and keep a map to restore it later
  - Prove what was removed with a per-category count and an offset list that never prints the removed value
  - Gate a release pipeline so a log containing personal data fails the build instead of being committed
support: Reply to the purchase email; a correctness or security issue gets a patched version
---

# Checksum-Verified PII Redactor for Logs and Transcripts

One command line tool for the moment when you have to hand a file to somebody
outside your organisation and the file has other people's details in it. It
reads one text file, replaces the personal data it can recognise, and writes the
result to standard output or to the one path you name. It holds no service, no
account, no configuration file and no state, and it never makes a network call.

The part that makes it different from a find-and-replace is that the risky
categories are **checksum-verified**. A card-shaped number is redacted only when
the Luhn checksum passes; an IBAN only when MOD 97 holds; a mainland China
identity number only when its ISO 7064 MOD 11-2 check character and its embedded
birth date both check out. So `9999 8888 7777 6669` and `ORDER-2026-0001234567`
come out the other side untouched, and the sentence you sent still reads like a
sentence.

## What it does

| Category | Caught | Decided by |
| --- | --- | --- |
| `EMAIL` | `jane.doe@example.com`, including inside a URL or query string | shape |
| `PHONE` | `+1 555 0100`, `+86 138 0013 8000`, `(555) 123-4567`, `020 7946 0958` | shape plus a 7-15 digit count |
| `CARD` | 13-19 digits, optionally separated by spaces or dashes | **Luhn checksum** |
| `IPV4` | `192.0.2.44` | parsed, every octet 0-255 |
| `IPV6` | `2001:db8::42`, `::1`, IPv4-mapped forms | parsed with `ipaddress` |
| `CN_ID` | 18 characters | **ISO 7064 MOD 11-2** plus a real birth date |
| `IBAN` | two letters, two digits, 11-30 alphanumerics | **MOD 97-10 equals 1** |
| `SSN` | `555-01-1234` | shape plus the real area ranges |
| `AUTH` | a 16+ character base64url run after `Bearer`, `Basic` or a parameter name such as `key`, `api[_.-]?key`, `access[_.-]?key`, `sig`; three-part `eyJ...` JWTs; `sk-`/`pk-`/`rk-` prefixed keys | marker plus length |

Names, street addresses, dates of birth and free-form account numbers are not
categories. `references/patterns.md` has the full table of what each rule does
and does not catch, plus a captured run over a file of near-misses that must all
survive.

## Requirements

Python 3.8 or newer. Nothing else: no `pip install`, no virtualenv, no
dependency file. The whole tool is one file that imports only the standard
library. The text is read from disk into memory, so there is no streaming mode.

## Usage

### 1. Redact, keeping a label where the value was

```
python scripts/redact.py support-log.txt > support-log-for-vendor.txt
```

Every match becomes `[EMAIL]`, `[PHONE]`, `[CARD]` and so on. `--out PATH` writes
the same text to a file instead; the tool refuses to write over its own input.

### 2. Choose the replacement style

```
python scripts/redact.py log.txt --style mask
python scripts/redact.py log.txt --style pseudonym --map restore-map.jsonl
```

- `label` (default) writes `[EMAIL]`. It says what was removed and keeps the
  line readable. The original is gone for good.
- `mask` writes `***`. Nothing about the category survives.
- `pseudonym` writes `EMAIL_1`, `EMAIL_2`. The same value always gets the same
  pseudonym within one run, so a conversation still reads as one between the
  same two parties. It cannot be undone unless you also pass `--map`.

`--map PATH` writes one JSON line per pseudonym holding the original value.
**That file is exactly as sensitive as the input.** Anyone who has it can undo
the redaction. Keep it out of the folder you hand over, and delete it when you no
longer need to restore the text. The tool prints this warning every time it
writes one, refuses to overwrite an existing map without `--force`, and refuses
`--map` at all without `--style pseudonym` (a label cannot be turned back).

### 3. See what was removed, without seeing it

```
python scripts/redact.py support-log.txt --report
```

The counts and the offset list go to standard error, so standard output stays a
clean pipe of redacted text. The report is a total, then one line per category
that matched, then one line per match holding the line number and the character
span. The full report from a real run is in the example below.

The report never prints a matched value, not even truncated. The text argument is
the only thing the report can echo, and the tool rewrites the report if a matched
value somehow appears in it.

### 4. Leave a category alone

```
python scripts/redact.py log.txt --skip PHONE,CARD
python scripts/redact.py --list-categories
```

Use this when you know a category is not personal data in your file, for example
order numbers that happen to satisfy Luhn. `--list-categories` prints the nine
names and exits 0.

### 5. Gate a pipeline

Exit code 1 means "at least one redaction was made", so a step that must not
publish raw text can be written as:

```
python scripts/redact.py build.log --report --out build-redacted.log
```

Exit 0 means nothing matched. Either way the redacted file is written, so the
step can publish `build-redacted.log` and fail separately if exit code 1 is not
acceptable.

## Example, captured from a real run

Input, `references/sample-support-log.txt` (every value in it is synthetic: the
card numbers use the impossible `9999` issuer range, the identity number uses the
unused area code `990000` with a `1900-01-01` birth date, the IBAN uses the
non-existent country code `ZZ`, the phones are in fiction ranges and the hosts are
in the documentation address blocks):

```
2026-12-11T09:14:02Z support  ticket 8812 opened
customer     jane.doe@example.com
callback     +1 555 0100  in the 555-01xx range reserved for fiction
mobile       +86 138 0013 8000
card on file 9999 8888 7777 6668  synthetic 9999 issuer range
previous card 9999 8888 7777 6669  same shape, fails the checksum, must survive
identity     990000190001010016
payout       ZZ8212345678901234567890
tax id       555-01-1234
server       192.0.2.44 and 198.51.100.7 and 2001:db8::42
route id     ORDER-2026-0001234567  must survive
short phone  555-1234  too short, must survive
authorization  [credential stripped before this file was written]
reset link   portal.example.com/reset?user=jane.doe@example.com&expires=3600
closing note ticket closed by agent 44
```

```
$ python scripts/redact.py references/sample-support-log.txt --report
2026-12-11T09:14:02Z support  ticket 8812 opened
customer     [EMAIL]
callback     [PHONE]  in the 555-01xx range reserved for fiction
mobile       [PHONE]
card on file [CARD]  synthetic 9999 issuer range
previous card 9999 8888 7777 6669  same shape, fails the checksum, must survive
identity     [CN_ID]
payout       [IBAN]
tax id       [SSN]
server       [IPV4] and [IPV4] and [IPV6]
route id     ORDER-2026-0001234567  must survive
short phone  555-1234  too short, must survive
authorization  [credential stripped before this file was written]
reset link   portal.example.com/reset?user=[EMAIL]&expires=3600
closing note ticket closed by agent 44
references/sample-support-log.txt: 11 redaction(s)
  EMAIL  2
  IBAN   1
  CN_ID  1
  CARD   1
  SSN    1
  IPV6   1
  IPV4   2
  PHONE  2
  offsets (line number, then character start-end, end exclusive):
    EMAIL  line 2  char 62-82
    PHONE  line 3  char 96-107
    PHONE  line 4  char 165-182
    CARD   line 5  char 196-215
    CN_ID  line 7  char 338-356
    IBAN   line 8  char 370-394
    SSN    line 9  char 408-419
    IPV4   line 10  char 433-443
    IPV4   line 10  char 448-460
    IPV6   line 10  char 465-477
    EMAIL  line 14  char 683-703
  the matched text is not printed here, only its category and position
```

Exit code 1. The redacted text went to standard output, the report to standard
error, so the two never mix in a pipe.

The lines worth reading twice are the two that did **not** change.
`9999 8888 7777 6669` is card-shaped and 16 digits long, and it survives because
it fails Luhn by one digit; change the last digit to `6668` and it is redacted.
`555-1234` survives because a grouped national number needs three groups and 7 to
11 digits. `ORDER-2026-0001234567` survives because no category claims a value
that mixes letters and digits.

Same input, `--style mask`, exit code 1:

```
$ python scripts/redact.py references/sample-support-log.txt --style mask
2026-12-11T09:14:02Z support  ticket 8812 opened
customer     ***
callback     ***  in the 555-01xx range reserved for fiction
mobile       ***
card on file ***  synthetic 9999 issuer range
previous card 9999 8888 7777 6669  same shape, fails the checksum, must survive
identity     ***
payout       ***
tax id       ***
server       *** and *** and ***
route id     ORDER-2026-0001234567  must survive
short phone  555-1234  too short, must survive
authorization  [credential stripped before this file was written]
reset link   portal.example.com/reset?user=***&expires=3600
closing note ticket closed by agent 44
```

The pseudonym run and the real restore map it writes are in
`references/sample-run.md`.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | nothing matched; the output is byte-identical to the input |
| 1 | at least one redaction was made |
| 2 | usage error: unknown style or category, `--map` without a pseudonym style, or an output path that would overwrite the input |
| 3 | the input could not be read (missing, unreadable, or not text) or an output path could not be written |

A non-zero exit code always comes with a plain English message on standard error
and never a Python traceback.

## Known limitations

Read these before you rely on the output. They are real constraints, not hedging.

- **This is pattern matching, not named-entity recognition.** Names, street
  addresses, dates of birth, job titles, account numbers and anything that is
  personal only because of context are not categories and will not be redacted. A
  transcript can be redacted by this tool and still identify somebody.
- **The checksums are deliberate and they cut both ways.** A real card number
  with a transposed digit fails Luhn and is left in the text. Any 16-digit value
  that happens to satisfy Luhn, including an order number, is replaced as `CARD`.
  The same applies to IBANs (a typo makes it invisible) and to mainland China
  identity numbers (the 15-digit legacy form is not detected at all).
- **A credential needs a marker.** Dense credentials are found after `Bearer`,
  `Basic`, `key=`, an `api`- or `access`-prefixed parameter name, `sig=`,
  `signature=`, a three-part `eyJ...` JWT, or an `sk-`/`pk-`/`rk-`/`xox[bap]-`
  prefix. A random string with no marker, a credential behind a parameter name
  not in that list, or a vendor prefix that is not in that list is **not**
  redacted.
- **A phone number needs a shape.** Mainland mobile numbers and `+`-prefixed
  international numbers are caught. A national number written as one bare run
  with no separators is not, and neither is a number written with two groups.
- **Only two encodings are read.** UTF-8 (with or without BOM) is tried first,
  then cp1252. A file containing a NUL byte is refused as binary with exit code
  3. Convert UTF-16 and other encodings first.
- **Text only, one file at a time.** PDFs, images, Office documents, archives and
  multi-file trees are not read. One invocation handles one file; there is no
  directory walk.
- **The whole file is read into memory.** There is no streaming mode. Split or
  sample a multi-gigabyte file first.
- **Offsets are character positions, not byte positions,** counted in the decoded
  text from 0, with an exclusive end. In a file that is not UTF-8 the two
  disagree.
- **`--report` counts occurrences, not distinct values.** Five mentions of one
  address are five redactions.
- **Only the pseudonym style is reversible.** With `--style label` or
  `--style mask` the original value is replaced and the tool keeps nothing, so
  the redaction cannot be undone even by you. Use `--style pseudonym --map` when
  you may need to restore the text, and remember that the map file is as
  sensitive as the original.
- **A pseudonym is stable only inside one run.** Two separate runs over two
  halves of a log will not agree on which address is `EMAIL_1`.
- **The restore map is a liability.** It is written in clear text by design,
  because that is what makes restoration possible. Anyone who reads it can read
  the original values.
- **Passing a scan is not proof of compliance.** The tool removes what it
  recognises and reports what it did. Whether the output is safe to disclose is a
  judgement about your document and your obligations, and it stays yours.

## Files

```
SKILL.md
scripts/redact.py
references/patterns.md
references/sample-run.md
references/sample-support-log.txt
references/sample-clean-note.txt
```

The test harness that produced the output above is deliberately **not** in the
package: it contains credential-shaped fixtures, and shipping strings that look
like live credentials inside a marketplace package is exactly what a security
review flags. It lives in the repository next to the package and covers 24 groups
of assertions, including the checksum near-misses, the map safety rules and the
"the report never echoes a matched value" rule.
