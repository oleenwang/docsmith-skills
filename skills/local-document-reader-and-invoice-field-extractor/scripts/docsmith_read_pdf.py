"""docsmith_read_pdf - read the text layer of a PDF and print it.

Standard library only. No installation and no network access.

It decodes the PDF content streams itself and prints the text operators it
finds. It does not reconstruct the visual layout: columns come out in the
order they appear in the content stream, and word spacing is approximate.

It reads the text layer only. There is no OCR, so a scanned or image-only PDF
has no text to find and this tool will say so instead of returning noise.
Encrypted PDFs are not decrypted.

Use docsmith_read.py for DOCX and plain text files.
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

class UnsupportedPdfError(ExtractionError):
    pass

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

def _extract_pdf(data: bytes) -> Extraction:
    if b'%PDF-' not in data[:1024]:
        raise UnsupportedFormatError('File does not start with a %PDF- header, so it is not a PDF.')
    if b'/Encrypt' in data:
        raise UnsupportedPdfError('PDF is encrypted. This package does not remove PDF encryption. Decrypt it first with a PDF tool that supports encryption.')
    pages = len(re.findall(b'/Type\\s*/Page(?![A-Za-z])', data))
    chunks = _pdf_stream_chunks(data)
    if not chunks:
        raise UnsupportedPdfError('PDF has no content streams, so there is no text to extract. Try a full PDF library instead.')
    warnings: List[str] = []
    skipped: List[str] = []
    texts: List[str] = []
    decoded = 0
    for header, payload in chunks:
        if _stream_is_not_text(header):
            continue
        decoded_bytes = _decode_pdf_stream(header, payload, skipped)
        if decoded_bytes is None:
            continue
        decoded += 1
        if not _looks_like_text_content(decoded_bytes):
            continue
        extracted = _content_stream_text(decoded_bytes)
        if extracted.strip():
            texts.append(extracted)
    if skipped:
        warnings.append('Some PDF streams were skipped (unsupported encodings): ' + '; '.join(sorted(set(skipped))) + '.')
    if not texts:
        raise UnsupportedPdfError('PDF has no extractable text layer: no text-showing operators were found in any decoded content stream. This is typical for scanned/image-only PDFs and for text drawn as vector outlines. docsmith does no OCR. Options: run OCR yourself (e.g. OCRmyPDF/Tesseract) and pass the text, or run OCR first.')
    text = _clean_text('\n'.join(texts))
    return Extraction(path='', suffix='.pdf', format='pdf', text=text, pages=pages or None, warnings=warnings, meta={'engine': 'native (no font mapping, no layout reconstruction)', 'streams': len(chunks), 'streams_decoded': decoded, 'pages_approximate': True})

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

_STREAM_START = re.compile(b'(?<!end)stream\\r?\\n')

_PDF_LENGTH = re.compile(b'/Length\\s+(\\d+)\\b')

_PDF_WHITESPACE = re.compile(b'\\s+')

_CONTROL_CHARS = re.compile('[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]')

_HEX_STRING = re.compile('^[0-9A-Fa-f]+$')

_NON_TEXT_MARKERS = (b'/Subtype/Image', b'/Subtype/XML', b'/Subtype/Link', b'/Type/ObjStm', b'/Type/XRef', b'/Type/Metadata', b'/Type/Font', b'/Type/FontDescriptor', b'/DCTDecode', b'/JPXDecode', b'/CCITTFaxDecode', b'/JBIG2Decode')

def _pdf_stream_chunks(data: bytes) -> List[Tuple[bytes, bytes]]:
    chunks: List[Tuple[bytes, bytes]] = []
    position = 0
    while True:
        match = _STREAM_START.search(data, position)
        if match is None:
            break
        window_start = max(0, match.start() - 2000)
        object_start = data.rfind(b' obj', window_start, match.start())
        header = data[object_start + 4:match.start()] if object_start != -1 else data[window_start:match.start()]
        payload_start = match.end()
        length_match = _PDF_LENGTH.search(header)
        if length_match is not None:
            length = int(length_match.group(1))
            if length > 0 and payload_start + length <= len(data):
                chunks.append((header, data[payload_start:payload_start + length]))
                position = payload_start + length
                continue
        end = data.find(b'endstream', payload_start)
        if end == -1:
            chunks.append((header, data[payload_start:]))
            break
        payload = data[payload_start:end]
        chunks.append((header, payload.rstrip(b'\r\n')))
        position = end + len(b'endstream')
    return chunks

def _stream_is_not_text(header: bytes) -> bool:
    compact = _PDF_WHITESPACE.sub(b'', header)
    return any((marker in compact for marker in _NON_TEXT_MARKERS))

def _decode_pdf_stream(header: bytes, payload: bytes, skipped: List[str]) -> Optional[bytes]:
    compact = _PDF_WHITESPACE.sub(b'', header)
    if b'/FlateDecode' in compact:
        inflated = _inflate(payload)
        if inflated is None:
            skipped.append('FlateDecode stream failed to decompress')
            return None
        return inflated
    if b'/Filter' in compact:
        skipped.append('stream uses an unsupported filter')
        return None
    return payload

def _inflate(payload: bytes) -> Optional[bytes]:
    for candidate in (payload, payload.rstrip(b'\r\n')):
        if not candidate:
            continue
        try:
            return zlib.decompress(candidate)
        except zlib.error:
            pass
        try:
            decompressor = zlib.decompressobj()
            output = decompressor.decompress(candidate) + decompressor.flush()
        except zlib.error:
            continue
        if output:
            return output
    return None

def _looks_like_text_content(content: bytes) -> bool:
    return b'BT' in content or b'Tj' in content or b'TJ' in content

def _content_stream_text(content: bytes) -> str:
    text = content.decode('latin-1', errors='replace')
    parts: List[str] = []
    index = 0
    size = len(text)
    while index < size:
        char = text[index]
        if char == '(':
            value, index = _read_literal_string(text, index)
            parts.append(value)
        elif char == '[':
            end = _find_array_end(text, index)
            if end == -1:
                break
            parts.append(_array_strings(text[index + 1:end]))
            index = end + 1
        elif char == '<' and text[index:index + 2] != '<<':
            end = text.find('>', index + 1)
            if end == -1:
                break
            parts.append(_hex_string(text[index + 1:end]))
            index = end + 1
        elif char == '%':
            newline = text.find('\n', index)
            index = size if newline == -1 else newline + 1
        elif char.isalpha() or char in '*\'"':
            match = re.match('[A-Za-z*\'\\"]+', text[index:])
            if match is None:
                index += 1
                continue
            op = match.group(0)
            index += len(op)
            if op in ('Td', 'TD', 'T*', 'ET', '"', "'"):
                parts.append('\n')
        else:
            index += 1
    return _clean_pdf_text(''.join(parts))

def _read_literal_string(text: str, start: int) -> Tuple[str, int]:
    output: List[str] = []
    depth = 1
    index = start + 1
    simple_escapes = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\x08', 'f': '\x0c', '(': '(', ')': ')', '\\': '\\'}
    while index < len(text):
        char = text[index]
        if char == '\\':
            index += 1
            if index >= len(text):
                break
            escaped = text[index]
            if escaped in simple_escapes:
                output.append(simple_escapes[escaped])
                index += 1
            elif escaped in '01234567':
                digits = ''
                while index < len(text) and text[index] in '01234567' and (len(digits) < 3):
                    digits += text[index]
                    index += 1
                output.append(chr(int(digits, 8)))
            elif escaped in '\r\n':
                if escaped == '\r' and index + 1 < len(text) and (text[index + 1] == '\n'):
                    index += 1
                index += 1
            else:
                output.append(escaped)
                index += 1
        elif char == '(':
            depth += 1
            output.append(char)
            index += 1
        elif char == ')':
            depth -= 1
            if depth == 0:
                return (''.join(output), index + 1)
            output.append(char)
            index += 1
        else:
            output.append(char)
            index += 1
    return (''.join(output), index)

def _find_array_end(text: str, start: int) -> int:
    depth = 1
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == '(':
            _, index = _read_literal_string(text, index)
            continue
        if char == '[':
            depth += 1
        elif char == ']':
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1

def _array_strings(array: str) -> str:
    parts: List[str] = []
    index = 0
    while index < len(array):
        if array[index] == '(':
            value, index = _read_literal_string(array, index)
            parts.append(value)
        else:
            index += 1
    return ''.join(parts)

def _hex_string(raw: str) -> str:
    digits = re.sub('\\s+', '', raw)
    if not digits or len(digits) % 2 or (not _HEX_STRING.match(digits)):
        return ''
    return bytes.fromhex(digits).decode('latin-1', errors='replace')

def _clean_pdf_text(raw: str) -> str:
    raw = _CONTROL_CHARS.sub('', raw)
    lines = [line.strip() for line in raw.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
    output: List[str] = []
    blank_run = 0
    for line in lines:
        if not line:
            blank_run += 1
            if blank_run > 1:
                continue
        else:
            blank_run = 0
        output.append(line)
    return '\n'.join(output).strip()


def extract_pdf(path: Any) -> Extraction:
    """Read a PDF file and return its text layer."""
    target = Path(path)
    data = target.read_bytes()
    result = _extract_pdf(data)
    result.path = str(target)
    return result


# ---------------------------------------------------------------- 命令行

def _main(argv=None):
    import argparse
    import json as _json
    import sys as _sys

    ap = argparse.ArgumentParser(
        prog="docsmith_read_pdf.py",
        description="Read the text layer of a PDF. Standard library only.")
    ap.add_argument("file", help="PDF file")
    ap.add_argument("--json", action="store_true",
                    help="print a JSON object instead of plain text")
    a = ap.parse_args(argv)

    try:
        r = extract_pdf(a.file)
    except (UnsupportedPdfError, UnsupportedFormatError, ExtractionError) as e:
        print(f"docsmith_read_pdf: {e}", file=_sys.stderr)
        return 4
    except FileNotFoundError:
        print(f"docsmith_read_pdf: file not found: {a.file}", file=_sys.stderr)
        return 3
    except OSError as e:
        print(f"docsmith_read_pdf: {e}", file=_sys.stderr)
        return 3

    if a.json:
        print(_json.dumps({
            "file": r.path,
            "format": r.format,
            "pages_approximate": r.pages,
            "chars": len(r.text),
            "text": r.text,
            "warnings": list(r.warnings),
        }, ensure_ascii=False, indent=2))
    else:
        print(r.text)
    for w in r.warnings:
        print(f"docsmith_read_pdf: warning: {w}", file=_sys.stderr)
    return 0


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(_main())
