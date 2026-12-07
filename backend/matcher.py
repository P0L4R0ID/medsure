"""
matcher.py -- Fuzzy-match OCR'd bill line items against Malaysian medical
fee reference databases.

Candidates from all indexed databases are ranked together. A high string
score alone is not enough to assign a legal cap to a vague bill label.

  1. extracted_schedule13_enriched.json -- Schedule 13 legal fee caps
                                            (2,174 procedures, English names
                                            + aliases via translation)
  2. drug_prices.json                   -- MyPriMe drug advisory benchmarks
                                            (54 drugs)
  3. reference_prices.json              -- General category advisory/market
                                            benchmarks (17 categories)
"""

import json
import re
import sys
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz, process, utils

DATA_DIR = Path(__file__).parent.parent / "data"

_HIGH_CONFIDENCE = 85  # > this -> "matched"
_LOW_CONFIDENCE = 70   # >= this (and <= high) -> "low_confidence"; below -> "unrecognised"


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


# ---------------------------------------------------------------------------
# Database loaders -- each normalises its source JSON into a common schema:
#   {id, name, aliases, reference_min, reference_max, reference_type, source_db}
# ---------------------------------------------------------------------------

def _load_schedule13() -> list:
    """
    Schedule 13 entries have no "id" field -- only procedure names and fee
    columns. We synthesize the id and use fee_min/fee_max as the reference
    range (falling back to the specialist fee columns when fee_min/fee_max
    are absent).

    Loads the *enriched* file (translated + manually curated), matching on
    procedure_name_en / aliases rather than the original Malay
    procedure_name_ms, so English-language OCR'd bill text can match
    directly. Falls back to the Malay name only if no English translation
    is present for a given row.
    """
    path = DATA_DIR / "extracted_schedule13_enriched.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for i, item in enumerate(raw["data"]):
        name = item.get("procedure_name_en") or item.get("procedure_name_ms")
        if not name:
            continue

        fee_candidates = [
            v for v in (
                item.get("fee_min"), item.get("fee_max"),
                item.get("pakar_bedah_fee"), item.get("pakar_anestesia_fee"),
            )
            if v is not None
        ]
        ref_min = item.get("fee_min")
        if ref_min is None:
            ref_min = min(fee_candidates) if fee_candidates else None
        ref_max = item.get("fee_max")
        if ref_max is None:
            ref_max = max(fee_candidates) if fee_candidates else None

        entries.append({
            "id":              f"schedule13_{i}",
            "name":            name,
            "aliases":         item.get("aliases") or [],
            "reference_min":   ref_min,
            "reference_max":   ref_max,
            "reference_type":  "legal_cap",
            "source_db":       "schedule13",
            "verification":    item.get("verification"),
        })
    return entries


def _load_drug_prices() -> list:
    path = DATA_DIR / "drug_prices.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for item in raw["items"]:
        name = item.get("drug_name")
        if not name:
            continue
        entries.append({
            "id":              f"drug_{_slugify(name)}",
            "name":            name,
            "aliases":         item.get("aliases") or [],
            "reference_min":   item.get("price_per_unit_min"),
            "reference_max":   item.get("price_per_unit_max"),
            "reference_type":  item.get("reference_type", "advisory_benchmark"),
            "source_db":       "drug_prices",
            "verification":    item.get("verification"),
        })
    return entries


def _load_reference_prices() -> list:
    path = DATA_DIR / "reference_prices.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for item in raw["items"]:
        name = item.get("name")
        if not name:
            continue
        entries.append({
            "id":              item.get("id") or f"reference_{_slugify(name)}",
            "name":            name,
            "aliases":         item.get("aliases") or [],
            "reference_min":   item.get("reference_min"),
            "reference_max":   item.get("reference_max"),
            "reference_type":  item.get("reference_type", "market_range"),
            "source_db":       "reference_prices",
            "verification":    item.get("verification"),
        })
    return entries


_DB_LOADERS = [
    ("schedule13",       _load_schedule13),
    ("drug_prices",      _load_drug_prices),
    ("reference_prices", _load_reference_prices),
]

_databases: Optional[list] = None  # lazy-loaded, cached at module scope


def _build_choice_index(entries: list):
    """
    Build parallel (choice_text, owner_index) lists so every "name" AND every
    alias is a separately searchable string that maps back to its entry.
    """
    choices = []
    owner = []
    for idx, entry in enumerate(entries):
        for label in [entry["name"], *entry["aliases"]]:
            normalized = _normalize_dosage(label)
            if normalized and normalized.casefold() not in _GENERIC_LABELS:
                choices.append(normalized)
                owner.append(idx)
    return choices, owner


def _get_databases() -> list:
    """Load and cache all three databases as (source_name, entries, choices, owner)."""
    global _databases
    if _databases is None:
        _databases = []
        for source_name, loader in _DB_LOADERS:
            entries = loader()
            choices, owner = _build_choice_index(entries)
            _databases.append((source_name, entries, choices, owner))
    return _databases


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def _empty_match() -> dict:
    return {
        "matched_id":      None,
        "matched_name":    None,
        "source_db":       None,
        "confidence":      0.0,
        "reference_max":   None,
        "reference_min":   None,
        "reference_type":  None,
        "status":          "unrecognised",
        "verification":    None,
    }


def _to_match_dict(entry: dict, source_name: str, score: float, status: str) -> dict:
    return {
        "matched_id":      entry["id"],
        "matched_name":    entry["name"],
        "source_db":       source_name,
        "confidence":      round(float(score), 2),
        "reference_max":   entry["reference_max"],
        "reference_min":   entry["reference_min"],
        "reference_type":  entry["reference_type"],
        "status":          status,
        "verification":    entry.get("verification"),
    }


_PAREN_RE = re.compile(r"\(.*?\)")
_QTY_SUFFIX_RE = re.compile(r"\s[×x]\s.*")


_FOLLOWUP_SUFFIX_RE = re.compile(r"follow[\s-]?up|review", re.IGNORECASE)
_DOSAGE_UNIT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg|mcg|g|ml)\b", re.IGNORECASE)
_TRAILING_FORM_RE = re.compile(r"\s+(?:tablets?|tabs?|capsules?|caps?)$", re.IGNORECASE)
_GENERIC_LABELS = {
    "antibiotic", "medication", "medications", "medicine", "drug",
    "injection", "consultation", "consult", "laboratory test", "lab test",
    "ward", "consumables", "follow-up", "follow up", "review",
}


def _normalize_dosage(text: str) -> str:
    """Treat a dosage form suffix as formatting, not a different medicine."""
    text = _DOSAGE_UNIT_RE.sub(lambda match: f"{match[1]}{match[2].lower()}", text)
    return _TRAILING_FORM_RE.sub("", re.sub(r"\s+", " ", text).strip())


def normalize_query(item_name: str) -> str:
    """
    Strip trailing modifiers that dilute fuzzy-match confidence but aren't
    part of the actual procedure name, e.g.
    "Specialist Consultation (Cardiology) - Initial Visit" ->
    "Specialist Consultation":

      1. Parenthetical asides: "(Cardiology)", "(FBC)", "(6%)"
      2. Generic visit-type suffixes after " - ": "- Initial Visit" (the
         default/baseline visit type -- dropping it still correctly matches
         the base "specialist consultation" reference entry)
      3. Quantity suffixes after " x "/" × ": "x 100", "× 2 bags"

    Follow-up/review suffixes ("- Follow-up", "- Review") are deliberately
    NOT stripped, unlike other visit-type suffixes: a follow-up consultation
    has its own, lower legal fee cap than an initial visit. Discarding
    "Follow-up" made both visit types normalize to the identical string,
    which (a) always matched the initial-visit reference entry regardless of
    which one was actually billed, silently comparing follow-up charges
    against the wrong (higher) cap, and (b) gave both items the same
    matched_id, which made flagging.py's duplicate-charge check think two
    genuinely different real visits were the same charge billed twice.
    """
    # Most parentheticals are incidental specialties or abbreviations, but
    # a parenthetical visit type or GP marker changes the applicable schedule.
    def keep_context(match: re.Match) -> str:
        content = match.group()[1:-1]
        if _FOLLOWUP_SUFFIX_RE.search(content) or is_gp_item(content):
            return f" {content}"
        return ""

    text = _PAREN_RE.sub(keep_context, item_name)

    if " - " in text:
        prefix, _, suffix = text.partition(" - ")
        text = f"{prefix} {suffix}" if _FOLLOWUP_SUFFIX_RE.search(suffix) else prefix

    text = _QTY_SUFFIX_RE.sub("", text)
    return _normalize_dosage(text)


_GP_RE = re.compile(
    r"\b(?:gp(?:\s+clinic)?|general\s+practitioner|general\s+practice|"
    r"klinik\s+am|klinik\s+perubatan|doktor\s+am)\b", re.IGNORECASE,
)


def is_gp_item(normalized_query: str) -> bool:
    """
    True if the (already-normalized) query names a GP/general-practice item.
    Private-clinic GP fees use their own schedule, not the private-hospital
    specialist cap. Without this guard, a bare "GP Consultation" can inherit
    a Schedule 13 specialist tier that does not apply to that setting.
    """
    return bool(_GP_RE.search(normalized_query))


def _ambiguous_consultation(query: str) -> bool:
    """Generic consultation/examination has no defensible single visit cap."""
    lowered = query.casefold()
    return (
        "consultation" in lowered and "examination" in lowered
        and not re.search(r"\b(?:initial|first|follow[\s-]?up|review|gp|specialist|pakar)\b", lowered)
    )


def _consultation_context_needed() -> dict:
    reference_entries = _load_reference_prices()
    ids = {"consult_specialist_first_private", "consult_specialist_followup_private"}
    alternatives = [
        {"matched_id": entry["id"], "matched_name": entry["name"],
         "reference_min": entry["reference_min"], "reference_max": entry["reference_max"],
         "source_db": entry["source_db"]}
        for entry in reference_entries if entry["id"] in ids
    ]
    result = _empty_match()
    result.update(status="context_needed", alternatives=alternatives)
    return result


def _candidate_rank(candidate: tuple, query: str) -> tuple:
    score, source_name, entry, label = candidate
    verification = entry.get("verification") or {}
    verified = verification.get("status") == "verified"
    # Prefer an exact, verified record to an equally scored unverified alias.
    # Source order only breaks ties after score, evidence and label specificity.
    source_priority = {"schedule13": 2, "drug_prices": 1, "reference_prices": 0}
    return (score, verified, label.casefold() == query.casefold(),
            source_priority[source_name])


def match_item(item_name: str) -> dict:
    """
    Fuzzy-match a bill line against all indexed reference databases.

    The item_name is normalized (see normalize_query()) before matching so
    that trailing modifiers -- specialty asides, visit-type suffixes,
    quantity suffixes -- don't dilute the fuzzy-match score against a
    reference procedure name. The original item_name is untouched in the
    caller's data; only the matching step uses the normalized form.

    If the normalized query names a GP/general-practice item (see
    is_gp_item()), Schedule 13 is skipped entirely and matching starts from
    drug_prices/reference_prices -- private-clinic GP fees have a separate
    schedule from private-hospital specialist fees.

    Rank the top candidates across all sources; never turn a vague category
    into a specific product or legal cap merely because an alias is identical.
    """
    if not item_name or not item_name.strip():
        return _empty_match()

    query = normalize_query(item_name) or item_name
    if query.casefold() in _GENERIC_LABELS:
        return _empty_match()
    if _ambiguous_consultation(query):
        return _consultation_context_needed()
    skip_schedule13 = is_gp_item(query)

    candidates = []

    for source_name, entries, choices, choice_to_entry in _get_databases():
        if source_name == "schedule13" and skip_schedule13:
            continue
        if not choices:
            continue

        # token_sort_ratio (not WRatio) is deliberate: WRatio's partial-ratio
        # component treats a short query as a substring to hunt for inside
        # much longer choices, which produces spurious high scores when
        # matching short English item names against long, unrelated Malay
        # Schedule 13 phrases (e.g. any phrase containing "sinar-X" scores
        # ~85 against "Chest X-Ray" purely by coincidental character overlap).
        for label, score, choice_idx in process.extract(
            query, choices, scorer=fuzz.token_sort_ratio,
            processor=utils.default_process, limit=20,
        ):
            entry = entries[choice_to_entry[choice_idx]]
            if skip_schedule13 and entry["reference_type"] == "legal_cap" and entry["id"] != "consult_gp_first_private":
                continue
            candidates.append((score, source_name, entry, label))

    if not candidates:
        return _empty_match()

    score, source_name, entry, _ = max(candidates, key=lambda candidate: _candidate_rank(candidate, query))
    if score > _HIGH_CONFIDENCE:
        return _to_match_dict(entry, source_name, score, "matched")
    if score >= _LOW_CONFIDENCE:
        return _to_match_dict(entry, source_name, score, "low_confidence")

    return _empty_match()


def match_bill(line_items: list) -> list:
    """
    Run match_item() on every OCR'd line item's item_name and merge the
    match result into the original line item dict.

    Unrecognised items are never dropped -- they pass through unchanged
    plus a status of "unrecognised".
    """
    results = []
    for item in line_items:
        match = match_item(item.get("item_name") or "")
        merged = dict(item)
        merged.update(match)
        results.append(merged)
    return results


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "Full Blood Count"
    print(json.dumps(match_item(query), indent=2, ensure_ascii=False))
