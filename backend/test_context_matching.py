"""Regression checks for candidate ranking and legal-cap context abstention."""

from demo_sample import build_demo_bill
from flagging import _check_legal_cap, flag_bill
from matcher import is_gp_item, match_bill, match_item, normalize_query


def test_generic_antibiotic_does_not_match_a_drug_sku():
    match = match_item("Antibiotic")
    assert match["status"] == "unrecognised"
    assert match["matched_id"] is None


def test_paracetamol_dosage_form_resolves_to_same_verified_drug():
    plain = match_item("Paracetamol 500mg")
    tablet = match_item("Paracetamol 500mg tablet")
    assert plain["matched_id"] == tablet["matched_id"] == "drug_paracetamol_500mg"
    assert plain["source_db"] == tablet["source_db"] == "drug_prices"


def test_ambiguous_consultation_exposes_ranges_not_a_red_cap():
    item = match_bill([{
        "item_name": "Consultation with examination", "total_price": 300,
        "quantity": 1, "facility_type": "private_hospital",
    }])[0]
    assert item["status"] == "context_needed"
    assert item["reference_max"] is None
    assert {(option["reference_min"], option["reference_max"])
            for option in item["alternatives"]} == {(80, 235), (40, 105)}
    report = flag_bill([item])
    assert report["summary"]["red_flags"] == 0
    assert report["summary"]["yellow_flags"] >= 1
    assert "RM235.00" in report["flagged_items"][0]["flags"][0]["message"]
    assert "RM105.00" in report["flagged_items"][0]["flags"][0]["message"]


def test_multiword_gp_guard_skips_specialist_schedule():
    for label in ("general practitioner", "klinik am", "klinik perubatan", "GP Clinic"):
        assert is_gp_item(label)
        assert match_item(label)["source_db"] != "schedule13"


def test_parenthetical_visit_and_gp_context_survive_normalization():
    assert "Follow-up" in normalize_query("Specialist Consultation (Follow-up)")
    assert match_item("Specialist Consultation (Follow-up)")["matched_id"] == "consult_specialist_followup_private"
    assert is_gp_item(normalize_query("Consultation (GP)"))


def test_explicit_context_incompatible_with_specialist_cap_is_advisory():
    item = {
        **match_item("Specialist Consultation (Cardiology) - Initial Visit"),
        "item_name": "Specialist Consultation (Cardiology) - Initial Visit",
        "total_price": 280, "quantity": 1, "unit_price": 280,
        "facility_type": "gp_clinic",
    }
    flag = _check_legal_cap(item)
    assert flag["severity"] == "yellow"
    assert flag["flag_type"] == "context_needed"


def test_unit_arithmetic_mismatch_cannot_make_a_red_cap():
    item = {
        **match_item("Specialist Consultation - Initial Visit"),
        "item_name": "Specialist Consultation - Initial Visit",
        "total_price": 600, "quantity": 2, "unit_price": 280,
        "facility_type": "private_hospital",
    }
    assert _check_legal_cap(item)["severity"] == "yellow"


def test_sample_impact_split_is_unchanged():
    sample = build_demo_bill()
    assert sample["impact"]["potential_excess_rm"] == 90
    assert sample["impact"]["advisory_amount_rm"] == 160
