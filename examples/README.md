# Example inputs

Every file in this folder is **synthetic**. The company names, invoice numbers,
amounts, dates and regions are invented, and no part of these files came from a
real document or a real customer.

They exist so that the commands in the top-level `README.md` can be copied and
run as-is, straight after cloning this repository.

| File | Used by |
| --- | --- |
| `invoice.txt` | `local-document-reader-and-invoice-field-extractor` — a plain-text invoice |
| `sales.csv` | `local-document-reader-and-invoice-field-extractor` — a semicolon-separated table |

The other two skills ship their own sample inputs inside their package, under
`references/`, so those commands run without this folder:

- `skills/csv-column-type-checker/references/sample-sales.csv`
- `skills/dataset-reconciler/references/sample-old.csv` and `references/sample-new.csv`
- `skills/checksum-verified-pii-redactor-for-logs-and-transcripts/references/sample-support-log.txt`
