# What each pattern catches, and what it deliberately leaves alone

The tool is built to be *narrow*. A redactor that replaces every long number is
useless, because the output no longer means anything and the reader cannot tell
what was removed. Every category below therefore has a shape rule and, where the
format has one, a checksum. If the checksum does not hold, the text is left
exactly as it was.

## The categories

| Category | What is caught | What is deliberately left alone |
| --- | --- | --- |
| `EMAIL` | one `@`, a dotted domain, a 2-24 letter final label: `jane.doe@example.com`; addresses inside a URL or a query string | anything without a dot in the domain, an address broken across a line |
| `PHONE` | `+` prefixed international numbers with 7-15 digits; mainland mobile numbers `1[3-9]` plus 9 digits; national numbers written in three separated groups with 7-11 digits | bare digit runs of any length, `555-1234` (two groups), `8812`, order and invoice numbers, dates |
| `CARD` | 13-19 digits, optionally separated by single spaces or dashes, **only when the Luhn checksum passes** | card-shaped values that fail Luhn, 20+ digit runs, any number of digits with no separators that fails Luhn |
| `IPV4` | four dot-separated octets, each 0-255, parsed by `ipaddress` | `999.1.1.1`, `1.2.3.4.5`, version strings, `12,345.67` |
| `IPV6` | values with two or more colons that `ipaddress` accepts, including `::` shorthand and IPv4-mapped forms | MAC addresses (six groups, not an address), times such as `09:14:02`, `std::vector` |
| `CN_ID` | 18 characters, ISO 7064 MOD 11-2 check character correct, and the eight-digit birth date a real calendar date | 18-digit runs whose check character or birth date does not add up, the 15-digit legacy form |
| `IBAN` | two letters, two check digits, 11-30 alphanumerics, **MOD 97-10 must equal 1** | country-and-digits look-alikes that fail the checksum, short order codes |
| `SSN` | `NNN-NN-NNNN` with a real area (not `000`, not `666`, not in the `9xx` range), a non-`00` group and a non-`0000` serial | `000-01-1234` and other impossible shapes, nine bare digits |
| `AUTH` | a 16+ character run of URL-safe base64url characters after `Bearer`, `Basic`, or one of the parameter names `key`, `api[_.-]?key`, `access[_.-]?key`, `auth[_.-]?key`, `sig`, `signature`, `credential` (also as a `name: value` header form); a three-part `eyJ...` JWT; a `sk-`, `pk-`, `rk-` or `xox[bap]-` prefixed key | a credential shorter than 16 characters, a bare random string with no marker, a vendor prefix that is not in the list |

## Why the checksums are load-bearing

Three categories are decided by arithmetic, not by shape:

- **`CARD`** uses the Luhn checksum. Roughly one card-shaped number in ten passes
  by accident, but nine in ten made-up or mistyped numbers do not. A support log
  that contains `9999 8888 7777 6669` is left intact; the same digits with the
  check digit corrected are replaced. This is deliberate: a customer's order
  number that happens to be 16 digits long is far more common than a real card
  number that fails Luhn.
- **`CN_ID`** uses ISO 7064 MOD 11-2 over the first seventeen digits and then
  checks that the embedded birth date is a real date. A fabricated 18-digit
  number almost always fails one or the other.
- **`IBAN`** uses MOD 97-10, which is the same check the banks use. Random
  uppercase alphanumerics fail it immediately, so order codes survive.

`IPV4`, `IPV6`, `SSN` and `PHONE` are shape-and-range rules. `PHONE` is the
strictest: it never treats a bare run of digits as a phone number, because doing
so would eat invoice numbers, timestamps and identifiers.

## A worked near-miss: the digit runs that must survive

This file was run through the tool. Every line below looks sensitive to a human
reading quickly, and every line is unchanged. This is the captured output, not an
illustration:

```
$ python scripts/redact.py near-miss.txt --report
account      12345678901234567890
card         9999 8888 7777 6669
ref          ORDER-2026-0001234567
phone        555-1234
short id     8812
ip           999.1.1.1
version      1.2.3.4.5
mac          00:1a:2b:3c:4d:5e
date         2026-12-11
amount       12,345.67
sku          AB12CD34EF56

near-miss.txt: 0 redaction(s)
  the matched text is not printed here, only its category and position
```

Exit code 0. Take each line apart:

- `12345678901234567890` is 20 digits. A card number is 13-19 digits and a phone
  number is 7-15, so a 20-digit run matches neither shape rule.
- `9999 8888 7777 6669` is card-shaped, is 16 digits, and fails Luhn by one. It
  stays. Change the last digit to `6668` and it is redacted, which is the whole
  point of the checksum.
- `ORDER-2026-0001234567` mixes letters and digits; no category claims it.
- `555-1234` has two groups, not three, so it is not a grouped national number.
- `999.1.1.1` is four octets but the first is 256 or more, so `ipaddress`
  rejects it.
- `1.2.3.4.5` is five parts, so the IPv4 pattern cannot match a prefix of it.
- `00:1a:2b:3c:4d:5e` has six groups. An IPv6 address needs two or more colons
  **and** has to parse; six colon-separated hex groups do not.
- `2026-12-11` and `12,345.67` are two-group and comma forms the phone pattern
  never considers.
- `AB12CD34EF56` looks like an IBAN prefix but is 12 characters and fails the
  MOD 97 check.

## Where this tool is likely to under-redact

- A phone number written as one bare run with no `+` and no separators
  (`13800138000`, `02079460958`) is not caught unless it is a mainland mobile
  number in the `1[3-9]xxxxxxxxx` form.
- An IBAN with spaces or lowercase letters is not caught; the check is on the
  compact uppercase form.
- A credential that appears with no marker at all, or behind a parameter name
  that is not in the list above, is not caught.
- Names, street addresses, dates of birth and account numbers are not categories
  at all. This is a pattern scrubber, not a named-entity recogniser.

## Where this tool is likely to over-redact

- Any 16-digit value that happens to satisfy Luhn, including some real order
  numbers, is replaced as `CARD`.
- A long hex or base64url value after `key=`, `sig=` or `signature=` is replaced
  as `AUTH` even when it is a cache key or an integrity digest.
- Use `--skip` to keep a category, and `--report` to see exactly what was
  claimed before you send the text anywhere.
