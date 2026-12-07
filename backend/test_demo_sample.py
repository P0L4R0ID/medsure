"""One-click synthetic path and conservative impact arithmetic."""

import unittest
from unittest.mock import patch

import main
from impact import build_impact


class DemoSampleTests(unittest.TestCase):
    def test_sample_is_complete_and_skips_ocr_and_llm(self):
        with patch.object(main, "process_bill", side_effect=AssertionError("OCR used")), patch(
            "demo_sample.generate_template_letter", wraps=main.build_demo_bill.__globals__["generate_template_letter"]
        ) as template:
            body = main.demo_sample()
        self.assertEqual(body["status"], "success")
        self.assertTrue(body["sample_demo"])
        self.assertEqual(body["flags"]["summary"]["red_flags"], 2)
        self.assertEqual(body["flags"]["summary"]["yellow_flags"], 4)
        self.assertEqual(body["impact"]["potential_excess_rm"], 90)
        self.assertEqual(body["impact"]["advisory_amount_rm"], 160)
        self.assertIn("english", body["letter"]["hospital_letter"])
        self.assertIn("bahasa_malaysia", body["letter"]["hospital_letter"])
        self.assertNotIn("This charge of", body["letter"]["hospital_letter"]["bahasa_malaysia"])
        template.assert_called_once()

    def test_advisory_is_not_counted_as_potential_refund(self):
        report = {"flagged_items": [{"item_name": "Pillowcase", "total_price": 20,
                                    "flags": [{"severity": "yellow", "flag_type": "unbundling_concern"},
                                              {"severity": "yellow", "flag_type": "duplicate_charge"}]}]}
        impact = build_impact(report)
        self.assertEqual(impact["potential_excess_rm"], 0)
        self.assertEqual(impact["advisory_amount_rm"], 20)

    def test_unverified_red_is_excluded_from_cap_arithmetic(self):
        report = {"flagged_items": [{"item_name": "Unverified", "total_price": 200,
                                    "flags": [{"severity": "red", "flag_type": "legal_cap_violation",
                                               "reference_max": 100, "verification_status": "pending_review",
                                               "source_url": "https://example.org"}]}]}
        self.assertEqual(build_impact(report)["potential_excess_rm"], 0)


if __name__ == "__main__":
    unittest.main()
