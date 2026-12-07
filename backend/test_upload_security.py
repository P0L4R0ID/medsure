"""Upload boundary checks; downstream OCR/LLM calls are mocked."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from fastapi import UploadFile
from pydantic import ValidationError

import main


def run_upload_without_windows_loop(file):
    """Drive the endpoint while replacing only the thread scheduler boundary.

    This sandbox cannot create asyncio's Windows socketpair, so a real event
    loop cannot start here. The endpoint's await and response logic still run.
    """
    async def local_thread(function, *args):
        return function(*args)

    async def local_wait(awaitable, _timeout):
        return await awaitable

    scheduler = SimpleNamespace(
        to_thread=local_thread, create_task=lambda awaitable: awaitable,
        shield=lambda awaitable: awaitable, wait_for=local_wait,
        TimeoutError=TimeoutError,
    )
    with patch.object(main, "asyncio", scheduler):
        coroutine = main.upload_bill(file)
        try:
            coroutine.send(None)
        except StopIteration as finished:
            return finished.value
        raise AssertionError("In-memory upload yielded unexpectedly")


class UploadSecurityTests(unittest.TestCase):
    def upload(self, filename, contents):
        backing_file = tempfile.SpooledTemporaryFile(max_size=len(contents) + 1)
        backing_file.write(contents)
        backing_file.seek(0)
        file = UploadFile(file=backing_file, filename=filename)
        try:
            response = run_upload_without_windows_loop(file)
        finally:
            backing_file.close()
        if isinstance(response, dict):
            return 200, response
        return response.status_code, json.loads(response.body)

    def test_rejects_unsupported_extension(self):
        status, _ = self.upload("bill.txt", b"text")
        self.assertEqual(status, 415)

    def test_rejects_oversized_upload_without_processing(self):
        with patch.object(main, "MAX_UPLOAD_BYTES", 4), patch.object(main, "process_bill") as ocr:
            status, _ = self.upload("bill.pdf", b"12345")
        self.assertEqual(status, 413)
        ocr.assert_not_called()

    def test_ocr_error_is_generic_and_temp_file_is_removed(self):
        temporary_paths = []

        def failing_ocr(path):
            temporary_paths.append(path)
            raise RuntimeError("internal secret details")

        with patch.object(main, "process_bill", side_effect=failing_ocr):
            with self.assertLogs("main", level="ERROR"):
                status, body = self.upload("bill.pdf", b"%PDF")

        self.assertEqual(status, 422)
        self.assertNotIn("internal secret details", str(body))
        self.assertEqual(body["step"], "ocr")
        self.assertEqual(len(temporary_paths), 1)
        self.assertFalse(os.path.exists(temporary_paths[0]))

    def test_upload_is_ocr_only_and_cleans_up(self):
        temporary_paths = []

        def successful_ocr(path):
            temporary_paths.append(path)
            return {
                "line_items": [],
                "raw_text": "",
                "pages": 1,
                "total_lines_extracted": 0,
            }

        with patch.object(main, "process_bill", side_effect=successful_ocr), patch.object(
            main, "match_bill"
        ) as matcher, patch.object(main, "generate_letter") as letter:
            status, body = self.upload("bill.pdf", b"%PDF")

        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "review_required")
        self.assertEqual(body["file_info"]["pages"], 1)
        matcher.assert_not_called()
        letter.assert_not_called()
        self.assertFalse(os.path.exists(temporary_paths[0]))

    def reviewed_bill(self, **overrides):
        payload = {
            "bill_type": "private", "currency": "RM", "confirmed": True,
            "line_items": [{"item_name": "Full Blood Count", "total_price": 60.0}],
        }
        payload.update(overrides)
        return main.ReviewedBill.model_validate(payload)

    def test_unconfirmed_or_missing_price_cannot_be_analysed(self):
        with self.assertRaises(ValidationError):
            self.reviewed_bill(confirmed=False)
        with self.assertRaises(ValidationError):
            self.reviewed_bill(line_items=[{"item_name": "FBC"}])

    def test_government_bill_never_reaches_matcher(self):
        with patch.object(main, "match_bill") as matcher:
            result = main.analyse_reviewed_bill(self.reviewed_bill(bill_type="government"))
        self.assertEqual(result.status_code, 422)
        matcher.assert_not_called()

    def test_gp_bill_never_reaches_schedule13_matcher(self):
        with patch.object(main, "match_bill") as matcher:
            result = main.analyse_reviewed_bill(self.reviewed_bill(bill_type="gp"))
        self.assertEqual(result.status_code, 422)
        matcher.assert_not_called()

    def test_private_bill_recalculates_match_and_flags(self):
        with patch.object(main, "match_bill", return_value=[]) as matcher, patch.object(
            main, "flag_bill", return_value={"flagged_items": [], "clean_items": []}
        ), patch.object(main, "generate_letter", return_value={"bill_summary": "ok"}) as letter:
            result = main.analyse_reviewed_bill(self.reviewed_bill())
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["letter"]["bill_summary"], "ok")
        self.assertEqual(matcher.call_args.args[0][0]["total_price"], 60.0)
        self.assertEqual(letter.call_args.kwargs["provider"], "local")

    def test_cloud_letter_mode_must_be_explicit(self):
        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value={"flagged_items": [], "clean_items": []}
        ), patch.object(main, "generate_letter", return_value={"bill_summary": "ok"}) as letter:
            main.analyse_reviewed_bill(self.reviewed_bill(letter_mode="groq"))
        self.assertEqual(letter.call_args.kwargs["provider"], "groq")

    def test_letter_uses_reviewed_metadata_not_unconfirmed_ocr_name(self):
        captured = {}

        def save_report(report, **_kwargs):
            captured.update(report)
            return {"bill_summary": "ok"}

        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value={"flagged_items": [], "clean_items": []}
        ), patch.object(main, "generate_letter", side_effect=save_report):
            main.analyse_reviewed_bill(self.reviewed_bill(
                raw_text="Patient Name: NURUL AISYAH BINT] RAHMAN",
                patient_name="Corrected Patient",
                bill_date="2026-12-03",
            ))
        self.assertEqual(captured["patient_name"], "Corrected Patient")
        self.assertEqual(captured["bill_date"], "2026-12-03")

    def test_unreviewed_metadata_uses_neutral_placeholder(self):
        captured = {}

        def save_report(report, **_kwargs):
            captured.update(report)
            return {"bill_summary": "ok"}

        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value={"flagged_items": [], "clean_items": []}
        ), patch.object(main, "generate_letter", side_effect=save_report):
            main.analyse_reviewed_bill(self.reviewed_bill(
                raw_text="Patient Name: NURUL AISYAH BINT] RAHMAN"
            ))
        self.assertEqual(captured["patient_name"], "Patient")
        self.assertEqual(captured["bill_date"], "Date not provided")


if __name__ == "__main__":
    unittest.main()
