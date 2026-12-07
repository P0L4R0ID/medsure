"""Phone-photo orientation, grayscale retry, and manual-review fallback."""

from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

import ocr


def test_exif_rotated_image_is_transposed_before_preprocessing(tmp_path):
    path = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (80, 40), "white")
    exif = Image.Exif()
    exif[274] = 6  # camera says rotate 90 degrees clockwise
    image.save(path, exif=exif)

    oriented = ocr._load_oriented_image(path)
    assert oriented.size == (40, 80)
    assert ocr.preprocess_image(path).shape[0] > ocr.preprocess_image(path).shape[1]


def test_shadowed_low_contrast_receipt_uses_grayscale_retry(tmp_path):
    path = tmp_path / "shadowed.png"
    gradient = np.tile(np.linspace(180, 230, 900, dtype=np.uint8), (650, 1))
    image = Image.fromarray(gradient, "L").convert("RGB")
    drawer = ImageDraw.Draw(image)
    drawer.text((30, 110), "Full Blood Count RM 60.00", fill=(130, 130, 130),
                font=ImageFont.truetype("arial.ttf", 28))
    image.save(path)

    with patch.object(ocr, "_run_rapid_ocr", return_value=None), patch.object(ocr, "run_ocr", side_effect=["", "Full Blood Count RM 60.00"] ) as engine, patch.object(
        ocr, "parse_layout_line_items", return_value=[]
    ), patch.object(ocr, "_ocr_line_confidences", return_value={1: 0.6}):
        result = ocr.process_bill(str(path))
    assert engine.call_count == 2
    assert result["line_items"][0]["item_name"] == "Full Blood Count"
    assert result["line_items"][0]["total_price"] == 60
    assert result["line_items"][0]["needs_review"] is True


def test_skewed_non_rm_columns_remain_editable_when_structured_parser_fails(tmp_path):
    path = tmp_path / "skewed.png"
    Image.new("RGB", (400, 300), "white").save(path)
    text = "Full Blood Count       60.00\nParacetamol 500mg          4.20"
    with patch.object(ocr, "_run_rapid_ocr", return_value=None), patch.object(ocr, "run_ocr", return_value=text), patch.object(
        ocr, "parse_layout_line_items", return_value=[]
    ), patch.object(ocr, "parse_skewed_layout_line_items", return_value=[]), patch.object(
        ocr, "_ocr_line_confidences", return_value={}
    ):
        result = ocr.process_bill(str(path))
    assert len(result["line_items"]) == 2
    assert [row["total_price"] for row in result["line_items"]] == [60.0, 4.2]
    assert all(row["needs_review"] for row in result["line_items"])


def test_skewed_description_and_price_in_adjacent_ocr_lines_are_paired():
    data = {
        "text": ["Full", "Blood", "Count", "60.00"],
        "left": [100, 170, 240, 810], "top": [400, 400, 400, 411],
        "conf": [88, 84, 80, 72],
        "block_num": [1, 1, 1, 1], "par_num": [1, 1, 1, 1],
        "line_num": [1, 1, 1, 2],
    }
    with patch.object(ocr.pytesseract, "image_to_data", return_value=data):
        items = ocr.parse_skewed_layout_line_items(np.zeros((1000, 1000), dtype=np.uint8), 1)
    assert [(item["item_name"], item["total_price"]) for item in items] == [("Full Blood Count", 60.0)]
    assert items[0]["needs_review"] is True


def test_missing_tesseract_binary_is_not_silenced():
    with patch.object(ocr.pytesseract, "get_languages", side_effect=ocr.pytesseract.TesseractNotFoundError()):
        with pytest.raises(ocr.OCREngineError, match="Tesseract is not installed"):
            ocr._tesseract_lang()
