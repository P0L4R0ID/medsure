"""Regression tests for evidence-aware legal-cap flags (no OCR dependency)."""

import unittest

from flagging import _check_legal_cap, _check_pac_tier1, _check_sst, _load_json
from matcher import match_item


class VerifiedSourceGateTests(unittest.TestCase):
    def test_verified_specialist_cap_can_be_red(self):
        item = {
            **match_item("Specialist Consultation (Cardiology) - Initial Visit"),
            "total_price": 280.0,
            "quantity": 1,
            "unit_price": 280.0,
        }
        flag = _check_legal_cap(item)
        self.assertEqual(flag["severity"], "red")
        self.assertEqual(flag["reference_max"], 235)
        self.assertEqual(flag["match_confidence"], 100)
        self.assertTrue(flag["source_url"].startswith("https://"))

    def test_missing_verification_never_becomes_red(self):
        item = {
            "reference_type": "legal_cap", "status": "matched",
            "confidence": 100, "matched_name": "Unverified procedure",
            "total_price": 200.0, "reference_max": 100.0,
            "quantity": 1, "verification": None,
        }
        flag = _check_legal_cap(item)
        self.assertEqual((flag["severity"], flag["tier"]), ("yellow", "advisory"))
        self.assertEqual(flag["flag_type"], "possible_overcharge")

    def test_pending_review_never_becomes_red(self):
        item = {
            "reference_type": "legal_cap", "status": "matched",
            "total_price": 200.0, "reference_max": 100.0,
            "quantity": 1,
            "verification": {
                "tier": "gazetted_law", "status": "pending_review",
                "source_url": "https://example.org/gazette",
                "gazette_reference": "Example", "clause_or_schedule": "Example",
            },
        }
        self.assertEqual(_check_legal_cap(item)["severity"], "yellow")

    def test_low_similarity_never_becomes_red(self):
        item = {
            "reference_type": "legal_cap", "status": "low_confidence",
            "total_price": 200.0, "reference_max": 100.0,
            "quantity": 1,
            "verification": {
                "tier": "gazetted_law", "status": "verified",
                "source_url": "https://example.org/gazette",
                "gazette_reference": "Example", "clause_or_schedule": "Example",
            },
        }
        self.assertEqual(_check_legal_cap(item)["severity"], "yellow")

    def test_aggregate_without_unit_price_is_not_red(self):
        item = {
            **match_item("Specialist Consultation"),
            "total_price": 280.0, "quantity": 2, "unit_price": None,
        }
        self.assertEqual(_check_legal_cap(item)["severity"], "yellow")

    def test_aggregate_with_unit_price_checks_unit_not_total(self):
        item = {
            **match_item("Specialist Consultation"),
            "total_price": 400.0, "quantity": 2, "unit_price": 200.0,
        }
        self.assertIsNone(_check_legal_cap(item))

    def test_pending_pac_record_is_advisory_not_red(self):
        item = {"item_name": "Clinical Waste Disposal", "raw_text": "Clinical Waste Disposal RM100"}
        room = {"item_name": "Semi-Private Room", "raw_text": "Room RM600"}
        flag = _check_pac_tier1(item, [room, item], _load_json("bundling_rules.json"))
        self.assertEqual((flag["severity"], flag["tier"]), ("yellow", "advisory"))
        self.assertEqual(flag["verification_status"], "pending_review")

    def test_even_verified_hansard_discussion_is_advisory(self):
        rules = _load_json("bundling_rules.json")
        rules["rules"]["tier_1_pac_confirmed"]["items"][0]["verification"]["status"] = "verified"
        room = {"item_name": "Semi-Private Room"}
        waste = {"item_name": "Clinical Waste Disposal"}
        flag = _check_pac_tier1(waste, [room, waste], rules)
        self.assertEqual((flag["severity"], flag["tier"]), ("yellow", "advisory"))

    def test_bill_wide_sst_line_does_not_prove_consultation_tax(self):
        tax = {"item_name": "SST 6%", "total_price": 12.0}
        consult = {"item_name": "Specialist Consultation", "total_price": 200.0}
        self.assertIsNone(_check_sst(tax, [tax, consult], {}))

    def test_sst_explicitly_on_consultation_is_query_only(self):
        item = {"item_name": "SST on Specialist Consultation", "total_price": 12.0}
        flag = _check_sst(item, [item], {})
        self.assertEqual(flag["severity"], "yellow")
        self.assertIn("Amendment No. 4", flag["source"])

    def test_gp_clinic_cap_requires_setting_and_effective_date(self):
        item = {
            **match_item("GP Consultation - Initial Visit"),
            "total_price": 100.0, "quantity": 1, "unit_price": 100.0,
        }
        self.assertEqual(item["reference_max"], 80)
        self.assertIsNone(_check_legal_cap(item))
        item["facility_type"] = "gp_clinic"
        item["service_date"] = "2026-04-01"
        self.assertIsNone(_check_legal_cap(item))
        item["service_date"] = "2026-04-02"
        self.assertEqual(_check_legal_cap(item)["severity"], "red")


if __name__ == "__main__":
    unittest.main()
