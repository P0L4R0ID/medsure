"""Private-only API context must still reach the context-aware matcher."""

from unittest.mock import patch

import pytest
from pydantic import ValidationError

import main


def reviewed_bill(**overrides):
    payload = {
        "bill_type": "private", "facility_type": "private_hospital",
        "currency": "RM", "confirmed": True,
        "line_items": [
            {"item_name": "Specialist Consultation - Initial Visit", "total_price": 280},
            {"item_name": "Full Blood Count", "total_price": 60},
            {"item_name": "Paracetamol 500mg", "total_price": 12},
        ],
    }
    return main.ReviewedBill.model_validate({**payload, **overrides})


def test_private_hospital_context_reaches_matcher():
    report = {"flagged_items": [], "clean_items": [], "summary": {}}
    with patch.object(main, "match_bill", return_value=[]) as matcher, patch.object(
        main, "flag_bill", return_value=report
    ), patch.object(main, "generate_letter", return_value={"bill_summary": "ok"}):
        result = main.analyse_reviewed_bill(reviewed_bill())

    assert result["status"] == "success"
    assert all(item["facility_type"] == "private_hospital" for item in matcher.call_args.args[0])


def test_other_facility_context_cannot_claim_private_hospital_fees():
    with pytest.raises(ValidationError):
        reviewed_bill(facility_type="gp_clinic")
