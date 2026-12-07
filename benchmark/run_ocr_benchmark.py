"""Compare MedSure's current image OCR with a PDF-text-layer control.

Run from the project root: python benchmark/run_ocr_benchmark.py
The PDF control isolates line-item parsing errors from image recognition errors.
No sample PDF or ground-truth file is modified.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from ocr import deduplicate_line_items, parse_line_items, process_bill  # noqa: E402

GROUND_TRUTH = ROOT / "benchmark" / "ground_truth.json"
SAMPLES = ROOT / "samples"
MATCH_THRESHOLD = 0.72


def normalized_name(value: str | None) -> str:
    text = (value or "").casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def pdf_text_items(path: Path) -> list[dict]:
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("pdftotext (Poppler) is needed for the PDF-text control")
    result = subprocess.run(
        [exe, "-layout", str(path), "-"],
        capture_output=True, check=True, encoding="utf-8", errors="replace",
    )
    pages = [page for page in result.stdout.split("\f") if page.strip()]
    items = [
        item
        for number, page in enumerate(pages, start=1)
        for item in parse_line_items(page, page_number=number)
    ]
    return deduplicate_line_items(items)


def align(expected: list[dict], actual: list[dict]) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """One-to-one, page-constrained fuzzy alignment; preserves duplicate rows."""
    candidates = []
    for ei, want in enumerate(expected):
        for ai, got in enumerate(actual):
            if want["page"] != got.get("page_number"):
                continue
            ratio = SequenceMatcher(
                None, normalized_name(want["name"]), normalized_name(got.get("item_name")),
            ).ratio()
            if ratio >= MATCH_THRESHOLD:
                price_bonus = 0.01 if got.get("total_price") == want["total_price"] else 0.0
                candidates.append((ratio + price_bonus, ei, ai))

    used_expected: set[int] = set()
    used_actual: set[int] = set()
    pairs = []
    for _, ei, ai in sorted(candidates, key=lambda row: (-row[0], row[1], row[2])):
        if ei not in used_expected and ai not in used_actual:
            pairs.append((ei, ai))
            used_expected.add(ei)
            used_actual.add(ai)
    missing = [i for i in range(len(expected)) if i not in used_expected]
    extras = [i for i in range(len(actual)) if i not in used_actual]
    return pairs, missing, extras


def score(expected: list[dict], actual: list[dict]) -> dict:
    pairs, missing, extras = align(expected, actual)
    field_errors = []
    counts = {"name": 0, "quantity": 0, "unit_price": 0, "total_price": 0}
    explicit_quantity_total = 0
    explicit_quantity_correct = 0
    for ei, ai in pairs:
        want, got = expected[ei], actual[ai]
        checks = {
            "name": normalized_name(want["name"]) == normalized_name(got.get("item_name")),
            "quantity": want["quantity"] == got.get("quantity"),
            "unit_price": want["unit_price"] == got.get("unit_price"),
            "total_price": want["total_price"] == got.get("total_price"),
        }
        for field, correct in checks.items():
            counts[field] += int(correct)
            if not correct:
                field_errors.append({
                    "page": want["page"], "item": want["name"], "field": field,
                    "expected": want[field],
                    "actual": got.get("item_name" if field == "name" else field),
                })
        if want["quantity"] is not None:
            explicit_quantity_total += 1
            explicit_quantity_correct += int(checks["quantity"])

    return {
        "expected_rows": len(expected), "predicted_rows": len(actual), "aligned_rows": len(pairs),
        "precision": round(len(pairs) / len(actual), 3) if actual else 0,
        "recall": round(len(pairs) / len(expected), 3) if expected else 0,
        "fields_correct_on_aligned": counts,
        "explicit_quantities_correct": f"{explicit_quantity_correct}/{explicit_quantity_total}",
        "missing": [{"page": expected[i]["page"], "item": expected[i]["name"]} for i in missing],
        "extras": [{"page": actual[i].get("page_number"), "item": actual[i].get("item_name"),
                    "price": actual[i].get("total_price")} for i in extras],
        "field_errors": field_errors,
    }


def main() -> None:
    ground_truth = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))["bills"]
    aggregate = {mode: {"expected": 0, "predicted": 0, "aligned": 0, "fields": {
        "name": 0, "quantity": 0, "unit_price": 0, "total_price": 0,
    }} for mode in ("image_ocr", "pdf_text_control")}

    for filename, expected in ground_truth.items():
        path = SAMPLES / filename
        if not path.is_file():
            raise FileNotFoundError(path)
        modes = {
            "image_ocr": process_bill(str(path))["line_items"],
            "pdf_text_control": pdf_text_items(path),
        }
        for mode, actual in modes.items():
            result = score(expected, actual)
            print(f"\n{filename} - {mode}")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            summary = aggregate[mode]
            summary["expected"] += result["expected_rows"]
            summary["predicted"] += result["predicted_rows"]
            summary["aligned"] += result["aligned_rows"]
            for field, count in result["fields_correct_on_aligned"].items():
                summary["fields"][field] += count

    print("\nOVERALL")
    for mode, totals in aggregate.items():
        totals["precision"] = round(totals["aligned"] / totals["predicted"], 3)
        totals["recall"] = round(totals["aligned"] / totals["expected"], 3)
        print(f"{mode}: {json.dumps(totals, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
