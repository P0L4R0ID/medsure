"""
apply_phase2c_sst_verification.py -- Phase 2c verification pass for all 11
entries in sst_rules.json (3 exempt categories, 4 taxable categories, 4 flag
rules).

Adds a "verification" block per VERIFICATION_STANDARDS.md to each entry.
Does NOT change any flagging logic, severity, or rule content.

=== Primary source retrieved (2026-07-09) ===
https://mysst.customs.gov.my/assets/document/Service%20Policy/STP%205-2025%20
(Private%20Healthcare)%20(Amendment%20No.%202).pdf -- WebFetch's summarizer
could not read the PDF binary directly (same limitation hit during Phase 2
gazette research), but it auto-saved the file locally; extracted with
pdftotext -layout (poppler-utils) into scripts/stp5_2025.txt for direct
reading. Full 6-page primary text obtained and read in full.

Confirmed clauses:
  Item 1(a): consultation fees by doctors/traditional-complementary
    practitioners/allied health at registered private healthcare
    facilities are exempt from service tax.
  Item 1(a) Conditions: the consultation fee must be separated from other
    medical treatment charges in the same invoice (this is the exact
    textual basis for SST-BUNDLE-001).
  Item 2(c) / Item 4(d): private healthcare facilities that ALSO provide
    accommodation services (Group A) or food & beverage services (Group B)
    must impose service tax on ALL taxable and non-taxable services they
    provide, effective 1 July 2025.

NOT found in this document (STP 5/2025 is narrowly an exemption policy,
not the base rate/registration-threshold provision):
  - No mention of "Facility Charges" as a named category.
  - No mention of "Equipment Charges" (MRI/CT) as a named category.
  - No mention of the 6% rate itself (that's set by the Service Tax Act
    2018 / Service Tax Regulations 2018 rate schedule, a different
    document not retrieved in this pass).
  - No mention of the RM1.5 million registration threshold (also set
    elsewhere in the Service Tax Act 2018, not in STP 5/2025).
  - "Administrative" services specifically -- only Group A (accommodation)
    and Group B (food & beverage) are named as the other-taxable-service
    categories.

=== tier classification note ===
The user's instruction is to mark these tier: gazetted_law. Applied as
instructed. Worth flagging for human review: STP 5/2025 is a Ministerial
exemption order issued under s.34(3)(a) of the Service Tax Act 2018 via
the Royal Malaysian Customs Department (mysst.customs.gov.my) -- it does
not carry a P.U.(A) gazette number and was not found indexed on the
official e-Federal Gazette portal (lom.agc.gov.my) the way the PHFSA
Schedule 13 P.U.(A) orders were in Phase 2. VERIFICATION_STANDARDS.md's
Tier 1 definition is text from an Act/Regulation/Order on the official
gazette; this document reads more like a Tier 2 (official_government)
circular in that framework. Not overridden here since it was explicitly
instructed, but documented in each entry's notes so a human reviewer can
weigh in.

Usage:
  python scripts/apply_phase2c_sst_verification.py
"""

import json
from pathlib import Path

DATA_PATH = Path(__file__).parent.parent / "data" / "sst_rules.json"

DATE_VERIFIED = "2026-07-09"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2c)"
SOURCE_URL = (
    "https://mysst.customs.gov.my/assets/document/Service%20Policy/"
    "STP%205-2025%20(Private%20Healthcare)%20(Amendment%20No.%202).pdf"
)
GAZETTE_REF = "Service Tax Policy No. 5/2025 (Amendment No. 2), 23 October 2025"

TIER_CAVEAT = (
    " Tier classification note: STP 5/2025 is a Ministerial exemption "
    "order under s.34(3)(a) of the Service Tax Act 2018, issued via RMCD "
    "(mysst.customs.gov.my) -- it does not carry a P.U.(A) gazette number "
    "and was not located on the official e-Federal Gazette portal "
    "(lom.agc.gov.my). Classified gazetted_law per instruction; a human "
    "reviewer may prefer official_government instead."
)


def verified_block(clause, note):
    return {
        "tier": "gazetted_law",
        "status": "verified",
        "source_url": SOURCE_URL,
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": GAZETTE_REF,
        "clause_or_schedule": clause,
        "notes": note + TIER_CAVEAT,
    }


def pending_review_block(note):
    return {
        "tier": "gazetted_law",
        "status": "pending_review",
        "source_url": SOURCE_URL,
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": GAZETTE_REF,
        "clause_or_schedule": "",
        "notes": note + TIER_CAVEAT,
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


def main():
    d = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    changed = []

    exempt = {e["category_name"]: e for e in d["exempt_categories"]}
    exempt["Doctor Consultation Fees"]["verification"] = verified_block(
        "Item 1(a)",
        "Confirmed verbatim: 'Consultation fees charged by professional "
        "doctors at registered private healthcare facilities... are "
        "exempted from the imposition of service tax.'",
    )
    changed.append(("Doctor Consultation Fees", "verified"))

    exempt["Traditional and Complementary Medicine"]["verification"] = verified_block(
        "Item 1(a)",
        "Confirmed verbatim: Item 1(a) also names 'practitioners of "
        "traditional and complementary private medical practices' among "
        "the exempted parties.",
    )
    changed.append(("Traditional and Complementary Medicine", "verified"))

    exempt["Allied Health Services"]["verification"] = verified_block(
        "Item 1(a)",
        "Confirmed verbatim: Item 1(a) also names 'private allied health "
        "services' among the exempted parties.",
    )
    changed.append(("Allied Health Services", "verified"))

    taxable = {c["category_name"]: c for c in d["taxable_categories"]}
    taxable["Facility Charges"]["verification"] = pending_review_block(
        "STP 5/2025 does not name 'Facility Charges' as a specific "
        "category anywhere in the document. Its taxability is only "
        "inferable by exclusion (it is not one of the 3 items exempted "
        "under Item 1(a)), not confirmed by a specific clause. Needs a "
        "human to check the base Service Tax Act 2018 / Service Tax "
        "Regulations 2018 First Schedule Group I (Items 14-16) text, "
        "which was not retrieved in this pass."
    )
    changed.append(("Facility Charges", "pending_review"))

    taxable["Accommodation / Ward Charges"]["verification"] = verified_block(
        "Item 2(c) / Item 4(d)",
        "Confirmed: private healthcare facilities registered under "
        "healthcare services (Group I) that also provide 'accommodation "
        "services (Group A)... are required to impose service tax on all "
        "taxable and non-taxable services provided, effective from 1 "
        "July 2025.'",
    )
    changed.append(("Accommodation / Ward Charges", "verified"))

    taxable["Equipment Charges"]["verification"] = pending_review_block(
        "No mention of equipment charges (MRI/CT scan or otherwise) found "
        "anywhere in STP 5/2025. Its taxability, like Facility Charges, "
        "is only inferable by exclusion, not confirmed by a specific "
        "clause. Needs the base Service Tax Act 2018 / Regulations First "
        "Schedule Group I text, not retrieved in this pass."
    )
    changed.append(("Equipment Charges", "pending_review"))

    taxable["Non-Consultation Hospital Services"]["verification"] = pending_review_block(
        "Partial match only: Item 4(d) covers food & beverage (Group B) "
        "and Item 2(c)/4(d)'s 'all taxable and non-taxable services "
        "provided' framing broadly supports this, but 'administrative' "
        "services specifically are not named anywhere in STP 5/2025 -- "
        "only Group A (accommodation) and Group B (food & beverage) are "
        "explicitly listed. Left pending_review rather than verified to "
        "avoid overclaiming a clause match for the administrative-charge "
        "component of this category."
    )
    changed.append(("Non-Consultation Hospital Services", "pending_review"))

    flags = {r["rule_id"]: r for r in d["flag_rules"]}
    flags["SST-EXEMPT-001"]["verification"] = verified_block(
        "Item 1(a)",
        "Directly derives from the Item 1(a) exemption text -- charging "
        "SST on an exempt consultation fee category contradicts the "
        "gazetted exemption.",
    )
    changed.append(("SST-EXEMPT-001", "verified"))

    flags["SST-RATE-001"]["verification"] = pending_review_block(
        "The 6% rate itself is not set by STP 5/2025 (an exemption "
        "policy) -- it is set by the Service Tax Act 2018 / Service Tax "
        "Regulations 2018 rate schedule, which was not retrieved in this "
        "pass. 6% is the well-known standard SST rate but the specific "
        "section establishing it needs separate primary-source "
        "confirmation."
    )
    changed.append(("SST-RATE-001", "pending_review"))

    flags["SST-THRESHOLD-001"]["verification"] = unverified_block(
        "The RM1.5 million annual revenue registration threshold is set "
        "elsewhere in the Service Tax Act 2018 (registration provisions), "
        "not in STP 5/2025, and was not located in this pass. The data "
        "file itself already carried 'verified: false' on this rule pre- "
        "existing this verification pass, consistent with this finding -- "
        "left unverified rather than guessing at a section number."
    )
    changed.append(("SST-THRESHOLD-001", "unverified"))

    flags["SST-BUNDLE-001"]["verification"] = verified_block(
        "Item 1(a), Conditions column",
        "Confirmed verbatim: 'The consultation fee must be separated "
        "from other medical treatment charges in the same invoice' -- "
        "the exact condition attached to the Item 1(a) exemption.",
    )
    changed.append(("SST-BUNDLE-001", "verified"))

    DATA_PATH.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Updated {len(changed)} entries in sst_rules.json\n")
    for entry_id, status in changed:
        print(f"  {entry_id}: {status}")

    verified = sum(1 for _, s in changed if s == "verified")
    pending = sum(1 for _, s in changed if s == "pending_review")
    unverified = sum(1 for _, s in changed if s == "unverified")
    print(f"\nverified: {verified}  pending_review: {pending}  unverified: {unverified}")


if __name__ == "__main__":
    main()
