# Supported formats, and what each one actually gets you

Every format below is read with the Python standard library only. There is no
optional dependency and no external binary.

## Fully supported

| Format | Suffix | Tool | What you get |
| --- | --- | --- | --- |
| Word document | `.docx` | `docsmith_read.py` | Paragraph text and table cell text, in document order |
| Word macro document | `.docm` | `docsmith_read.py` | Same as `.docx`; macros are never executed or inspected |
| Plain text | `.txt` `.text` | `docsmith_read.py` | Text, decoded from UTF-8, UTF-16 or Latin-1 with the encoding reported |
| Markdown | `.md` `.markdown` | `docsmith_read.py` | Text as written |
| Log | `.log` | `docsmith_read.py` | Text as written |
| reStructuredText | `.rst` | `docsmith_read.py` | Text as written |
| JSON | `.json` | `docsmith_read.py` | Flattened to `path.to.key: value` lines |
| CSV | `.csv` | `docsmith_read.py` (raw text) or `docsmith_table.py` (typed) | Use the table tool for typed columns and statistics |
| TSV | `.tsv` | same as CSV | |
| Delimited, other | any | `docsmith_table.py` with `--delimiter` | Comma, tab, semicolon and pipe are sniffed automatically |
| PDF | `.pdf` | `docsmith_read_pdf.py` | The text layer, read from the content streams |

## Partly supported

### PDF

Supported:

- Flate-compressed and uncompressed content streams.
- Text drawn with `Tj`, `TJ`, `'` and `"` operators.
- Literal strings and hexadecimal strings, with the escape sequences PDF
  defines.
- The `pdftotext`-style byte order marks and common control characters.

Not supported:

- **Scanned or image-only PDFs.** No text layer means no text. There is no OCR.
- **Encrypted PDFs.** Refused outright; the tool will not produce partial text.
- **Visual layout.** Text comes out in content-stream order. A two-column page
  reads down one column and then the other only if the producer wrote it that
  way. Table columns are not aligned.
- **Custom font encodings.** Text drawn through a `/Differences` array or a
  subset font without a `ToUnicode` map may come out garbled or empty.
- **Form field values.** Widget annotation contents are not read; only the
  page content streams are.
- **Javascript, embedded files, attachments.** Never touched.

### DOCX

Supported: body paragraphs, table cells, and the core properties block.

Not supported: headers and footers, footnotes and endnotes, comments, tracked
change markup (the inserted *and* deleted runs are read as text), text boxes,
and images.

## Not supported at all

| Format | Why | What to do instead |
| --- | --- | --- |
| `.doc` (Word 97-2003) | A completely different binary container | Open it and save as `.docx` |
| `.xls`, `.xlsx` | Not implemented here | `openpyxl` or `pandas` reads these well |
| `.ppt`, `.pptx` | Not implemented here | `python-pptx` |
| `.rtf` | Not implemented here | `striprtf`, or convert to `.docx` |
| `.odt`, `.ods` | Not implemented here | `odfpy` |
| HTML, XML | Markup, not text | `html.parser` or `lxml` |
| Images (`.png`, `.jpg`, `.tif`) | Would require OCR | OCRmyPDF, Tesseract |
| Email (`.eml`, `.msg`) | Not implemented here | `email` module, or `extract-msg` |

## Encoding

- Text files are decoded as UTF-8, then UTF-16 (with BOM), then Latin-1 as a
  last resort. The encoding that was used is reported in the JSON `meta` field.
- A `utf-8-sig` BOM is stripped, so the first header cell of a CSV is not
  polluted by it.
- Invalid bytes are replaced rather than raising, and a warning is added.

## What "no network access" means here

None of the five scripts opens a network connection, starts another program,
reads configuration or credentials from the machine, or writes anything
outside the output file you name. There is no telemetry, no licence check and
no update ping. You can verify this by reading the files: they are plain
Python, with no obfuscation, no encoded payloads and no compressed blobs that
get unpacked at runtime.
