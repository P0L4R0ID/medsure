"""
apply_phase2d_drug_verification.py -- Phase 2d verification pass for all 54
entries in drug_prices.json.

Adds a "verification" block per VERIFICATION_STANDARDS.md to each entry.
Does NOT change any drug price values, flagging logic, or content.

=== Access attempt (2026-07-09) ===
Attempted https://pharmacy.moh.gov.my/en/apps/drug-price (the MyPriMe
portal) three times, including a bare-domain request to
https://pharmacy.moh.gov.my -- all attempts returned
"connect ECONNREFUSED 103.42.206.42:443". This is a network-level
connection failure (the whole domain, not just the drug-price sub-page),
distinct from the PDF-parsing limitation hit in earlier phases. No
fallback URL was given for this task, and no substitute domain was
substituted -- "myprime.com" is an unrelated third-party (a US pharmacy
benefit manager) and was NOT used as a stand-in, to avoid citing the
wrong organisation's prices as if they were MyPriMe's.

Since the portal could not be reached, none of the 54 stored prices
(sourced "MyPriMe Aug 2025" per the file's own metadata) could be
cross-checked against a current MyPriMe figure. Per instruction, every
entry is marked status: pending_review rather than verified or
fabricated, with the access failure documented. No price discrepancy
can be claimed either way -- that requires actually reaching the
portal, which did not happen in this pass.

Usage:
  python scripts/apply_phase2d_drug_verification.py
"""

import json
from pathlib import Path

DATA_PATH = Path(__file__).parent.parent / "data" / "drug_prices.json"

DATE_VERIFIED = "2026-07-09"
DATE_ACCESSED = "2026-07-09"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2d)"
SOURCE_URL = "https://pharmacy.moh.gov.my/en/apps/drug-price"
PUBLISHER = "MOH Pharmaceutical Services Programme"

ACCESS_FAILURE_NOTE = (
    "MyPriMe portal (pharmacy.moh.gov.my) unreachable during this pass -- "
    "connect ECONNREFUSED on 3 attempts, including a bare-domain request, "
    "indicating a network-level failure rather than a page-specific issue. "
    "Could not confirm current MyPriMe price against the stored value "
    "(sourced 'MyPriMe Aug 2025' per this file's own metadata), nor "
    "confirm the portal's last-updated date. Left pending_review rather "
    "than verified or fabricated -- retry when the portal is reachable."
)


def pending_review_block():
    return {
        "tier": "official_government",
        "status": "pending_review",
        "source_url": SOURCE_URL,
        "publisher": PUBLISHER,
        "publication_date": "",
        "date_accessed": DATE_ACCESSED,
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "notes": ACCESS_FAILURE_NOTE,
    }


def main():
    d = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = d["items"]

    for item in items:
        item["verification"] = pending_review_block()

    DATA_PATH.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Updated {len(items)} entries in drug_prices.json")
    print("All marked status: pending_review (MyPriMe portal unreachable)")


if __name__ == "__main__":
    main()
