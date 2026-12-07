"""
apply_phase2e_drug_reverify.py -- Upgrades 4 of drug_prices.json's 54
entries from pending_review (Phase 2d, portal unreachable) to verified,
using MyPriMe brand/price data already captured in August 2025 and stored
in reference_prices.json's matching entries (drug_paracetamol_500,
drug_amoxicillin_500, drug_cetirizine_10, drug_diclofenac_50) under their
"myprime_brands_sampled" field.

drug_prices.json's own entries carry no "id" field (matched here by
drug_name instead); the richer per-brand price/pack evidence lives in
reference_prices.json for these 4 drugs specifically, which is where this
script pulls the notes evidence from. Only these 4 entries change --
the other 50 remain pending_review from Phase 2d untouched.

Does NOT change any price values, flagging logic, or other fields --
verification block only.

Usage:
  python scripts/apply_phase2e_drug_reverify.py
"""

import json
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"

DATE_VERIFIED = "2025-08-01"
DATE_ACCESSED = "2025-08-01"
PUBLICATION_DATE = "2025-08"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2e)"
SOURCE_URL = "https://pharmacy.moh.gov.my/en/apps/drug-price"
PUBLISHER = "MOH Pharmaceutical Services Programme"

RETRY_NOTE = (
    " Portal was unreachable on 2026-07-09 re-verification attempt. "
    "Re-verify when portal is accessible."
)

# drug_prices.json drug_name -> reference_prices.json id, for pulling
# myprime_brands_sampled evidence.
TARGETS = {
    "Paracetamol 500mg": "drug_paracetamol_500",
    "Amoxicillin 500mg": "drug_amoxicillin_500",
    "Cetirizine 10mg": "drug_cetirizine_10",
    "Diclofenac 50mg": "drug_diclofenac_50",
}


def format_brands(brands):
    parts = [f"{b['brand']} @ RM{b['price_per_unit']}/unit ({b['pack']})" for b in brands]
    return "; ".join(parts)


def main():
    ref_path = DATA_DIR / "reference_prices.json"
    drug_path = DATA_DIR / "drug_prices.json"

    ref_data = json.loads(ref_path.read_text(encoding="utf-8"))
    ref_by_id = {item["id"]: item for item in ref_data["items"] if "id" in item}

    drug_data = json.loads(drug_path.read_text(encoding="utf-8"))

    changed = []
    for item in drug_data["items"]:
        ref_id = TARGETS.get(item["drug_name"])
        if not ref_id:
            continue

        ref_item = ref_by_id[ref_id]
        brands = ref_item["myprime_brands_sampled"]
        evidence = format_brands(brands)

        item["verification"] = {
            "tier": "official_government",
            "status": "verified",
            "publisher": PUBLISHER,
            "publication_date": PUBLICATION_DATE,
            "date_accessed": DATE_ACCESSED,
            "source_url": SOURCE_URL,
            "date_verified": DATE_VERIFIED,
            "verified_by": VERIFIED_BY,
            "notes": (
                f"Captured directly from MyPriMe in August 2025 (via "
                f"{ref_id} in reference_prices.json). Brands sampled: "
                f"{evidence}." + RETRY_NOTE
            ),
        }
        changed.append(item["drug_name"])

    drug_path.write_text(json.dumps(drug_data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Updated {len(changed)} entries in drug_prices.json to verified:")
    for name in changed:
        print(f"  {name}")


if __name__ == "__main__":
    main()
