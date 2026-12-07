"""Sparse-bill guard, request letters, and reviewed-analysis integration."""

import unittest
from unittest.mock import patch

import main
from itemisation import detect_non_itemised
from letter_generator import generate_letter


def charge(name, amount):
    return {"item_name": name, "total_price": amount}


class ItemisationTests(unittest.TestCase):
    def test_short_bill_is_marked_as_possible_non_itemised(self):
        result = detect_non_itemised([charge("Hospital Charges", 1200)])
        self.assertTrue(result["detected"])
        self.assertIn("too_few_items", result["reason_codes"])

    def test_summary_categories_dominate(self):
        result = detect_non_itemised([
            charge("Hospital Charges", 500), charge("Surgical & Ward Package", 900),
            charge("Medical Treatment", 300), charge("Full Blood Count", 60),
        ])
        self.assertIn("summary_categories_dominate", result["reason_codes"])

    def test_itemised_bill_is_not_marked(self):
        result = detect_non_itemised([
            charge("Specialist Consultation", 80), charge("Full Blood Count", 60),
            charge("Paracetamol 500mg", 12),
        ])
        self.assertFalse(result["detected"])

    def test_empty_ocr_needs_total_cue(self):
        self.assertFalse(detect_non_itemised([], "blurred scan")["detected"])
        self.assertIn("total_without_items", detect_non_itemised([], "TOTAL AMOUNT DUE RM 1,200")["reason_codes"])

    def test_bilingual_request_is_local_and_cites_regulation(self):
        report = {"hospital_name": "Example Private Hospital", "patient_name": "Example Patient",
                  "bill_date": "2026-12-07", "invoice_number": "ABC-123"}
        with patch("letter_generator.call_llm", side_effect=AssertionError("LLM called")):
            result = generate_letter(report, provider="groq", mode="itemisation_request")
        english = result["hospital_letter"]["english"]
        bahasa = result["hospital_letter"]["bahasa_malaysia"]
        self.assertIn("Regulation 26(3)", english)
        self.assertIn("at no extra cost", english)
        self.assertIn("Peraturan 26(3)", bahasa)
        self.assertIn("tanpa caj tambahan", bahasa)
        self.assertIn("ABC-123", english)
        self.assertIn("ABC-123", bahasa)

    def test_analysis_withholds_cap_flags_for_sparse_bill(self):
        bill = main.ReviewedBill.model_validate({
            "bill_type": "private", "currency": "RM", "confirmed": True,
            "line_items": [charge("Specialist Consultation", 280)],
        })
        fake_findings = {"flagged_items": [{"item_name": "Specialist Consultation",
                                            "flags": [{"severity": "red"}]}], "clean_items": []}
        with patch.object(main, "match_bill", return_value=[{"item_name": "Specialist Consultation"}]), \
             patch.object(main, "flag_bill", return_value=fake_findings):
            result = main.analyse_reviewed_bill(bill)
        self.assertTrue(result["non_itemised"]["detected"])
        self.assertEqual(result["letter_purpose"], "itemisation_request")
        self.assertEqual(result["flags"]["summary"]["red_flags"], 0)
        self.assertEqual(result["impact"]["potential_excess_rm"], 0)
        self.assertIn("Regulation 26(3)", result["letter"]["hospital_letter"]["english"])

    def test_zero_rows_with_total_can_request_itemisation(self):
        bill = main.ReviewedBill.model_validate({
            "bill_type": "private", "currency": "RM", "confirmed": True,
            "raw_text": "TOTAL AMOUNT DUE RM 1,200", "line_items": [],
        })
        with patch.object(main, "match_bill") as matcher:
            result = main.analyse_reviewed_bill(bill)
        matcher.assert_not_called()
        self.assertTrue(result["non_itemised"]["detected"])

    def test_itemised_bill_can_select_request_mode(self):
        bill = main.ReviewedBill.model_validate({
            "bill_type": "private", "currency": "RM", "confirmed": True,
            "letter_purpose": "itemisation_request",
            "line_items": [charge("Full Blood Count", 60), charge("Paracetamol 500mg", 12),
                           charge("Specialist Consultation", 80)],
        })
        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value={"flagged_items": [], "clean_items": [],
                                            "summary": {"total_items": 3, "red_flags": 0, "yellow_flags": 0}}
        ):
            result = main.analyse_reviewed_bill(bill)
        self.assertFalse(result["non_itemised"]["detected"])
        self.assertEqual(result["letter_purpose"], "itemisation_request")
        self.assertIn("Peraturan 26(3)", result["letter"]["hospital_letter"]["bahasa_malaysia"])

    def test_blank_scan_without_rows_cannot_be_analysed(self):
        bill = main.ReviewedBill.model_validate({
            "bill_type": "private", "currency": "RM", "confirmed": True,
            "raw_text": "unclear", "line_items": [],
        })
        self.assertEqual(main.analyse_reviewed_bill(bill).status_code, 422)


if __name__ == "__main__":
    unittest.main()
