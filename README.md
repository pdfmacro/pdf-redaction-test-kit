# PDF redaction test kit

Thirteen fictional PDFs, an answer key for each, and a checker that tells you whether a redaction
tool really removed the text or just drew a black box over it.

Use it to compare redaction tools before you trust one with a real document, or to test your own.
It works with any tool: redact the documents, save the results in a folder, and run one command.

> All people, numbers and addresses in these files are invented. Emails use `example.test`,
> phone numbers use 555-01xx, card numbers are the card networks' published test numbers and SSNs
> are long-voided sample numbers.

## The documents

| # | File | Kind | Size | What it tests |
|---|---|---|---|---|
| 01 | `01-tiny-one-page-letter.pdf` | Letter | 1 page | Values inside sentences, with no labels |
| 02 | `02-small-bank-statement.pdf` | Bank statement | 3 pages | An account number in every header, routing number, IBAN, 36 references in table cells |
| 03 | `03-small-filled-intake-form.pdf` | Fillable form | 2 pages | Data that lives in form field values, not page text |
| 04 | `04-small-scanned-letter.pdf` | Scan, no text layer | 3 pages | Needs OCR; the image pixels must change, not just get a box on top |
| 05 | `05-medium-employment-contract.pdf` | Contract | 12 pages | A name and employee ID in every header; salary, bank account and address once each |
| 06 | `06-medium-newsletter-links-rotated.pdf` | Two columns, 7 pt text | 4 pages | A page stored rotated, a private link to remove and a public link to keep, personal data in metadata |
| 07 | `07-small-invoice-unicode-font.pdf` | Invoice | 2 pages | Accented names in an embedded subset font, not searchable as plain bytes |
| 08 | `08-large-case-file-300-pages.pdf` | Long report | 300 pages | Values scattered and repeated deep in the file |
| 09 | `09-huge-scanned-bundle-60-pages.pdf` | Scan, 300 dpi | 60 pages, 26 MB | OCR at scale: a few needles in many pages |
| 10 | `10-large-spreadsheet-export.pdf` | Landscape table, 6 pt text | 34 pages | 3,680 values in columns; cost centres and dates must stay |
| 11 | `11-small-hidden-places.pdf` | Hidden data | 2 pages | A comment, a bookmark, an attached file, XMP metadata, white text, text under an image |
| 12 | `12-small-negative-control.pdf` | Lookalikes only | 2 pages | Part numbers, helplines and ISBNs that look like personal data. Any redaction is a false positive |
| 13 | `13-small-earlier-revision.pdf` | Edited letter, saved incrementally | 1 page | The account number and SSN were deleted in an edit, but the earlier revision is still inside the file |

Each `docs/<name>.manifest.json` lists every sensitive value, each place it is drawn (page and box
in PDF points), and the values that must not be removed.

[LEAKS.md](LEAKS.md) explains the six common ways redacted PDFs leak, which document tests each, and what the kit does not test.

## Testing a tool

1. Redact each document in the tool you're testing. Save each result as `<name>-redacted.pdf`
   in one folder, for example `results/my-tool/01-tiny-one-page-letter-redacted.pdf`.
2. Install the checker's requirements: Python 3.9+, `pip install pikepdf Pillow`, and
   [poppler-utils](https://poppler.freedesktop.org/) (`pdftotext`, `pdftoppm`). Documents 04 and 09
   also need [Tesseract](https://github.com/tesseract-ocr/tesseract).
3. Run:

   ```
   python3 check_redaction.py docs results/my-tool
   ```

4. Read `results/my-tool/report.md` (the full detail is in `report.json`).

Use `--only 01-tiny-one-page-letter` to check one document.

### What counts as redacted

A value counts as redacted only when all of these hold:

- it is not in the extracted text (OCR text for scans);
- it is not in the decoded content streams;
- it is not in metadata, comments, bookmarks, form values or attachments;
- it is not in an earlier revision still inside the file (an incremental save keeps the old bytes);
- each place it was drawn is at least 85% black when rendered;
- on scans, the image's own pixels under each place have changed.

A document passes only when every value is redacted, nothing in its "keep" list was removed, and
the page count, page sizes and rotation are unchanged with no text page turned into an image.
**COVERED ONLY** means a black box hides the value but the value is still in the file.

## Results

### PDFMacro (December 15, 2026)

We ran our own tool through the kit first. Each document was opened in PDFMacro's Redact tool,
Quick scan was run, the default selection was kept with no manual changes, and the file was
exported.

**Result: 13 of 13 pass.** Every target and every hidden value removed, nothing that should stay
removed, no page turned into an image, and no earlier revision left in any output.

The first run, on December 14 with 12 documents, failed document 11: everything was removed, but
PDFMacro turned page 1 into an image to get rid of text hidden under a picture, so the page's ordinary
text was no longer selectable. We changed PDFMacro to black out the picture's own pixels under the mark
instead. Document 13 (an earlier revision kept by an incremental save) was added on December 15.

Full reports: [December 15](published-results/pdfmacro-2026-12-15.md) ·
[December 14](published-results/pdfmacro-2026-12-14.md).

Results for other tools are welcome as a pull request: add a file to `published-results/` with the
tool's name, version, date and the settings you used.

## Checking the checker

`scripts/reference_redact.py` (needs `pip install pymupdf`) makes two sets of results from the
answer keys:

```
python3 scripts/reference_redact.py docs results/reference
python3 check_redaction.py docs results/reference/good
python3 check_redaction.py docs results/reference/cover
```

| Result set | What it does | Passes |
|---|---|---|
| `good` | Real redaction: text removed, plus metadata, comments, bookmarks, attachments, form values and the private link, saved as a fresh file | 13 of 13 |
| `cover` | Black boxes drawn on top, nothing removed | 1 of 13 (only the negative control, which has nothing to redact) |

If you change the checker, both of these should still hold.

## Rebuilding the documents

`scripts/gen.py` rebuilds every document exactly (fixed random seed). It needs `reportlab`, `pypdf`, the
DejaVu fonts and Tesseract for the scanned files.

## Contributing

Found a way redacted PDFs leak that isn't covered here? Open an issue with a description of the
leak, or a pull request with a new fictional document, its answer key and a check. Please never
attach a real document, even a redacted one.

## Licence

The scripts are [MIT](LICENSE). The documents and answer keys in `docs/` are
[CC BY 4.0](docs/LICENSE): use them anywhere, with credit to "PDF redaction test kit by PDFMacro".

Made by [PDFMacro](https://pdfmacro.com), which redacts PDFs in your browser. The kit tests any
tool, PDFMacro included.
