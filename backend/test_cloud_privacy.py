"""Cloud boundary: minimal payload, explicit consent, and local restoration."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import letter_generator as letters
import main


PATIENT = "Nurul Aisyah Binti Rahman"
NRIC = "900101-14-5678"
PHONE = "+60123456789"
EMAIL = "nurul@example.com"
INVOICE = "INV-PRIVATE-001"


def report():
    return {
        "hospital_name": "Example Private Hospital",
        "patient_name": PATIENT,
        "invoice_number": INVOICE,
        "bill_date": "2026-12-07", "total_amount": "1,190.00",
        "flagged_items": [{
            "item_name": f"Paracetamol for {PATIENT} {NRIC} {PHONE} {EMAIL}",
            "raw_text": f"MRN: SECRET123 Patient ID: SECRET987 {EMAIL}",
            "matched_name": "Paracetamol 500mg",
            "source_db": "drug_prices", "status": "matched", "total_price": 120,
            "flags": [{"flag_type": "drug_overcharge", "severity": "yellow",
                       "reference_max": 0.2, "message": f"Ask {PATIENT} at {PHONE}"}],
        }],
    }


def reviewed_payload(**overrides):
    data = {
        "bill_type": "private", "currency": "RM", "confirmed": True,
        "patient_name": PATIENT, "invoice_number": INVOICE,
        "raw_text": f"Patient Name: {PATIENT}\nNRIC: {NRIC}\nPhone: {PHONE}\nEmail: {EMAIL}",
        "line_items": [
            {"item_name": "Full Blood Count", "total_price": 60},
            {"item_name": "Specialist Consultation", "total_price": 80},
            {"item_name": "Paracetamol 500mg", "total_price": 12},
        ],
    }
    data.update(overrides)
    return data


class CloudPrivacyTests(unittest.TestCase):
    def test_default_auto_provider_never_uses_groq(self):
        with patch.object(letters, "GROQ_API_KEY", "test-key"), patch.object(
            letters, "Groq"
        ) as groq, patch.object(letters, "call_ollama", return_value="local"):
            self.assertEqual(letters.call_llm("text"), "local")
        groq.assert_not_called()

    def test_regex_scrubber_masks_structured_identifiers(self):
        raw = f"{PATIENT} {NRIC} {PHONE} 03-12345678 {EMAIL} MRN: SECRET123 Invoice No: INV-4455"
        masked = letters.scrub_pii(raw, PATIENT)
        for secret in (PATIENT, NRIC, PHONE, "03-12345678", EMAIL, "SECRET123", "INV-4455"):
            self.assertNotIn(secret, masked)
        for placeholder in ("[PATIENT_NAME]", "[NRIC_REDACTED]", "[PHONE_REDACTED]",
                            "[EMAIL_REDACTED]", "[MRN_REDACTED]"):
            self.assertIn(placeholder, masked)

    def test_preview_contains_only_canonical_charges_and_no_identifiers(self):
        payload = letters.build_cloud_payload(report())
        preview = json.dumps(payload["requests"])
        for secret in (PATIENT, NRIC, PHONE, EMAIL, INVOICE, "SECRET123", "SECRET987"):
            self.assertNotIn(secret, preview)
        self.assertIn("Paracetamol 500mg", preview)
        self.assertIn("drug_overcharge", preview)
        self.assertIn("[PATIENT_NAME]", preview)
        self.assertEqual(len(payload["requests"]), 4)

    def test_groq_receives_previewed_text_and_rehydrates_locally(self):
        short = {"bill_summary": "For [PATIENT_NAME]", "your_rights": "Rights",
                 "action_steps": ["Call"], "escalation_guide": "Guide", "verbal_script": "Script"}
        formal = {"hospital_letter": {
            "english": "Dear [PATIENT_NAME], invoice [INVOICE_REDACTED], dated [BILL_DATE], total RM[BILL_TOTAL], NRIC [NRIC_REDACTED], phone [PHONE_REDACTED], email [EMAIL_REDACTED], MRN [MRN_REDACTED]",
            "bahasa_malaysia": "Kepada [PATIENT_NAME], invois [INVOICE_REDACTED]",
        }}
        response = lambda content: SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=json.dumps(content)))])
        with patch.object(letters, "GROQ_API_KEY", "test-key"), patch.object(letters, "Groq") as groq:
            groq.return_value.chat.completions.create.side_effect = [response(short), response(formal)]
            result = letters.generate_letter(report(), provider="groq", cloud_consent=True,
                                             private_context=f"NRIC: {NRIC}\nPhone: {PHONE}\nEmail: {EMAIL}\nMRN: MED-321")
            requests = groq.return_value.chat.completions.create.call_args_list
        self.assertEqual(len(requests), 2)
        preview = letters.build_cloud_payload(report())["requests"]
        self.assertEqual(requests[0].kwargs["messages"], preview[0]["messages"])
        self.assertEqual(requests[1].kwargs["messages"], preview[2]["messages"])
        for call in requests:
            outbound = json.dumps(call.kwargs)
            for secret in (PATIENT, NRIC, PHONE, EMAIL, INVOICE, "SECRET123"):
                self.assertNotIn(secret, outbound)
        self.assertIn(PATIENT, result["hospital_letter"]["english"])
        self.assertIn(INVOICE, result["hospital_letter"]["english"])
        self.assertIn("2026-12-07", result["hospital_letter"]["english"])
        self.assertIn("RM1,190.00", result["hospital_letter"]["english"])
        self.assertIn(NRIC, result["hospital_letter"]["english"])
        self.assertIn(PHONE, result["hospital_letter"]["english"])
        self.assertIn(EMAIL, result["hospital_letter"]["english"])
        self.assertIn("MRN MED-321", result["hospital_letter"]["english"])
        self.assertIn(PATIENT, result["hospital_letter"]["bahasa_malaysia"])

    def test_direct_cloud_call_requires_consent(self):
        with patch.object(letters, "Groq") as groq:
            with self.assertRaises(PermissionError):
                letters.generate_letter(report(), provider="groq")
            with self.assertRaises(PermissionError):
                letters.call_llm("private", provider="groq")
            with self.assertRaises(PermissionError):
                letters.call_llm("private", provider="groq", cloud_consent=True)
        groq.assert_not_called()

    def test_server_rejects_missing_consent_and_stale_preview(self):
        bill = main.ReviewedBill.model_validate(reviewed_payload(letter_mode="groq"))
        with patch.object(main, "match_bill", return_value=[]), patch.object(main, "flag_bill", return_value={
            "flagged_items": [], "clean_items": [], "summary": {"red_flags": 0, "yellow_flags": 0}
        }), patch.object(main, "generate_letter") as generator:
            denied = main.analyse_reviewed_bill(bill)
            self.assertEqual(denied.status_code, 403)
            stale = main.analyse_reviewed_bill(bill.model_copy(update={
                "cloud_consent": True, "privacy_preview_hash": "wrong"}))
            self.assertEqual(stale.status_code, 409)
        generator.assert_not_called()

    def test_regeneration_rejects_cloud_without_consent(self):
        bill = main.ReviewedBill.model_validate(reviewed_payload(letter_mode="groq"))
        fake_flags = {"flagged_items": [], "clean_items": [],
                      "summary": {"red_flags": 0, "yellow_flags": 0}}
        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value=fake_flags
        ), patch.object(main, "generate_letter") as generator:
            denied = main.regenerate_letter(bill)
        self.assertEqual(denied.status_code, 403)
        generator.assert_not_called()

    def test_regeneration_uses_local_provider_without_cloud_consent(self):
        bill = main.ReviewedBill.model_validate(reviewed_payload(letter_mode="local"))
        fake_flags = {"flagged_items": [], "clean_items": [],
                      "summary": {"red_flags": 0, "yellow_flags": 0}}
        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value=fake_flags
        ), patch.object(main, "generate_letter", return_value={"bill_summary": "ok"}) as generator:
            result = main.regenerate_letter(bill)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["letter"], {"bill_summary": "ok"})
        self.assertEqual(generator.call_args.kwargs["provider"], "local")

    def test_preview_endpoint_and_matching_consent_complete(self):
        preview_bill = main.PrivacyPreviewRequest.model_validate(reviewed_payload())
        fake_flags = {"flagged_items": [], "clean_items": [],
                      "summary": {"red_flags": 0, "yellow_flags": 0}}
        with patch.object(main, "match_bill", return_value=[]), patch.object(
            main, "flag_bill", return_value=fake_flags
        ), patch.object(main, "generate_letter", return_value={"bill_summary": "ok"}) as generator:
            preview = main.preview_cloud_payload(preview_bill)
            bill = main.ReviewedBill.model_validate(reviewed_payload(
                letter_mode="groq", cloud_consent=True,
                privacy_preview_hash=preview["preview_hash"]))
            result = main.analyse_reviewed_bill(bill)
        self.assertEqual(preview["status"], "success")
        self.assertEqual(result["status"], "success")
        self.assertTrue(generator.call_args.kwargs["cloud_consent"])
        for secret in (PATIENT, NRIC, PHONE, EMAIL, INVOICE):
            self.assertNotIn(secret, json.dumps(preview["outbound_payloads"]))


if __name__ == "__main__":
    unittest.main()
