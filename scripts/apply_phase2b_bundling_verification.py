"""
apply_phase2b_bundling_verification.py -- Phase 2b verification pass for
bundling_rules.json: the 4 tier_1_pac_confirmed items, the 12
tier_2_hansard_testimony items, and the 4 tier_4_billing_standard lab_panel_rules
items (20 of 38 total rules). The remaining 18 rules (tier_3_expert_documented,
procedure_pair_rules, tier_5_price_discrimination) are out of scope for this pass.

Adds a "verification" block per VERIFICATION_STANDARDS.md to each targeted
rule. Does NOT change any flagging logic, severity, or rule content --
only adds the verification block.

=== Research findings (2026-07-09) ===

TIER 1 (PAC-confirmed, June 25 2026 Dewan Rakyat statement):
Confirmed via three independent secondary sources (CodeBlue, The Star,
Malay Mail, all dated 2026-06-25) that PAC chairwoman Mas Ermieyati
Samsudin's statement named exactly THREE unbundled items: clinical waste
disposal, pillowcases/pillow covers, and alcohol swabs. Dr Halimah Ali is
independently confirmed (Malay Mail) as the PAC member who delivered this
statement in Parliament on June 25, 2026 -- corroborating her attribution
on 2 of the 4 stored items. The official Parliament Hansard portal
(hansard.parlimen.gov.my) could not be reached (certificate error), so no
official page number was obtained -- these 3 items are "pending_review",
not "verified".

BEDSHEETS (T1-ROOM-004) could NOT be corroborated by any source located --
none of the three secondary sources listing PAC's confirmed items mention
bedsheets/bed linen. This is left as tier: unverified pending human review
of whether this item belongs in tier_1 at all.

TIER 2 (Hansard testimony, stored as "AIA CEO Heng Zee Wang, June 19, 2025"):
This attribution itself appears to be incorrect. Multiple sources
(FreeMalaysiaToday, insurance trade press) independently show:
  - The June 19, 2025 PAC testimony slot is attributed to Zakri Khir,
    chairman of Allianz Malaysia (not Heng Zee Wang / AIA), discussing
    equipment-utilisation economics (e.g. lithotripter ROI) -- not any of
    the 12 granular consumable/procedure items stored here.
  - Heng Zee Wang did testify to PAC, but was "Chief Health Care Officer"
    at AIA at the time -- he was only promoted to CEO on 2025-10-30, i.e.
    AFTER the stated June 19, 2025 testimony date. Calling him "AIA CEO"
    on that date is anachronistic.
  - His confirmed testimony content (hospital discount ineffectiveness,
    MRI/endoscopy overutilisation) does not match any of these 12 items.
A separate, unconfirmed lead (search-engine summary, primary article not
directly retrievable) describes a blood-pressure-monitor (RM53.60) and
pulse-oximeter (RM57.40) being billed separately in "a notable case
involving the CEO of the Life Insurance Association of Malaysia [LIAM]" --
a THIRD, different organisation from AIA. This only partially resembles
T2-VITAL-001/003 and, if anything, further contradicts the stored
attribution rather than confirming it.
No source located for any of the other 10 items (OT hourly/table billing,
IV setup, needle insertion/removal, garbage bags, syringe bags, plastic
apron) under any speaker or date.
Given the specific, sourced contradiction of the stored attribution, all
12 are marked tier: unverified rather than parliamentary_record --
"parliamentary_record" would overstate what's actually confirmed on the
record for these specific claims.

TIER 4 (lab panel rules): FBC/LFT/RFT/Lipid panel composition is standard,
textbook clinical laboratory medicine (i.e. what a "Full Blood Count"
IS, by definition) rather than a claim needing a specific citable
document or survey. Marked tier: market_estimate per instruction, status:
verified, with methodology notes explicitly stating this is definitional
consensus, not a proprietary dataset or averaged estimate -- so as not to
overstate its authority as if it were a specific study.

Usage:
  python scripts/apply_phase2b_bundling_verification.py
"""

import json
from pathlib import Path

DATA_PATH = Path(__file__).parent.parent / "data" / "bundling_rules.json"

DATE_VERIFIED = "2026-07-09"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2b)"

TIER1_ATTRIBUTION_NOTE = (
    "Confirmed via 3 independent secondary sources (CodeBlue 2026-06-25, "
    "The Star 2026-06-25, Malay Mail 2026-06-25), all naming PAC chairwoman "
    "Mas Ermieyati Samsudin's June 25, 2026 Dewan Rakyat statement as the "
    "origin. Official Hansard transcript (hansard.parlimen.gov.my) could "
    "not be reached during this pass (certificate error) -- no official "
    "page number obtained, so marked pending_review rather than verified."
)

T2_ATTRIBUTION_NOTE = (
    "ATTRIBUTION PROBLEM FOUND: the stored source ('AIA CEO Heng Zee Wang, "
    "June 19, 2025') does not hold up. Multiple sources independently "
    "attribute the June 19, 2025 PAC testimony slot to Zakri Khir, "
    "chairman of Allianz Malaysia -- not Heng Zee Wang -- discussing "
    "equipment-utilisation economics, unrelated to this item. Separately, "
    "Heng Zee Wang was AIA's Chief Health Care Officer at the time, not "
    "CEO (promoted 2025-10-30, after the stated date) -- 'AIA CEO' is an "
    "anachronistic title for a June 2025 testimony. His confirmed "
    "testimony content (hospital discount ineffectiveness, MRI/endoscopy "
    "overutilisation) does not mention this item. No primary or secondary "
    "source was located that supports this specific claim under any "
    "speaker or date. Recommend human review of where this line item "
    "originated."
)

T2_VITAL_LEAD_NOTE = (
    " A separate, only partially-confirmed lead exists: a search-engine "
    "summary (primary article not directly retrievable during this pass) "
    "describes a blood-pressure-monitor (RM53.60) and pulse-oximeter "
    "(RM57.40) billed separately in a case involving 'the CEO of the Life "
    "Insurance Association of Malaysia [LIAM]' -- a third, different "
    "organisation from AIA. This resembles this item's subject matter but "
    "does not confirm the stored AIA/Heng Zee Wang attribution -- if "
    "anything it further contradicts it. Needs a human to locate and read "
    "the primary article before this can be marked verified or even "
    "pending_review against the correct source."
)


def pac_pending_block(clause_or_item):
    return {
        "tier": "parliamentary_record",
        "status": "pending_review",
        "source_url": "https://www.thestar.com.my/news/nation/2026/06/25/pac-uncovers-inflated-fees-at-private-hospitals-gl-holders-charged-more-than-cash-paying-patients",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "hansard_date": "2026-06-25",
        "speaker_or_committee": "PAC Chairwoman Mas Ermieyati Samsudin (statement tabled in Dewan Rakyat by Dr Halimah Ali)",
        "page_number": "",
        "notes": (
            f"This reflects an official statement, not an independently audited fact. "
            f"{clause_or_item} {TIER1_ATTRIBUTION_NOTE}"
        ),
    }


def t1_unverified_block():
    return {
        "tier": "unverified",
        "status": "unverified",
        "source_url": "",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "notes": (
            "Could not corroborate. None of the 3 secondary sources found "
            "for the June 25, 2026 PAC statement (CodeBlue, The Star, "
            "Malay Mail) mention bedsheets/bed linen -- all three list "
            "exactly 3 items (clinical waste disposal, pillowcases, "
            "alcohol swabs), not 4. This entry may not belong in "
            "tier_1_pac_confirmed at all; recommend human review, "
            "including a direct check of the official Hansard transcript "
            "once accessible (hansard.parlimen.gov.my returned a "
            "certificate error during this pass)."
        ),
    }


def t2_unverified_block(extra_note=""):
    return {
        "tier": "unverified",
        "status": "unverified",
        "source_url": "",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "notes": T2_ATTRIBUTION_NOTE + extra_note,
    }


def lab_panel_block(panel_name):
    return {
        "tier": "market_estimate",
        "status": "verified",
        "source_url": "",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "methodology": (
            f"{panel_name} panel component composition reflects standard, "
            "universally-taught clinical laboratory/hematology/chemistry "
            "practice (i.e. what the named panel IS by definition), not a "
            "proprietary dataset, survey, or averaged rate card. No "
            "single citable source_url applies since this is textbook "
            "consensus rather than a specific document -- see any "
            "standard clinical pathology reference. Marked market_estimate "
            "per instruction since it is industry convention rather than "
            "law or parliamentary record; should not be presented with "
            "the same confidence as a Tier 1-3 finding, and flagging "
            "logic already treats it as advisory only."
        ),
        "date_collected": DATE_VERIFIED,
        "notes": (
            f"Composition of the {panel_name} panel is a matter of "
            "standard clinical laboratory definition, not a contested or "
            "empirical claim -- do not overstate this as if it were a "
            "specific regulatory or survey finding."
        ),
    }


def main():
    d = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    rules = d["rules"]
    changed = []

    tier1_items = rules["tier_1_pac_confirmed"]["items"]
    for item in tier1_items:
        if item["rule_id"] == "T1-ROOM-004":
            item["verification"] = t1_unverified_block()
            changed.append((item["rule_id"], "unverified"))
        else:
            item["verification"] = pac_pending_block(
                f"Gazette/statement confirms '{item['item']}' as one of the unbundled items."
            )
            changed.append((item["rule_id"], "pending_review"))

    tier2_items = rules["tier_2_hansard_testimony"]["items"]
    vital_lead_ids = {"T2-VITAL-001", "T2-VITAL-003"}
    for item in tier2_items:
        extra = T2_VITAL_LEAD_NOTE if item["rule_id"] in vital_lead_ids else ""
        item["verification"] = t2_unverified_block(extra)
        changed.append((item["rule_id"], "unverified"))

    lab_items = rules["tier_4_billing_standard"]["lab_panel_rules"]
    for item in lab_items:
        item["verification"] = lab_panel_block(item["panel"])
        changed.append((item["rule_id"], "verified"))

    DATA_PATH.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Updated {len(changed)} rules in bundling_rules.json\n")
    for rule_id, status in changed:
        print(f"  {rule_id}: {status}")

    verified = sum(1 for _, s in changed if s == "verified")
    pending = sum(1 for _, s in changed if s == "pending_review")
    unverified = sum(1 for _, s in changed if s == "unverified")
    print(f"\nverified: {verified}  pending_review: {pending}  unverified: {unverified}")


if __name__ == "__main__":
    main()
