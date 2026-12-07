"""Conservative detection of bills that cannot support a line-item price audit."""

import re


SUMMARY_NAMES = (
    r"hospital\s+charges?", r"medical\s+treatment", r"treatment\s+charges?",
    r"surgical\s*(?:&|and)\s*ward\s+package", r"surgery\s+package",
    r"hospitalisation\s+package", r"medical\s+package", r"caj\s+hospital",
    r"caj\s+rawatan", r"pakej\s*(?:pembedahan|rawatan)",
)
SUMMARY_PATTERN = re.compile(r"^(?:" + "|".join(SUMMARY_NAMES) + r")(?:\s*[-:/].*)?$", re.I)
TOTAL_CUE = re.compile(
    r"\b(?:total\s+(?:amount|charges?|due)|amount\s+due|grand\s+total|"
    r"jumlah\s+(?:bayaran|keseluruhan|perlu\s+dibayar)|hospital\s+charges?|"
    r"surgical\s*(?:&|and)\s*ward\s+package|medical\s+treatment)\b",
    re.I,
)


def detect_non_itemised(line_items: list[dict], raw_text: str = "") -> dict:
    """Return an explicit, non-legal classification based on the reviewed rows.

    Zero OCR rows alone could mean a blurry scan, not a lump-sum bill. A
    recognizable total/package cue is therefore required in that case.
    """
    billable = [item for item in line_items if item.get("item_name")
                and isinstance(item.get("total_price"), (int, float))
                and item["total_price"] > 0]
    broad = [item for item in billable if SUMMARY_PATTERN.fullmatch(
        re.sub(r"\s+", " ", item["item_name"].strip()))]
    count = len(billable)
    reason_codes = []
    if count == 0 and TOTAL_CUE.search(raw_text or ""):
        reason_codes.append("total_without_items")
    elif 0 < count < 3:
        reason_codes.append("too_few_items")
    if count >= 3 and len(broad) > count / 2:
        reason_codes.append("summary_categories_dominate")

    detected = bool(reason_codes)
    return {
        "detected": detected,
        "reason_codes": reason_codes,
        "billable_item_count": count,
        "summary_category_count": len(broad),
        "explanation": (
            "This bill does not show enough distinct procedure, medicine and service "
            "charges for a reliable line-item check. Request the full itemised bill "
            "before relying on Schedule 13 or MOH price comparisons. A short bill "
            "may still be complete; confirm with the hospital."
            if detected else ""
        ),
    }
