"""Guard against the parser misses found by the three-bill OCR benchmark."""

import unittest
from unittest.mock import patch

import numpy as np

from ocr import parse_layout_line_items, parse_line_items
from flagging import flag_bill


class OcrParserRegressions(unittest.TestCase):
    @staticmethod
    def layout_data(orphan=False, wrapped=False):
        words = []
        if orphan:
            words.append(("100.00", 850, 370, 1))
        for row in range(5):
            y = 400 + row * 40
            words.extend([
                ("Service-" if row == 0 and wrapped else "Service", 100, y, row + 2),
                ("item", 175, y, row + 2),
                (f"{row + 1}.00", 600, y, row + 2),
                (f"{row + 1}.00" if row != 4 else "99.00", 850, y, row + 2),
            ])
        if wrapped:
            words.append(("(extended)", 110, 410, 9))
        words.extend([
            ("SUB", 100, 620, 8), ("TOTAL", 150, 620, 8),
            ("20.00", 600, 620, 8), ("20.00", 850, 620, 8),
        ])
        return {
            "text": [word for word, _, _, _ in words],
            "left": [x for _, x, _, _ in words],
            "top": [y for _, _, y, _ in words],
            "conf": [90] * len(words),
            "block_num": [1] * len(words),
            "par_num": [1] * len(words),
            "line_num": [line for _, _, _, line in words],
        }

    def test_layout_uses_payable_only_when_columns_agree(self):
        with patch("ocr.pytesseract.image_to_data", return_value=self.layout_data()):
            rows = parse_layout_line_items(np.zeros((1000, 1000), dtype=np.uint8), 1)
        self.assertEqual(len(rows), 5)
        self.assertEqual([row["total_price"] for row in rows], [1.0, 2.0, 3.0, 4.0, None])
        self.assertNotIn("SUB TOTAL", [row["item_name"] for row in rows])

    def test_layout_orphan_price_makes_all_amounts_unconfirmed(self):
        with patch("ocr.pytesseract.image_to_data", return_value=self.layout_data(orphan=True)):
            rows = parse_layout_line_items(np.zeros((1000, 1000), dtype=np.uint8), 1)
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(row["total_price"] is None for row in rows))

    def test_layout_joins_only_explicit_wrapped_description(self):
        with patch("ocr.pytesseract.image_to_data", return_value=self.layout_data(wrapped=True)):
            rows = parse_layout_line_items(np.zeros((1000, 1000), dtype=np.uint8), 1)
        self.assertEqual(rows[0]["item_name"], "Service- item (extended)")

    def test_charged_amount_table_uses_patient_column_not_hospital_cost(self):
        text = "\n".join([
            "PERIHAL BAYARAN KADAR KOS SEBENAR AMAUN DICAJ CATATAN",
            "Full Blood Count (FBC) 40.00/1 40.00 5.00/1 0.00 Pengecualian",
            "Creatinine 35.001 35.00 2.001 0.00 Pengecualian",
            "JUMLAH KOS SEBENAR 1,418.00",
        ])
        rows = parse_line_items(text)
        self.assertEqual([row["item_name"] for row in rows], ["Full Blood Count (FBC)", "Creatinine"])
        self.assertEqual([row["total_price"] for row in rows], [0.0, 0.0])
        self.assertTrue(all(row["unit_price"] is None for row in rows))

    def test_zero_price_item_is_preserved(self):
        rows = parse_line_items("Wound Dressing (included in nursing) RM 0.00", page_number=2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_name"], "Wound Dressing (included in nursing)")
        self.assertEqual(rows[0]["total_price"], 0.0)
        self.assertIsNone(rows[0]["quantity"])
        self.assertIsNone(rows[0]["unit_price"])

    def test_damaged_subtotal_and_summary_are_not_items(self):
        text = "\n".join([
            "Subtotal: RM 3210..00",
            "Medications & Supplies RM 3,210..00",
            "Nursing & Ancillary Services RM 310..00",
            "Professional Fees RM 320.00",
            "Full Blood Count (FBC) RM 60.00",
        ])
        rows = parse_line_items(text, page_number=2)
        self.assertEqual([row["item_name"] for row in rows], ["Full Blood Count (FBC)"])

    def test_real_nursing_item_is_not_filtered(self):
        rows = parse_line_items("Nursing Care (2 days) RM 200.00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_name"], "Nursing Care")
        self.assertEqual(rows[0]["quantity"], 2)

    def test_repeated_lab_charge_stays_repeated(self):
        rows = parse_line_items("Full Blood Count (FBC) RM 60.00\nFull Blood Count (FBC) RM 60.00")
        self.assertEqual(len(rows), 2)

    def test_included_zero_price_service_does_not_trigger_unbundling(self):
        items = [
            {"item_name": "Nursing Care", "raw_text": "Nursing Care RM 300.00",
             "total_price": 300.0, "status": "unrecognised"},
            {"item_name": "Wound Dressing (included in nursing)",
             "raw_text": "Wound Dressing (included in nursing) RM 0.00",
             "total_price": 0.0, "status": "unrecognised"},
        ]
        result = flag_bill(items)
        self.assertEqual(result["summary"]["total_flags"], 0)
        self.assertEqual(len(result["clean_items"]), 2)

    def test_malaysian_hospital_rm_column_without_row_prefix(self):
        text = "\n".join([
            "ITEM NAME                         TOTAL (RM)",
            "HOSPITAL CHARGES",
            "ADMINISTRATION CHARGES                 45.00",
            "ROOM CHARGES                       1,360.00",
            "SUB TOTAL                         35,279.70",
            "TOTAL                             47,159.70",
        ])
        rows = parse_line_items(text)
        self.assertEqual(
            [(row["item_name"], row["total_price"]) for row in rows],
            [("ADMINISTRATION CHARGES", 45.0), ("ROOM CHARGES", 1360.0)],
        )
        self.assertTrue(all(row["unit_price"] is None for row in rows))

    def test_clinic_tax_discount_columns_use_final_total(self):
        text = "\n".join([
            "No Description Qty Tax(%) Tax Amt. Unit Price (RM) Discount Total Price (RM)",
            "1 Registration fee 1 0% 0.00 50.00 5.00 45.00",
            "2 GP Consultation [<30min] 1 0% 0.00 35.00 3.50 31.50",
            "Subtotal: 460.71",
            "PRN na et aE Subtotal 460.71",
            "Rounding: -0.01",
            "Total: 460.70",
            "Payment Type: CASH Total 460.70",
        ])
        rows = parse_line_items(text)
        self.assertEqual(
            [(row["item_name"], row["total_price"]) for row in rows],
            [("Registration fee", 45.0), ("GP Consultation [<30min]", 31.5)],
        )
        self.assertEqual([row["unit_price"] for row in rows], [50.0, 35.0])
        self.assertEqual([row["quantity"] for row in rows], [1, 1])

    def test_bare_prices_without_rm_column_are_not_guessed(self):
        rows = parse_line_items("Patient ID 12345\nBlood pressure 120.80\n2024-07-19")
        self.assertEqual(rows, [])

    def test_pantai_style_dated_payable_column(self):
        text = "\n".join([
            "TXN DATE Description Gross Amount (RM) Tax Amount (RM) Payable (RM)",
            "19.07.2024 MRSA RAPID SCREENING 1 611.00 0.00 611.00 0.00 611.00",
            "Sub Total 668.00 0.00 668.00",
        ])
        rows = parse_line_items(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_name"], "MRSA RAPID SCREENING")
        self.assertEqual(rows[0]["total_price"], 611.0)
        self.assertIsNone(rows[0]["unit_price"])


if __name__ == "__main__":
    unittest.main()
