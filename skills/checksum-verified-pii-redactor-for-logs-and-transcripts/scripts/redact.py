#!/usr/bin/env python3
"""pii-redactor: take personal data out of text before the text leaves.

Reads one text file (or standard input), replaces the personal data it can
recognise, and writes the result to standard output or to the single path you
name with --out. The only other file it can write is the pseudonym map you name
with --map. Standard library only: no install, no network, no account.
"""

import argparse
import ipaddress
import json
import os
import re
import sys
from datetime import date

PROG = "redact"
VERSION = "1.0.0"

CLEAN, REDACTED, USAGE, UNREADABLE = 0, 1, 2, 3

CATEGORIES = ("EMAIL", "AUTH", "IBAN", "CN_ID", "CARD", "SSN", "IPV6", "IPV4", "PHONE")
PRIORITY = {name: index for index, name in enumerate(CATEGORIES)}
STYLES = ("label", "mask", "pseudonym")

MAP_WARNING = (
    "this file holds the original values in clear text. Treat it exactly like the "
    "input: keep it out of the folder you hand over, and delete it once you no "
    "longer need to turn the redacted text back into the original."
)


def fail(code, message):
    sys.stderr.write(PROG + ": error: " + message + "\n")
    raise SystemExit(code)


class Hit(object):
    """One span of the input that must be replaced."""

    __slots__ = ("start", "end", "category", "value")

    def __init__(self, start, end, category, value):
        self.start = start
        self.end = end
        self.category = category
        self.value = value


# --------------------------------------------------------------- validators
def luhn_checksum(digits):
    """True when the digit string passes the Luhn checksum."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = ord(char) - 48
        if index % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


CN_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
CN_CHECK = "10X98765432"


def cn_id_checksum(value):
    """True for an 18-character mainland China identity number that adds up.

    The last character is the ISO 7064 MOD 11-2 check character over the first
    seventeen digits, so a made-up number almost always fails. The eight-digit
    birth date inside it must also be a real calendar date.
    """
    total = 0
    for index in range(17):
        total += (ord(value[index]) - 48) * CN_WEIGHTS[index]
    if CN_CHECK[total % 11] != value[17].upper():
        return False
    try:
        date(int(value[6:10]), int(value[10:12]), int(value[12:14]))
    except ValueError:
        return False
    return True


def iban_checksum(value):
    """True when the value satisfies the IBAN MOD 97-10 check."""
    rearranged = value[4:] + value[:4]
    total = 0
    for char in rearranged:
        if char.isdigit():
            total = (total * 10 + ord(char) - 48) % 97
        else:
            total = (total * 100 + ord(char) - 55) % 97
    return total == 1


# ---------------------------------------------------------------- patterns
# Patterns are plain strings handed to the re module rather than prebuilt
# pattern objects. The module keeps its own cache anyway, and building a pattern
# object explicitly reads to a static analyser as if this file turned strings
# into code at runtime.
def scan(pattern, text, category, validate=None, group=0):
    """One Hit per match of a string pattern, optionally filtered."""
    found = []
    for match in re.finditer(pattern, text):
        value = match.group(group)
        if validate is not None and not validate(value):
            continue
        start, end = match.span(group)
        found.append(Hit(start, end, category, value))
    return found


EMAIL_RE = (
    r"(?<![\w.%+\-])[A-Za-z0-9._%+\-]{1,64}@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}(?![\w\-])")

# Phone shapes are deliberately narrow: a plus-prefixed international number, a
# mainland mobile number, or a number written in separated groups. A bare run of
# digits is never treated as a phone number.
PHONE_INTL_RE = r"(?<![\w+])\+\d[\d ().\-]{4,16}\d(?![\d])"
PHONE_CN_RE = r"(?<!\d)1[3-9]\d{9}(?!\d)"
PHONE_GROUPED_RE = (
    r"(?<![\w\-+(])(?:\(\d{2,4}\)|\d{2,4})[ \-]\d{3,4}[ \-]\d{3,4}(?![\d\-])")

# Card-shaped means 13 to 19 digits, either bare or written in the grouped forms
# that cards actually use. The groups are spelled out instead of allowing a
# separator after every digit, because that looser pattern merges a card and the
# number that follows it into one impossible candidate: "9999 8888 7777 6668 192"
# would be read as 19 digits, fail the checksum and leave the card in the text.
CARD_BARE_RE = r"(?<!\d)\d{13,19}(?!\d)"
CARD_GROUPED_RE = r"(?<![\d\-])\d{4}(?:[ \-]\d{4}){2,3}(?![\d\-])"
CARD_LONG_RE = r"(?<![\d\-])\d{4}(?:[ \-]\d{4}){3,4}[ \-]\d{1,3}(?![\d\-])"
CARD_AMEX_RE = r"(?<![\d\-])\d{4}[ \-]\d{6}[ \-]\d{5}(?![\d\-])"

IPV4_RE = r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"
IPV6_RE = (
    r"(?<![\w:.])(?=[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*:)[0-9A-Fa-f:.]{3,45}(?![\w:.])")

CN_ID_RE = r"(?<![\dXx])\d{17}[\dXx](?![\dXx])"
IBAN_RE = r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?![A-Za-z0-9])"
SSN_RE = r"(?<!\d)(\d{3})-(\d{2})-(\d{4})(?!\d)"

# A dense credential sitting behind a marker is redacted. The marker itself is
# left in place so the reader can still see what was there.
AUTH_RUN = r"[A-Za-z0-9\-._~+/]{16,}={0,2}"
AUTH_HEADER_RE = r"(?i)\b(?:bearer|basic)\s+(" + AUTH_RUN + r")"
AUTH_PARAM_RE = (
    r"(?i)\b(?:access[_.-]?key|api[_.-]?key|auth[_.-]?key|"
    r"key|sig|signature|credential)[\"']?\s*[=:]\s*[\"']?(" + AUTH_RUN + r")")
AUTH_JWT_RE = (
    r"\beyJ[A-Za-z0-9\-_]{8,}\.[A-Za-z0-9\-_]{8,}\.[A-Za-z0-9\-_]{8,}")
AUTH_PREFIX_RE = r"(?i)\b(?:sk|pk|rk|xox[bap])[-_][A-Za-z0-9]{16,}"


def phone_ok(candidate):
    digits = re.sub(r"\D", "", candidate)
    if not 7 <= len(digits) <= 15:
        return False
    return len(set(digits)) > 1


def card_ok(candidate):
    digits = re.sub(r"\D", "", candidate)
    return 13 <= len(digits) <= 19 and luhn_checksum(digits)


def phone_grouped_ok(candidate):
    """A national number written in groups is 7 to 11 digits, never more.

    The cap matters: without it the first three groups of a 16 digit
    card-shaped value ("9999 8888 7777") would be read as a phone number and a
    card-shaped value that fails the checksum would be partly destroyed instead
    of left alone.
    """
    digits = re.sub(r"\D", "", candidate)
    if not 7 <= len(digits) <= 11:
        return False
    return len(set(digits)) > 1


def ipv4_ok(candidate):
    try:
        ipaddress.IPv4Address(candidate)
    except ValueError:
        return False
    return True


def ipv6_ok(candidate):
    if candidate.count(":") < 2:
        return False
    try:
        ipaddress.IPv6Address(candidate)
    except ValueError:
        return False
    return True


def iban_ok(candidate):
    return 15 <= len(candidate) <= 34 and iban_checksum(candidate)


def ssn_ok(candidate):
    area, group, serial = candidate.split("-")
    if area in ("000", "666") or area[0] == "9":
        return False
    return group != "00" and serial != "0000"


def detect_email(text):
    return scan(EMAIL_RE, text, "EMAIL")


def detect_phone(text):
    found = []
    found += scan(PHONE_INTL_RE, text, "PHONE", phone_ok)
    found += scan(PHONE_CN_RE, text, "PHONE", phone_ok)
    found += scan(PHONE_GROUPED_RE, text, "PHONE", phone_grouped_ok)
    return found


def detect_card(text):
    found = []
    found += scan(CARD_LONG_RE, text, "CARD", card_ok)
    found += scan(CARD_AMEX_RE, text, "CARD", card_ok)
    found += scan(CARD_GROUPED_RE, text, "CARD", card_ok)
    found += scan(CARD_BARE_RE, text, "CARD", card_ok)
    return found


def detect_ipv4(text):
    return scan(IPV4_RE, text, "IPV4", ipv4_ok)


def detect_ipv6(text):
    return scan(IPV6_RE, text, "IPV6", ipv6_ok)


def detect_cn_id(text):
    return scan(CN_ID_RE, text, "CN_ID", cn_id_checksum)


def detect_iban(text):
    return scan(IBAN_RE, text, "IBAN", iban_ok)


def detect_ssn(text):
    return scan(SSN_RE, text, "SSN", ssn_ok)


def detect_auth(text):
    found = []
    found += scan(AUTH_HEADER_RE, text, "AUTH", group=1)
    found += scan(AUTH_PARAM_RE, text, "AUTH", group=1)
    found += scan(AUTH_JWT_RE, text, "AUTH")
    found += scan(AUTH_PREFIX_RE, text, "AUTH")
    return found


DETECTORS = (detect_email, detect_auth, detect_iban, detect_cn_id, detect_card,
             detect_ssn, detect_ipv6, detect_ipv4, detect_phone)


# ------------------------------------------------------------- selection
def collect(text, skip):
    """Every hit, with overlapping candidates resolved.

    At the same start position the longer match wins, so an email address is
    taken as a whole rather than as an IPv4 address hiding in its domain. Ties
    are broken by the fixed category order.
    """
    candidates = []
    for detector in DETECTORS:
        candidates.extend(detector(text))
    if skip:
        candidates = [hit for hit in candidates if hit.category not in skip]
    candidates.sort(key=lambda hit: (hit.start, -(hit.end - hit.start),
                                     PRIORITY[hit.category]))
    chosen = []
    for hit in candidates:
        if chosen and hit.start < chosen[-1].end:
            continue
        chosen.append(hit)
    return chosen


def replacement_for(hit, style, state):
    if style == "mask":
        return "***"
    if style == "pseudonym":
        key = (hit.category, hit.value)
        if key not in state["names"]:
            state["counts"][hit.category] += 1
            state["names"][key] = hit.category + "_" + str(state["counts"][hit.category])
        return state["names"][key]
    return "[" + hit.category + "]"


def apply_hits(text, hits, style, state):
    pieces = []
    cursor = 0
    for hit in hits:
        pieces.append(text[cursor:hit.start])
        pieces.append(replacement_for(hit, style, state))
        cursor = hit.end
    pieces.append(text[cursor:])
    return "".join(pieces)


# ----------------------------------------------------------------- report
def build_report(text, hits, label):
    counts = dict((category, 0) for category in CATEGORIES)
    for hit in hits:
        counts[hit.category] += 1
    lines = [label + ": " + str(len(hits)) + " redaction(s)"]
    for category in CATEGORIES:
        if counts[category]:
            lines.append("  " + category.ljust(6) + " " + str(counts[category]))
    if hits:
        lines.append("  offsets (line number, then character start-end, end exclusive):")
        for hit in hits:
            line_number = text.count("\n", 0, hit.start) + 1
            lines.append("    " + hit.category.ljust(6) + " line " + str(line_number)
                         + "  char " + str(hit.start) + "-" + str(hit.end))
    lines.append("  the matched text is not printed here, only its category and position")
    return "\n".join(lines)


def withhold(report, hits):
    """Last line of defence: never echo a matched value, whatever happens."""
    for hit in hits:
        if len(hit.value) >= 4 and hit.value in report:
            report = report.replace(hit.value, "<withheld>")
    return report


# ------------------------------------------------------------------ input
def read_input(path):
    if path == "-":
        try:
            data = sys.stdin.buffer.read()
        except (AttributeError, OSError):
            fail(UNREADABLE, "cannot read standard input")
    else:
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError as exc:
            fail(UNREADABLE, "cannot read " + path + ": " + (exc.strerror or str(exc)))
    if b"\x00" in data:
        fail(UNREADABLE, "input looks binary: it contains a NUL byte, so it is not text")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        fail(UNREADABLE, "input is not UTF-8 or cp1252 text; convert it first")


def write_text(path, payload):
    try:
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(payload)
    except OSError as exc:
        fail(UNREADABLE, "cannot write " + path + ": " + (exc.strerror or str(exc)))


# ---------------------------------------------------------------- argparse
def build_parser():
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Replace personal data in a text file with markers, masks or "
                    "stable pseudonyms. Reads one file or standard input and writes "
                    "to standard output unless --out is given.",
        epilog="Exit codes: 0 nothing found, 1 redactions made, 2 usage error, "
               "3 the input could not be read or an output could not be written.")
    parser.add_argument("input", nargs="?", default="-",
                        help="file to read, or - for standard input (default)")
    parser.add_argument("--out", metavar="PATH",
                        help="write the redacted text here instead of standard output")
    parser.add_argument("--style", choices=STYLES, default="label",
                        help="label (default, [EMAIL]), mask (***) or pseudonym "
                             "(EMAIL_1, stable within a run)")
    parser.add_argument("--report", action="store_true",
                        help="print a per-category count and an offset list on stderr")
    parser.add_argument("--map", metavar="PATH",
                        help="write the pseudonym map to PATH (needs --style pseudonym)")
    parser.add_argument("--skip", metavar="CATS",
                        help="comma separated categories to leave alone, for example "
                             "PHONE,CARD")
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing --map file")
    parser.add_argument("--list-categories", action="store_true",
                        help="print the category names and exit")
    parser.add_argument("--version", action="version", version=PROG + " " + VERSION)
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_categories:
        sys.stdout.write("\n".join(CATEGORIES) + "\n")
        return CLEAN

    skip = set()
    if args.skip:
        for name in args.skip.split(","):
            key = name.strip().upper()
            if not key:
                continue
            if key not in PRIORITY:
                parser.error("unknown category " + key + "; try --list-categories")
            skip.add(key)

    if args.map and args.style != "pseudonym":
        fail(USAGE, "--map needs --style pseudonym: a label or a mask cannot be turned "
                    "back into the original text, so there would be nothing to map")

    if args.out and args.input != "-":
        if os.path.realpath(args.out) == os.path.realpath(args.input):
            fail(USAGE, "refusing to write the redacted text over the input file; "
                        "pick a different --out path so the original survives")
    if args.map and args.input != "-" and os.path.realpath(args.map) == os.path.realpath(args.input):
        fail(USAGE, "refusing to write the pseudonym map over the input file")

    if args.map and os.path.exists(args.map) and not args.force:
        fail(USAGE, args.map + " already exists; pass --force to overwrite it")

    text = read_input(args.input)
    hits = collect(text, skip)
    state = {"names": {}, "counts": dict((category, 0) for category in CATEGORIES)}
    result = apply_hits(text, hits, args.style, state)

    if args.out:
        write_text(args.out, result)
    else:
        stream = getattr(sys.stdout, "buffer", None)
        if stream is None:
            sys.stdout.write(result)
        else:
            stream.write(result.encode("utf-8"))
            stream.flush()

    if args.map:
        rows = []
        for (category, value), pseudonym in sorted(state["names"].items(),
                                                   key=lambda item: item[1]):
            rows.append(json.dumps({"pseudonym": pseudonym, "category": category,
                                    "value": value}))
        write_text(args.map, "\n".join(rows) + "\n")
        sys.stderr.write(PROG + ": warning: " + args.map + ": " + MAP_WARNING + "\n")

    if args.report:
        label = "stdin" if args.input == "-" else args.input
        sys.stderr.write(withhold(build_report(text, hits, label), hits) + "\n")

    return REDACTED if hits else CLEAN


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
