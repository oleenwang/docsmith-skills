"""table_inspect - check what a delimited file's columns actually hold.

Standard library only. Reads one local file; nothing is installed, uploaded or
sent anywhere over the network.

It sniffs the delimiter, cleans header names, drops columns that are completely
empty, and classifies every column as numeric, date-like, text or mixed. A
mostly numeric column stays text with a warning instead of being quietly
coerced, and numeric values with leading zeros stay text so identifiers are not
turned into numbers.

Per column you get non-empty count, empty-cell count, distinct count, min, max,
sum and a one-line verdict. --json gives a machine-readable report and
--csv-out also writes the cleaned rows back out.
"""

from __future__ import annotations
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path
from typing import Any, Dict, List, Optional, Iterable, Sequence, Tuple

NUMERIC = 'numeric'

DATE_LIKE = 'date-like'

TEXT = 'text'

MIXED = 'mixed'

EMPTY = 'empty'

_MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}

_CURRENCY_SYMBOLS = '$€£₩¥'

_NUMBER = '^[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)$'

_ISO_DATE = '^(\\d{4})-(\\d{1,2})-(\\d{1,2})$'

_ISO_DATETIME = '^(\\d{4})-(\\d{1,2})-(\\d{1,2})[T ](\\d{1,2}):(\\d{2})(?::(\\d{2}))?(?:\\.\\d+)?(?:Z|[+-]\\d{2}:?\\d{2})?$'

_ISO_SLASH = '^(\\d{4})/(\\d{1,2})/(\\d{1,2})$'

_ISO_DOT = '^(\\d{4})\\.(\\d{1,2})\\.(\\d{1,2})$'

_YEAR_MONTH = '^(\\d{4})-(\\d{2})$'

_DAY_MON_YEAR = '^(\\d{1,2})[ -]([A-Za-z]{3,9})[ -](\\d{2,4})$'

_MON_DAY_YEAR = '^([A-Za-z]{3,9})[ ]+(\\d{1,2}),?[ ]+(\\d{4})$'

_MON_YEAR = '^([A-Za-z]{3,9})[ ]+(\\d{4})$'

_AMBIGUOUS_DATE = '^\\d{1,2}[/.-]\\d{1,2}[/.-]\\d{2,4}$'

_LEADING_ZERO = '^[+-]?0\\d'

_SPACE_RUN = '\\s+'

@dataclass
class ColumnProfile:
    name: str
    kind: str
    non_empty: int
    nulls: int
    distinct: int
    min: Any = None
    max: Any = None
    total: Optional[float] = None
    unparsed: int = 0
    sample: List[str] = field(default_factory=list)
    verdict: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return {'name': self.name, 'kind': self.kind, 'non_empty': self.non_empty, 'nulls': self.nulls, 'distinct': self.distinct, 'min': self.min, 'max': self.max, 'sum': self.total, 'unparsed': self.unparsed, 'sample': list(self.sample), 'verdict': self.verdict}

@dataclass
class TableProfile:
    source: str
    delimiter: str
    encoding: str
    header: List[str]
    rows: List[List[Any]]
    columns: List[ColumnProfile]
    warnings: List[str] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return len(self.header)

    def to_dict(self) -> Dict[str, Any]:
        return {'source': self.source, 'delimiter': self.delimiter, 'encoding': self.encoding, 'row_count': self.row_count, 'column_count': self.column_count, 'header': list(self.header), 'rows': self.rows, 'columns': [column.to_dict() for column in self.columns], 'warnings': list(self.warnings)}

def _normalize_cell(cell: Any) -> Optional[str]:
    if cell is None:
        return None
    text = re.sub(_SPACE_RUN, ' ', str(cell)).strip()
    return text or None

def _unique_headers(header: List[Any]) -> List[str]:
    names: List[str] = []
    seen: Dict[str, int] = {}
    for index, raw in enumerate(header):
        base = re.sub(_SPACE_RUN, ' ', str(raw or '')).strip() or f'column_{index + 1}'
        key = base.lower()
        seen[key] = seen.get(key, 0) + 1
        names.append(base if seen[key] == 1 else f'{base}_{seen[key]}')
    return names

def load_profile(path: Any, delimiter: Optional[str]=None, has_header: bool=True) -> TableProfile:
    target = Path(path)
    raw = target.read_bytes()
    if not raw.strip():
        raise ValueError('The file is empty; there is nothing to check.')
    if b'\x00' in raw[:4096]:
        raise ValueError('The file contains NUL bytes, so it does not look like delimited text.')
    text, encoding, note = _decode(raw)
    if encoding == 'utf-8-sig':
        encoding = 'utf-8'
    profile = profile_text(text, delimiter=delimiter, has_header=has_header, source=target.as_posix(), encoding=encoding)
    if note:
        profile.warnings.insert(0, note)
    return profile

def _decode(raw: bytes):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return (raw.decode(encoding), encoding, None)
        except UnicodeDecodeError:
            continue
    return (raw.decode('utf-8', 'replace'), 'utf-8', 'The file is not valid UTF-8 or cp1252; undecodable bytes were replaced.')

def profile_text(text: str, delimiter: Optional[str]=None, has_header: bool=True, source: str='', encoding: str='utf-8') -> TableProfile:
    text = text.lstrip('\ufeff')
    if not text.strip():
        raise ValueError('The input is empty; nothing to check.')
    chosen = delimiter if delimiter is not None else sniff_delimiter(text)
    try:
        raw_rows = [row for row in csv.reader(io.StringIO(text), delimiter=chosen)]
    except csv.Error as exc:
        raise ValueError(f'Could not parse the delimited text: {exc}') from exc
    raw_rows = [row for row in raw_rows if any((cell.strip() for cell in row))]
    if not raw_rows:
        raise ValueError('The input has no rows with content.')
    warnings: List[str] = []
    if has_header:
        header = list(raw_rows[0])
        data_rows = raw_rows[1:]
        if not data_rows:
            raise ValueError('The file has a header but no data rows.')
    else:
        width = max((len(row) for row in raw_rows), default=0)
        header = [f'column_{index + 1}' for index in range(width)]
        data_rows = raw_rows
        warnings.append('No header row was declared; columns are named column_1, column_2, ...')
    profile = profile_table(header, data_rows, delimiter=chosen, source=source, encoding=encoding)
    profile.warnings[0:0] = warnings
    return profile

def profile_table(header: List[Any], rows: List[List[Any]], delimiter: str=',', source: str='', encoding: str='utf-8') -> TableProfile:
    warnings: List[str] = []
    names = _unique_headers(header)
    width = len(names)
    cleaned: List[List[Optional[str]]] = []
    ragged = 0
    for row in rows:
        cells = [_normalize_cell(cell) for cell in row]
        if len(cells) < width:
            ragged += 1
            cells.extend([None] * (width - len(cells)))
        elif len(cells) > width:
            ragged += 1
            cells = cells[:width]
        if any((cell is not None for cell in cells)):
            cleaned.append(cells)
    if ragged:
        warnings.append(f'{ragged} row(s) did not match the header width; padded or truncated.')
    if not cleaned:
        raise ValueError('The input has no data rows with content.')
    keep = [index for index in range(width) if any((row[index] is not None for row in cleaned))]
    dropped = width - len(keep)
    if dropped:
        warnings.append(f'Dropped {dropped} column(s) that were completely empty.')
    names = [names[index] for index in keep]
    cleaned = [[row[index] for index in keep] for row in cleaned]
    if not names:
        raise ValueError('Every column is empty; there is nothing to check.')
    columns: List[ColumnProfile] = []
    final_rows: List[List[Any]] = [[] for _ in cleaned]
    for index, name in enumerate(names):
        values = [row[index] for row in cleaned]
        column, coerced, note = _profile_column(name, values)
        if note:
            warnings.append(note)
        columns.append(column)
        for row_index, value in enumerate(coerced):
            final_rows[row_index].append(value)
    return TableProfile(source=source, delimiter=delimiter, encoding=encoding, header=names, rows=final_rows, columns=columns, warnings=warnings)

def _profile_column(name: str, values: List[Optional[str]]):
    non_empty = [value for value in values if value is not None]
    sample = [str(value) for value in non_empty[:3]]
    nulls = len(values) - len(non_empty)
    if not non_empty:
        column = ColumnProfile(name=name, kind=EMPTY, non_empty=0, nulls=len(values), distinct=0, verdict='empty column; drop it or fill it before use')
        return (column, list(values), None)
    distinct = len({str(value) for value in non_empty})
    numeric = [(value, parse_number(value)) for value in non_empty]
    numeric = [(value, number) for value, number in numeric if number is not None]
    numeric_ratio = len(numeric) / len(non_empty)
    dated = [(value, parse_date(value)) for value in non_empty]
    dated = [(value, canon) for value, canon in dated if canon is not None]
    date_ratio = len(dated) / len(non_empty)
    unparsed = len(non_empty) - max(len(numeric), len(dated))
    ambiguous = [value for value in non_empty if parse_number(value) is None and parse_date(value) is None and re.match(_AMBIGUOUS_DATE, str(value))]
    note = None
    if numeric_ratio == 1.0:
        zeros = [value for value in non_empty if re.match(_LEADING_ZERO, str(value))]
        if zeros:
            note = f'Column {name!r} holds numbers but {len(zeros)} value(s) start with 0 (for example {zeros[0]!r}); kept as text so the leading zeros are not lost.'
            column = ColumnProfile(name=name, kind=TEXT, non_empty=len(non_empty), nulls=nulls, distinct=distinct, unparsed=0, sample=sample, verdict=_verdict(TEXT, len(non_empty), nulls, distinct, 0))
            return (column, list(values), note)
        numbers = [number for _, number in numeric]
        mapping = {value: number for value, number in numeric}
        coerced = [None if value is None else _typed(mapping[value]) for value in values]
        total = round(sum(numbers), 10)
        column = ColumnProfile(name=name, kind=NUMERIC, non_empty=len(non_empty), nulls=nulls, distinct=distinct, min=_typed(min(numbers)), max=_typed(max(numbers)), total=_typed(total), unparsed=0, sample=sample, verdict=_verdict(NUMERIC, len(non_empty), nulls, distinct, 0))
        return (column, coerced, None)
    if date_ratio == 1.0:
        canon = [value for _, value in dated]
        grains = {len(value) for value in canon}
        if len(grains) == 1:
            column = ColumnProfile(name=name, kind=DATE_LIKE, non_empty=len(non_empty), nulls=nulls, distinct=distinct, min=min(canon), max=max(canon), unparsed=0, sample=sample, verdict=_verdict(DATE_LIKE, len(non_empty), nulls, distinct, 0))
            return (column, list(values), None)
        note = f'Column {name!r} mixes day-level and month-level dates; kept as text.'
        column = ColumnProfile(name=name, kind=MIXED, non_empty=len(non_empty), nulls=nulls, distinct=distinct, unparsed=0, sample=sample, verdict=_verdict(MIXED, len(non_empty), nulls, distinct, 0))
        return (column, list(values), note)
    best = max(numeric_ratio, date_ratio)
    kind = MIXED if best >= 0.5 else TEXT
    if numeric_ratio >= 0.9:
        note = f'Column {name!r} is {numeric_ratio:.0%} numeric but {len(non_empty) - len(numeric)} value(s) did not parse as numbers, so the column was kept as text. Check those cells before summing.'
    elif date_ratio >= 0.9:
        note = f'Column {name!r} is {date_ratio:.0%} date-like but {len(non_empty) - len(dated)} value(s) did not parse as dates, so the column was kept as text.'
    elif numeric_ratio > 0.0:
        note = f'Column {name!r} is only {numeric_ratio:.0%} numeric; kept as text.'
    elif ambiguous:
        note = f'Column {name!r} looks like dates but the day/month order is ambiguous (for example {ambiguous[0]!r}); values were left as text rather than guessed.'
    column = ColumnProfile(name=name, kind=kind, non_empty=len(non_empty), nulls=nulls, distinct=distinct, unparsed=unparsed, sample=sample, verdict=_verdict(kind, len(non_empty), nulls, distinct, unparsed))
    return (column, list(values), note)

def _verdict(kind: str, non_empty: int, nulls: int, distinct: int, unparsed: int) -> str:
    if kind == NUMERIC:
        if distinct == 1:
            return 'constant numeric value; not useful as a measure'
        if nulls:
            return f'numeric with {nulls} empty cell(s); decide how to treat them before summing'
        return 'clean numeric column; safe to sum'
    if kind == DATE_LIKE:
        if nulls:
            return f'date-like with {nulls} empty cell(s); one unambiguous format'
        return 'date-like in one unambiguous format'
    if kind == MIXED:
        return f'{unparsed} of {non_empty} non-empty cell(s) do not fit the dominant type; review before summing'
    if nulls:
        return f'text with {nulls} empty cell(s) and {distinct} distinct value(s)'
    if distinct == non_empty:
        return 'all values distinct; looks like an identifier'
    if distinct == 1:
        return 'constant text value'
    if distinct <= max(2, non_empty // 5):
        return f'text with {distinct} distinct value(s); categorical candidate'
    return f'text with {distinct} distinct value(s); not arithmetic'

def parse_number(raw: Any) -> Optional[float]:
    text = str(raw).strip()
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
        whole = text.split('.')[0]
        groups = whole.split(',')
        if len(groups) < 2 or not all((len(group) == 3 for group in groups[1:])):
            return None
        if not groups[0].lstrip('+-').isdigit():
            return None
        text = text.replace(',', '')
    if text.endswith('-'):
        negative = True
        text = text[:-1]
    if not re.match(_NUMBER, text):
        return None
    value = float(text)
    return -value if negative else value

def parse_date(raw: Any) -> Optional[str]:
    text = str(raw).strip()
    if not text:
        return None
    for pattern in (_ISO_DATE, _ISO_DATETIME, _ISO_SLASH, _ISO_DOT):
        match = re.match(pattern, text)
        if match:
            return _iso(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    match = re.match(_YEAR_MONTH, text)
    if match:
        month = int(match.group(2))
        return _month_key(int(match.group(1)), month) if 1 <= month <= 12 else None
    match = re.match(_DAY_MON_YEAR, text)
    if match:
        month = _month_number(match.group(2))
        if month:
            return _iso(_year(int(match.group(3))), month, int(match.group(1)))
        return None
    match = re.match(_MON_DAY_YEAR, text)
    if match:
        month = _month_number(match.group(1))
        if month:
            return _iso(int(match.group(3)), month, int(match.group(2)))
        return None
    match = re.match(_MON_YEAR, text)
    if match:
        month = _month_number(match.group(1))
        if month:
            return _month_key(int(match.group(2)), month)
    return None

def _month_key(year: int, month: int) -> str:
    return '%04d-%02d' % (year, month)

def _month_number(text: Any) -> Optional[int]:
    return _MONTHS.get(str(text).strip().lower()[:3])

def _year(value: int) -> int:
    if 100 > value:
        return 2000 + value if value < 70 else 1900 + value
    return value

def _iso(year: int, month: int, day: int) -> Optional[str]:
    try:
        return _date(year, month, day).isoformat()
    except ValueError:
        return None

def _typed(number: float):
    return int(number) if float(number).is_integer() else float(number)

CANDIDATE_DELIMITERS: Tuple[str, ...] = (',', '\t', ';', '|')

def sniff_delimiter(sample: str) -> str:
    lines = [line for line in sample.splitlines() if line.strip()][:30]
    if not lines:
        return ','
    best = ','
    best_score = -1.0
    for candidate in CANDIDATE_DELIMITERS:
        counts = [line.count(candidate) for line in lines]
        nonzero = [count for count in counts if count > 0]
        if not nonzero:
            continue
        mode = max(set(nonzero), key=nonzero.count)
        coverage = len(nonzero) / len(lines)
        consistency = nonzero.count(mode) / len(nonzero)
        score = coverage * consistency + min(mode, 8) * 0.01
        if score > best_score:
            best_score = score
            best = candidate
    return best


# ---------------------------------------------------------------- command line


def _show(value):
    if value is None:
        return "-"
    if isinstance(value, float):
        return str(_typed(value))
    return str(value)


def _main(argv=None):
    import argparse
    import json
    import sys

    ap = argparse.ArgumentParser(
        prog="table_inspect.py",
        description="Check what a delimited file's columns actually hold. "
                    "Standard library only.")
    ap.add_argument("file", help="CSV, TSV or other delimited text file")
    ap.add_argument("--delimiter", default=None,
                    help="force a delimiter, for example ';' or a tab")
    ap.add_argument("--no-header", action="store_true",
                    help="the file has no header row")
    ap.add_argument("--csv-out", default=None,
                    help="also write the cleaned rows to this CSV file")
    ap.add_argument("--json", action="store_true",
                    help="print a JSON object instead of a text report")
    options = ap.parse_args(argv)

    try:
        profile = load_profile(options.file, delimiter=options.delimiter,
                               has_header=not options.no_header)
    except ValueError as exc:
        print(f"table_inspect: {exc}", file=sys.stderr)
        return 4
    except FileNotFoundError:
        print(f"table_inspect: file not found: {options.file}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"table_inspect: {exc}", file=sys.stderr)
        return 3

    if options.csv_out:
        with open(options.csv_out, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(profile.header)
            for row in profile.rows:
                writer.writerow(["" if value is None else str(value) for value in row])

    if options.json:
        print(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2, default=str))
    else:
        print("columns: " + ", ".join(profile.header))
        print(f"rows: {profile.row_count}   delimiter: {profile.delimiter!r}   "
              f"encoding: {profile.encoding}")
        for column in profile.columns:
            print(f"  - {column.name}: {column.kind}  non_empty={column.non_empty} "
                  f"nulls={column.nulls} distinct={column.distinct} "
                  f"min={_show(column.min)} max={_show(column.max)} "
                  f"sum={_show(column.total)}")
            print(f"      verdict: {column.verdict}")
    for warning in profile.warnings:
        print(f"table_inspect: warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(_main())
