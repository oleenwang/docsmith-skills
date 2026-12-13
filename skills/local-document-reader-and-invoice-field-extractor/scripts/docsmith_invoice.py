"""docsmith_invoice - pull the identity fields out of an invoice.

Standard library only. No installation and no network access.

It reads a plain text file (produce one with docsmith_read.py or
docsmith_read_pdf.py) and returns vendor, invoice number, date and currency.
Every field comes with a confidence score and the exact line it was taken
from. A field that is not found is returned empty with a note; nothing is
guessed to fill a gap.

The money fields (total, tax, line items) are in docsmith_totals.py.

The confidence score is a rule-strength score in [0, 1]. It is not a
calibrated probability. Treat anything below 0.6 as needing a human check.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from datetime import date as date_class
from typing import Any, Dict, List, Optional, Sequence, Tuple

REVIEW_THRESHOLD = 0.6

CONFIDENCE_NOTE = 'confidence is a rule-strength score in [0, 1], not a calibrated probability'

@dataclass
class InvoiceField:
    name: str
    value: Any
    confidence: float
    evidence: str = ''
    note: str = ''

    @property
    def ok(self) -> bool:
        return self.value is not None and self.confidence >= REVIEW_THRESHOLD

    def to_dict(self) -> Dict[str, Any]:
        return {'value': self.value, 'confidence': round(self.confidence, 2), 'evidence': self.evidence, 'note': self.note}

_DATE_LIKE = re.compile('\\d{4}[-/.]\\d{1,2}[-/.]\\d{1,2}|\\d{1,2}[-/.]\\d{1,2}[-/.]\\d{2,4}')

_MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12}

_MONTH_PATTERN = '(jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec)[a-z]*\\.?,?'

def _clean(value: str) -> str:
    return re.sub('\\s+', ' ', value).strip(' \t:;,-#')

def _missing(name: str, note: str='') -> InvoiceField:
    return InvoiceField(name=name, value=None, confidence=0.0, evidence='', note=note)

_VENDOR_LABEL = re.compile('^(?:bill(?:ed)?\\s*from|invoiced?\\s*by|issued\\s*by|from|supplier|vendor|seller|company)\\s*[:\\-]\\s*(?P<rest>.*)$', re.IGNORECASE)

_NOT_VENDOR_LINE = re.compile('invoice|inv[ -]?no|date|total|amount|tax|vat|gst|subtotal|due|bill\\s*to|ship\\s*to|customer|client|phone|fax|email|www\\.|https?:|@', re.IGNORECASE)

def _vendor(lines: Sequence[str]) -> InvoiceField:
    non_empty = [(index, line.strip()) for index, line in enumerate(lines) if line.strip()]
    for position, (_, line) in enumerate(non_empty[:40]):
        match = _VENDOR_LABEL.match(line)
        if match is None:
            continue
        rest = _clean(match.group('rest'))
        if rest:
            return InvoiceField(name='vendor', value=rest, confidence=0.9, evidence=line, note='matched an explicit vendor/supplier label')
        if position + 1 < len(non_empty):
            following = _clean(non_empty[position + 1][1])
            if following and (not _NOT_VENDOR_LINE.search(following)):
                return InvoiceField(name='vendor', value=following, confidence=0.8, evidence=f'{line} / {following}', note='label was on its own line; used the next line')
    for _, line in non_empty[:5]:
        candidate = _clean(line)
        if not candidate or _NOT_VENDOR_LINE.search(candidate):
            continue
        if len(candidate) < 2 or len(candidate) > 80:
            continue
        digits = sum((character.isdigit() for character in candidate))
        confidence = 0.5
        note = 'no vendor label found; used the first non-label line'
        if digits > len(candidate) / 3:
            confidence = 0.35
            note = 'no vendor label found and the first line looks like an address or ID'
        return InvoiceField(name='vendor', value=candidate, confidence=confidence, evidence=line, note=note)
    return _missing('vendor', 'no vendor-like line found in the first lines')

_INVOICE_LABELLED = re.compile('\\b(?:invoice|inv)\\s*(?:no\\.?|number|num|nr\\.?|#|id)?\\s*[:#\\-]?\\s*([A-Za-z0-9][A-Za-z0-9._/\\-]{1,29})', re.IGNORECASE)

_INVOICE_PREFIXED = re.compile('\\b(?:inv|invoice)[-_. ]?[A-Z0-9][A-Z0-9._/\\-]{2,29}\\b', re.IGNORECASE)

_INVOICE_LOOSE = re.compile('\\binvoice\\b\\s*[:#\\-]?\\s*([A-Za-z0-9][A-Za-z0-9._/\\-]{2,29})', re.IGNORECASE)

_INVOICE_CJK = re.compile('发\\s*票\\s*(?:号\\s*码|号)\\s*[:：]?\\s*([A-Za-z0-9][A-Za-z0-9._/\\-]{1,29})')

_REJECTED_NUMBERS = {'date', 'no', 'number', 'num', 'nr', 'id', 'total', 'amount', 'due', 'to', 'from', 'for', 'ref', 'page', 'status'}

def _looks_like_invoice_number(value: str) -> bool:
    value = value.strip(' .,:;#-')
    if not value or len(value) > 30:
        return False
    if not any((character.isdigit() for character in value)):
        return False
    if value.lower().strip('.') in _REJECTED_NUMBERS:
        return False
    if _DATE_LIKE.fullmatch(value):
        return False
    return True

def _invoice_number(lines: Sequence[str]) -> InvoiceField:
    for line in lines:
        match = _INVOICE_CJK.search(line)
        if match is not None and _looks_like_invoice_number(match.group(1)):
            return InvoiceField(name='invoice_no', value=match.group(1), confidence=0.9, evidence=line.strip(), note='matched the Chinese 发票号码 label')
    for line in lines:
        match = _INVOICE_LABELLED.search(line)
        if match is None:
            continue
        value = match.group(1)
        start = match.start(1)
        if start > 0 and line[start - 1] in '-_/.':
            op_start = start
            while op_start > 0 and (not line[op_start - 1].isspace()):
                op_start -= 1
            value = line[op_start:start] + value
        if _looks_like_invoice_number(value):
            return InvoiceField(name='invoice_no', value=value.strip(' .,:;#-'), confidence=0.9, evidence=line.strip(), note='matched an explicit invoice number label')
    for line in lines:
        match = _INVOICE_PREFIXED.search(line)
        if match is not None and _looks_like_invoice_number(match.group(0)):
            return InvoiceField(name='invoice_no', value=match.group(0).strip(' .,:;#-'), confidence=0.8, evidence=line.strip(), note='found an INV-... style identifier')
    for line in lines:
        match = _INVOICE_LOOSE.search(line)
        if match is not None and _looks_like_invoice_number(match.group(1)):
            return InvoiceField(name='invoice_no', value=match.group(1).strip(' .,:;#-'), confidence=0.55, evidence=line.strip(), note="only a loose 'invoice ...' match; verify this value")
    return _missing('invoice_no', 'no invoice number with a digit was found')

def _make_date(year: int, month: int, day: int) -> Optional[str]:
    if year < 100:
        year += 2000
    try:
        return date_class(year, month, day).isoformat()
    except ValueError:
        return None

def _date_candidates(lines: Sequence[str]) -> List[Tuple[float, str, str, str]]:
    candidates: List[Tuple[float, str, str, str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        is_date_line = 'date' in low or '日期' in stripped
        due_only = 'due date' in low and 'invoice date' not in low
        for match in re.finditer('(20\\d{2})\\s*年\\s*(\\d{1,2})\\s*月\\s*(\\d{1,2})\\s*日', stripped):
            iso = _make_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            if iso:
                candidates.append((_date_score(0.95, is_date_line, due_only), iso, stripped, 'read from the Chinese 年/月/日 date format'))
        for match in re.finditer('\\b(20\\d{2})[-/.](\\d{1,2})[-/.](\\d{1,2})\\b', stripped):
            iso = _make_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            if iso:
                candidates.append((_date_score(0.9, is_date_line, due_only), iso, stripped, ''))
        for match in re.finditer('\\b(\\d{1,2})[ \\t]+' + _MONTH_PATTERN + '[ \\t]+(\\d{4})\\b', stripped, re.IGNORECASE):
            iso = _make_date(int(match.group(3)), _MONTHS[match.group(2).lower()], int(match.group(1)))
            if iso:
                candidates.append((_date_score(0.9, is_date_line, due_only), iso, stripped, ''))
        for match in re.finditer('\\b' + _MONTH_PATTERN + '[ \\t]+(\\d{1,2}),?[ \\t]+(\\d{4})\\b', stripped, re.IGNORECASE):
            iso = _make_date(int(match.group(3)), _MONTHS[match.group(1).lower()], int(match.group(2)))
            if iso:
                candidates.append((_date_score(0.9, is_date_line, due_only), iso, stripped, ''))
        for match in re.finditer('\\b(\\d{1,2})[/.\\-](\\d{1,2})[/.\\-](\\d{2,4})\\b', stripped):
            first, second, year_raw = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
            year = year_raw + 2000 if year_raw < 100 else year_raw
            if first > 12 and second <= 12:
                iso = _make_date(year, second, first)
                note = ''
                confidence = 0.85
            elif second > 12 and first <= 12:
                iso = _make_date(year, first, second)
                note = ''
                confidence = 0.85
            elif first <= 12 and second <= 12:
                iso = _make_date(year, second, first)
                note = 'day/month order is ambiguous; assumed DD/MM/YYYY'
                confidence = 0.4
            else:
                continue
            if iso:
                candidates.append((_date_score(confidence, is_date_line, due_only), iso, stripped, note))
    return candidates

def _date_score(confidence: float, is_date_line: bool, due_only: bool) -> float:
    score = confidence
    if is_date_line:
        score = min(0.97, score + 0.05)
    if due_only:
        score -= 0.15
    return score

def _document_date(lines: Sequence[str]) -> InvoiceField:
    candidates = _date_candidates(lines)
    if not candidates:
        return _missing('date', 'no recognisable date found')
    best = max(candidates, key=lambda item: item[0])
    score, iso, evidence, note = best
    if note:
        note += '; verify against the source'
    confidence = min(0.95, score)
    return InvoiceField(name='date', value=iso, confidence=confidence, evidence=evidence, note=note)

_CURRENCY_CODES = ('USDC', 'USDT', 'USD', 'EUR', 'GBP', 'INR', 'JPY', 'CAD', 'AUD', 'CNY', 'RMB', 'SGD', 'CHF', 'HKD', 'NZD', 'ZAR', 'BRL', 'MXN', 'AED')

_CURRENCY_CODE_RE = re.compile('\\b(' + '|'.join(_CURRENCY_CODES) + ')\\b')

_SYMBOL_CURRENCY = {'$': ('USD', 0.55, 'the $ symbol is used by USD, CAD and AUD'), '€': ('EUR', 0.85, ''), '£': ('GBP', 0.85, ''), '₹': ('INR', 0.85, ''), '¥': ('JPY', 0.5, 'the ¥ symbol is used by JPY and CNY')}

def _currency(lines: Sequence[str], warnings: List[str]) -> InvoiceField:
    for line in lines:
        if '人民币' in line:
            return InvoiceField(name='currency', value='CNY', confidence=0.9, evidence=line.strip(), note='matched the 人民币 marker')
        if '￥' in line:
            return InvoiceField(name='currency', value='CNY', confidence=0.85, evidence=line.strip(), note='matched the fullwidth yuan sign ￥')
    counts: Dict[str, int] = {}
    symbol_counts: Dict[str, int] = {}
    currency_lines: List[str] = []
    for line in lines:
        for match in _CURRENCY_CODE_RE.finditer(line.upper()):
            code = match.group(1)
            if code == 'RMB':
                code = 'CNY'
            counts[code] = counts.get(code, 0) + 1
            if line.strip() not in currency_lines:
                currency_lines.append(line.strip())
        for symbol in _SYMBOL_CURRENCY:
            if symbol in line:
                symbol_counts[symbol] = symbol_counts.get(symbol, 0) + 1
    if counts:
        code = max(counts, key=lambda key: counts[key])
        conflict = None
        for symbol in symbol_counts:
            symbol_code = _SYMBOL_CURRENCY[symbol][0]
            if symbol_code != code:
                conflict = symbol
        if conflict:
            warnings.append(f'Currency conflict: the code {code} appears, but so does the symbol {conflict}; the explicit code was used.')
        return InvoiceField(name='currency', value=code, confidence=0.95, evidence=f'explicit code {code}', note='')
    if symbol_counts:
        symbol = max(symbol_counts, key=lambda key: symbol_counts[key])
        code, confidence, note = _SYMBOL_CURRENCY[symbol]
        evidence = f'symbol {symbol} appears {symbol_counts[symbol]} time(s)'
        if confidence < REVIEW_THRESHOLD:
            note = f'{note}; verify the currency before charging anything'
        return InvoiceField(name='currency', value=code, confidence=confidence, evidence=evidence, note=note)
    return _missing('currency', 'no currency code or symbol found')


# ---------------------------------------------------------------- 命令行

def _main(argv=None):
    import argparse
    import json as _json
    import sys as _sys

    ap = argparse.ArgumentParser(
        prog="docsmith_invoice.py",
        description="Read invoice text and return vendor, number, date and currency. "
                    "Standard library only.")
    ap.add_argument("textfile", help="a .txt file with the document text")
    a = ap.parse_args(argv)

    try:
        with open(a.textfile, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except FileNotFoundError:
        print(f"docsmith_invoice: file not found: {a.textfile}", file=_sys.stderr)
        return 3
    except OSError as e:
        print(f"docsmith_invoice: {e}", file=_sys.stderr)
        return 3

    lines = text.splitlines()
    warnings = []
    fields = {
        'vendor': _vendor(lines),
        'invoice_no': _invoice_number(lines),
        'date': _document_date(lines),
        'currency': _currency(lines, warnings),
    }
    if fields['vendor'].value is not None and not fields['vendor'].note:
        fields['vendor'].note = 'vendor names are heuristic; check the source document'
    for name, item in fields.items():
        if item.value is None:
            warnings.append(f'{name} was not found')

    print(_json.dumps({
        'source': a.textfile,
        'text_length': len(text),
        'needs_review': any(f.value is None or f.confidence < REVIEW_THRESHOLD
                             for f in fields.values()),
        'confidence_note': CONFIDENCE_NOTE,
        'fields': {name: f.to_dict() for name, f in fields.items()},
        'warnings': warnings,
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(_main())
