# What the confidence score means

`docsmith_invoice.py` and `docsmith_totals.py` return a `confidence` value
between `0.0` and `1.0` for every field. Read this before you build any
automation on top of it.

## It is a rule-strength score, not a probability

The score records **how strong the rule that produced the value was**. It is
not the probability that the value is correct, and it was not calibrated
against a labelled corpus. A field at `0.9` is not "90% likely right"; it means
"an explicit label on the document named this field".

Do not average the scores, do not treat them as a distribution, and do not
convert them to an expected error rate.

## The bands

| Score | What produced it |
| --- | --- |
| 0.95 | An explicit label plus an unambiguous value shape, for example `Invoice Date: 2024-03-15` |
| 0.90 | An explicit label, with the value shape only partly checked |
| 0.85 | A rate or a number found next to a labelled percentage |
| 0.80 | A value taken from the line after the label, or a row count between clear boundaries |
| 0.75 | A totalling label whose value needed disambiguation from other numbers on the line |
| 0.50 | No label was found; a heuristic fallback was used and it should be checked |
| 0.35 | Heuristic fallback where the candidate looks more like an address or an identifier |
| 0.00 | Nothing was found; `value` is `null` |

## Write your threshold from the document, not from the number

A single global threshold is rarely right for every field:

- **Invoice number and date** are usually safe at `>= 0.9`. They are printed
  for exactly this purpose.
- **Vendor** is the weakest field. It scores `0.9` only when a label like
  `Bill from:` or `Supplier:` is present. Otherwise it scores `0.5` or `0.35`,
  and it is *supposed* to. Always show a human the vendor.
- **Total** is safe at `>= 0.9` on documents that print a totalling label. A
  document that prints only bare numbers at the bottom will score lower, and it
  deserves a lower score.
- **Tax** legitimately varies: a tax line is often printed without a label the
  rules recognise, and a `0.75` here is normal, not a bug.

`needs_review` on the top level object is `true` when any field is `null` or
scores below `0.6`. That is a floor for "a human should look", not a pass
mark.

## Nothing is filled in

The tools never invent a value to complete a record:

- A missing field is `null`, with the reason in `note`.
- The tax amount is never computed from a rate, because the taxable base is
  unknown. The tool leaves `tax` as `null` and adds a warning instead.
- The total is never computed by summing line items, because discounts,
  shipping and rounding make that a guess.
- A currency is never assumed from a locale.

If you need a derived value, derive it yourself and record that you did.

## The evidence field

Every field carries `evidence`: a slice of the exact line of input that the
rule matched. This is what makes the score reviewable. A reviewer can judge a
`0.5` in two seconds because the source line is right there.

Combined rule of thumb: **if you cannot show the evidence line to a human, do
not automate on the value.**
