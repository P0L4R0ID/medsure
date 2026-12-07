"""Contextual inquiries must remain advisory and appear in both letters."""

from flagging import flag_bill
import letter_generator


def _item(name, amount=100, **fields):
    return {
        "item_name": name,
        "raw_text": name,
        "total_price": amount,
        "quantity": 1,
        "unit_price": amount,
        "status": "unrecognised",
        **fields,
    }


def _flags(report):
    return [flag for item in report["flagged_items"] for flag in item["flags"]]


def test_multiple_surgical_lines_add_context_only_without_cap_math():
    report = flag_bill([_item("Appendectomy"), _item("Anaesthesia fee")])
    notes = [flag for flag in _flags(report) if flag["flag_type"] == "surgical_context_needed"]
    assert len(notes) == 1
    assert notes[0]["severity"] == "yellow"
    assert "50%" in notes[0]["message"]
    assert "20%" in notes[0]["message"]
    assert "RM125" in notes[0]["message"]
    assert report["summary"]["red_flags"] == 0


def test_intrinsic_care_note_is_advisory_and_zero_price_not_flagged():
    report = flag_bill([_item("Wound dressing", amount=45)])
    notes = [flag for flag in _flags(report) if flag["flag_type"] == "intrinsic_care_context_needed"]
    assert len(notes) == 1
    assert notes[0]["severity"] == "yellow"
    assert "separately" in notes[0]["message"]
    assert not _flags(flag_bill([_item("Wound dressing", amount=0)]))


def test_medicine_advisory_and_bilingual_template_clause():
    report = flag_bill([_item("Paracetamol 500mg", amount=30, source_db="drug_prices",
                              reference_type="advisory_benchmark", reference_max=1)])
    drug_note = next(flag for flag in _flags(report) if flag["flag_type"] == "drug_overcharge")
    assert "P.U. (A) 141/2025" in drug_note["action"]
    letters = letter_generator.generate_template_letters(report)["hospital_letter"]
    assert "generic/active ingredient" in letters["english"]
    assert "selling-price list" in letters["english"]
    assert "MyPriMe" in letters["english"]
    assert "nama generik/bahan aktif" in letters["bahasa_malaysia"]
    assert "1 Mei 2025" in letters["bahasa_malaysia"]
    assert "MyPriMe" in letters["bahasa_malaysia"]


def test_llm_letters_receive_context_clauses_locally(monkeypatch):
    report = flag_bill([_item("Appendectomy"), _item("Anaesthesia fee"),
                        _item("Suture removal", amount=30)])

    def fake_llm(_prompt, parser, _reminder, **_kwargs):
        if parser is letter_generator.parse_short_response:
            return letter_generator.generate_template_short(report)
        return {"hospital_letter": {"english": "Dear hospital,", "bahasa_malaysia": "Tuan/Puan,"}}

    monkeypatch.setattr(letter_generator, "call_llm_with_retry", fake_llm)
    letters = letter_generator.generate_letter(report, provider="local")["hospital_letter"]
    assert "same incision" in letters["english"]
    assert "wound dressing" in letters["english"]
    assert "insisi" in letters["bahasa_malaysia"]
    assert "balutan luka" in letters["bahasa_malaysia"]
