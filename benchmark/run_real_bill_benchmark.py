"""Local-only, provisional OCR benchmark for reviewed real-bill pages.

Prints aggregate counts only: raw OCR text and bill identifiers never leave
the machine or appear in the report. First-pass labels are not final truth.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from ocr import process_bill  # noqa: E402
from run_ocr_benchmark import align, normalized_name  # noqa: E402

ANNOTATIONS = ROOT / "benchmark" / "real_ground_truth.json"
DATASET = ROOT / "medical-bill-dataset"


def evaluate_case(case: dict) -> dict:
    """Compare only available source pages; never combine independent bills."""
    expected = [
        {**row, "name": row["item_name"]}
        for row in case["line_items"]
    ]
    actual = []
    for page, filename in enumerate(case["source_files"], start=1):
        source = DATASET / filename
        if not source.is_file():
            raise FileNotFoundError(source)
        result = process_bill(str(source))
        if result["pages"] != 1:
            raise ValueError(f"Expected one image page per source file: {filename}")
        actual.extend({**item, "page_number": page} for item in result["line_items"])

    pairs, missing, extra = align(expected, actual)
    price_pairs = [
        (expected[ei], actual[ai]) for ei, ai in pairs
        if expected[ei]["total_price"] is not None
    ]
    confirmed_prices = [
        (want, got) for want, got in price_pairs
        if got.get("total_price") is not None
    ]
    return {
        "label_status": case["annotation_status"],
        "available_pages": len(case["source_files"]),
        "expected_rows": len(expected),
        "ocr_rows": len(actual),
        "aligned_rows": len(pairs),
        "missing_rows": len(missing),
        "extra_rows": len(extra),
        "charged_amount_exact": sum(
            want["total_price"] == got.get("total_price")
            for want, got in confirmed_prices
        ),
        "charged_amount_predicted": len(confirmed_prices),
        "charged_amount_unconfirmed": len(price_pairs) - len(confirmed_prices),
        "exact_item_names": sum(
            normalized_name(expected[ei]["name"])
            == normalized_name(actual[ai].get("item_name"))
            for ei, ai in pairs
        ),
    }


def main() -> None:
    if not ANNOTATIONS.is_file():
        raise SystemExit("Copy real_ground_truth.template.json to real_ground_truth.json first.")
    cases = json.loads(ANNOTATIONS.read_text(encoding="utf-8"))["cases"]
    for case in cases:
        if not case["line_items"]:
            print(f"{case['case_id']}: skipped (not annotated)")
            continue
        print(f"{case['case_id']}: {json.dumps(evaluate_case(case))}")
    print("Provisional only: first-pass labels and partial bills are not a validated accuracy estimate.")


if __name__ == "__main__":
    main()
