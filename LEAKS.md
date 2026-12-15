# Six ways a redacted PDF still leaks

Most redaction failures aren't clever attacks. Someone opens the "redacted" file, selects the black
box, copies, and pastes. These are the six places sensitive text most often survives, and the
document in this kit that tests each one.

## 1. A black box drawn over live text

The most common failure. A filled rectangle is drawn on top of the page, and the words underneath
are still in the file's content stream. Copy and paste, a screen reader or `pdftotext` returns them.

A real redaction removes the text from the content stream. The black box is only the visible sign
that something was there. Tested by every document with targets; `check_redaction.py` reports
these values as **COVERED ONLY**.

## 2. The same value somewhere else on the page or in the file

A name redacted in the body is still in the running header on every page; an account number is
still in a table further down. Redacting one occurrence and missing the rest is the second most
common failure. Tested by `02-small-bank-statement` (an account number in every page header) and
`05-medium-employment-contract` (a name and an employee ID in every header).

## 3. Outside the page: metadata, comments, bookmarks, attachments, form values

A PDF carries text that isn't drawn on any page:

- the document's title, author and subject, and its XMP metadata;
- sticky-note comments and their replies;
- bookmark titles;
- attached files;
- the values typed into form fields.

Tested by `03-small-filled-intake-form` (form field values), `06-medium-newsletter-links-rotated`
(metadata and a private link) and `11-small-hidden-places` (all the rest).

## 4. Text that isn't visible

White text on a white background, text placed under an image, and text clipped outside the page
area are invisible on screen and fully extractable. Tested by `11-small-hidden-places`.

## 5. Scans: a box on top, the pixels underneath

A scanned page is a picture. Drawing a box over it hides the value on screen, but the original
image, with the value in its pixels, is still in the file and can be extracted with any PDF tool.
If the scan has an OCR text layer, the value is also in that layer. A real redaction changes the
image's own pixels and removes the OCR text. Tested by `04-small-scanned-letter` and
`09-huge-scanned-bundle-60-pages`; `check_redaction.py` checks that the image itself changed under
each place.

## 6. An earlier version still inside the file

Many PDF editors save changes incrementally: the edit is appended to the end of the file and the old
bytes stay where they were. Delete an account number, save, and the version with the number is still in
the file. Opening the file at its first `%%EOF` (or with a tool that lists revisions) shows the old
page. A redaction tool that saves incrementally, or that keeps the old revision when it rewrites the
file, leaks this way. Tested by `13-small-earlier-revision`: the visible page no longer shows the account
number or SSN, but the earlier revision does. `check_redaction.py` also checks every other document's
output for earlier revisions that still hold a target.

## And the opposite failure: redacting too much

A tool that blacks out every number that looks like a card, a phone or an SSN produces a
document nobody can use. `12-small-negative-control` has part numbers, helplines and ISBNs that
look like personal data and aren't; any redaction there is a false positive. Most documents also
list values in their answer key that must stay.

## What this kit does not test

- **The length of what was removed.** A black box is as wide as the text it replaced, and in a
  proportional font the widths of the words around it are fixed. With a guess at the content (a name
  from a short list), box width alone can narrow it down. Some tools vary the box size to blur this;
  the kit does not measure it.
- **Images that were never marked.** A logo, a signature or a photo with personal data in it is only
  checked if the answer key marks it.
- **Other file formats.** Only PDF.
