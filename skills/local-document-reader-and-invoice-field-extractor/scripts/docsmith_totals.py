"""docsmith_totals - pull the money fields out of an invoice.

Standard library only. No installation and no network access.

It reads a plain text file (produce one with docsmith_read.py or
docsmith_read_pdf.py) and returns total, tax, tax rate and the number of
line items. Every value comes with a confidence score and the exact line it
was taken from. A value that is not found is returned empty with a note; it
is never derived from another number without saying so.

The identity fields (vendor, invoice number, date, currency) are in
docsmith_invoice.py.

The confidence score is a rule-strength score in [0, 1]. It is not a
calibrated probability. Treat anything below 0.6 as needing a human check.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from datetime import date as date_class
from typing import Any, Dict, List, Optional, Sequence, Tuple
import csv
import io
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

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

_AMOUNT_RE = re.compile('(?:[$€£₹¥]\\s*)?\\(?-?(?:\\d[\\d,\\u00a0]*(?:\\.\\d+)?|\\.\\d+)\\)?')

_RATE = re.compile('(\\d{1,2}(?:\\.\\d+)?)\\s*%')

def _amount_matches(line: str) -> List[Tuple[float, int]]:
    cleaned = _DATE_LIKE.sub(lambda match: ' ' * len(match.group(0)), line)
    matches: List[Tuple[float, int]] = []
    for match in _AMOUNT_RE.finditer(cleaned):
        if cleaned.startswith('%', match.end()):
            continue
        value = parse_number(match.group(0))
        if value is not None:
            matches.append((value, match.start()))
    return matches

def _first_number_after(line: str, position: int) -> Optional[float]:
    matches = _amount_matches(line)
    for value, start in matches:
        if start >= position:
            return value
    return None

def _missing(name: str, note: str='') -> InvoiceField:
    return InvoiceField(name=name, value=None, confidence=0.0, evidence='', note=note)

_TOTAL_LABELS: Sequence[Tuple[str, float]] = (('价税合计', 0.95), ('合计金额', 0.8), ('amount due', 0.95), ('total due', 0.95), ('balance due', 0.9), ('grand total', 0.92), ('invoice total', 0.92), ('total amount', 0.9), ('total', 0.75))

def _total_label_hits(line: str) -> List[Tuple[int, float, str, int]]:
    low = line.lower()
    hits: List[Tuple[int, float, str, int]] = []
    if '大写' in low:
        return hits
    for priority, (label, confidence) in enumerate(_TOTAL_LABELS):
        start = 0
        while True:
            position = low.find(label, start)
            if position == -1:
                break
            start = position + 1
            if not _is_word(low, position, len(label)):
                continue
            if label == 'total':
                before = low[:position].rstrip()
                after = low[position + len(label):].lstrip()
                if before.endswith('sub') or before.endswith('sub-'):
                    continue
                if after.startswith(('tax', 'vat', 'gst', 'discount')):
                    continue
            hits.append((priority, confidence, label, position))
    return hits

def _is_word(text: str, position: int, length: int) -> bool:
    before_ok = position == 0 or not text[position - 1].isalnum()
    after_ok = position + length >= len(text) or not text[position + length].isalnum()
    return before_ok and after_ok

def _total(lines: Sequence[str], warnings: List[str]) -> InvoiceField:
    candidates: List[Tuple[int, float, float, str, str]] = []
    for line in lines:
        hits = _total_label_hits(line)
        if not hits:
            continue
        hits.sort(key=lambda item: item[0])
        priority, confidence, label, position = hits[0]
        value = _first_number_after(line, position)
        note = ''
        if value is None:
            amounts = _amount_matches(line)
            if not amounts:
                continue
            value = amounts[-1][0]
            confidence -= 0.2
            note = 'the amount appears before the label; verify the row layout'
        candidates.append((priority, confidence, value, line.strip(), note))
    if not candidates:
        return _missing('total', 'no total-like label with an amount was found')
    best_priority = min((candidate[0] for candidate in candidates))
    best = [candidate for candidate in candidates if candidate[0] == best_priority]
    chosen = best[0]
    priority, confidence, value, evidence, note = chosen
    distinct = {round(candidate[2], 2) for candidate in best}
    if len(best) > 1 and len(distinct) > 1:
        alternatives = ', '.join((f'{candidate[2]:,.2f} ({candidate[3]})' for candidate in best))
        note = f'conflicting {_TOTAL_LABELS[priority][0]!r} lines: {alternatives}; used the first one'
        confidence = 0.45
        warnings.append('Multiple conflicting totals were found; the total is not safe to auto-post.')
    return InvoiceField(name='total', value=round(value, 2), confidence=confidence, evidence=evidence, note=note)

_TAX_LABELS: Sequence[Tuple[str, float]] = (('合计税额', 0.9), ('税额合计', 0.9), ('税额', 0.7), ('sales tax', 0.9), ('tax amount', 0.9), ('vat', 0.85), ('gst', 0.85), ('tax', 0.7))

def _tax(lines: Sequence[str]) -> Tuple[InvoiceField, InvoiceField]:
    amount_field: Optional[InvoiceField] = None
    rate_field: Optional[InvoiceField] = None
    for line in lines:
        low = line.lower()
        position = -1
        label_confidence = 0.0
        for label, confidence in _TAX_LABELS:
            found = low.find(label)
            if found != -1 and _is_word(low, found, len(label)):
                position = found
                label_confidence = confidence
                break
        if position == -1:
            continue
        amount = _first_number_after(line, position)
        if amount is not None and amount_field is None:
            amount_field = InvoiceField(name='tax', value=round(amount, 2), confidence=min(0.9, label_confidence + 0.05), evidence=line.strip(), note='')
        rate_match = _RATE.search(line, position)
        if rate_match is not None and rate_field is None:
            rate = parse_number(rate_match.group(1))
            if rate is not None:
                rate_field = InvoiceField(name='tax_rate', value=rate, confidence=0.85, evidence=line.strip(), note='percentage shown on the document')
        if amount_field is not None and rate_field is not None:
            break
    if amount_field is None:
        amount_field = _missing('tax', 'no tax amount found; it was not derived from the total or a rate')
    if rate_field is None:
        rate_field = _missing('tax_rate', 'no percentage rate found')
    return (amount_field, rate_field)

_ITEM_HEADER_HINTS = ('description', 'item', 'product', 'service', 'qty', 'quantity', 'unit price', 'unit cost', 'price', 'amount', 'hours')

_STOP_HINTS = ('subtotal', 'sub-total', 'sub total', 'total', 'tax', 'vat', 'gst', 'amount due', 'balance due', 'discount')

_SKIP_ROW_HINTS = _STOP_HINTS + ('invoice', 'date', 'ref', 'number')

def _line_items(lines: Sequence[str]) -> InvoiceField:
    for index, line in enumerate(lines):
        low = line.lower()
        header_hits = sum((1 for hint in _ITEM_HEADER_HINTS if hint in low))
        if header_hits < 2:
            continue
        count = 0
        for following in lines[index + 1:]:
            following_low = following.lower()
            if not following.strip():
                continue
            if any((stop in following_low for stop in _STOP_HINTS)):
                break
            if not re.search('[A-Za-z]', following):
                continue
            if len(_amount_matches(following)) >= 1:
                count += 1
        return InvoiceField(name='line_items', value=count, confidence=0.8, evidence=line.strip(), note=f'counted non-empty rows after the item header at line {index + 1}')
    fallback = 0
    for line in lines:
        low = line.lower()
        if any((stop in low for stop in _SKIP_ROW_HINTS)):
            continue
        if not re.search('[A-Za-z]', line):
            continue
        if len(_amount_matches(line)) >= 2:
            fallback += 1
    if fallback:
        return InvoiceField(name='line_items', value=fallback, confidence=0.35, evidence='counted lines with a label and at least two amounts', note='no item table header was found; this count is a rough estimate')
    return _missing('line_items', 'no item rows could be counted')

_CURRENCY_SYMBOLS = '$€£₩¥'

_NUMBER = re.compile('^[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)$')

def parse_number(raw: str) -> Optional[float]:
    text = raw.strip()
    if not text:
        return None
    negative = False
    if text.startswith('(') and text.endswith(')'):
        negative = True
        text = text[1:-1].strip()
    if text.endswith('%'):
        text = text[:-1].strip()
    if text and text[0] in _CURRENCY_SYMBOLS:
        text = text[1:].strip()
    if text and text[-1] in _CURRENCY_SYMBOLS:
        text = text[:-1].strip()
    text = text.replace('\xa0', ' ').replace(' ', '')
    if not text:
        return None
    has_comma = ',' in text
    has_dot = '.' in text
    if has_comma and has_dot and (text.rfind(',') > text.rfind('.')):
        return None
    if has_dot and text.count('.') > 1:
        return None
    if has_comma:
        text = text.replace(',', '')
    if text.endswith('-'):
        negative = True
        text = text[:-1]
    if not _NUMBER.match(text):
        return None
    value = float(text)
    return -value if negative else value


# ---------------------------------------------------------------- 命令行

def _main(argv=None):
    import argparse
    import json as _json
    import sys as _sys

    ap = argparse.ArgumentParser(
        prog="docsmith_totals.py",
        description="Read invoice text and return total, tax and line item count. "
                    "Standard library only.")
    ap.add_argument("textfile", help="a .txt file with the document text")
    a = ap.parse_args(argv)

    try:
        with open(a.textfile, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except FileNotFoundError:
        print(f"docsmith_totals: file not found: {a.textfile}", file=_sys.stderr)
        return 3
    except OSError as e:
        print(f"docsmith_totals: {e}", file=_sys.stderr)
        return 3

    lines = text.splitlines()
    warnings = []
    tax_field, rate_field = _tax(lines)
    fields = {
        'total': _total(lines, warnings),
        'tax': tax_field,
        'tax_rate': rate_field,
        'line_items': _line_items(lines),
    }
    if tax_field.value is None and rate_field.value is not None:
        warnings.append('A tax rate was found but no tax amount; the amount was not '
                        'calculated because the taxable base is unknown.')
    if tax_field.value is not None and fields['total'].value is not None \
            and tax_field.value > fields['total'].value:
        warnings.append('The tax amount is larger than the total; one of them is '
                        'probably wrong.')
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
