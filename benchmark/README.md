# Bill OCR benchmark

## Real-bill pilot (not yet labelled)

`real_ground_truth.template.json` lists five **distinct private-bill cases**
from `medical-bill-dataset/`. The first two cases each contain multiple pages
of one bill; never count those pages as independent bills. The source images
have not been anonymised and their provenance/reuse permission is unknown.
The entire source folder and the working annotation file are Git-ignored.
Do not add them to a commit or upload them to a cloud OCR/LLM service.

To start locally, copy the template to `real_ground_truth.json`. For each case,
record where the files came from and whether local evaluation and any further
sharing/training are permitted. Redact patient names, IDs, addresses, account
numbers, and other identifiers in a separate working copy before sharing it.
Visually transcribe **every** itemised row into `line_items`, including real
duplicates and zero-price items. A row has this shape:

```json
{"page": 1, "item_name": "Printed item description", "quantity": null,
 "unit_price": null, "total_price": 42.00}
```

Use `null` for a value that is absent or unreadable; do not infer it from
other columns. Set `annotation_status` to `complete` only after a second
visual pass against the original. A zero-row case marked `not_started` is
**not** ground truth. Keep the government bill (`image8.jpeg`) separate from
the private-fee benchmark; it is useful for OCR-only evaluation.

The existing `ground_truth.json` and runner below cover synthetic samples,
not these real cases. Do not combine their metrics or report the synthetic
accuracy as real-world performance.

The local first-pass annotations can be checked with
`python benchmark/run_real_bill_benchmark.py`. It prints counts only, skips
unlabelled cases, and never uploads images. Its name alignment is provisional:
doctor names were omitted from labels, so some correct OCR rows may not align.
The output is a debugging baseline, not a publishable accuracy claim, until
the labels and document permissions are reviewed.

The coordinate-based fallback is deliberately cautious. On the first-pass
photo pilot it finds 24 candidate rows on the angled Perdana page (previously
0) but leaves all charged amounts unconfirmed because OCR column alignment
is unstable. It finds 19 candidate rows on the Kuching page (previously 0),
with 9 amounts emitted only where amount/payable OCR columns agree. This is
useful for manual review, **not** evidence that the photos are fully read.
Negative discounts and rounding adjustments are not treated as charge rows.

Run from the repository root:

```powershell
python benchmark/run_ocr_benchmark.py
```

The benchmark uses all three synthetic two-page PDFs in `samples/`. The
ground-truth file contains only itemised service/medicine rows, transcribed
from rendered pages. It deliberately includes zero-price rows and both
occurrences of the duplicate FBC in Bill 3. It excludes patient details,
section subtotals, tax, and grand totals. Null means the field was not
explicitly printed; no unit price is calculated from quantity and total.

The script evaluates two paths:

- `image_ocr`: MedSure's current PDF -> image -> OpenCV -> Tesseract -> parser.
- `pdf_text_control`: Poppler's `pdftotext -layout` -> the *same* parser.

Rows are aligned one-to-one within each page by normalized item-name
similarity (threshold 0.72). Duplicate names are treated as distinct rows.
The alignment is an evaluation convenience, not a claim that name recognition
itself is correct. Field accuracy is reported only for aligned rows; missing
and extra rows are reported separately. `pdftotext` and Tesseract/Poppler are
required to repeat both paths.

## Baseline (2026-12-01)

| Bill | Ground truth rows | Image OCR: matched/predicted | PDF text: matched/predicted |
| --- | ---: | ---: | ---: |
| Bill 1 | 18 | 17/17 | 17/17 |
| Bill 2 | 17 | 16/16 | 16/16 |
| Bill 3 | 17 | 17/19 | 17/19 |
| **Total** | **52** | **50/52** | **50/52** |

Both paths have 50/52 (96.2%) row precision and 50/52 (96.2%) row recall
under this alignment. Name, quantity, unit price, and total price are each
correct on all 50 aligned rows. This is *not* a real-world accuracy estimate:
all three PDFs are clean, digitally generated, and share closely related
layouts. There are no phone photos or real hospital bills in the test set.

Observed errors, identical on both paths:

1. Bill 1 and Bill 2 each omit a zero-price `Wound Dressing (included in
   nursing)` row. `_clean_price()` rejects RM0.00.
2. Bill 3 yields two false items from the deliberately malformed
   `Subtotal: RM 3210..00` and `Medications & Supplies RM 3,210..00` lines.

## After parser fixes (2026-12-01)

`_clean_price()` now retains RM0.00 service rows, and the anchored
subtotal/summary filter tolerates OCR-damaged monetary punctuation. The
image-OCR and PDF-text-control paths each recover **52/52** rows with
**52/52 precision** and **52/52 recall** on this three-bill set. Names,
quantities, unit prices, and totals all match on the 52 aligned rows.

The audit engine keeps zero-price services visible but excludes them from
unbundling/duplicate-charge checks. Its flag totals remain unchanged after
this parser fix: Bill 1 has 0 red/6 yellow; Bill 2 has 2 red/8 yellow;
Bill 3 has 0 red/5 yellow.

Do not train a new OCR model on the basis of this tiny clean set. Next, add
de-identified, consented phone photos and scanned bills to a separate
held-out evaluation set; do not commit patient-identifiable images.
