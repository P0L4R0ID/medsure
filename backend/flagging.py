"""
flagging.py -- Apply rule-based overcharge/unbundling/compliance checks to
a matcher.py-matched Malaysian medical bill.

Runs checks, in order, against every matched line item (some checks need
whole-bill context -- e.g. "is there a room charge anywhere on this bill" --
and are evaluated per-item against the full list):

  1. Schedule 13 / legal cap violation        (red)
  2. PAC-discussed room-charge unbundling      (yellow, advisory)
  3. Bundling Tier 2-5 (bundling_rules.json)   (yellow)
  4. Drug overcharge (> 3x reference price)    (yellow)
  5. SST exemption violation                   (yellow)
  6. Duplicate line item                       (yellow)
  7. Quantity vs. length-of-stay plausibility   (yellow)

Two known data-pipeline limitations (documented at the relevant check):
  - ocr.py's _SKIP_PATTERNS intentionally discards generic "Sales & Service Tax",
    "Payment Method", "Admission/Discharge Date" and "Length of Stay" lines
    as headers/noise, so checks 5 and 7 rarely have the signal they need
    from real OCR'd bills. Check 5 abstains unless a single line explicitly
    links SST to an itemised consultation fee; a bill-wide tax line is not proof.
  - the drug overcharge check (4) is specified against source_db ==
    "drug_prices", but matcher.py's fuzzy search can resolve a drug to
    reference_prices.json instead (both files use reference_type ==
    "advisory_benchmark" for drug entries), so this check keys off
    reference_type rather than source_db to actually catch those cases.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

DATA_DIR = Path(__file__).parent.parent / "data"

_DRUG_OVERCHARGE_MULTIPLIER = 3.0

_ROOM_WARD_KEYWORDS = ["room", "ward", "accommodation", "bilik", "wad"]
_CONSULTATION_KEYWORDS = ["consultation", "consult", "perundingan"]
_SST_KEYWORDS = ["sst", "service tax", "sales tax"]
_LENGTH_OF_STAY_KEYWORDS = ["length of stay"]
_GL_KEYWORDS = ["gl patient", "guarantee letter", " gl "]
_SURGICAL_TERMS = re.compile(
    r"\b(?:surg(?:ery|ical)|operat(?:ion|ive)|appendectom\w*|"
    r"laparoscop\w*|cholecystectom\w*|hernia repair|excision|"
    r"caesarean|cesarean|c.section|hysterectom\w*|tonsillectom\w*|"
    r"cataract|arthroscop\w*|"
    r"anaesth\w*|anesth\w*|pembedahan|bius)\b", re.I,
)
_INTRINSIC_CARE_TERMS = re.compile(
    r"\b(?:wound dressing|dressing luka|suture removal|removal of sutures|"
    r"buang jahitan|plaster(?: of paris)? cast|plaster cast application)\b", re.I,
)
_MOH_CHARGING_PROTOCOLS_URL = "https://hq.moh.gov.my/medicalprac/mcofee/"
_SCHEDULE_13_URL = (
    "https://hq.moh.gov.my/medicalprac/wp-content/uploads/2024/06/"
    "JADUAL-KETIGA-BELAS-P.U.-A-358-PERINTAH-KEMUDAHAN-DAN-JAGAAN-"
    "KESIHATAN-SWASTA-HOSPITAL-SWASTA-DAN-KEMUDAHAN-JAGAAN-"
    "KESIHATAN-SWASTA-LAIN-PINDAAN-2013-1.pdf"
)


def _load_json(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _text(item: dict) -> str:
    """Lowercased searchable text for an item (name + raw OCR line)."""
    parts = [item.get("item_name") or "", item.get("raw_text") or ""]
    return " ".join(parts).lower()


def _contains_any(haystack: str, needles: list) -> bool:
    """
    Word-boundary substring match (not naive `in`): several lab-panel
    component aliases are dangerously short 1-3 letter abbreviations
    (e.g. "Na" for sodium, "K" for potassium, "AST"/"ALT" liver enzymes),
    which collide with ordinary English words under plain substring
    matching -- "AST" is a substring of "waste", "Na" is a substring of
    "maintenance". \\b anchors reject those mid-word collisions while still
    matching the alias as a standalone token or multi-word phrase.
    """
    for needle in needles:
        if not needle:
            continue
        pattern = r"\b" + re.escape(needle.lower()) + r"\b"
        if re.search(pattern, haystack):
            return True
    return False


# ---------------------------------------------------------------------------
# Check 1: Schedule 13 / legal cap violation
# ---------------------------------------------------------------------------

def _check_legal_cap(item: dict) -> Optional[dict]:
    if item.get("status") == "context_needed":
        if item.get("total_price") is None:
            return None
        alternatives = item.get("alternatives") or []
        if not alternatives:
            return None
        ranges = "; ".join(
            f"{option['matched_name']}: RM{option['reference_min']:.2f}–RM{option['reference_max']:.2f}"
            for option in alternatives
        )
        return {
            "flag_type": "context_needed", "severity": "yellow",
            "message": (
                f"This consultation needs more context before a fee cap can be applied. "
                f"Possible specialist ranges are {ranges}. Confirm whether this was "
                "an initial or follow-up visit and whether the provider was a specialist or GP."
            ),
            "action": "Ask for the provider type, visit type, date and itemised per-visit fee.",
            "source": "PHFSA fee schedules (applicability not yet confirmed)",
            "tier": "advisory", "alternatives": alternatives,
        }
    if item.get("reference_type") != "legal_cap":
        return None
    # The 2026 Schedule 7 RM80 cap is for private GP *clinics*, not GP
    # services at a private hospital. It also began on 2 April 2026. The
    # current bill pipeline does not supply these verified contexts, so
    # abstain rather than applying the clinic cap to a hospital charge.
    if item.get("matched_id") == "consult_gp_first_private":
        if item.get("facility_type") != "gp_clinic":
            return None
        try:
            service_date = date.fromisoformat(item.get("service_date") or "")
        except ValueError:
            return None
        if service_date < date(2026, 4, 2):
            return None
    total = item.get("total_price")
    cap = item.get("reference_max")
    if total is None or cap is None:
        return None

    # Direct matcher callers may not carry the original bill row; the
    # matched reference label is the only available visit context there.
    name = item.get("item_name") or item.get("matched_name") or ""
    matched_id = item.get("matched_id") or ""
    facility = item.get("facility_type")
    context_issue = None
    if facility and facility not in {"private_hospital", "gp_clinic"}:
        context_issue = "the facility type does not match the cited private fee schedule"
    elif matched_id.startswith("consult_specialist_"):
        if facility == "gp_clinic":
            context_issue = "a private-clinic GP charge cannot use a hospital specialist cap"
        elif matched_id.endswith("followup_private") and not re.search(r"follow[\s-]?up|review|susulan", name, re.I):
            context_issue = "the bill does not confirm a follow-up visit"
        elif matched_id.endswith("first_private") and not re.search(r"initial|first|pertama", name, re.I):
            context_issue = "the bill does not confirm an initial visit"
    elif facility == "gp_clinic" and item.get("source_db") == "schedule13":
        context_issue = "Schedule 13 hospital fees do not apply to a GP clinic"
    elif not facility and item.get("item_name"):
        context_issue = "the facility type has not been confirmed"
    if not context_issue and re.search(r"after[\s-]?hours|emergency|out[\s-]?of[\s-]?hours|kecemasan", name, re.I):
        context_issue = "an after-hours or emergency visit may have a different applicable fee"

    quantity = item.get("quantity")
    unit_price = item.get("unit_price")
    if not context_issue and quantity is None:
        context_issue = "the number of billed services has not been confirmed"
    if not context_issue and quantity is not None and unit_price is not None:
        if abs(quantity * unit_price - total) > max(0.05 * total, 0.01):
            context_issue = "the quantity, unit price and total do not reconcile"

    verification = item.get("verification") or {}
    evidence = {
        "matched_name": item.get("matched_name"),
        "match_confidence": item.get("confidence"),
        "reference_max": cap,
        "verification_status": verification.get("status"),
        "source_url": verification.get("source_url") or None,
        "gazette_reference": verification.get("gazette_reference"),
        "clause_or_schedule": verification.get("clause_or_schedule"),
    }
    verified_source = (
        verification.get("tier") == "gazetted_law"
        and verification.get("status") == "verified"
        and bool(verification.get("source_url"))
        and bool(verification.get("gazette_reference"))
        and bool(verification.get("clause_or_schedule"))
    )

    # A bill line may represent several visits/procedures. Comparing the
    # aggregate line total to a per-service cap would create a false red flag.
    has_multiple_units = quantity is not None and quantity > 1
    aggregate_without_unit = has_multiple_units and unit_price is None
    billed = unit_price if has_multiple_units else total
    if not aggregate_without_unit and billed <= cap:
        return None

    if context_issue:
        return {
            "flag_type": "context_needed", "severity": "yellow",
            "message": f"Possible overcharge, but {context_issue}; confirm the applicable fee before comparing with RM{cap:.2f}.",
            "action": "Check the facility, provider, visit type and itemised unit price with the hospital.",
            "source": "Reference record (context not confirmed)", "tier": "advisory",
            **evidence,
        }

    # A shaky fuzzy match (confidence 70-85, status "low_confidence") is not
    # solid enough ground to tell a patient they have grounds to formally
    # dispute a "legal violation" -- e.g. "Pelvic Ultrasound" matching
    # "Detailed fetal ultrasound scan" at 78.79% is the wrong procedure
    # entirely, and its reference_max is meaningless for this charge.
    # Only status == "matched" (confidence > 85) earns the red flag; anything
    # weaker is downgraded to a cautious yellow advisory instead.
    if item.get("status") != "matched":
        return {
            "flag_type": "possible_overcharge",
            "severity": "yellow",
            "message": (
                "Possible overcharge — match confidence too low to confirm "
                "legal violation. Verify this item manually."
            ),
            "action": (
                "Manually check this item against PHFSA Schedule 13 before "
                "assuming it is a legal violation -- the automatic match to "
                "a reference procedure was not confident enough to rely on."
            ),
            "source": "Reference record (match unconfirmed)",
            "tier": "advisory",
            **evidence,
        }

    if not verified_source or aggregate_without_unit:
        if aggregate_without_unit:
            reason = "the bill shows multiple units but no reliable unit price"
        else:
            reason = "the matched fee reference has not been verified against a cited gazette"
        return {
            "flag_type": "possible_overcharge",
            "severity": "yellow",
            "message": f"Possible overcharge — {reason}. Verify the charge and applicable fee manually.",
            "action": "Ask the hospital for a per-service breakdown and check the applicable gazetted fee before disputing the charge.",
            "source": "Reference record (legal basis needs confirmation)",
            "tier": "advisory",
            **evidence,
        }

    return {
        "flag_type": "legal_cap_violation",
        "severity": "red",
        "message": (
            f"This charge of RM{billed:.2f} exceeds the legal maximum of "
            f"RM{cap:.2f} in the cited gazetted fee schedule. You have grounds to "
            f"formally dispute this charge."
        ),
        "action": (
            "Request a written explanation and bill correction from the "
            "hospital's billing department, citing the linked gazette. If "
            "unresolved, lodge a complaint with the Ministry of Health "
            "Medical Practice Division."
        ),
        "source": verification["gazette_reference"],
        "tier": "legal_violation",
        **evidence,
    }


# ---------------------------------------------------------------------------
# Check 2: PAC Tier 1 confirmed unbundling
# ---------------------------------------------------------------------------

def _bill_has_room_or_ward_charge(all_items: list) -> bool:
    return any(_contains_any(_text(it), _ROOM_WARD_KEYWORDS) for it in all_items)


def _check_pac_tier1(item: dict, all_items: list, bundling_rules: dict) -> Optional[dict]:
    tier1 = bundling_rules["rules"]["tier_1_pac_confirmed"]
    text = _text(item)

    for rule in tier1["items"]:
        aliases = [rule["item"]] + rule.get("aliases", [])
        if not (_contains_any(text, aliases) and _bill_has_room_or_ward_charge(all_items)):
            continue

        verification = rule.get("verification") or {}
        evidence = {
            "rule_id": rule.get("rule_id"),
            "verification_status": verification.get("status"),
            "source_url": verification.get("source_url") or None,
        }

        # A rule can carry a severity_override (see bundling_rules.json) when
        # its PAC Tier 1 sourcing turns out not to hold up under
        # verification -- e.g. bedsheets, which no located source actually
        # confirms as part of the PAC's officially stated findings. Such a
        # rule no longer earns the red "officially confirmed" flag; it drops
        # to the same yellow tier as other not-yet-confirmed unbundling
        # concerns, with a message that doesn't claim parliamentary backing.
        if rule.get("severity_override") == "medium":
            return {
                "flag_type": rule.get("flag_type_override", "unbundling_concern"),
                "severity": "yellow",
                "message": (
                    f"'{rule['item']}' was originally reported alongside PAC's "
                    "room-charge unbundling findings, but no primary source "
                    "confirms it as part of the PAC's officially stated Tier "
                    "1 findings -- worth querying with your hospital pending "
                    "source verification."
                ),
                "action": (
                    "Ask the hospital to confirm why this consumable is billed "
                    "separately from your daily room charge and whether an "
                    "adjustment is appropriate."
                ),
                "source": "Secondary reporting (primary record not verified)",
                "tier": "advisory",
                **evidence,
            }

        hansard_cited = "hansard.parlimen.gov.my" in (verification.get("source_url") or "")
        return {
            "flag_type": "unbundling_concern",
            "severity": "yellow",
            "message": (
                f"{rule['item']} was mentioned in a June 2026 parliamentary discussion "
                "of room-charge unbundling. This is worth querying with the hospital; "
                "the statement does not by itself establish an unlawful charge."
                if hansard_cited else
                f"{rule['item']} may be part of the room charge, but the primary "
                "parliamentary record has not been verified. Ask the hospital "
                "why it was billed separately."
            ),
            "action": (
                "Request an itemised explanation of the room charge and this "
                "separate item; ask whether an adjustment is appropriate."
            ),
            "source": (
                "Dewan Rakyat Hansard, 25 June 2026 (draft transcript)"
                if hansard_cited else "Secondary reporting (primary record not verified)"
            ),
            "tier": "advisory",
            **evidence,
        }
    return None


# ---------------------------------------------------------------------------
# Check 3: Bundling Tier 2-5
# ---------------------------------------------------------------------------

def _check_tier_items(item: dict, tier_key: str, bundling_rules: dict) -> Optional[dict]:
    """Generic scan against a flat tier["items"] list of
    {item, aliases, source[, flag_threshold_rm]}. Used for tiers 2 and 3."""
    tier = bundling_rules["rules"][tier_key]
    text = _text(item)

    for rule in tier["items"]:
        aliases = [rule["item"]] + rule.get("aliases", [])
        if not _contains_any(text, aliases):
            continue

        threshold = rule.get("flag_threshold_rm")
        if threshold is not None:
            price = item.get("unit_price")
            if price is None:
                price = item.get("total_price")
            if price is None or price <= threshold:
                continue

        source_verified = (rule.get("verification") or {}).get("status") == "verified"
        return {
            "flag_type": f"{tier_key}_unbundling",
            "severity": "yellow",
            "message": (
                tier["flag_message"] if source_verified else
                "This separately billed item may be worth querying, but the "
                "attribution for this rule has not been verified. Ask the "
                "hospital to explain what is included in the existing charges."
            ),
            "action": (
                "Ask the hospital to justify this separate charge and "
                "whether it should be folded into an existing room, "
                "nursing, or procedure fee."
            ),
            "source": rule["source"] if source_verified else "Source attribution pending review",
            "tier": "expert_documented" if source_verified else "advisory",
        }
    return None


def _check_lab_panels(item: dict, bundling_rules: dict) -> Optional[dict]:
    tier4 = bundling_rules["rules"]["tier_4_billing_standard"]
    text = _text(item)

    for rule in tier4["lab_panel_rules"]:
        if _contains_any(text, rule["components_that_should_not_be_billed_individually"]):
            return {
                "flag_type": "tier4_lab_panel_unbundling",
                "severity": "yellow",
                "message": tier4["flag_message"],
                "action": (
                    f"Ask the hospital why this appears separately from the "
                    f"{rule['panel']} panel charge."
                ),
                "source": rule["source"],
                "tier": "advisory",
            }
    return None


def _check_procedure_pairs(item: dict, all_items: list, bundling_rules: dict) -> Optional[dict]:
    tier4 = bundling_rules["rules"]["tier_4_billing_standard"]
    text = _text(item)

    for rule in tier4["procedure_pair_rules"]:
        aliases_a = rule.get("procedure_a_aliases")
        aliases_b = rule.get("procedure_b_aliases")
        if not aliases_a or not aliases_b:
            continue  # rules with no alias pairs (e.g. drug-dup, same-incision) -- not alias-matchable

        is_a = _contains_any(text, aliases_a)
        is_b = _contains_any(text, aliases_b)
        if not (is_a or is_b):
            continue

        other_aliases = aliases_b if is_a else aliases_a
        if any(other is not item and _contains_any(_text(other), other_aliases) for other in all_items):
            return {
                "flag_type": "tier4_procedure_pair_unbundling",
                "severity": "yellow",
                "message": rule["flag_message"],
                "action": "Ask the hospital why both related charges appear as separate line items.",
                "source": rule["source"],
                "tier": "advisory",
            }
    return None


def _check_tier5(item: dict, bundling_rules: dict) -> Optional[dict]:
    tier5 = bundling_rules["rules"]["tier_5_price_discrimination"]
    if not _contains_any(_text(item), _GL_KEYWORDS):
        return None

    rule = tier5["items"][0]
    return {
        "flag_type": "tier5_price_discrimination",
        "severity": "yellow",
        "message": tier5["flag_message"],
        "action": rule["advice"],
        "source": rule["source"],
        "tier": "advisory",
    }


def _check_bundling_tiers_2to5(item: dict, all_items: list, bundling_rules: dict) -> Optional[dict]:
    return (
        _check_tier_items(item, "tier_2_hansard_testimony", bundling_rules)
        or _check_tier_items(item, "tier_3_expert_documented", bundling_rules)
        or _check_lab_panels(item, bundling_rules)
        or _check_procedure_pairs(item, all_items, bundling_rules)
        or _check_tier5(item, bundling_rules)
    )


# ---------------------------------------------------------------------------
# Check 4: Drug overcharge
# ---------------------------------------------------------------------------

def _check_drug_overcharge(item: dict) -> Optional[dict]:
    if item.get("reference_type") != "advisory_benchmark":
        return None
    total = item.get("total_price")
    ref_max = item.get("reference_max")
    quantity = item.get("quantity")
    if total is None or ref_max is None or not quantity:
        return None

    threshold = ref_max * quantity * _DRUG_OVERCHARGE_MULTIPLIER
    if total <= threshold:
        return None

    per_unit = total / quantity
    multiplier = per_unit / ref_max if ref_max else 0.0

    return {
        "flag_type": "drug_overcharge",
        "severity": "yellow",
        "message": (
            f"This drug is priced at RM{per_unit:.2f}/unit. The MOH Medicine "
            f"Price Guide (MyPriMe) lists the reference price at "
            f"RM{ref_max:.2f}/unit. This is {multiplier:.1f}x the reference "
            f"price."
        ),
        "action": (
            "Ask the pharmacy or hospital to justify the markup, or request "
            "a generic-equivalent substitution. Also ask to see the hospital's "
            "price marking, or for medicines not displayed for sale its "
            "accessible selling-price list, and confirm the billed unit "
            "price, generic ingredient, strength and trade name under "
            "P.U. (A) 141/2025. This is separate from the MyPriMe benchmark."
        ),
        "source": "MyPriMe, MOH Pharmaceutical Services Programme",
        "tier": "advisory",
    }


def _check_surgical_context(item: dict, all_items: list) -> Optional[dict]:
    """Ask for operative context; line-item names alone cannot establish a breach."""
    surgical_items = [entry for entry in all_items if _SURGICAL_TERMS.search(_text(entry))]
    if len(surgical_items) < 2 or item is not surgical_items[0]:
        return None
    return {
        "flag_type": "surgical_context_needed",
        "severity": "yellow",
        "message": (
            "Advisory / Context Needed: This bill has multiple surgical or "
            "anaesthetic lines. Ask whether any lesser procedure shared the "
            "same incision on the same occasion (the Thirteenth Schedule's "
            "50% rule for other-than-intended procedures), or whether "
            "local anaesthesia was given by the operating practitioner "
            "(20% of the procedure fee or RM125, whichever is lower). "
            "The latter additional fee does not apply where local "
            "anaesthesia is routine. The bill alone cannot confirm these circumstances."
        ),
        "action": "Request the operative note and an explanation of the procedures, incisions and anaesthesia provider before comparing fees.",
        "source": "PHFSA Thirteenth Schedule (P.U. (A) 358/2013)",
        "source_url": _SCHEDULE_13_URL,
        "tier": "advisory",
    }


def _check_intrinsic_care_context(item: dict) -> Optional[dict]:
    if not _INTRINSIC_CARE_TERMS.search(_text(item)):
        return None
    return {
        "flag_type": "intrinsic_care_context_needed",
        "severity": "yellow",
        "message": (
            "Advisory / Context Needed: Ask whether this wound dressing, "
            "suture removal or plaster-cast application was performed "
            "separately, or was part of the primary procedure. MOH charging "
            "protocols allow exceptions depending on the clinical circumstances; "
            "the bill alone does not establish an improper charge."
        ),
        "action": "Ask the hospital which procedure this relates to and why it was billed separately; request the applicable MOH charging-protocol basis.",
        "source": "MOH Charging Protocols for Selected Medical Procedures",
        "source_url": _MOH_CHARGING_PROTOCOLS_URL,
        "tier": "advisory",
    }


# ---------------------------------------------------------------------------
# Check 5: SST exemption violation
# ---------------------------------------------------------------------------

def _check_sst(item: dict, all_items: list, sst_rules: dict) -> Optional[dict]:
    """
    Flag only a line that itself explicitly associates SST with a separately
    itemised consultation fee. A generic bill-wide SST line is not evidence
    that the consultation fee formed part of the taxable base.
    """
    text = _text(item)
    if not _contains_any(text, _SST_KEYWORDS):
        return None
    if not _contains_any(text, _CONSULTATION_KEYWORDS):
        return None

    return {
        "flag_type": "sst_consultation_query",
        "severity": "yellow",
        "message": (
            "This line appears to associate SST with a doctor's consultation "
            "fee. Under RMCD Service Tax Policy No. 5/2025 (Amendment No. 4), "
            "the consultation exemption depends on the fee being separately "
            "itemised from treatment charges on the same invoice. Ask the "
            "hospital to show the taxable base before assuming an error."
        ),
        "action": "Request an itemised tax calculation and clarification of whether the consultation fee was included in the SST base.",
        "source": "RMCD Service Tax Policy No. 5/2025 (Amendment No. 4), Item 1",
        "source_url": "https://mysst.customs.gov.my/service-tax-policy/",
        "tier": "advisory",
    }


# ---------------------------------------------------------------------------
# Check 6: Duplicate line item
# ---------------------------------------------------------------------------

def _check_duplicates(all_items: list) -> dict:
    """Returns {id(item): flag_dict} for every item in a same-matched_id,
    same-item_name, same-quantity duplicate group of size > 1.

    Grouping on matched_id alone is not enough: two textually different
    bill line items (e.g. "Specialist Consultation - Initial Visit" and
    "... - Follow-up") can fuzzy-match to the same reference entry when the
    matcher's confidence is low or the entries are similarly worded, even
    though they are legitimately two distinct real charges. Requiring the
    original item_name to also match keeps this check limited to genuine
    same-name repeats (e.g. Bill #3's double-billed "Full Blood Count
    (FBC)"), not different-named items that happen to share a reference
    entry.
    """
    groups: dict = {}
    for item in all_items:
        matched_id = item.get("matched_id")
        if not matched_id:
            continue
        name_key = (item.get("item_name") or "").strip().lower()
        if not name_key:
            continue
        groups.setdefault((matched_id, name_key), []).append(item)

    flags = {}
    for group in groups.values():
        if len(group) < 2:
            continue
        if len({g.get("quantity") for g in group}) > 1:
            continue  # quantities differ -- not a naive duplicate

        flag = {
            "flag_type": "duplicate_charge",
            "severity": "yellow",
            "message": (
                "This item appears more than once on your bill. Please "
                "verify both charges were for separate, distinct services."
            ),
            "action": (
                "Ask the hospital to confirm both charges relate to "
                "genuinely separate services, or request a refund for the "
                "duplicate."
            ),
            "source": "Line-item duplicate detection",
            "tier": "advisory",
        }
        for g in group:
            flags[id(g)] = flag
    return flags


# ---------------------------------------------------------------------------
# Check 7: Quantity vs. length-of-stay plausibility
# ---------------------------------------------------------------------------

def _extract_length_of_stay_days(all_items: list) -> Optional[int]:
    for item in all_items:
        if _contains_any(_text(item), _LENGTH_OF_STAY_KEYWORDS) and item.get("quantity"):
            return item["quantity"]
    return None


def _check_quantity_plausibility(item: dict, all_items: list) -> Optional[dict]:
    """
    Best-effort: see module docstring -- ocr.py discards "Length of Stay: N
    days" as a metadata line, so `all_items` will rarely carry that signal
    in the current pipeline.
    """
    if not _contains_any(_text(item), _ROOM_WARD_KEYWORDS):
        return None
    quantity = item.get("quantity")
    if not quantity:
        return None

    days = _extract_length_of_stay_days(all_items)
    if days is None or quantity <= days:
        return None

    return {
        "flag_type": "quantity_plausibility",
        "severity": "yellow",
        "message": (
            f"The quantity billed ({quantity}) exceeds your recorded length "
            f"of stay ({days} days)."
        ),
        "action": "Ask the hospital to explain the discrepancy between the billed quantity and your length of stay.",
        "source": "Bill self-consistency check",
        "tier": "advisory",
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def flag_bill(matched_items: list) -> dict:
    """
    Run all checks against every item in a matcher.py-matched bill.

    Returns:
      {
        "flagged_items": list,  # original items + "flags": [flag, ...]
        "clean_items":   list,  # items with no flags (still has "flags": [])
        "summary": {
          "total_items": int,
          "total_flags": int,
          "red_flags": int,
          "yellow_flags": int,
          "unrecognised_items": int,
        },
      }
    """
    bundling_rules = _load_json("bundling_rules.json")
    sst_rules = _load_json("sst_rules.json")
    # Zero-price rows describe included services, not separately billed
    # charges. Keep them visible, but don't let them trigger unbundling or
    # make a paid nursing/room item look like a separately billed pair.
    chargeable_items = [item for item in matched_items if item.get("total_price") != 0]
    duplicate_flags = _check_duplicates(chargeable_items)

    flagged_items = []
    clean_items = []
    total_flags = 0
    red_flags = 0
    yellow_flags = 0
    unrecognised_items = 0

    for item in matched_items:
        if item.get("status") == "unrecognised":
            unrecognised_items += 1

        if item.get("total_price") == 0:
            checks = []
        else:
            checks = [
                _check_legal_cap(item),
                _check_pac_tier1(item, chargeable_items, bundling_rules),
                _check_bundling_tiers_2to5(item, chargeable_items, bundling_rules),
                _check_drug_overcharge(item),
                _check_surgical_context(item, chargeable_items),
                _check_intrinsic_care_context(item),
                _check_sst(item, chargeable_items, sst_rules),
                duplicate_flags.get(id(item)),
                _check_quantity_plausibility(item, chargeable_items),
            ]
        item_flags = [flag for flag in checks if flag]

        merged = dict(item)
        merged["flags"] = item_flags

        if item_flags:
            flagged_items.append(merged)
            total_flags += len(item_flags)
            red_flags += sum(1 for f in item_flags if f["severity"] == "red")
            yellow_flags += sum(1 for f in item_flags if f["severity"] == "yellow")
        else:
            clean_items.append(merged)

    return {
        "flagged_items": flagged_items,
        "clean_items": clean_items,
        "summary": {
            "total_items": len(matched_items),
            "total_flags": total_flags,
            "red_flags": red_flags,
            "yellow_flags": yellow_flags,
            "unrecognised_items": unrecognised_items,
        },
    }
