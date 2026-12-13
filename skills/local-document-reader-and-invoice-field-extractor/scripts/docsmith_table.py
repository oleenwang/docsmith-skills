"""docsmith_table - normalise a delimited file into typed columns.

Standard library only. No installation and no network access.

It sniffs the delimiter, cleans the header names, drops columns that are
completely empty, and decides for every column whether it holds numbers or
text. A column that is only mostly numeric is deliberately kept as text, so
that no value is silently changed. Per-column statistics come with it.

Run docsmith_read.py or docsmith_read_pdf.py first if the source is a PDF or
a DOCX.
"""

from __future__ import annotations
import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

CANDIDATE_DELIMITERS: Tuple[str, ...] = (',', '\t', ';', '|')

_WHITESPACE_RUN = re.compile('\\s+')

_CURRENCY_SYMBOLS = '$€£₩¥'

_NUMBER = re.compile('^[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)$')

@dataclass
class ColumnStats:
    name: str
    kind: str
    non_empty: int
    nulls: int
    unique: int
    min: Optional[float] = None
    max: Optional[float] = None
    sum: Optional[float] = None
    mean: Optional[float] = None
    unparsed: int = 0
    sample: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {'name': self.name, 'kind': self.kind, 'non_empty': self.non_empty, 'nulls': self.nulls, 'unique': self.unique, 'min': self.min, 'max': self.max, 'sum': self.sum, 'mean': self.mean, 'unparsed': self.unparsed, 'sample': list(self.sample)}

@dataclass
class Table:
    header: List[str]
    rows: List[List[Any]]
    stats: List[ColumnStats]
    delimiter: str
    warnings: List[str] = field(default_factory=list)
    source: str = ''

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return len(self.header)

    def to_dicts(self) -> List[Dict[str, Any]]:
        return [dict(zip(self.header, row)) for row in self.rows]

    def to_dict(self) -> Dict[str, Any]:
        return {'source': self.source, 'delimiter': self.delimiter, 'row_count': self.row_count, 'column_count': self.column_count, 'header': list(self.header), 'rows': self.rows, 'stats': [stat.to_dict() for stat in self.stats], 'warnings': list(self.warnings)}

def load_table(path: Any, delimiter: Optional[str]=None, has_header: bool=True) -> Table:
    text = Path(path).read_text(encoding='utf-8-sig', errors='replace')
    table = parse_table(text, delimiter=delimiter, has_header=has_header)
    table.source = str(path)
    return table

def parse_table(text: str, delimiter: Optional[str]=None, has_header: bool=True) -> Table:
    text = text.lstrip('\ufeff')
    if not text.strip():
        raise ValueError('The input is empty; nothing to parse.')
    chosen = delimiter if delimiter is not None else sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=chosen)
    try:
        raw_rows = [row for row in reader]
    except csv.Error as exc:
        raise ValueError(f'Could not parse the delimited text: {exc}') from exc
    raw_rows = [row for row in raw_rows if any((cell.strip() for cell in row))]
    if not raw_rows:
        raise ValueError('The input has no rows with content.')
    if has_header:
        header = list(raw_rows[0])
        data_rows = raw_rows[1:]
    else:
        width = infer_header_width(raw_rows)
        header = [f'column_{index + 1}' for index in range(width)]
        data_rows = raw_rows
    return normalize(header, data_rows, delimiter=chosen)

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

def infer_header_width(rows: Iterable[Sequence[str]]) -> int:
    return max((len(row) for row in rows), default=0)

def normalize(header: Sequence[Any], rows: Sequence[Sequence[str]], delimiter: str=',') -> Table:
    warnings: List[str] = []
    names = _unique_headers(header)
    width = len(names)
    cleaned_rows: List[List[Optional[str]]] = []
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
            cleaned_rows.append(cells)
    if ragged:
        warnings.append(f'{ragged} row(s) did not match the header width; padded or truncated.')
    names, cleaned_rows = _drop_empty_columns(names, cleaned_rows, warnings)
    if not names:
        raise ValueError('Every column is empty; nothing to normalize.')
    stats: List[ColumnStats] = []
    final_rows: List[List[Any]] = [[] for _ in cleaned_rows]
    for column_index, name in enumerate(names):
        values = [row[column_index] for row in cleaned_rows]
        coerced, stat, note = _coerce_column(name, values)
        if note:
            warnings.append(note)
        stats.append(stat)
        for row_index, value in enumerate(coerced):
            final_rows[row_index].append(value)
    return Table(header=names, rows=final_rows, stats=stats, delimiter=delimiter, warnings=warnings)

def _normalize_cell(cell: Any) -> Optional[str]:
    if cell is None:
        return None
    text = _WHITESPACE_RUN.sub(' ', str(cell)).strip()
    return text or None

def _unique_headers(header: Sequence[Any]) -> List[str]:
    names: List[str] = []
    seen: Dict[str, int] = {}
    for index, raw in enumerate(header):
        base = _WHITESPACE_RUN.sub(' ', str(raw or '')).strip() or f'column_{index + 1}'
        key = base.lower()
        seen[key] = seen.get(key, 0) + 1
        names.append(base if seen[key] == 1 else f'{base}_{seen[key]}')
    return names

def _drop_empty_columns(names: List[str], rows: List[List[Optional[str]]], warnings: List[str]) -> Tuple[List[str], List[List[Optional[str]]]]:
    keep = [index for index in range(len(names)) if any((row[index] is not None for row in rows))]
    dropped = len(names) - len(keep)
    if dropped:
        warnings.append(f'Dropped {dropped} column(s) that were completely empty.')
    return ([names[index] for index in keep], [[row[index] for index in keep] for row in rows])

def _coerce_column(name: str, values: Sequence[Optional[str]]) -> Tuple[List[Any], ColumnStats, Optional[str]]:
    non_empty = [value for value in values if value is not None]
    sample = [str(value) for value in non_empty[:3]]
    unique = {str(value) for value in non_empty}
    if not non_empty:
        return ([None for _ in values], ColumnStats(name=name, kind='empty', non_empty=0, nulls=len(values), unique=0, sample=[]), None)
    parsed = [(value, parse_number(value)) for value in non_empty]
    good = [(raw, number) for raw, number in parsed if number is not None]
    ratio = len(good) / len(non_empty)
    if ratio < 1.0:
        kind = 'mixed' if ratio >= 0.5 else 'text'
        note = None
        if ratio >= 0.9:
            note = f'Column {name!r} is {ratio:.0%} numeric but {len(non_empty) - len(good)} value(s) did not parse as numbers, so the column was kept as text.'
        elif ratio > 0.0:
            note = f'Column {name!r} is only {ratio:.0%} numeric; kept as text.'
        stat = ColumnStats(name=name, kind=kind, non_empty=len(non_empty), nulls=len(values) - len(non_empty), unique=len(unique), unparsed=len(non_empty) - len(good), sample=sample)
        return (list(values), stat, note)
    numbers = [number for _, number in good]
    mapping = {raw: number for raw, number in good}
    coerced: List[Any] = []
    for value in values:
        if value is None:
            coerced.append(None)
        else:
            number = mapping[value]
            coerced.append(int(number) if number.is_integer() else number)
    total = sum(numbers)
    stat = ColumnStats(name=name, kind='numeric', non_empty=len(non_empty), nulls=len(values) - len(non_empty), unique=len(unique), min=min(numbers), max=max(numbers), sum=total, mean=total / len(numbers), unparsed=len(non_empty) - len(good), sample=sample)
    return (coerced, stat, None)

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
    import csv as _csv
    import json as _json
    import sys as _sys

    ap = argparse.ArgumentParser(
        prog="docsmith_table.py",
        description="Normalise a delimited file. Standard library only.")
    ap.add_argument("file", help="CSV, TSV or other delimited file")
    ap.add_argument("--delimiter", default=None, help="force a delimiter, for example ';'")
    ap.add_argument("--no-header", action="store_true", help="the file has no header row")
    ap.add_argument("--csv-out", default=None, help="also write the cleaned rows to this CSV file")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a text table")
    a = ap.parse_args(argv)

    try:
        t = load_table(a.file, delimiter=a.delimiter, has_header=not a.no_header)
    except ValueError as e:
        print(f"docsmith_table: {e}", file=_sys.stderr)
        return 4
    except FileNotFoundError:
        print(f"docsmith_table: file not found: {a.file}", file=_sys.stderr)
        return 3
    except OSError as e:
        print(f"docsmith_table: {e}", file=_sys.stderr)
        return 3

    if a.csv_out:
        with open(a.csv_out, "w", encoding="utf-8", newline="") as fh:
            w = _csv.writer(fh)
            w.writerow(t.header)
            for row in t.rows:
                w.writerow(["" if c is None else c for c in row])

    if a.json:
        print(_json.dumps({
            "source": t.source,
            "delimiter": t.delimiter,
            "header": t.header,
            "row_count": len(t.rows),
            "rows": t.rows,
            "stats": [vars(s) for s in t.stats],
            "warnings": list(t.warnings),
        }, ensure_ascii=False, indent=2, default=str))
    else:
        print("columns: " + ", ".join(t.header))
        print(f"rows: {len(t.rows)}   delimiter: {t.delimiter!r}")
        for s in t.stats:
            print(f"  - {s.name}: {s.kind}  non_empty={s.non_empty} nulls={s.nulls} "
                  f"unique={s.unique} min={s.min} max={s.max} sum={s.sum}")
    for w in t.warnings:
        print(f"docsmith_table: warning: {w}", file=_sys.stderr)
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(_main())
