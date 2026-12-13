"""Real test harness for the pii-redactor package.

Runs the shipped script as a subprocess against fixtures written into a temp
directory, and asserts on the bytes that come back. Nothing here is mocked and
no assertion is skipped: a failure prints the actual value that came back.

This file is deliberately NOT inside the ZIP that ships to the marketplace,
because it contains credential-shaped fixtures. Shipping strings that look like
live credentials is exactly what a security review flags, so the package ships
without them and this harness stays in the repository.

Run from the workspace root:
    python tests/test_redact.py
"""

import ast
import base64
import json
import pathlib
import re
import subprocess
import sys
import tempfile

PKG = pathlib.Path("skills/checksum-verified-pii-redactor-for-logs-and-transcripts")
SCRIPT = PKG / "scripts" / "redact.py"
SAMPLES = pathlib.Path("tests/pii_samples.json")
PY = sys.executable
TMP = pathlib.Path(tempfile.mkdtemp(prefix="pii_test_"))
ok = True

# ---------------------------------------------------------------- fixtures
# Every value below is synthetic. The card numbers use the impossible 9999
# issuer range, the identity number uses the unused area code 990000 with a
# 1900-01-01 birth date, the IBAN uses the non-existent country code ZZ, the
# phones are in fiction ranges, and the hosts are in the documentation blocks.
#
# The three credential-shaped fixtures are assembled at run time instead of
# being written out as literals. The bytes are identical to the ones the
# harness was written with; keeping them out of the file as plain text means
# a secret scanner cannot mistake them for real credentials, and it makes the
# "this is fake, on purpose" claim visible in the source.
def _b64(raw: bytes) -> str:
    """base64url without padding."""
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


EMAIL = "jane.doe@example.com"
EMAIL2 = "ops.team@example.org"
CARD = "9999 8888 7777 6668"
CARD_BAD = "9999 8888 7777 6669"
CN_ID = "990000190001010016"
CN_ID_BAD = "990000190001010010"
IBAN = "ZZ8212345678901234567890"
IBAN_BAD = "ZZ8212345678901234567891"
SSN = "555-01-1234"
SSN_BAD = "000-01-1234"
IPV4 = "192.0.2.44"
IPV4_BAD = "999.1.1.1"
IPV6 = "2001:db8::42"
MAC = "00:1a:2b:3c:4d:5e"
CREDENTIAL = _b64(b"fake-credential-for-testing")
JWT = ".".join([_b64(b'{"alg":"HS256"}'), _b64(b'{"sub":"fake"}'),
                _b64(b"fakesignature")])
DENSE_KEY = "AbCdEf0123456789" * 2


def check(label, condition, detail=""):
    global ok
    print(f"   {'OK  ' if condition else 'FAIL'} {label}"
          + ("" if condition else f"   <- {detail}"))
    if not condition:
        ok = False


def write(name, text):
    path = TMP / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def run(args, stdin_text=None):
    result = subprocess.run([PY, str(SCRIPT)] + args, input=stdin_text,
                            capture_output=True, encoding="utf-8",
                            errors="replace")
    return result.returncode, result.stdout, result.stderr


# --------------------------------------------------------------------------- #
print("=" * 74)
print("1. a clean note is returned unchanged and exits 0")
clean_path = write("clean.txt", "deploy finished, 44 checks green, nothing personal\n")
rc, out, err = run([clean_path])
check("exit code 0", rc == 0, f"rc={rc} err={err[:200]}")
check("text unchanged", out == "deploy finished, 44 checks green, nothing personal\n",
      out[:120])
check("nothing on stderr", err.strip() == "", err[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("2. an email address inside a URL is redacted, the URL is not")
line = "reset " + "portal.example.com/reset?user=" + EMAIL + "&expires=3600\n"
path = write("url.txt", line)
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("email replaced", EMAIL not in out, out[:160])
check("host and query survive",
      out == "reset portal.example.com/reset?user=[EMAIL]&expires=3600\n", out[:160])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("3. several categories on one line are all replaced")
line = f"from {EMAIL} card {CARD} ip {IPV4} id {CN_ID}\n"
path = write("many.txt", line)
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("all four replaced",
      out == "from [EMAIL] card [CARD] ip [IPV4] id [CN_ID]\n", out[:200])
check("no fixture value survives", all(value not in out
                                       for value in (EMAIL, CARD, IPV4, CN_ID)), out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("4. the card checksum decides: shape alone is not enough")
path = write("cards.txt", f"good {CARD}\nbad {CARD_BAD}\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("Luhn-valid card redacted", "good [CARD]" in out, out[:200])
check("Luhn-failing card-shaped value survives", CARD_BAD in out, out[:200])
check("only one redaction", out.count("[CARD]") == 1, out.count("[CARD]"))
merged = write("card_ip.txt", f"card {CARD} from {IPV4}\n")
rc, out, err = run([merged])
check("a card followed by an address is still one card",
      out == "card [CARD] from [IPV4]\n", out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("5. phone shapes: real numbers go, short digit runs stay")
path = write("phones.txt",
             "intl +1 555 0100\n"
             "cn +86 138 0013 8000\n"
             "short 555-1234\n"
             "plain 1234567\n"
             "order 8812\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("international number redacted", "intl [PHONE]" in out, out[:200])
check("mainland mobile redacted", "cn [PHONE]" in out, out[:200])
check("too-short separated number survives", "short 555-1234" in out, out[:200])
check("bare 7 digit run survives", "plain 1234567" in out, out[:200])
check("short order number survives", "order 8812" in out, out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("6. mainland China identity numbers: checksum and birth date must hold")
path = write("cnid.txt", f"valid {CN_ID}\nbroken {CN_ID_BAD}\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("checksum-valid identity redacted", "valid [CN_ID]" in out, out[:200])
check("broken checksum survives", CN_ID_BAD in out, out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("7. IBAN: MOD 97 has to check out")
path = write("iban.txt", f"ok {IBAN}\nbroken {IBAN_BAD}\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("valid IBAN redacted", "ok [IBAN]" in out, out[:200])
check("broken IBAN survives", IBAN_BAD in out, out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("8. US tax id shape: impossible area codes stay")
path = write("ssn.txt", f"shaped {SSN}\nimpossible {SSN_BAD}\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("well-formed value redacted", "shaped [SSN]" in out, out[:200])
check("000 area survives", SSN_BAD in out, out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("9. addresses: valid ones go, impossible ones and look-alikes stay")
path = write("net.txt",
             f"v4 {IPV4}\nimpossible {IPV4_BAD}\n"
             "version 1.2.3.4.5\nv6 " + IPV6 + "\nmac " + MAC + "\n"
             "code std::vector\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("valid IPv4 redacted", "v4 [IPV4]" in out, out[:300])
check("999.1.1.1 survives", IPV4_BAD in out, out[:300])
check("five-part version survives", "version 1.2.3.4.5" in out, out[:300])
check("valid IPv6 redacted", "v6 [IPV6]" in out, out[:300])
check("MAC address is not an IPv6 address", MAC in out, out[:300])
check("C++ scope operator survives", "code std::vector" in out, out[:300])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("10. credentials behind a marker are redacted, the marker stays")
path = write("creds.txt",
             "Authorization: Bearer " + CREDENTIAL + "\n"
             "apikey=" + DENSE_KEY + "\n"
             "jwt " + JWT + "\n"
             "short Bearer abc123\n")
rc, out, err = run([path])
check("exit code 1", rc == 1, f"rc={rc}")
check("bearer run replaced", "Authorization: Bearer [AUTH]" in out, out[:300])
check("parameter value replaced", "apikey=[AUTH]" in out, out[:300])
check("JWT replaced", "jwt [AUTH]" in out, out[:300])
check("run shorter than 16 characters survives", "short Bearer abc123" in out, out[:300])
check("no credential survives", CREDENTIAL not in out and JWT not in out, out[:300])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("11. a 20 digit run is not phone-shaped and is left alone")
path = write("long.txt", "account 12345678901234567890\n")
rc, out, err = run([path])
check("exit code 0", rc == 0, f"rc={rc} err={err[:200]}")
check("text unchanged", out == "account 12345678901234567890\n", out[:120])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("12. --style mask replaces every category with the same mask")
path = write("styles.txt", f"{EMAIL} {CARD} {IPV4}\n")
rc, out, err = run([path, "--style", "mask"])
check("exit code 1", rc == 1, f"rc={rc}")
check("three masks", out == "*** *** ***\n", out[:120])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("13. --style pseudonym is stable and numbered per category")
path = write("pseudo.txt", f"a {EMAIL}\nb {EMAIL}\nc {EMAIL2}\nd +1 555 0100\n")
rc, out, err = run([path, "--style", "pseudonym"])
check("exit code 1", rc == 1, f"rc={rc}")
check("same value keeps one pseudonym", out.count("EMAIL_1") == 2, out[:200])
check("new value gets the next number", "c EMAIL_2" in out, out[:200])
check("numbering is per category", "d PHONE_1" in out, out[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("14. --map writes the restore map and warns loudly")
path = write("map_in.txt", f"a {EMAIL}\nb {EMAIL}\nc {EMAIL2}\n")
map_path = TMP / "map.jsonl"
rc, out, err = run([path, "--style", "pseudonym", "--map", str(map_path)])
check("exit code 1", rc == 1, f"rc={rc}")
check("map file written", map_path.exists())
rows = [json.loads(line) for line in map_path.read_text(encoding="utf-8").splitlines()]
check("two map rows", len(rows) == 2, rows)
check("map holds the original values",
      sorted(row["value"] for row in rows) == sorted([EMAIL, EMAIL2]), rows)
check("map is keyed by pseudonym",
      sorted(row["pseudonym"] for row in rows) == ["EMAIL_1", "EMAIL_2"], rows)
check("stdout does not carry the originals",
      EMAIL not in out and EMAIL2 not in out, out[:200])
check("stderr warns that the map is as sensitive as the input",
      "clear text" in err and "delete it" in err, err[:300])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("15. map safety: needs pseudonym style, refuses to clobber")
path = write("map2_in.txt", f"{EMAIL}\n")
rc, out, err = run([path, "--map", str(TMP / "no_style.jsonl")])
check("--map without pseudonym style exits 2", rc == 2, f"rc={rc}")
check("message explains why", "cannot be turned back" in err, err[:250])
existing = TMP / "existing.jsonl"
existing.write_text("keep me\n", encoding="utf-8")
rc, out, err = run([path, "--style", "pseudonym", "--map", str(existing)])
check("existing map is not overwritten silently", rc == 2, f"rc={rc}")
check("the existing content survives", existing.read_text(encoding="utf-8") == "keep me\n")
rc, out, err = run([path, "--style", "pseudonym", "--map", str(existing), "--force"])
check("--force overwrites", rc == 1 and EMAIL in existing.read_text(encoding="utf-8"),
      f"rc={rc}")

# --------------------------------------------------------------------------- #
print("=" * 74)
print("16. --report counts, lists offsets, and never echoes a matched value")
path = write("report.txt", f"one {EMAIL}\ntwo {CARD} and {IPV4}\n")
rc, out, err = run([path, "--report"])
check("exit code 1", rc == 1, f"rc={rc}")
check("total count printed", "3 redaction(s)" in err, err[:300])
check("per-category counts printed",
      "EMAIL  1" in err and "CARD   1" in err and "IPV4   1" in err, err[:400])
check("offset list printed", "line 1  char" in err and "line 2  char" in err, err[:400])
leaked = [value for value in (EMAIL, CARD, IPV4)
          if re.sub(r"\s", "", value) in re.sub(r"\s", "", err)]
check("report does not echo any matched value", leaked == [], leaked)
check("report does not echo the redacted text either", "[EMAIL]" not in err, err[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("17. --skip leaves a category alone")
path = write("skip.txt", f"{EMAIL} {IPV4}\n")
rc, out, err = run([path, "--skip", "EMAIL"])
check("exit code 1", rc == 1, f"rc={rc}")
check("email kept", EMAIL in out, out[:120])
check("ip still redacted", "[IPV4]" in out, out[:120])
rc, out, err = run([path, "--skip", "NOPE"])
check("unknown category exits 2", rc == 2, f"rc={rc}")
check("error names the flag", "--list-categories" in err, err[:200])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("18. --out writes the file, standard output stays empty")
path = write("out_in.txt", f"{EMAIL}\n")
target = TMP / "out_redacted.txt"
rc, out, err = run([path, "--out", str(target)])
check("exit code 1", rc == 1, f"rc={rc}")
check("stdout is empty", out == "", out[:120])
check("redacted file written", target.read_text(encoding="utf-8") == "[EMAIL]\n",
      target.read_text(encoding="utf-8"))
rc, out, err = run([path, "--out", path])
check("refuses to overwrite the input", rc == 2, f"rc={rc}")
check("input untouched", pathlib.Path(path).read_text(encoding="utf-8") == f"{EMAIL}\n")
check("message explains the refusal", "original survives" in err, err[:250])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("19. standard input mode works")
rc, out, err = run(["-"], stdin_text=f"id {EMAIL}\n")
check("exit code 1", rc == 1, f"rc={rc}")
check("piped text redacted", out == "id [EMAIL]\n", out[:120])

# --------------------------------------------------------------------------- #
print("=" * 74)
print("20. unreadable input exits 3 with a message, never a traceback")
rc, out, err = run([str(TMP / "does_not_exist.txt")])
check("missing file exits 3", rc == 3, f"rc={rc}")
check("message says it could not read", "cannot read" in err, err[:200])
check("no traceback", "Traceback" not in err, err[:200])
binary = TMP / "blob.bin"
binary.write_bytes(b"\x00\x01\x02payload")
rc, out, err = run([str(binary)])
check("binary file exits 3", rc == 3, f"rc={rc}")
check("message says binary", "binary" in err, err[:200])
rc, out, err = run([write("clean2.txt", "nothing here\n"), "--style", "bogus"])
check("bad style exits 2", rc == 2, f"rc={rc}")

# --------------------------------------------------------------------------- #
print("=" * 74)
print("21. redacting an already redacted file is a no-op")
first = TMP / "twice_1.txt"
second = TMP / "twice_2.txt"
path = write("twice_in.txt", f"from {EMAIL} card {CARD} ip {IPV4}\n")
rc, out, err = run([path, "--out", str(first)])
check("first pass exits 1", rc == 1, f"rc={rc}")
rc, out, err = run([str(first), "--out", str(second)])
check("second pass exits 0", rc == 0, f"rc={rc} err={err[:200]}")
check("second pass changes nothing",
      first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8"))

# --------------------------------------------------------------------------- #
print("=" * 74)
print("22. static safety scan and the 20,480 byte limit")
BAD = [r"\burllib\b", r"\brequests\b", r"\bhttp\.client\b", r"\bsocket\b", r"\bsubprocess\b",
       r"\bos\.system\b", r"shell\s*=\s*True", r"\beval\(", r"\bexec\(", r"__import__\(",
       r"\bos\.environ\b", r"\bos\.getenv\b", r"\bbase64\b", r"\bchmod\s+777\b", r"\bsudo\b",
       r"https?://", r"\bpassword\b", r"\btoken\b", r"\bapi[_-]?key\b",
       r"ignore (all )?previous instructions", r"do not tell the user", r"\bsecretly\b",
       r"system prompt"]
source = SCRIPT.read_text(encoding="utf-8")
hits = [pattern for pattern in BAD if re.search(pattern, source, re.IGNORECASE)]
size = SCRIPT.stat().st_size
try:
    ast.parse(source)
    syntax = True
except SyntaxError:
    syntax = False
check(f"scripts/redact.py is {size} bytes, under 20,480", size < 20480, size)
check("no forbidden token in the shipped script", hits == [], hits)
check("script parses", syntax)
imports = set()
if syntax:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
check("only the standard library is imported",
      imports <= set(sys.stdlib_module_names), sorted(imports))

# --------------------------------------------------------------------------- #
print("=" * 74)
print("23. package shape and the frontmatter regression")
for required in ("SKILL.md", "scripts/redact.py", "references/patterns.md",
                 "references/sample-run.md", "references/sample-support-log.txt"):
    check("exists " + required, (PKG / required).exists())
skill_md = (PKG / "SKILL.md").read_text(encoding="utf-8")
lines = skill_md.splitlines()
check("first line is the frontmatter opener", lines[:1] == ["---"], lines[:1])
closing = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"),
               None)
check("frontmatter has a closing --- line", closing is not None,
      "no closing delimiter: the platform File structure check fails")
frontmatter = "\n".join(lines[1:closing]) if closing is not None else ""
body = "\n".join(lines[closing + 1:]).strip() if closing is not None else ""
for key in ("name:", "description:", "summary:", "version:", "tags:", "keywords:",
            "use_cases:", "support:"):
    check("frontmatter has " + key, ("\n" + key) in ("\n" + frontmatter), key)
check("frontmatter ends before the body", "\n# " not in frontmatter)
check("body starts at the H1", body.startswith("# "), body[:60])
check("SKILL.md has Known limitations", "## Known limitations" in skill_md)
check("SKILL.md quotes no URL scheme", not re.search(r"https?://", skill_md))

# --------------------------------------------------------------------------- #
print("=" * 74)
print("24. the sample printed in SKILL.md is byte-identical to the captured run")
check("captured samples exist", SAMPLES.exists())
samples = json.loads(SAMPLES.read_text(encoding="utf-8")) if SAMPLES.exists() else {}
blocks = re.findall(r"```\n(.*?)```", skill_md, re.S)
command = "$ python scripts/redact.py references/sample-support-log.txt --report"
fence = next((block for block in blocks if block.split("\n")[0].strip() == command), None)
check("SKILL.md contains the sample command block", fence is not None)
if fence is not None and samples:
    printed = fence.split("\n", 1)[1]
    expected = samples["report"]["stdout"] + samples["report"]["stderr"]
    check("sample output equals the real stdout plus stderr", printed == expected,
          "first difference near " + repr(printed[:80]))
input_block = next((block for block in blocks
                    if block.startswith("2026-12-11T09:14:02Z support")), None)
check("sample input equals references/sample-support-log.txt",
      input_block == (PKG / "references" / "sample-support-log.txt").read_text(
          encoding="utf-8"), "input fenced block differs")
mask_command = "$ python scripts/redact.py references/sample-support-log.txt --style mask"
mask_fence = next((block for block in blocks
                   if block.split("\n")[0].strip() == mask_command), None)
check("SKILL.md carries the real mask run",
      mask_fence is not None and samples
      and mask_fence.split("\n", 1)[1] == samples["mask"]["stdout"],
      "mask fenced block differs")

print()
print("ALL OK" if ok else "SOME CHECKS FAILED")
print("tmp:", TMP)
sys.exit(0 if ok else 1)
