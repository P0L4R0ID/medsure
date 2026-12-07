"""The default API route must never send reviewed bill data to Groq."""

import unittest
from unittest.mock import patch

import letter_generator


class LetterPrivacyTests(unittest.TestCase):
    def test_local_provider_skips_groq_even_when_key_exists(self):
        with patch.object(letter_generator, "GROQ_API_KEY", "test-key"), patch.object(
            letter_generator, "Groq"
        ) as groq, patch.object(letter_generator, "call_ollama", return_value="local") as ollama:
            result = letter_generator.call_llm("test", provider="local")
        self.assertEqual(result, "local")
        groq.assert_not_called()
        ollama.assert_called_once()

    def test_template_provider_never_calls_an_llm(self):
        report = {"flagged_items": [], "clean_items": []}
        with patch.object(letter_generator, "call_llm") as llm:
            result = letter_generator.generate_letter(report, provider="template")
        llm.assert_not_called()
        self.assertIn("hospital_letter", result)

    def test_template_guidance_uses_precise_regulations_and_ckaps_limit(self):
        result = letter_generator.generate_template_letter({"flagged_items": []})
        self.assertIn("26(3)", result["your_rights"])
        self.assertIn("40(4)", result["your_rights"])
        self.assertIn("AFTER receiving the complaint", result["escalation_guide"])
        self.assertIn("cannot itself compel a fee reduction or refund", result["escalation_guide"])
        for language in ("english", "bahasa_malaysia"):
            letter = result["hospital_letter"][language]
            self.assertIn("26(3)", letter)
            self.assertIn("40(4)", letter)

    def test_advisory_only_template_does_not_claim_legal_breach(self):
        report = {
            "flagged_items": [{
                "item_name": "Pillowcase", "total_price": 10,
                "flags": [{
                    "severity": "yellow", "source": "Draft Hansard",
                    "message": "Ask the hospital whether this belongs in the room fee.",
                }],
            }],
        }
        letter = letter_generator.generate_template_letters(report)["hospital_letter"]["english"]
        self.assertIn("advisory questions", letter)
        self.assertNotIn("which appear to exceed the legal maximum", letter)


if __name__ == "__main__":
    unittest.main()
