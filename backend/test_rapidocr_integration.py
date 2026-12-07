"""RapidOCR primary path, safe price repair, and local Tesseract fallback."""

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

import ocr


def test_price_repair_only_changes_rm_amounts_and_keeps_review_marker():
    original = "Paracetamol RM 6O.OO\nSST is not a price\nRoom RM l5.S0"
    repaired, changed = ocr.repair_rm_prices(original)
    assert repaired == "Paracetamol RM 60.00\nSST is not a price\nRoom RM 15.50"
    assert changed == {1, 3}
    assert ocr.correct_medical_term("ParacetamoI 500mg") == "Paracetamol 500mg"
    assert ocr.correct_medical_term("Antibiotic") == "Antibiotic"


def test_rapidocr_boxes_grouped_and_used_before_tesseract(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGB", (400, 200), "white").save(path)
    result = SimpleNamespace(
        boxes=np.array([
            [[10, 20], [220, 20], [220, 40], [10, 40]],
            [[290, 22], [390, 22], [390, 42], [290, 42]],
        ]),
        txts=("Full Blood Count", "RM 6O.OO"), scores=(0.95, 0.76),
    )
    with patch.object(ocr, "_rapid_engine", return_value=lambda _image: result), patch.object(
        ocr, "run_ocr"
    ) as tesseract, patch.object(ocr, "parse_layout_line_items", return_value=[]):
        bill = ocr.process_bill(str(path))
    tesseract.assert_not_called()
    item = bill["line_items"][0]
    assert item["item_name"] == "Full Blood Count"
    assert item["total_price"] == 60.0
    assert item["raw_text"] == "Full Blood Count RM 6O.OO"
    assert item["price_repaired"] is True
    assert item["ocr_engine"] == "rapidocr"
    assert item["extraction_confidence"] == 0.76
    assert item["needs_review"] is True


def test_tesseract_fallback_when_rapidocr_unavailable(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGB", (400, 200), "white").save(path)
    with patch.object(ocr, "_rapid_engine", return_value=None), patch.object(
        ocr, "run_ocr", return_value="Full Blood Count RM 60.00"
    ) as tesseract, patch.object(ocr, "parse_layout_line_items", return_value=[]), patch.object(
        ocr, "_ocr_line_confidences", return_value={1: 0.9}
    ):
        bill = ocr.process_bill(str(path))
    tesseract.assert_called_once()
    assert bill["line_items"][0]["ocr_engine"] == "tesseract"
    assert bill["line_items"][0]["total_price"] == 60


def test_tesseract_checks_rapid_text_with_no_structured_charge(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("RGB", (400, 200), "white").save(path)
    with patch.object(ocr, "_run_rapid_ocr", return_value=("Hospital bill information only", {1: 0.9})), patch.object(
        ocr, "run_ocr", return_value="Full Blood Count RM 60.00"
    ) as tesseract, patch.object(ocr, "parse_layout_line_items", return_value=[]), patch.object(
        ocr, "_ocr_line_confidences", return_value={1: 0.9}
    ):
        bill = ocr.process_bill(str(path))
    tesseract.assert_called_once()
    assert bill["line_items"][0]["item_name"] == "Full Blood Count"
    assert bill["line_items"][0]["ocr_engine"] == "tesseract"


def test_tesseract_word_list_uses_indexed_medical_terms():
    _, words = ocr._medical_vocabulary()
    assert "paracetamol" in words
    assert "consultation" in words
    assert "--user-words" in ocr._tesseract_config()
