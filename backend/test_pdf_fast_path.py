"""Embedded-PDF fast path and extraction safety regression checks."""

import json
import tempfile
from unittest.mock import patch

import numpy as np
from fastapi import UploadFile
from PIL import Image

import main
import ocr
from test_upload_security import run_upload_without_windows_loop


def test_digital_pdf_does_not_rasterise_or_ocr(tmp_path):
    path = tmp_path / "digital.pdf"
    path.write_bytes(b"%PDF")
    text = "Hospital bill\nFull Blood Count RM 60.00\nParacetamol 500mg RM 10.00"
    with patch.object(ocr, "pdf_page_count", return_value=1), patch.object(
        ocr, "embedded_page_text", return_value=text
    ), patch.object(ocr, "pdf_to_images") as raster, patch.object(ocr, "run_ocr") as engine:
        result = ocr.process_bill(str(path))
    raster.assert_not_called()
    engine.assert_not_called()
    assert [item["extraction_source"] for item in result["line_items"]] == ["embedded_pdf_text"] * 2
    assert all(item["extraction_confidence"] == 1 for item in result["line_items"])


def test_scanned_pdf_uses_bounded_raster_and_marks_uncertain_rows(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"%PDF")
    with patch.object(ocr, "pdf_page_count", return_value=1), patch.object(
        ocr, "embedded_page_text", return_value=""
    ), patch.object(ocr, "pdf_to_images", return_value=[Image.new("RGB", (100, 100))]) as raster, patch.object(
        ocr, "preprocess_image", return_value=np.zeros((100, 100), dtype=np.uint8)
    ), patch.object(ocr, "_run_rapid_ocr", return_value=None), patch.object(ocr, "run_ocr", return_value="Full Blood Count RM 60.00"), patch.object(
        ocr, "_ocr_line_confidences", return_value={1: 0.43}
    ), patch.object(ocr, "parse_layout_line_items", return_value=[]):
        result = ocr.process_bill(str(path))
    raster.assert_called_once_with(str(path), first_page=1, last_page=1)
    item = result["line_items"][0]
    assert item["extraction_source"] == "ocr_raster"
    assert item["extraction_confidence"] == 0.43
    assert item["needs_review"] is True


def test_page_count_limit_is_rejected_before_rasterisation():
    with patch("pdf2image.pdfinfo_from_path", return_value={"Pages": 16}):
        try:
            ocr.pdf_page_count("too-long.pdf")
        except ocr.ExtractionLimitError as error:
            assert "15" in str(error)
        else:
            raise AssertionError("Expected a page-limit error")


def test_upload_surfaces_page_limit_as_validation_error():
    backing = tempfile.SpooledTemporaryFile()
    backing.write(b"%PDF")
    backing.seek(0)
    try:
        with patch.object(main, "process_bill", side_effect=ocr.ExtractionLimitError("PDF must contain 1–15 pages.")):
            response = run_upload_without_windows_loop(UploadFile(file=backing, filename="bill.pdf"))
        assert response.status_code == 422
        assert "15 pages" in json.loads(response.body)["message"]
    finally:
        backing.close()


def test_low_confidence_row_survives_upload_response():
    backing = tempfile.SpooledTemporaryFile()
    backing.write(b"fake-image")
    backing.seek(0)
    try:
        extracted = {"pages": 1, "raw_text": "Full Blood Count RM60.00", "total_lines_extracted": 1,
                     "line_items": [{"item_name": "Full Blood Count", "total_price": 60,
                                     "extraction_source": "ocr_raster", "extraction_confidence": 0.42,
                                     "needs_review": True}]}
        with patch.object(main, "process_bill", return_value=extracted):
            response = run_upload_without_windows_loop(UploadFile(file=backing, filename="bill.png"))
        assert response["line_items"][0]["needs_review"] is True
        assert response["line_items"][0]["extraction_confidence"] == 0.42
    finally:
        backing.close()
