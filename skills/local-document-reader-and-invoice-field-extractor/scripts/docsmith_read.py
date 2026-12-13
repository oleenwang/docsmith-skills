"""docsmith_read - read a document and print its text.

Standard library only. No installation and no network access.

Supports:
  DOCX  paragraphs and table cells
  TXT MD LOG RST
  JSON  flattened to key: value lines
  CSV TSV  returned as raw text, use docsmith_table.py for typed columns

PDF files are handled by docsmith_read_pdf.py.

There is no OCR. A scanned document has no text layer and cannot be read.
Legacy .doc files are not supported.
"""

from __future__ import annotations
import io
import json
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree

class ExtractionError(Exception):
    pass

class UnsupportedFormatError(ExtractionError):
    pass

PLAIN_SUFFIXES = frozenset({'.txt', '.text', '.md', '.markdown', '.log', '.rst'})

@dataclass
class Extraction:
    path: str
    suffix: str
    format: str
    text: str
    pages: Optional[int] = None
    warnings: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return len(self.text)

    def to_dict(self) -> Dict[str, Any]:
        return {'path': self.path, 'suffix': self.suffix, 'format': self.format, 'chars': self.char_count, 'pages': self.pages, 'warnings': list(self.warnings), 'meta': dict(self.meta), 'text': self.text}

def extract_text(path: Any) -> Extraction:
    target = Path(path)
    data = target.read_bytes()
    result = extract_bytes(data, target.suffix)
    result.path = str(target)
    return result

def extract_bytes(data: bytes, suffix: str) -> Extraction:
    normalised = suffix.lower() if suffix else ''
    if normalised not in _DISPATCH:
        normalised = _sniff_suffix(data)
        if normalised is None:
            supported = ', '.join(sorted(_DISPATCH))
            raise UnsupportedFormatError(f'Unsupported file type {suffix!r}. Supported suffixes: {supported}. Convert the file to text first, or use the a PDF library that supports it for other formats.')
        result = _dispatch(normalised, data)
        result.warnings.insert(0, f'Unknown suffix {suffix!r}; sniffed content as {normalised}.')
        result.suffix = normalised
        return result
    return _dispatch(normalised, data)

def _dispatch(normalised: str, data: bytes) -> Extraction:
    return _DISPATCH[normalised](data)

def _extract_plain(data: bytes, suffix: str='.txt') -> Extraction:
    text, encoding, warnings = _decode_text(data)
    return Extraction(path='', suffix=suffix, format=suffix.lstrip('.'), text=_clean_text(text), warnings=warnings, meta={'encoding': encoding})

def _extract_delimited(data: bytes, suffix: str) -> Extraction:
    text, encoding, warnings = _decode_text(data)
    warnings = list(warnings)
    warnings.append('Delimited files are returned as raw text here; use docsmith_table.py for typed columns and column statistics.')
    return Extraction(path='', suffix=suffix, format='delimited', text=_clean_text(text), warnings=warnings, meta={'encoding': encoding})

def _extract_json(data: bytes) -> Extraction:
    text, encoding, warnings = _decode_text(data)
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ExtractionError(f'Not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})') from exc
    lines: List[str] = []
    _flatten_json(value, '', lines)
    warnings = list(warnings)
    if not lines:
        warnings.append('JSON document is empty; no values to extract.')
    return Extraction(path='', suffix='.json', format='json', text='\n'.join(lines), warnings=warnings, meta={'encoding': encoding, 'values': len(lines), 'root_type': type(value).__name__})

def _extract_docx(data: bytes, suffix: str='.docx') -> Extraction:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractionError('Not a valid DOCX container (expected a ZIP archive).') from exc
    names = set(archive.namelist())
    if 'word/document.xml' not in names:
        raise UnsupportedFormatError('ZIP archive has no word/document.xml, so it is not a DOCX file. Legacy .doc files are not supported and there is no OCR for pictures.')
    try:
        root = ElementTree.fromstring(archive.read('word/document.xml'))
    except ElementTree.ParseError as exc:
        raise ExtractionError(f'word/document.xml is not valid XML: {exc}') from exc
    lines: List[str] = []
    table_count = 0
    body = root.find(_w('body'))
    if body is not None:
        for block in body:
            if block.tag == _w('p'):
                lines.append(_paragraph_text(block))
            elif block.tag == _w('tbl'):
                table_count += 1
                for row in _table_rows(block):
                    lines.append('\t'.join(row))
                lines.append('')
    text = _clean_text('\n'.join(lines))
    warnings: List[str] = []
    meta: Dict[str, Any] = {'tables': table_count}
    meta.update(_docx_properties(archive))
    if not text:
        warnings.append('DOCX contains no paragraph text (it may contain only drawings or images).')
    return Extraction(path='', suffix=suffix, format='docx', text=text, warnings=warnings, meta=meta)

_DISPATCH = {suffix: lambda data, s=suffix: _extract_plain(data, s) for suffix in PLAIN_SUFFIXES}

_DISPATCH.update({'.json': _extract_json, '.csv': lambda data: _extract_delimited(data, '.csv'), '.tsv': lambda data: _extract_delimited(data, '.tsv'), '.docx': _extract_docx, '.docm': lambda data: _extract_docx(data, '.docm')})

def _sniff_suffix(data: bytes) -> Optional[str]:
    if data[:2] == b'PK' and b'word/document.xml' in data[:4096]:
        return '.docx'
    return None

def _decode_text(data: bytes) -> Tuple[str, str, List[str]]:
    warnings: List[str] = []
    if data.startswith(b'\xff\xfe') or data.startswith(b'\xfe\xff'):
        text = data.decode('utf-16', errors='replace')
        return (text, 'utf-16', warnings)
    try:
        return (data.decode('utf-8-sig'), 'utf-8', warnings)
    except UnicodeDecodeError:
        pass
    text = data.decode('cp1252', errors='replace')
    warnings.append('File is not valid UTF-8; decoded as cp1252, so some characters may be garbled.')
    return (text, 'cp1252', warnings)

def _clean_text(text: str) -> str:
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [line.rstrip() for line in text.split('\n')]
    output: List[str] = []
    blank_run = 0
    for line in lines:
        if not line.strip():
            blank_run += 1
            if blank_run > 1:
                continue
        else:
            blank_run = 0
        output.append(line)
    return '\n'.join(output).strip('\n')

def _flatten_json(value: Any, prefix: str, out: List[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            path = f'{prefix}.{key}' if prefix else str(key)
            _flatten_json(child, path, out)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _flatten_json(child, f'{prefix}[{index}]', out)
    elif value is None:
        out.append(f'{prefix} = null')
    elif isinstance(value, bool):
        out.append(f"{prefix} = {('true' if value else 'false')}")
    else:
        out.append(f'{prefix} = {value}')

_WORD_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'

_CORE_NS = {'cp': 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties', 'dc': 'http://purl.org/dc/elements/1.1/'}

def _w(tag: str) -> str:
    return f'{{{_WORD_NS}}}{tag}'

def _paragraph_text(paragraph: ElementTree.Element) -> str:
    parts: List[str] = []
    for node in paragraph.iter():
        if node.tag == _w('t'):
            if node.text:
                parts.append(node.text)
        elif node.tag == _w('tab'):
            parts.append('\t')
        elif node.tag in (_w('br'), _w('cr')):
            parts.append('\n')
    return ''.join(parts)

def _table_rows(table: ElementTree.Element) -> List[List[str]]:
    rows: List[List[str]] = []
    for row in table.findall(_w('tr')):
        cells: List[str] = []
        for cell in row.findall(_w('tc')):
            paragraphs = [_paragraph_text(p) for p in cell.findall(_w('p'))]
            cells.append(' '.join((part for part in paragraphs if part)).strip())
        rows.append(cells)
    return rows

def _docx_properties(archive: zipfile.ZipFile) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}
    if 'docProps/core.xml' not in archive.namelist():
        return meta
    try:
        root = ElementTree.fromstring(archive.read('docProps/core.xml'))
    except (ElementTree.ParseError, KeyError):
        return meta
    for key, tag in (('title', 'dc:title'), ('author', 'dc:creator')):
        node = root.find(tag, _CORE_NS)
        if node is not None and node.text:
            meta[key] = node.text
    return meta


# ---------------------------------------------------------------- 命令行

def _main(argv=None):
    import argparse
    import json as _json
    import sys as _sys

    ap = argparse.ArgumentParser(
        prog="docsmith_read.py",
        description="Read a DOCX or text file and print its text. Standard library only.")
    ap.add_argument("file", help="DOCX, TXT, MD, JSON, CSV or TSV file")
    ap.add_argument("--json", action="store_true",
                    help="print a JSON object instead of plain text")
    a = ap.parse_args(argv)

    try:
        r = extract_text(a.file)
    except (UnsupportedFormatError, ExtractionError) as e:
        print(f"docsmith_read: {e}", file=_sys.stderr)
        return 4
    except FileNotFoundError:
        print(f"docsmith_read: file not found: {a.file}", file=_sys.stderr)
        return 3
    except OSError as e:
        print(f"docsmith_read: {e}", file=_sys.stderr)
        return 3

    if a.json:
        print(_json.dumps({
            "file": r.path,
            "format": r.format,
            "chars": len(r.text),
            "text": r.text,
            "warnings": list(r.warnings),
        }, ensure_ascii=False, indent=2))
    else:
        print(r.text)
    for w in r.warnings:
        print(f"docsmith_read: warning: {w}", file=_sys.stderr)
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(_main())
