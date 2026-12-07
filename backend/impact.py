"""Conservative, item-level bill impact arithmetic. No advisory amount is a refund."""

from decimal import Decimal, InvalidOperation


def _money(value):
    try:
        amount = Decimal(str(value))
        return amount if amount.is_finite() and amount >= 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def build_impact(flagged_report: dict) -> dict:
    cap_items = []
    advisory_items = []
    for item in flagged_report.get("flagged_items", []):
        billed = _money(item.get("total_price"))
        if billed is None:
            continue
        legal = next((flag for flag in item.get("flags", [])
                      if flag.get("flag_type") == "legal_cap_violation"
                      and flag.get("severity") == "red"
                      and flag.get("verification_status") == "verified"
                      and flag.get("source_url")), None)
        if legal:
            cap = _money(legal.get("reference_max"))
            quantity = item.get("quantity") or 1
            unit = _money(item.get("unit_price"))
            # Do not turn an inconsistent multi-unit row into an RM claim.
            if cap is not None and (quantity == 1 or
                                    (unit is not None and abs(unit * quantity - billed) <= Decimal("0.01"))):
                allowed = cap * quantity
                excess = billed - allowed
                if excess > 0:
                    name = item.get("item_name") or "Unknown item"
                    visit = "follow-up" if "follow-up" in name.lower() else "initial" if "initial" in name.lower() else None
                    assumptions = ["same_service", "quantity"]
                    if visit:
                        assumptions += ["visit_type", "ordinary_hours", "no_home_visit"]
                    cap_items.append({
                        "item_name": name, "billed_rm": float(billed),
                        "verified_cap_rm": float(allowed), "quantity": quantity,
                        "potential_excess_rm": float(excess), "visit_type": visit,
                        "assumption_codes": assumptions,
                        "source": legal.get("source"), "source_url": legal["source_url"],
                        "clause_or_schedule": legal.get("clause_or_schedule"),
                    })
                    continue
        if any(flag.get("severity") == "yellow" for flag in item.get("flags", [])):
            advisory_items.append({
                "item_name": item.get("item_name") or "Unknown item",
                "billed_rm": float(billed),
                "flag_types": [flag.get("flag_type") for flag in item["flags"]
                               if flag.get("severity") == "yellow"],
            })
    return {
        "potential_excess_rm": float(sum((Decimal(str(i["potential_excess_rm"])) for i in cap_items), Decimal(0))),
        "potential_excess_items": cap_items,
        "advisory_amount_rm": float(sum((Decimal(str(i["billed_rm"])) for i in advisory_items), Decimal(0))),
        "advisory_items": advisory_items,
    }
