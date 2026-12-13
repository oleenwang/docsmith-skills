"""reconcile_report - turn a reconcile JSON report into a readable Markdown diff.

Standard library only, no network. Reads the JSON that
`reconcile.py --json` produced and writes a Markdown document you can paste into
a ticket, an email or a commit message.

    python scripts/reconcile.py old.csv new.csv --json > report.json
    python scripts/reconcile_report.py report.json > diff.md

Exit codes: 0 written, 2 usage error, 3 the report could not be read.
"""

import argparse
import json
import sys
from pathlib import Path

MAX_LISTED = 200


def md_cell(value):
    """Make one value safe inside a Markdown table cell."""
    text = '' if value is None else str(value)
    return text.replace('\\', '\\\\').replace('|', '\\|').replace('\n', ' ').strip()


def table(headers, rows):
    """Render a Markdown table, or a short note when there is nothing to list."""
    if not rows:
        return ['_none_']
    out = ['| ' + ' | '.join(headers) + ' |',
           '| ' + ' | '.join('---' for _ in headers) + ' |']
    for row in rows:
        out.append('| ' + ' | '.join(md_cell(cell) for cell in row) + ' |')
    return out


def render(report, title=None):
    """Build the Markdown document for one parsed report."""
    summary = report['summary']
    old, new = report['old'], report['new']
    lines = ['# %s' % (title or 'Dataset reconciliation: %s vs %s'
                       % (old['path'], new['path'])), '']
    verdict = 'IDENTICAL' if summary['identical'] else 'DIFFERENT'
    lines.append('**%s.** Key column `%s`. %d row(s) in the old file, %d in the new file.'
                 % (verdict, report['key'], old['rows'], new['rows']))
    lines.append('')

    lines.extend(table(['bucket', 'count'], [
        ['only in old', summary['only_in_old']],
        ['only in new', summary['only_in_new']],
        ['changed', summary['changed']],
        ['field(s) changed', summary['fields_changed']],
        ['unchanged', summary['unchanged']],
        ['formatting-only differences ignored', summary['formatting_only']],
    ]))
    lines.append('')

    lines.extend(table(['', 'old file', 'new file'], [
        ['path', old['path'], new['path']],
        ['rows', old['rows'], new['rows']],
        ['delimiter', repr(old['delimiter']), repr(new['delimiter'])],
        ['encoding', old['encoding'], new['encoding']],
    ]))
    lines.append('')

    columns = report['compare_columns']
    lines.append('Compared columns: %s.'
                 % (', '.join('`%s`' % name for name in columns) or '_the key only_'))
    if report['columns_only_in_old']:
        lines.append('')
        lines.append('Columns only in the old file, not compared: %s.'
                     % ', '.join('`%s`' % name for name in report['columns_only_in_old']))
    if report['columns_only_in_new']:
        lines.append('')
        lines.append('Columns only in the new file, not compared: %s.'
                     % ', '.join('`%s`' % name for name in report['columns_only_in_new']))

    headers = [report['key']] + [name for name in columns]
    lines.append('')
    lines.append('## Rows only in the old file (%d)' % summary['only_in_old'])
    lines.append('')
    lines.extend(table(headers, [[item['key']] + [item['values'].get(name, '')
                                                 for name in columns]
                                 for item in report['only_in_old'][:MAX_LISTED]]))

    lines.append('')
    lines.append('## Rows only in the new file (%d)' % summary['only_in_new'])
    lines.append('')
    lines.extend(table(headers, [[item['key']] + [item['values'].get(name, '')
                                                 for name in columns]
                                 for item in report['only_in_new'][:MAX_LISTED]]))

    lines.append('')
    lines.append('## Changed rows (%d)' % summary['changed'])
    lines.append('')
    rows = []
    for item in report['changed'][:MAX_LISTED]:
        for field in item['fields']:
            rows.append([item['key'], field['column'], field['old'], field['new']])
    lines.extend(table([report['key'], 'column', 'old', 'new'], rows))

    lines.append('')
    lines.append('## Formatting-only differences (%d, not counted as changes)'
                 % summary['formatting_only'])
    lines.append('')
    lines.extend(table([report['key'], 'column', 'old', 'new', 'rule'],
                       [[item['key'], item['column'], item['old'], item['new'], item['rule']]
                        for item in report['formatting_only'][:MAX_LISTED]]))

    if report['warnings']:
        lines.append('')
        lines.append('## Notes')
        lines.append('')
        for warning in report['warnings']:
            lines.append('- %s' % warning)
    lines.append('')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='reconcile_report.py',
        description='Render a reconcile JSON report as Markdown. Standard library only.')
    parser.add_argument('report', help='JSON produced by reconcile.py --json, or - for stdin')
    parser.add_argument('--title', default=None, help='override the document heading')
    parser.add_argument('--output', default=None, help='write the Markdown to this file too')
    options = parser.parse_args(argv)

    try:
        if options.report == '-':
            payload = json.load(sys.stdin)
        else:
            payload = json.loads(Path(options.report).read_text(encoding='utf-8'))
    except FileNotFoundError:
        print('reconcile_report: cannot read %s: file not found' % options.report,
              file=sys.stderr)
        return 3
    except OSError as exc:
        print('reconcile_report: cannot read %s: %s' % (options.report, exc), file=sys.stderr)
        return 3
    except ValueError as exc:
        print('reconcile_report: %s is not a reconcile JSON report: %s'
              % (options.report, exc), file=sys.stderr)
        return 3

    for required in ('summary', 'old', 'new', 'key'):
        if required not in payload:
            print('reconcile_report: %s is missing the %r field, so it is not a reconcile '
                  'report' % (options.report, required), file=sys.stderr)
            return 3

    document = render(payload, options.title)
    print(document)
    if options.output:
        Path(options.output).write_text(document + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
