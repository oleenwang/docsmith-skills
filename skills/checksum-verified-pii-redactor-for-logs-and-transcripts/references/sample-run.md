# Captured sample runs

Every byte below came from a real run of `scripts/redact.py` in this package on
`references/sample-support-log.txt`. Nothing here was typed by hand. The sample
input contains only synthetic values: the card numbers use the impossible `9999`
issuer range, the identity number uses the unused area code `990000` with a
`1900-01-01` birth date, the IBAN uses the non-existent country code `ZZ`, the
phone numbers are in the ranges reserved for fiction, and the hosts are in the
documentation address blocks.

## Input

`references/sample-support-log.txt`:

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

## Default run with a report

Run from the package directory:

```
python scripts/redact.py references/sample-support-log.txt --report
```

Exit code: 1 (something was redacted)

stdout (the redacted text, ready to send):

```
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
```

stderr (the report; no matched value appears in it):

```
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

The two lines that matter most are the ones that did **not** change:
`9999 8888 7777 6669` is card-shaped and fails Luhn, and `555-1234` is too short
to be a grouped national number.

## Mask style

```
python scripts/redact.py references/sample-support-log.txt --style mask
```

Exit code: 1

```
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

## Pseudonym style with a restore map

```
python scripts/redact.py references/sample-support-log.txt --style pseudonym --map restore-map.jsonl
```

Exit code: 1

stdout:

```
2026-12-11T09:14:02Z support  ticket 8812 opened
customer     EMAIL_1
callback     PHONE_1  in the 555-01xx range reserved for fiction
mobile       PHONE_2
card on file CARD_1  synthetic 9999 issuer range
previous card 9999 8888 7777 6669  same shape, fails the checksum, must survive
identity     CN_ID_1
payout       IBAN_1
tax id       SSN_1
server       IPV4_1 and IPV4_2 and IPV6_1
route id     ORDER-2026-0001234567  must survive
short phone  555-1234  too short, must survive
authorization  [credential stripped before this file was written]
reset link   portal.example.com/reset?user=EMAIL_1&expires=3600
closing note ticket closed by agent 44
```

Note that the same address on two lines keeps the same pseudonym (`EMAIL_1`), so
the text still reads as a conversation between the same two parties.

stderr:

```
redact: warning: restore-map.jsonl: this file holds the original values in clear text. Treat it exactly like the input: keep it out of the folder you hand over, and delete it once you no longer need to turn the redacted text back into the original.
```

`restore-map.jsonl` (this is the restart key: anyone holding it can undo the
redaction, so it is exactly as sensitive as the input):

```
{"pseudonym": "CARD_1", "category": "CARD", "value": "9999 8888 7777 6668"}
{"pseudonym": "CN_ID_1", "category": "CN_ID", "value": "990000190001010016"}
{"pseudonym": "EMAIL_1", "category": "EMAIL", "value": "jane.doe@example.com"}
{"pseudonym": "IBAN_1", "category": "IBAN", "value": "ZZ8212345678901234567890"}
{"pseudonym": "IPV4_1", "category": "IPV4", "value": "192.0.2.44"}
{"pseudonym": "IPV4_2", "category": "IPV4", "value": "198.51.100.7"}
{"pseudonym": "IPV6_1", "category": "IPV6", "value": "2001:db8::42"}
{"pseudonym": "PHONE_1", "category": "PHONE", "value": "+1 555 0100"}
{"pseudonym": "PHONE_2", "category": "PHONE", "value": "+86 138 0013 8000"}
{"pseudonym": "SSN_1", "category": "SSN", "value": "555-01-1234"}
```

## A clean note exits 0

```
python scripts/redact.py references/sample-clean-note.txt
```

Exit code: 0

```
2026-12-11T10:02:00Z deploy finished, 44 checks green, no customer data in this note.
```

## Category names

```
python scripts/redact.py --list-categories
```

```
EMAIL
AUTH
IBAN
CN_ID
CARD
SSN
IPV6
IPV4
PHONE
```
