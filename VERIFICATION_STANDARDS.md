# Data Verification Standards

## Why This Exists
This project makes claims about legal fee caps, parliamentary findings,
and drug prices in Malaysia. Every number must be traceable to a real
source. This document defines what "verified" means and how
contributors add or update data.

## Verification Tiers

### Tier 1 — Gazetted Law
Qualifies: Text taken directly from an Act, Regulation, or Order
published on the official e-Federal Gazette (lom.agc.gov.my) or a
state gazette.
Required fields: gazette_reference, clause_or_schedule, source_url,
date_verified, verified_by

### Tier 2 — Official Government Publication
Qualifies: MyPriMe, MOH circulars, Bank Negara reports, DOSM
statistics — published by a government body but not law itself.
Required fields: publisher, publication_date, source_url,
date_accessed (separate from publication_date, since web pages
change), date_verified, verified_by

### Tier 3 — Parliamentary Record
Qualifies: Hansard transcripts, official PAC/committee reports
tabled in Parliament, ministerial statements in Dewan Rakyat/Dewan
Negara.
Required fields: hansard_date, speaker_or_committee, page_number,
source_url, date_verified, verified_by
Note: This tier reflects what was officially SAID, not an
independently audited fact. Entries at this tier must include:
"note": "This reflects an official statement, not an independently
audited fact."

### Tier 4 — Market Estimate / Crowdsourced
Qualifies: Anything without an official document backing it —
averaged rate cards, community submissions, secondary reporting.
Required fields: methodology, sample_size (if averaged),
date_collected, date_verified, verified_by
This tier must never be presented with the same confidence as
Tiers 1-3. Flagging logic must treat this tier as advisory only.

## Required Schema Per Entry

Every data value in every JSON file must carry a "verification"
object with this shape:

{
  "value": <the actual number/data>,
  "verification": {
    "tier": "gazetted_law" | "official_government" | "parliamentary_record" | "market_estimate" | "unverified",
    "status": "verified" | "unverified" | "pending_review",
    "source_url": "",
    "date_verified": "",
    "verified_by": "",
    "notes": ""
  }
}

If a source cannot be cited, tier must be "unverified" — never guess
or leave the block out entirely.

## Re-Verification Policy
Every entry should be re-checked within 12 months of date_verified.
The audit script flags entries older than this automatically.

## Conflict Resolution
If two sources disagree, the higher tier always wins (Tier 1 beats
Tier 2, etc.). Document the conflict in the entry's "notes" field
rather than silently picking one and deleting the disagreement.

## How to Submit New Data (for contributors)
1. Determine which tier your source falls into
2. Fill in all required fields for that tier
3. If you cannot cite a source, mark tier as "unverified"
4. Submit via pull request — do not merge directly into main data files
5. Run scripts/audit_data.py locally before submitting to confirm
   your entry passes schema validation
