"""Replace fixture header identifiers with unmistakably fictional values.

Requires PyMuPDF. This is deliberately limited to the three sample PDFs;
never use it as a general-purpose redactor for real patient documents.
"""

from collections import Counter
from pathlib import Path
import re
import shutil

import pymupdf


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
OUTPUT = ROOT / "tmp" / "pdfs" / "sanitized-samples"
BACKUP = ROOT / "tmp" / "pdfs" / "original-samples"
FIELD_RE = re.compile(
    r"(?im)^(Patient Name|Patient ID|Hospital Bill Number)\s*:\s*(\S[^\n]*)"
)
PRICE_RE = re.compile(r"\bRM\s*\d[\d,]*(?:\.\d{2})?\b")
INVISIBLE_RE = re.compile("[\u200b-\u200d\ufeff]")


def extracted_text(document):
    return "\n".join(page.get_text() for page in document)


def sanitize_file(number):
    source = SAMPLES / f"Bill_{number}.pdf"
    destination = OUTPUT / source.name
    shutil.copy2(source, BACKUP / source.name)
    document = pymupdf.open(source)
    original_text = extracted_text(document)
    removed_values = []

    for page in document:
        clean_text = INVISIBLE_RE.sub("", page.get_text())
        replacements = []
        for match in FIELD_RE.finditer(clean_text):
            field, value = match.group(1), match.group(2).strip()
            hits = page.search_for(value)
            if len(hits) != 1:
                raise ValueError(f"Expected one {field} value on {source.name}, got {len(hits)}")
            replacement = {
                "Patient Name": f"SAMPLE PATIENT {number} (FICTIONAL)",
                "Patient ID": f"SAMPLE-ID-{number:03}",
                "Hospital Bill Number": f"SAMPLE-INVOICE-{number:03}",
            }[field]
            page.add_redact_annot(hits[0], fill=(1, 1, 1))
            replacements.append((hits[0], replacement))
            removed_values.append(value)
        if replacements:
            page.apply_redactions()
            for rectangle, replacement in replacements:
                page.insert_text((rectangle.x0, rectangle.y1 - 1), replacement,
                                 fontname="helv", fontsize=8, color=(0.05, 0.20, 0.18))
        page.insert_text((page.rect.width - 220, 18),
                         "SYNTHETIC DEMO - NO REAL PATIENT",
                         fontname="helv", fontsize=8, color=(0.05, 0.20, 0.18))

    if len(removed_values) != 3:
        raise ValueError(f"Expected three header identifiers in {source.name}; found {len(removed_values)}")
    document.set_metadata({
        "title": f"MedSure Synthetic Sample Bill {number}",
        "author": "MedSure Demo",
        "subject": "Fictional patient invoice for OCR testing",
        "keywords": "synthetic sample fictional no real patient",
        "creator": "MedSure sample sanitization",
    })
    document.save(destination, garbage=4, deflate=True, clean=True)
    document.close()

    verified = pymupdf.open(destination)
    updated_text = extracted_text(verified)
    if Counter(PRICE_RE.findall(original_text)) != Counter(PRICE_RE.findall(updated_text)):
        raise ValueError(f"Medical amounts changed in {source.name}")
    for value in removed_values:
        if value in updated_text or value.encode("utf-8") in destination.read_bytes():
            raise ValueError(f"Identifier survived redaction in {source.name}")
    for placeholder in (f"SAMPLE PATIENT {number} (FICTIONAL)",
                        f"SAMPLE-ID-{number:03}", f"SAMPLE-INVOICE-{number:03}"):
        if placeholder not in updated_text:
            raise ValueError(f"Missing synthetic placeholder in {source.name}")
    if updated_text.count("SYNTHETIC DEMO - NO REAL PATIENT") != len(verified):
        raise ValueError(f"Missing synthetic notice on a page of {source.name}")
    verified.close()
    return source, destination


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    BACKUP.mkdir(parents=True, exist_ok=True)
    completed = [sanitize_file(number) for number in (1, 2, 3)]
    for source, destination in completed:
        shutil.copy2(destination, source)
    shutil.copy2(OUTPUT / "Bill_1.pdf", ROOT / "frontend" / "public" / "sample-bill.pdf")
    print("Sanitized all three two-page sample bills and the public sample copy.")


if __name__ == "__main__":
    main()
