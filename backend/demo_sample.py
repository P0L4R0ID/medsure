"""Deterministic synthetic example; never OCRs a file or contacts an LLM."""

from flagging import flag_bill
from impact import build_impact
from itemisation import detect_non_itemised
from letter_generator import generate_template_letter
from matcher import match_bill


SAMPLE_CHARGES = [
    ("Specialist Consultation (Cardiology) - Initial Visit", 280.0, None),
    ("Specialist Consultation (Cardiology) - Follow-up", 150.0, None),
    ("Semi-Private Room", 600.0, None),
    ("Pillowcase", 12.0, None),
    ("Clinical Waste Disposal", 20.0, None),
    ("Alcohol Swabs", 8.0, None),
    ("Paracetamol 500mg", 120.0, 100),
]


def build_demo_bill() -> dict:
    line_items = [
        {"page_number": 1, "line_number": index, "raw_text": name,
         "item_name": name, "quantity": 1 if "Specialist Consultation" in name else quantity,
         "unit_price": None,
         "facility_type": "private_hospital",
         "total_price": total}
        for index, (name, total, quantity) in enumerate(SAMPLE_CHARGES, start=1)
    ]
    flagged = flag_bill(match_bill(line_items))
    flagged.update({
        "hospital_name": "MedSure Demo Private Hospital (Synthetic)",
        "patient_name": "Sample Patient", "bill_date": "15 July 2026",
        "invoice_number": "DEMO-001", "total_amount": "1,190.00",
    })
    return {
        "status": "success", "sample_demo": True,
        "sample_label": "SAMPLE DEMO BILL (Synthetic Malaysian Private Hospital)",
        "file_info": {"filename": "Synthetic itemised private-hospital bill", "pages": 1,
                      "total_lines": len(line_items)},
        "line_items": line_items, "flags": flagged,
        "non_itemised": detect_non_itemised(line_items),
        "letter_purpose": "inquiry",
        "impact": build_impact(flagged),
        "letter": generate_template_letter(flagged),
    }
