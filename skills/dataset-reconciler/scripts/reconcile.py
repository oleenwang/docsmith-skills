"""reconcile - say what really changed between two versions of one table.

Standard library only; both files are read from disk and nothing is sent
anywhere. Differences that are only formatting (decimal comma, thousands
separators, date layouts, whitespace) are normalised before the comparison and
counted separately, so a re-export that reformatted its numbers is not a page
of false changes.

Exit codes: 0 identical, 1 differences found, 2 usage error, 3 unreadable file.
"""

import argparse
import csv
import io
import json
import re
import sys
from datetime import date as _date
from pathlib import Path

DELIMITERS = (',', '\t', ';', '|')
NUMBER_RE = r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$'
MAX_ROWS = 50

# Unambiguous date layouts only: a day/month order that reads two ways is never
# guessed, so 03/04/2024 stays text and is compared as text.
DATES = (
    (r'^(\d{4})-(\d{1,2})-(\d{1,2})$', 'ymd'),
    (r'^(\d{4})/(\d{1,2})/(\d{1,2})$', 'ymd'),
    (r'^(\d{4})\.(\d{1,2})\.(\d{1,2})$', 'ymd'),
    (r'^(\d{4})-(\d{1,2})-(\d{1,2})[T ]\d{1,2}:\d{2}', 'ymd'),
    (r'^(\d{1,2})[ -]([A-Za-z]{3,9})[ -](\d{2,4})$', 'dmy'),
    (r'^([A-Za-z]{3,9})[ ]+(\d{1,2}),?[ ]+(\d{4})$', 'mdy'),
)
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7,
          'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}

# Name fragments that make a column a likely key. Lower rank wins.
KEY_HINTS = ('id', 'key', 'ref', 'reference', 'number', 'no', 'num', 'code',
             'account', 'acct', 'invoice', 'order', 'sku', 'transaction',
             'entry', 'line')


class UsageError(Exception):
    pass


# --- parsing

def decode_bytes(raw):
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return raw.decode(encoding), ('utf-8' if encoding == 'utf-8-sig' else encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', 'replace'), 'utf-8'


def sniff_delimiter(text):
    lines = [line for line in text.splitlines() if line.strip()][:30]
    best, best_score = ',', -1.0
    for candidate in DELIMITERS:
        counts = [line.count(candidate) for line in lines]
        nonzero = [count for count in counts if count > 0]
        if not nonzero:
            continue
        mode = max(set(nonzero), key=nonzero.count)
        score = ((len(nonzero) / len(lines)) * (nonzero.count(mode) / len(nonzero))
                 + min(mode, 8) * 0.01)
        if score > best_score:
            best, best_score = candidate, score
    return best


def clean_cell(cell):
    return re.sub(r'\s+', ' ', str(cell)).strip()


def canonical_name(name):
    return re.sub(r'[^0-9a-z]+', '', str(name).lower())


def load_table(path, delimiter=None):
    raw = Path(path).read_bytes()
    if not raw.strip():
        raise ValueError('the file is empty; there is nothing to compare')
    if b'\x00' in raw[:4096]:
        raise ValueError('the file contains NUL bytes, so it is not delimited text')
    text, encoding = decode_bytes(raw)
    chosen = delimiter or sniff_delimiter(text)
    try:
        parsed = [row for row in csv.reader(io.StringIO(text), delimiter=chosen)]
    except csv.Error as exc:
        raise ValueError('the delimited text could not be parsed: %s' % exc)
    parsed = [row for row in parsed if any(str(cell).strip() for cell in row)]
    if len(parsed) < 2:
        raise ValueError('the file needs a header row and at least one data row')

    display, canonical, seen = [], [], {}
    for index, cell in enumerate(parsed[0]):
        name = clean_cell(cell) or 'column_%d' % (index + 1)
        base = canonical_name(name) or 'column%d' % (index + 1)
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            base = '%s%d' % (base, seen[base])
        display.append(name)
        canonical.append(base)

    width = len(canonical)
    rows, trimmed = [], 0
    for row in parsed[1:]:
        cells = [clean_cell(cell) for cell in row]
        if len(cells) != width:
            cells = (cells + [''] * width)[:width]
        for index in range(width):
            if str(row[index] if index < len(row) else '') != cells[index]:
                trimmed += 1
        if any(cells):
            rows.append(dict(zip(canonical, cells)))
    if not rows:
        raise ValueError('the file has no data rows with content')
    # A trailing delimiter leaves one all-empty column; drop all of them so a
    # re-export that gained or lost an empty column is not a schema difference.
    mapping = dict(zip(canonical, display))
    kept = [name for name in canonical if any(row[name] for row in rows)]
    if not kept:
        raise ValueError('every column is empty; there is nothing to compare')
    if len(kept) != len(canonical):
        rows = [{name: row[name] for name in kept} for row in rows]
        mapping = {name: mapping[name] for name in kept}
    return {'path': str(path), 'delimiter': chosen, 'encoding': encoding,
            'columns': [mapping[name] for name in kept], 'canon': kept,
            'display': mapping, 'rows': rows, 'trimmed': trimmed}


# --- values

def number_value(text, thousands=False):
    if text is None:
        return None
    body = str(text).replace('\u00a0', ' ').replace(' ', '').strip()
    if not body:
        return None
    negative = False
    if body.startswith('(') and body.endswith(')'):
        negative, body = True, body[1:-1]
    if body.endswith('-') and len(body) > 1:
        negative, body = True, body[:-1]
    if not body:
        return None

    comma, dot = body.rfind(','), body.rfind('.')
    if comma >= 0 and dot >= 0:
        thousands_mark, decimal_mark = ('.', ',') if comma > dot else (',', '.')
        body = body.replace(thousands_mark, '').replace(decimal_mark, '.')
        if body.count('.') != 1:
            return None
    elif comma >= 0:
        groups = body.split(',')
        head, tail = groups[0], (groups[1] if len(groups) == 2 else '')
        if len(groups) > 2:
            if not all(len(group) == 3 for group in groups[1:]):
                return None
            if not head.lstrip('+-').isdigit():
                return None
            body = ''.join(groups)
        elif tail.isdigit() and len(tail) <= 2:
            body = head + '.' + tail
        elif len(tail) == 3 and thousands:
            body = head + tail
        else:
            return None
    elif dot >= 0 and body.count('.') > 1:
        groups = body.split('.')
        if not all(len(group) == 3 for group in groups[1:]):
            return None
        if not groups[0].lstrip('+-').isdigit():
            return None
        body = ''.join(groups)

    if not re.match(NUMBER_RE, body):
        return None
    try:
        value = float(body)
    except ValueError:
        return None
    return -value if negative else value


def date_value(text):
    body = str(text).strip()
    for pattern, order in DATES:
        match = re.match(pattern, body) if body else None
        if not match:
            continue
        if order == 'ymd':
            year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
        elif order == 'dmy':
            year, day = int(match.group(3)), int(match.group(1))
            month = MONTHS.get(match.group(2).strip().lower()[:3])
        else:
            year, day = int(match.group(3)), int(match.group(2))
            month = MONTHS.get(match.group(1).strip().lower()[:3])
        if month is None:
            return None
        try:
            return _date(2000 + year if year < 100 else year, month, day).isoformat()
        except ValueError:
            return None
    return None


def formatting_rule(old, new, thousands):
    if not old or not new:
        return None
    left, right = number_value(old, thousands), number_value(new, thousands)
    if left is not None and right is not None:
        if abs(left - right) <= 1e-9 * max(1.0, abs(left), abs(right)):
            return 'number'
        return None
    canonical_date = date_value(old)
    if canonical_date and canonical_date == date_value(new):
        return 'date'
    return None


# --- key choice

def hint_rank(name):
    if name in KEY_HINTS:
        return (KEY_HINTS.index(name), 0)
    for index, hint in enumerate(KEY_HINTS):
        if name.startswith(hint) or name.endswith(hint):
            return (index, 1)
    return (len(KEY_HINTS), 2)


def choose_key(old, new, requested):
    shared = [name for name in old['canon'] if name in set(new['canon'])]
    if not shared:
        raise UsageError('the two files have no column in common, so no key can be chosen')
    if requested:
        wanted = canonical_name(requested)
        if wanted in shared:
            return wanted
        raise UsageError('--key %r is not a column in both files; shared columns are: %s'
                         % (requested, ', '.join(old['display'][name] for name in shared)))
    candidates = []
    for position, name in enumerate(shared):
        left = [row[name] for row in old['rows']]
        right = [row[name] for row in new['rows']]
        if any(not value for value in left) or any(not value for value in right):
            continue
        if len(set(left)) != len(left) or len(set(right)) != len(right):
            continue
        candidates.append(hint_rank(name) + (position, name))
    if not candidates:
        raise UsageError('no column is non-empty and unique in both files; pass --key COLUMN')
    candidates.sort()
    return candidates[0][-1]


# --- comparison

def row_key(value, thousands):
    text = str(value).strip().lstrip('+-')
    if len(text) > 1 and text[0] == '0' and text[1] != '.':
        return None
    parsed = number_value(value, thousands)
    return None if parsed is None else repr(round(parsed, 9))


def match_rows(old, new, key, thousands):
    by_text, by_number = {}, {}
    for row in new['rows']:
        by_text.setdefault(row[key], []).append(row)
        normalised = row_key(row[key], thousands)
        if normalised is not None:
            by_number.setdefault(normalised, []).append(row)

    used, pairs, only_old = set(), [], []
    for row in old['rows']:
        partner = next((other for other in by_text.get(row[key], [])
                        if id(other) not in used), None)
        if partner is None:
            normalised = row_key(row[key], thousands)
            if normalised is not None:
                partner = next((other for other in by_number.get(normalised, [])
                                if id(other) not in used), None)
        if partner is None:
            only_old.append(row)
        else:
            used.add(id(partner))
            pairs.append((row, partner))
    only_new = [row for row in new['rows'] if id(row) not in used]
    return pairs, only_old, only_new


def duplicate_keys(table, key, limit=20):
    counts = {}
    for row in table['rows']:
        counts[row[key]] = counts.get(row[key], 0) + 1
    return [value for value, count in counts.items() if count > 1][:limit]


def build_report(old, new, options):
    def shape(table):
        return {'path': table['path'], 'rows': len(table['rows']),
                'delimiter': table['delimiter'], 'encoding': table['encoding'],
                'columns': table['columns']}

    warnings = []
    key = choose_key(old, new, options.key)
    ignored = {canonical_name(name) for name in options.ignore or []}
    new_names, old_names = set(new['canon']), set(old['canon'])
    missing = [name for name in ignored if name not in new_names or name not in old_names]
    if missing:
        warnings.append('--ignore matched no column in both files: %s'
                        % ', '.join(sorted(missing)))
    shared = [name for name in old['canon'] if name in new_names and name not in ignored]
    only_old_columns = [old['display'][name] for name in old['canon'] if name not in new_names]
    only_new_columns = [new['display'][name] for name in new['canon'] if name not in old_names]
    for columns, side in ((only_old_columns, 'old'), (only_new_columns, 'new')):
        if columns:
            warnings.append('column(s) only in the %s file, not compared: %s'
                            % (side, ', '.join(columns)))
    for name in shared:
        if old['display'][name] != new['display'][name]:
            warnings.append('column %r is spelled %r in the new file; matched by name'
                            % (old['display'][name], new['display'][name]))
    if old['trimmed'] or new['trimmed']:
        warnings.append('%d cell(s) in the old file and %d in the new file had extra '
                        'whitespace, removed before comparing'
                        % (old['trimmed'], new['trimmed']))

    pairs, only_old, only_new = match_rows(old, new, key, options.thousands)
    changed, formatting, unchanged, fields_changed, formatting_total = [], [], 0, 0, 0
    for old_row, new_row in pairs:
        fields = []
        for name in shared:
            if name == key:
                continue
            left, right = old_row[name], new_row[name]
            if left == right:
                continue
            rule = formatting_rule(left, right, options.thousands)
            if not rule:
                fields.append({'column': old['display'][name], 'old': left, 'new': right})
                continue
            formatting_total += 1
            if len(formatting) < 50:
                formatting.append({'key': old_row[key], 'column': old['display'][name],
                                   'old': left, 'new': right, 'rule': rule})
        if fields:
            changed.append({'key': old_row[key], 'fields': fields})
            fields_changed += len(fields)
        else:
            unchanged += 1

    duplicates = {'old': duplicate_keys(old, key), 'new': duplicate_keys(new, key)}
    for side, values in duplicates.items():
        if values:
            warnings.append('the key column is not unique in the %s file: %d value(s) repeat, '
                            'for example %s; only one row per value can be paired'
                            % (side, len(values), ', '.join(repr(value) for value in values[:5])))

    identical = not (only_old or only_new or changed or only_old_columns
                     or only_new_columns or duplicates['old'] or duplicates['new'])
    return {
        'old': shape(old),
        'new': shape(new),
        'key': old['display'][key],
        'compare_columns': [old['display'][name] for name in shared if name != key],
        'columns_only_in_old': only_old_columns,
        'columns_only_in_new': only_new_columns,
        'summary': {'only_in_old': len(only_old), 'only_in_new': len(only_new),
                    'changed': len(changed), 'unchanged': unchanged,
                    'fields_changed': fields_changed, 'formatting_only': formatting_total,
                    'identical': identical},
        'only_in_old': [{'key': row[key],
                         'values': {old['display'][name]: row[name] for name in old['canon']}}
                        for row in only_old],
        'only_in_new': [{'key': row[key],
                         'values': {new['display'][name]: row[name] for name in new['canon']}}
                        for row in only_new],
        'changed': changed,
        'formatting_only': formatting,
        'duplicate_keys': duplicates,
        'warnings': warnings,
    }


# --- output

def render_text(report):
    summary, old, new = report['summary'], report['old'], report['new']
    out = ['=' * 74, 'dataset reconcile',
           '  key        : %s' % report['key'],
           '  old        : %s  (%d rows, delimiter %r)'
           % (old['path'], old['rows'], old['delimiter']),
           '  new        : %s  (%d rows, delimiter %r)'
           % (new['path'], new['rows'], new['delimiter']),
           '  compared   : %s' % (', '.join(report['compare_columns']) or '(the key only)'),
           '=' * 74,
           'RESULT: %s' % ('IDENTICAL - no row was added, removed or changed'
                           if summary['identical'] else 'DIFFERENT'),
           '  only in old : %d' % summary['only_in_old'],
           '  only in new : %d' % summary['only_in_new'],
           '  changed     : %d  (%d field(s))' % (summary['changed'],
                                                 summary['fields_changed']),
           '  unchanged   : %d' % summary['unchanged'],
           '  formatting-only differences ignored: %d' % summary['formatting_only']]
    for columns, side in ((report['columns_only_in_old'], 'old'),
                          (report['columns_only_in_new'], 'new')):
        if columns:
            out.append('  columns only in %s: %s' % (side, ', '.join(columns)))

    def section(title, count, lines):
        if not lines:
            return
        out.extend(['', '%s (%d)' % (title, count)] + lines)
        if count > len(lines):
            out.append('  ... %d more, use --json for the full list' % (count - len(lines)))

    for title, items, count in (('ONLY IN OLD', report['only_in_old'], summary['only_in_old']),
                                ('ONLY IN NEW', report['only_in_new'], summary['only_in_new'])):
        section(title, count, ['  %s   %s' % (
            item['key'], ', '.join('%s=%s' % (name, value)
                                   for name, value in item['values'].items()
                                   if value and name != report['key']))
            for item in items[:MAX_ROWS]])

    lines = []
    for item in report['changed'][:MAX_ROWS]:
        lines.append('  %s' % item['key'])
        lines.extend('      %s: %r -> %r' % (field['column'], field['old'], field['new'])
                     for field in item['fields'])
    section('CHANGED', summary['changed'], lines)
    section('FORMATTING ONLY - same value, not counted as a change',
            summary['formatting_only'],
            ['  %s  %s: %r vs %r  [%s]'
             % (item['key'], item['column'], item['old'], item['new'], item['rule'])
             for item in report['formatting_only'][:MAX_ROWS]])
    return '\n'.join(out)


def build_parser():
    parser = argparse.ArgumentParser(
        prog='reconcile.py',
        description='Compare two delimited files on a key column and report what really '
                    'changed. Standard library only.')
    parser.add_argument('old', help='the earlier file (CSV, TSV or other delimited text)')
    parser.add_argument('new', help='the later file')
    parser.add_argument('--key', default=None,
                        help='column that identifies a row; auto-detected when omitted')
    parser.add_argument('--delimiter', default=None,
                        help="force a delimiter for both files, for example ';'")
    parser.add_argument('--ignore', action='append', metavar='COLUMN',
                        help='do not compare this column; repeatable')
    parser.add_argument('--thousands', action='store_true',
                        help='read one comma plus three digits as thousands (1,500 = 1500)')
    parser.add_argument('--json', action='store_true',
                        help='print the machine-readable report instead of text')
    return parser


def main(argv=None):
    options = build_parser().parse_args(argv)
    loaded = []
    for path in (options.old, options.new):
        try:
            loaded.append(load_table(path, options.delimiter))
        except (OSError, ValueError) as exc:
            reason = getattr(exc, 'strerror', None) or exc
            print('reconcile: cannot read %s: %s' % (path, reason), file=sys.stderr)
            return 3
    try:
        report = build_report(loaded[0], loaded[1], options)
    except UsageError as exc:
        print('reconcile: %s' % exc, file=sys.stderr)
        return 2

    if options.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    else:
        print(render_text(report))
    for warning in report['warnings']:
        print('reconcile: warning: %s' % warning, file=sys.stderr)
    return 0 if report['summary']['identical'] else 1


if __name__ == '__main__':
    sys.exit(main())
