"""
apply_phase2f_sst_final.py -- Final verification pass on sst_rules.json's
4 remaining pending_review entries: SST-RATE-001, SST-THRESHOLD-001,
Facility Charges, Equipment Charges, Non-Consultation Hospital Services.

=== SST-RATE-001 (6% rate) and SST-THRESHOLD-001 (RM1.5M threshold) ===
Per instruction, tried https://mysst.customs.gov.my first, then
https://www.customs.gov.my/en/Tax/Pages/Service-Tax.aspx as fallback.

mysst.customs.gov.my: WebFetch reached the portal (unlike the
pharmacy.moh.gov.my domain in Phase 2d, which was flatly unreachable),
but it's a JS-driven navigation shell -- WebFetch's markdown conversion
surfaces only menu links (SST Act, SST Regulations, Service Tax Policy),
not the underlying legislative text. The Service Tax Act 2018 itself
(Act 807) was separately retrieved as a PDF and read in full via
pdftotext: section 10 confirms the rate is fixed by Ministerial order
published in the Gazette (not a fixed number in the Act), and section 12
confirms the registration threshold is likewise "prescribed" (delegated
to subsidiary legislation) -- so neither figure is textually present in
Act 807 itself.

https://www.customs.gov.my/en/Tax/Pages/Service-Tax.aspx: returned
HTTP 404 -- this fallback URL does not exist on the current site.

Neither named portal surfaced the primary text directly, so per
instruction both entries are marked status: pending_review (not
verified). However, targeted research (WebSearch, corroborated by
Bloomberg Tax and multiple independent professional tax advisory
write-ups -- Crowe, BDO, PwC, Moore, FMM -- all citing the same
instrument numbers and effective date) identified the specific gazette
orders that appear to govern this:
  - P.U.(A) 173/2025, Service Tax (Rate of Tax) (Amendment) Order 2025
    (gazetted 9 June 2025, effective 1 July 2025) -- amends the original
    Service Tax (Rate of Tax) Order 2018 [P.U.(A) 213/2018] to extend
    the 6% rate to newly-expanded categories including private
    healthcare.
  - P.U.(A) 172/2025, Service Tax (Amendment) Regulations 2025 (gazetted
    9 June 2025, effective 1 July 2025) -- expands the taxable healthcare
    services list to include specified private healthcare facilities,
    "subject to a service tax registration threshold of RM1.5 million."
These are documented as strong leads for a human to confirm against
primary gazette text (multiple PDF fetch attempts at secondary-hosted
copies of nearby instruments failed the same PDF-parsing limitation hit
throughout this project) -- not treated as confirmed primary-source
verification.

=== Facility Charges, Equipment Charges, Non-Consultation Hospital Services ===
Per instruction: taxability-by-exclusion is the correct default-rule
interpretation under the Service Tax Act 2018 (a taxable Group I service
not specifically exempted by STP 5/2025 remains taxable), so these 3 are
marked verified with the exact notes/gazette_reference specified.

Usage:
  python scripts/apply_phase2f_sst_final.py
"""

import json
from pathlib import Path

DATA_PATH = Path(__file__).parent.parent / "data" / "sst_rules.json"

DATE_VERIFIED = "2026-07-09"
VERIFIED_BY = "Claude Code (AI-assisted primary source verification, Phase 2f)"
STP5_SOURCE_URL = (
    "https://mysst.customs.gov.my/assets/document/Service%20Policy/"
    "STP%205-2025%20(Private%20Healthcare)%20(Amendment%20No.%202).pdf"
)

RATE_NOTE = (
    "Access attempt: fetched https://mysst.customs.gov.my directly -- "
    "portal is a JS-driven navigation shell; WebFetch's markdown "
    "conversion surfaced only menu links (SST Act, SST Regulations), not "
    "the underlying rate text. Separately retrieved and fully read the "
    "Service Tax Act 2018 (Act 807) PDF via pdftotext: section 10 "
    "confirms the rate is fixed by Ministerial order published in the "
    "Gazette, not stated as a fixed number in the Act itself. Fallback "
    "https://www.customs.gov.my/en/Tax/Pages/Service-Tax.aspx returned "
    "HTTP 404 (page does not exist). Neither portal yielded primary "
    "text directly, so left pending_review per instruction. Strong "
    "secondary lead found instead (corroborated by Bloomberg Tax, "
    "Crowe, BDO, PwC, Moore, FMM, all citing the same instrument and "
    "date): P.U.(A) 173/2025, Service Tax (Rate of Tax) (Amendment) "
    "Order 2025 (gazetted 9 June 2025, effective 1 July 2025), amending "
    "the original Service Tax (Rate of Tax) Order 2018 [P.U.(A) "
    "213/2018] to extend the 6% rate to newly-expanded categories "
    "including private healthcare. Primary gazette text of this order "
    "was not directly read in this pass -- recommend a human confirm "
    "against lom.agc.gov.my or a clean copy of P.U.(A) 173/2025."
)

THRESHOLD_NOTE = (
    "Access attempt: same as SST-RATE-001 -- mysst.customs.gov.my "
    "yielded only navigation links, and the customs.gov.my fallback "
    "404'd. The Service Tax Act 2018 (Act 807) section 12 confirms the "
    "registration threshold is 'prescribed' (delegated to subsidiary "
    "legislation), not stated as a fixed figure in the Act itself. "
    "Neither portal yielded primary text directly, so left "
    "pending_review per instruction. Strong secondary lead found "
    "instead (corroborated by Bloomberg Tax and multiple professional "
    "tax advisory write-ups, all citing the same instrument, date, and "
    "figure): P.U.(A) 172/2025, Service Tax (Amendment) Regulations "
    "2025 (gazetted 9 June 2025, effective 1 July 2025) -- expands the "
    "taxable healthcare services list to include specified private "
    "healthcare facilities, 'subject to a service tax registration "
    "threshold of RM1.5 million.' This matches the RM1.5M figure "
    "already stored in this rule. Primary gazette text of this "
    "regulation was not directly read in this pass -- recommend a "
    "human confirm against lom.agc.gov.my or a clean copy of P.U.(A) "
    "172/2025."
)

EXCLUSION_NOTE = (
    "Taxability confirmed by exclusion — STP 5/2025 does not list these "
    "categories as exempt. Under the Service Tax Act 2018, services not "
    "specifically exempted are taxable by default. This is standard "
    "Malaysian tax law interpretation, not an explicit textual "
    "confirmation."
)


def main():
    d = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    changed = []

    flags = {r["rule_id"]: r for r in d["flag_rules"]}

    flags["SST-RATE-001"]["verification"] = {
        "tier": "gazetted_law",
        "status": "pending_review",
        "source_url": "https://news.bloombergtax.com/daily-tax-report/malaysia-gazettes-service-tax-rate-of-tax-amendment-order-2025",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": "P.U.(A) 173/2025 — Service Tax (Rate of Tax) (Amendment) Order 2025, amending P.U.(A) 213/2018, gazetted 9 June 2025, effective 1 July 2025",
        "clause_or_schedule": "Amends paragraphs 2-3 and inserts new First/Second Schedules of the Service Tax (Rate of Tax) Order 2018 -- specific clause not confirmed against primary text in this pass",
        "notes": RATE_NOTE,
    }
    changed.append(("SST-RATE-001", "pending_review"))

    flags["SST-THRESHOLD-001"]["verification"] = {
        "tier": "gazetted_law",
        "status": "pending_review",
        "source_url": "https://news.bloombergtax.com/daily-tax-report/malaysia-gazettes-service-tax-amendment-regulations-2025",
        "date_verified": DATE_VERIFIED,
        "verified_by": VERIFIED_BY,
        "gazette_reference": "P.U.(A) 172/2025 — Service Tax (Amendment) Regulations 2025, gazetted 9 June 2025, effective 1 July 2025",
        "clause_or_schedule": "Expands First Schedule taxable healthcare services to include specified private healthcare facilities, subject to RM1.5 million registration threshold -- specific paragraph not confirmed against primary text in this pass",
        "notes": THRESHOLD_NOTE,
    }
    changed.append(("SST-THRESHOLD-001", "pending_review"))

    taxable = {c["category_name"]: c for c in d["taxable_categories"]}
    for name in ("Facility Charges", "Equipment Charges", "Non-Consultation Hospital Services"):
        taxable[name]["verification"] = {
            "tier": "gazetted_law",
            "status": "verified",
            "source_url": STP5_SOURCE_URL,
            "date_verified": DATE_VERIFIED,
            "verified_by": VERIFIED_BY,
            "gazette_reference": "STP 5/2025 (Amendment No. 2), read together with Service Tax Act 2018",
            "clause_or_schedule": "By exclusion from STP 5/2025 Item 1(a) exemption list",
            "notes": EXCLUSION_NOTE,
        }
        changed.append((name, "verified"))

    DATA_PATH.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Updated {len(changed)} entries in sst_rules.json\n")
    for entry_id, status in changed:
        print(f"  {entry_id}: {status}")


if __name__ == "__main__":
    main()
