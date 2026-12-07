"""
apply_phase2_consultation_verification.py -- One-off Phase 2 verification
pass for consultation-fee / legal-cap entries in reference_prices.json and
extracted_schedule13_enriched.json.

Adds a "verification" block per VERIFICATION_STANDARDS.md to each targeted
entry. Does NOT change fee_min/fee_max/reference_min/reference_max values
-- where the real gazette figure differs from what's stored, that's
recorded in the verification notes as a flagged discrepancy for human
review, not silently corrected.

Primary source found: Federal Government Gazette P.U.(A) 358/2013
(16 Dec 2013), "Private Healthcare Facilities and Services (Private
Hospitals and Other Private Healthcare Facilities) (Amendment) Order
2013", amending the Thirteenth Schedule of P.U.(A) 138/2006 under Act 586
s.106(2). Retrieved via a third-party-hosted reproduction (College of
Radiology); the official lom.agc.gov.my copy was not directly accessible
during this pass.

Usage:
  python scripts/apply_phase2_consultation_verification.py
"""

import json
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"

DATE_VERIFIED = "2026-07-08"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2)"
GAZETTE_URL = "https://collegeofradiology.org/wp-content/uploads/2021/05/The-Thirteenth-Fee-Schedule.pdf"
GAZETTE_REF = "P.U.(A) 358/2013"

THIRD_PARTY_CAVEAT = (
    "Source document is a third-party-hosted reproduction (College of "
    "Radiology), not the official lom.agc.gov.my portal (not directly "
    "accessible during this pass) -- recommend cross-checking against the "
    "official AGC portal when available."
)


def verified_block(clause, note_prefix):
    return {
        "tier": "gazetted_law",
        "status": "verified",
        "source_url": GAZETTE_URL,
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": GAZETTE_REF,
        "clause_or_schedule": clause,
        "notes": f"{note_prefix} {THIRD_PARTY_CAVEAT}",
    }


def pending_review_block(clause, note):
    return {
        "tier": "gazetted_law",
        "status": "pending_review",
        "source_url": GAZETTE_URL,
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": GAZETTE_REF,
        "clause_or_schedule": clause,
        "notes": f"{note} {THIRD_PARTY_CAVEAT}",
    }


def unverified_block(note):
    return {
        "tier": "unverified",
        "status": "unverified",
        "source_url": "",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "notes": note,
    }


def apply_reference_prices():
    path = DATA_DIR / "reference_prices.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    changed = []

    for item in d["items"]:
        if item["id"] == "consult_specialist_first_private":
            item["verification"] = verified_block(
                "Thirteenth Schedule, Part A (Fi Perubatan), Section 2(a) "
                "'Fi pakar - Lawatan pertama/Perundingan awal'",
                "Gazette states specialist first-visit consultation fee "
                "(private hospital) RM80-235, matching this entry's stored "
                "range (80-235) exactly.",
            )
            changed.append((item["id"], "verified"))

        elif item["id"] == "consult_gp_first_private":
            item["verification"] = pending_review_block(
                "Thirteenth Schedule, Part A, Section 1(a) 'Pengamal am "
                "(bukan pakar) - Lawatan pertama' (private HOSPITAL, not clinic)",
                "DISCREPANCY, NOT RESOLVED: this entry is labeled "
                "'(private clinic)' but its stored reference_max (125) "
                "matches the PRIVATE HOSPITAL GP rate (RM30-125) in this "
                "gazette, not a clinic rate. Private clinic GP fees are "
                "governed by a separate regulation, P.U.(A) 137/2006 "
                "(Private Medical Clinics or Private Dental Clinics "
                "Regulations), which was not located in primary form "
                "during this pass. A secondary (non-primary) source "
                "suggests private-clinic GP fees were frozen at a 1992 "
                "rate of RM10-35 and were NOT raised by the 2013 hospital "
                "amendment. If accurate, this entry may be citing the "
                "wrong regulation/setting entirely and should be corrected "
                "to RM10-35 sourced to P.U.(A) 137/2006 -- unconfirmed "
                "against primary text. Needs human review before relying "
                "on this cap.",
            )
            changed.append((item["id"], "pending_review"))

        elif item["id"] == "consult_specialist_followup_private":
            item["verification"] = pending_review_block(
                "Thirteenth Schedule, Part A, Section 2(b) 'Fi pakar - "
                "Lawatan susulan/Perundingan susulan'",
                "VALUE MISMATCH: gazette states specialist follow-up "
                "consultation fee (private hospital) RM40-105, but this "
                "entry's stored reference_max is 150 -- does not match. "
                "This entry was already flagged verified:false ('confirm "
                "exact gazetted figure before demo') pre-Phase-2; this "
                "pass found the real figure and it differs from what's "
                "stored. Likely correction: reference_min 40, "
                "reference_max 105. Not marked 'verified' since the "
                "stored value contradicts the primary source found.",
            )
            changed.append((item["id"], "pending_review"))

    path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    return changed


def apply_schedule13():
    path = DATA_DIR / "extracted_schedule13_enriched.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    items = d["data"]
    changed = []

    # Verified: GP first-visit, private hospital, RM30-125 (matches gazette exactly)
    for i in (5, 6, 7):
        items[i]["verification"] = verified_block(
            "Thirteenth Schedule, Part A, Section 1(a) 'Pengamal am (bukan "
            "pakar) - Lawatan pertama/Perundingan awal'",
            "Gazette states GP first-visit consultation fee (private "
            "hospital) RM30-125, applying as one bracketed range across "
            "'Perundingan sahaja / dengan pemeriksaan / dengan pemeriksaan "
            "dan pelan rawatan' -- matches this entry's fee_min/fee_max "
            "(30/125) exactly.",
        )
        changed.append((f"[{i}] {items[i]['procedure_name_en']}", "verified"))

    # Unverified: 10-35 tier -- secondary source only, no primary text viewed
    for i in (0, 1, 2):
        items[i]["verification"] = unverified_block(
            "Could not locate primary gazette text for this range during "
            "this pass. A secondary (non-primary) source suggests RM10-35 "
            "may be the private-clinic GP consultation rate frozen since "
            "1992 under P.U.(A) 137/2006, unchanged by the 2013 hospital-"
            "fee amendment (P.U.(A) 358/2013) -- but this was not "
            "confirmed against primary regulation text, so left "
            "unverified per policy (no fabricated source_url)."
        )
        changed.append((f"[{i}] {items[i]['procedure_name_en']}", "unverified"))

    # Unverified: 60-180 and 35-90 tiers -- no match found anywhere in the
    # located gazette text
    for i in (8, 9, 10, 11, 12, 13):
        fee_range = f"{items[i]['fee_min']}-{items[i]['fee_max']}"
        items[i]["verification"] = unverified_block(
            f"No matching fee range ({fee_range}) found anywhere in the "
            "primary gazette text located during this pass (P.U.(A) "
            "358/2013). Does not correspond to any GP, specialist, or "
            "dental consultation tier found in that document. Possible "
            "sources not yet checked: an older/superseded schedule "
            "version, a different practitioner/facility category, or a "
            "different amendment order. Left unverified rather than "
            "guessing."
        )
        changed.append((f"[{i}] {items[i]['procedure_name_en']}", "unverified"))

    # Unverified: dental tier, no fee value at all
    for i in (2152, 2153):
        items[i]["verification"] = unverified_block(
            "No fee value extracted for this entry (fee_min/fee_max both "
            "null) -- nothing to verify against a source. This is an "
            "original extraction gap, not addressed in this verification pass."
        )
        changed.append((f"[{i}] {items[i]['procedure_name_en']} (Dental)", "unverified"))

    # Unverified: dental tier with value, but doesn't match the hospital
    # dental rate found in the primary source (30-285); secondary source
    # suggests it's a different (clinic) rate, unconfirmed
    for i in (2154,):
        items[i]["verification"] = unverified_block(
            "This entry's value (RM25-250) does NOT match the Schedule 13 "
            "(private HOSPITAL) dental consultation rate found in the "
            "primary gazette P.U.(A) 358/2013 (RM30-285, Part B Section I "
            "'Fi Perundingan'). A secondary (non-primary) source suggests "
            "RM25-250 may instead be the private-CLINIC dental "
            "consultation rate under a separate regulation (P.U.(A) "
            "137/2006), but this was not confirmed against primary text, "
            "so left unverified per policy."
        )
        changed.append((f"[{i}] {items[i]['procedure_name_en']} (Dental)", "unverified"))

    path.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    return changed


def main():
    ref_changes = apply_reference_prices()
    s13_changes = apply_schedule13()

    print("=== reference_prices.json ===")
    for entry_id, status in ref_changes:
        print(f"  {entry_id}: {status}")

    print("\n=== extracted_schedule13_enriched.json ===")
    for entry_id, status in s13_changes:
        print(f"  {entry_id}: {status}")

    total = len(ref_changes) + len(s13_changes)
    verified = sum(1 for _, s in ref_changes + s13_changes if s == "verified")
    pending = sum(1 for _, s in ref_changes + s13_changes if s == "pending_review")
    unverified = sum(1 for _, s in ref_changes + s13_changes if s == "unverified")

    print(f"\nTotal entries processed: {total}")
    print(f"  verified: {verified}")
    print(f"  pending_review (source found, value mismatch): {pending}")
    print(f"  unverified: {unverified}")


if __name__ == "__main__":
    main()
