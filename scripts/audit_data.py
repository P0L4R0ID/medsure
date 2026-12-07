"""
audit_data.py -- Read-only compliance audit against VERIFICATION_STANDARDS.md.

Scans all 6 project data files and checks every entry for a "verification"
block, and -- if present -- whether it has every field required for its
claimed tier, and whether date_verified is more than 12 months old.

This script NEVER modifies any data file. It only reports the gap between
what VERIFICATION_STANDARDS.md requires and what the data currently has --
the output is a punch list for a later phase, not a fix.

Usage:
  python scripts/audit_data.py
"""

import json
import sys
from datetime import date, datetime
from pathlib import Path

# Windows consoles default to a legacy codepage (cp1252) that can't encode
# the em dashes and non-ASCII entry names (Malay procedure names, etc.)
# this report contains -- without this, print() crashes partway through.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

DATA_DIR = Path(__file__).parent.parent / "data"
REPORT_PATH = Path(__file__).parent.parent / "audit_report.md"

REVERIFICATION_MAX_AGE_DAYS = 365

# Fields every "verification" block must have, for any tier that IS
# claiming a source (gazetted_law, official_government, parliamentary_record,
# market_estimate).
BASE_REQUIRED_FIELDS = ["tier", "status", "source_url", "date_verified", "verified_by"]

# tier: "unverified" is structurally different from the other tiers: it
# exists precisely for values with no citable source, so requiring
# source_url/verified_by from it (as BASE_REQUIRED_FIELDS does) penalizes
# an entry for correctly declaring it has no source. An unverified entry is
# compliant once it explains itself: a status, a date it was looked at
# (date_verified doubles as "date audited, source not found" here -- no
# separate placeholder field), and a notes field saying why no source was found.
UNVERIFIED_REQUIRED_FIELDS = ["status", "date_verified", "notes"]

# Additional fields required on top of BASE_REQUIRED_FIELDS, per
# VERIFICATION_STANDARDS.md's per-tier "Required fields" lists. Only applies
# to tiers that use BASE_REQUIRED_FIELDS -- "unverified" has its own
# (smaller) required set above instead.
TIER_EXTRA_FIELDS = {
    "gazetted_law": ["gazette_reference", "clause_or_schedule"],
    "official_government": ["publisher", "publication_date", "date_accessed"],
    "parliamentary_record": ["hansard_date", "speaker_or_committee", "page_number"],
    "market_estimate": ["methodology", "date_collected"],
}

# date_verified is assumed to be ISO 8601 (YYYY-MM-DD) -- VERIFICATION_STANDARDS.md
# doesn't pin a format explicitly, so this script's parsing choice is the de
# facto standard until stated otherwise.
DATE_FORMAT = "%Y-%m-%d"


def check_entry(verification):
    """
    Given an entry's "verification" value (a dict, or None if absent),
    return (has_block, missing_fields, needs_reverification).
    """
    if verification is None or not isinstance(verification, dict):
        return False, list(BASE_REQUIRED_FIELDS), False

    tier = verification.get("tier")

    if tier == "unverified":
        missing = [f for f in UNVERIFIED_REQUIRED_FIELDS if not verification.get(f)]
    else:
        missing = [f for f in BASE_REQUIRED_FIELDS if not verification.get(f)]
        missing += [f for f in TIER_EXTRA_FIELDS.get(tier, []) if not verification.get(f)]

        if tier == "parliamentary_record" and not verification.get("notes"):
            missing.append("notes (required disclaimer for parliamentary_record tier)")

    needs_reverification = False
    date_verified = verification.get("date_verified")
    if date_verified:
        try:
            parsed = datetime.strptime(date_verified, DATE_FORMAT).date()
            if (date.today() - parsed).days > REVERIFICATION_MAX_AGE_DAYS:
                needs_reverification = True
        except ValueError:
            missing.append(f"date_verified (unparseable -- expected {DATE_FORMAT})")

    return True, missing, needs_reverification


def load_entries():
    """Returns [(file_name, entry_id, entry_dict), ...] for every auditable
    entry across all 6 data files."""
    entries = []

    d = json.loads((DATA_DIR / "mpsn_db.json").read_text(encoding="utf-8"))
    for item in d["procedures"]:
        entries.append(("mpsn_db.json", item.get("demo_code", "?"), item))

    d = json.loads((DATA_DIR / "reference_prices.json").read_text(encoding="utf-8"))
    for item in d["items"]:
        entries.append(("reference_prices.json", item.get("id", "?"), item))

    d = json.loads((DATA_DIR / "drug_prices.json").read_text(encoding="utf-8"))
    for item in d["items"]:
        entries.append(("drug_prices.json", item.get("drug_name", "?"), item))

    d = json.loads((DATA_DIR / "bundling_rules.json").read_text(encoding="utf-8"))
    rules = d["rules"]
    for tier_key in (
        "tier_1_pac_confirmed", "tier_2_hansard_testimony",
        "tier_3_expert_documented", "tier_5_price_discrimination",
    ):
        for item in rules[tier_key]["items"]:
            entries.append(("bundling_rules.json", item.get("rule_id", "?"), item))
    for item in rules["tier_4_billing_standard"]["lab_panel_rules"]:
        entries.append(("bundling_rules.json", item.get("rule_id", "?"), item))
    for item in rules["tier_4_billing_standard"]["procedure_pair_rules"]:
        entries.append(("bundling_rules.json", item.get("rule_id", "?"), item))

    d = json.loads((DATA_DIR / "sst_rules.json").read_text(encoding="utf-8"))
    for item in d["exempt_categories"]:
        entries.append(("sst_rules.json", item.get("category_name", "?"), item))
    for item in d["taxable_categories"]:
        entries.append(("sst_rules.json", item.get("category_name", "?"), item))
    for item in d["flag_rules"]:
        entries.append(("sst_rules.json", item.get("rule_id", "?"), item))

    d = json.loads((DATA_DIR / "extracted_schedule13_enriched.json").read_text(encoding="utf-8"))
    for i, item in enumerate(d["data"]):
        label = item.get("procedure_name_en") or item.get("procedure_name_ms") or "?"
        entries.append(("extracted_schedule13_enriched.json", f"[{i}] {label}", item))

    return entries


def run_audit(entries):
    """Returns (totals dict, by_file dict, non_compliant list)."""
    totals = {"total": 0, "no_block": 0, "incomplete": 0, "needs_reverif": 0, "compliant": 0}
    by_file = {}
    non_compliant = []

    for file_name, entry_id, entry in entries:
        verification = entry.get("verification")
        has_block, missing, needs_rv = check_entry(verification)

        stats = by_file.setdefault(file_name, {"total": 0, "compliant": 0, "missing_counts": {}})
        stats["total"] += 1
        totals["total"] += 1

        if not has_block:
            totals["no_block"] += 1
            non_compliant.append((file_name, entry_id, "missing verification block entirely"))
            for f in missing:
                stats["missing_counts"][f] = stats["missing_counts"].get(f, 0) + 1
            continue

        if missing:
            totals["incomplete"] += 1
            non_compliant.append(
                (file_name, entry_id, f"incomplete verification -- missing: {', '.join(missing)}")
            )
            for f in missing:
                stats["missing_counts"][f] = stats["missing_counts"].get(f, 0) + 1
            if needs_rv:
                totals["needs_reverif"] += 1
            continue

        if needs_rv:
            totals["needs_reverif"] += 1
            non_compliant.append(
                (file_name, entry_id, "verification stale -- date_verified older than 12 months")
            )
            continue

        totals["compliant"] += 1
        stats["compliant"] += 1

    return totals, by_file, non_compliant


def build_report(totals, by_file, non_compliant):
    lines = [f"# Data Audit Report — Generated {date.today().isoformat()}", ""]

    lines += [
        "## Summary",
        f"Total entries scanned: {totals['total']}",
        f"Entries with no verification block: {totals['no_block']}",
        f"Entries with incomplete verification: {totals['incomplete']}",
        f"Entries needing re-verification (12+ months): {totals['needs_reverif']}",
        f"Entries fully compliant: {totals['compliant']}",
        "",
        "## By File",
    ]

    for file_name in sorted(by_file):
        stats = by_file[file_name]
        lines.append(f"### {file_name}")
        lines.append(f"- {stats['compliant']}/{stats['total']} entries compliant")
        if stats["missing_counts"]:
            breakdown = ", ".join(
                f"{field} ({count})"
                for field, count in sorted(stats["missing_counts"].items(), key=lambda kv: -kv[1])
            )
            lines.append(f"- Missing fields breakdown: {breakdown}")
        else:
            lines.append("- Missing fields breakdown: none")
        lines.append("")

    lines.append("## Full List of Non-Compliant Entries")
    lines.append("")
    if not non_compliant:
        lines.append("None -- every entry is fully compliant.")
    else:
        lines.append("| File | Entry ID | Issue |")
        lines.append("|---|---|---|")
        for file_name, entry_id, issue in non_compliant:
            entry_id_escaped = str(entry_id).replace("|", "\\|")
            issue_escaped = issue.replace("|", "\\|")
            lines.append(f"| {file_name} | {entry_id_escaped} | {issue_escaped} |")

    return "\n".join(lines) + "\n"


def main():
    entries = load_entries()
    totals, by_file, non_compliant = run_audit(entries)
    report = build_report(totals, by_file, non_compliant)

    print(report)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"\nSaved to: {REPORT_PATH}")


if __name__ == "__main__":
    main()
