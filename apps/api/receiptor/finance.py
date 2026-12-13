import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .evidence import (
    ITEM,
    LABELS,
    TAX_LABEL,
    critical_candidates,
    good_line,
    match_fields,
    parse_amount,
    same,
    simplify,
    source_money_currency,
    source_payment_kind,
    source_payment_state,
    tax_entries,
)
from .schema import CORE, MONEY, Extraction, exponent, number


def units(code: str) -> Decimal:
    places = exponent(code)
    if places is None:
        raise ValueError("Unsupported currency")
    return Decimal(1).scaleb(-places)


def rounded(amount: Decimal, code: str) -> str:
    return format(amount.quantize(units(code), rounding=ROUND_HALF_UP), "f")


TAX_SCHEMA = 1
GST_TYPES = {"cgst", "sgst", "utgst", "igst"}
VALID_GST_GROUPS = (set(), {"cgst", "sgst"}, {"cgst", "utgst"}, {"igst"})
ADJUSTMENTS = ("tip", "service_charge", "shipping", "rounding")


def distinct_tax_rows(left: dict, right: dict) -> bool:
    a, b = left.get("source_region"), right.get("source_region")
    return bool(a and b and (left["page"] != right["page"] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]))


def tax_summary(fields: dict, metadata: dict, minor: Decimal | None) -> dict:
    printed_field = fields.get("tax", {})
    printed = number(printed_field.get("value"))
    components = metadata.get("tax_components", [])
    accepted = [part for part in components if part.get("status", "supported") in ("supported", "confirmed")]
    known = accepted
    groups = defaultdict(list)
    for part in known:
        groups[part["label"], number(part.get("rate"))].append(part)
    gst = {part["label"] for part in components} & GST_TYPES
    invalid_amount = any(
        (amount := number(part.get("amount"))) is None or (minor and amount % minor) for part in known
    )
    conflicting_keys = {
        key
        for key, parts in groups.items()
        if any(
            number(part["amount"]) != number(other["amount"])
            and "confirmed" not in (part.get("status"), other.get("status"))
            and not distinct_tax_rows(part, other)
            for i, part in enumerate(parts)
            for other in parts[:i]
        )
    }
    labels_conflict = bool(conflicting_keys)
    total = number(fields.get("total", {}).get("value"))
    too_large = (
        metadata.get("tax_inclusion") == "inclusive"
        and total is not None
        and (
            printed is not None
            and abs(printed) > abs(total)
            or any(
                abs(amount) > abs(total)
                for part in known
                if (amount := number(part.get("amount"))) is not None
            )
        )
    )
    incomplete = gst not in VALID_GST_GROUPS or len(accepted) != len(components)
    parts_conflict = invalid_amount or labels_conflict
    disputed_source = any(part.get("status") == "conflict" for part in components)
    can_sum = bool(known) and not incomplete and not parts_conflict
    derived = sum((number(part["amount"]) for part in known), Decimal(0)) if can_sum else None
    gst_only = (
        sum((number(part["amount"]) for part in known if part["label"] in (GST_TYPES | {"gst"})), Decimal(0))
        if can_sum
        else None
    )
    aggregate_type = metadata.get("printed_tax_type")
    scope = metadata.get("printed_tax_scope", "all")
    scoped_subtotal = (
        printed is not None
        and scope == "gst"
        and any(part["label"] not in GST_TYPES | {"gst"} for part in components)
    )
    comparison = gst_only if scoped_subtotal else derived
    mismatch = printed is not None and derived is not None and printed not in (derived, comparison)
    conflict = (
        parts_conflict
        or mismatch
        or disputed_source
        or too_large
        or printed_field.get("status") == "conflict"
    )
    if conflict:
        status = "conflict"
    elif incomplete:
        status = "partial"
    elif printed is not None or derived is not None:
        status = (
            "confirmed"
            if printed_field.get("status") == "confirmed"
            or any(part.get("status") == "confirmed" for part in known)
            else "supported"
        )
    else:
        status = "unknown"
    # A single VAT/GST/sales-tax row can describe the tax type and the printed amount.
    # After a correction, retain the original amount in history and use the reviewed component.
    same_claim = (
        len(known) == 1
        and known[0].get("also_component")
        and (
            known[0].get("evidence_ref") == printed_field.get("evidence_ref")
            or known[0].get("original_evidence_ref") == printed_field.get("evidence_ref")
        )
    )
    if same_claim and not parts_conflict and known[0].get("status") == "confirmed":
        mismatch = False
        status = "confirmed"
    effective = None
    effective_source = None
    if status == "partial" and printed is not None and not scoped_subtotal:
        effective = printed
        effective_source = "reviewed" if printed_field.get("status") == "confirmed" else "printed"
    elif status in ("supported", "confirmed"):
        if scoped_subtotal or same_claim and status == "confirmed" or printed is None:
            effective = derived
            effective_source = "reviewed" if status == "confirmed" else "derived"
        else:
            effective = printed
            effective_source = "reviewed" if printed_field.get("status") == "confirmed" else "printed"

    def display(amount):
        return format(amount, "f") if amount is not None else None

    # A type-only view of one standalone row is not a second, independently derived total.
    reported_derived = derived if not same_claim else None
    return {
        "status": status,
        "printed": metadata.get("printed_tax_claim", display(printed)),
        "reviewed": display(printed) if printed_field.get("status") == "confirmed" else None,
        "printed_type": aggregate_type,
        "printed_scope": scope,
        "derived": display(reported_derived),
        "effective": display(effective),
        "effective_source": effective_source,
        "components": [
            {
                **part,
                "status": "conflict",
                "confidence": "low",
            }
            if (part["label"], number(part.get("rate"))) in conflicting_keys
            or (too_large and (amount := number(part.get("amount"))) is not None and abs(amount) > abs(total))
            else part
            for part in components
        ],
        "mismatch": mismatch,
        "conflicting_components": parts_conflict,
    }


def payment_classification(metadata):
    return {**metadata.get("source_payment", {}), **metadata.get("payment_review", {})}


def payment_conflicts(metadata):
    source = metadata.get("source_payment", {})
    review = metadata.get("payment_review", {})
    return [
        field
        for field in ("direction", "status")
        if source.get(field) and review.get(field) not in (None, "unknown", source[field])
    ]


def merchant_payment(metadata):
    review = payment_classification(metadata)
    return (
        metadata.get("document_kind") == "payment"
        and not payment_conflicts(metadata)
        and metadata.get("total_kind") == "paid"
        and (review.get("direction"), review.get("status"), review.get("purpose"))
        == ("outgoing", "successful", "merchant_expense")
    )


def finance(fields: dict, metadata: dict) -> dict:
    amounts = {field: number(fields.get(field, {}).get("value")) for field in MONEY}
    total, subtotal = (amounts[key] for key in ("total", "subtotal"))
    currency = fields.get("currency", {}).get("value")
    minor = units(currency) if currency else None
    tax = tax_summary(fields, metadata, minor)
    flags = []
    result = {
        "arithmetic": "unavailable",
        "expected": None,
        "flags": flags,
        "tax_summary": tax,
        "equation": [],
        "tax_treatment": metadata.get("tax_inclusion", "unknown"),
        "tax_treatment_source": "printed"
        if metadata.get("tax_inclusion") in ("inclusive", "exclusive")
        else None,
    }
    if tax["mismatch"] or tax["conflicting_components"]:
        flags.append("TAX_COMPONENT_MISMATCH")
        result["arithmetic"] = "fail"
    for key in CORE:
        field = fields.get(key, {})
        if field.get("status") == "conflict":
            flags.append(f"CONFLICT_{key.upper()}")
        elif field.get("value") is None:
            flags.append(f"MISSING_{key.upper()}")
        elif field.get("status") not in ("confirmed", "supported"):
            flags.append(f"UNVERIFIED_{key.upper()}")
    if metadata["document_kind"] == "payment":
        payment = payment_classification(metadata)
        direction, status = payment.get("direction", "unknown"), payment.get("status", "unknown")
        if direction == "unknown":
            flags.append("PAYMENT_DIRECTION_REVIEW")
        if status == "unknown":
            flags.append("PAYMENT_STATUS_REVIEW")
        flags.extend(f"PAYMENT_{field.upper()}_CONFLICT" for field in payment_conflicts(metadata))
        if direction == "incoming" and payment.get("purpose") == "merchant_expense":
            flags.append("PAYMENT_PURPOSE_CONFLICT")
        if total is not None and metadata["total_kind"] != "paid":
            flags.append("TOTAL_SEMANTICS_REVIEW")
        if total is not None and total <= 0:
            flags.append("PAYMENT_AMOUNT_REVIEW")
        if total is not None and minor and total % minor:
            flags.append("INVALID_MINOR_UNIT")
        if (
            direction == "outgoing"
            and status == "successful"
            and payment.get("purpose", "unknown") == "unknown"
        ):
            flags.append("PAYMENT_PURPOSE_REVIEW")
        result["arithmetic"] = "not_applicable"
        return result
    if any(
        fields.get(key, {}).get("status") != "confirmed" for key in metadata.get("unreadable_adjustments", [])
    ):
        flags.append("UNREADABLE_ADJUSTMENT")
    if any(fields.get(key, {}).get("status") == "conflict" for key in ("subtotal", "discount", *ADJUSTMENTS)):
        flags.append("CONFLICT_BREAKDOWN")
    if metadata["document_kind"] not in ("receipt", "invoice", "refund"):
        flags.append("DOCUMENT_KIND_REVIEW")
    if metadata["total_kind"] not in ("total", "unknown") or metadata["total_kind"] == "unknown" and total:
        flags.append("TOTAL_SEMANTICS_REVIEW")
    if minor and any(amount is not None and amount % minor for amount in amounts.values()):
        flags.append("INVALID_MINOR_UNIT")
    if total is not None and total < 0 and not metadata.get("refund_evidence"):
        flags.append("REFUND_NEEDS_EVIDENCE")
    if total is not None and total >= 0 and metadata["document_kind"] == "refund":
        flags.append("REFUND_DIRECTION_REVIEW")
    if total is None or minor is None:
        return result

    items = metadata.get("line_items", [])
    if metadata.get("line_math_conflict"):
        flags.append("LINE_ITEM_MISMATCH")
        result["arithmetic"] = "fail"
    for item in items:
        qty, price, amount = (number(item[key]) for key in ("quantity", "unit_price", "amount"))
        if qty is not None and price is not None and amount is not None and abs(qty * price - amount) > minor:
            if "LINE_ITEM_MISMATCH" not in flags:
                flags.append("LINE_ITEM_MISMATCH")
            result["arithmetic"] = "fail"
            break
    if not complete_breakdown(fields, metadata) or metadata["document_kind"] == "refund":
        return result
    if subtotal is None and items and metadata["line_basis"] in ("net", "gross"):
        line_amounts = [number(item["amount"]) for item in items]
        if all(amount is not None for amount in line_amounts):
            subtotal = sum(line_amounts, Decimal(0))
    if subtotal is None:
        return result
    effective_tax = number(tax["effective"])
    treatment = result["tax_treatment"]
    if tax["mismatch"] or tax["conflicting_components"]:
        return result
    discount = discount_application(fields, metadata)
    if amounts["discount"] and discount == "unknown":
        return result
    adjustments = {
        key: amounts[key]
        for key in ADJUSTMENTS
        if amounts[key] is not None
        and not re.search(
            r"\b(?:included|already applied)\b", simplify(fields.get(key, {}).get("quote") or "")
        )
    }
    if discount == "subtract" and amounts["discount"] is not None:
        adjustments = {"discount": -abs(amounts["discount"]), **adjustments}
    net = subtotal + sum(adjustments.values(), Decimal(0))
    if treatment == "unknown" and effective_tax:
        inclusive_difference = abs(net - total)
        exclusive_difference = abs(net + effective_tax - total)
        tolerance = 0 if 0 in (inclusive_difference, exclusive_difference) else minor
        inclusive_matches = inclusive_difference <= tolerance
        exclusive_matches = exclusive_difference <= tolerance
        if inclusive_matches != exclusive_matches:
            treatment = "inclusive" if inclusive_matches else "exclusive"
            result.update(tax_treatment=treatment, tax_treatment_source="arithmetic")
        elif not inclusive_matches:
            flags.append("TOTAL_MISMATCH")
            result["arithmetic"] = "fail"
            return result
        else:
            return result
    basis = metadata.get("subtotal_basis", "unknown")
    add_tax = basis == "net" or basis == "unknown" and treatment == "exclusive"
    if effective_tax is None and (add_tax or treatment != "inclusive" and basis != "gross"):
        return result
    if (
        items
        and all(number(item["amount"]) is not None for item in items)
        and metadata["line_basis"] in ("net", "gross")
        and abs(sum((number(item["amount"]) for item in items), Decimal(0)) - subtotal) > minor
    ):
        flags.append("LINE_SUM_MISMATCH")
    terms = {"subtotal": subtotal, **adjustments}
    if add_tax and effective_tax is not None:
        terms["tax"] = effective_tax
    expected = sum(terms.values(), Decimal(0))
    if abs(expected - total) > minor:
        flags.append("TOTAL_MISMATCH")
    result.update(
        arithmetic="fail" if any("MISMATCH" in flag for flag in flags) else "pass",
        expected=rounded(expected, currency),
        equation=[{"key": key, "amount": rounded(amount, currency)} for key, amount in terms.items()],
    )
    return result


def discount_application(fields: dict, metadata: dict) -> str:
    field = fields.get("discount", {})
    quote = simplify(field.get("quote") or "")
    subtotal = simplify(fields.get("subtotal", {}).get("quote") or "")
    if re.search(r"\b(?:included|already applied|after discount)\b", quote) or re.search(
        r"\b(?:after discount|discount included|net of discount)\b", subtotal
    ):
        return "already_applied"
    if field.get("status") in ("supported", "confirmed") and field.get("value") is not None:
        return "subtract"
    return metadata.get("discount_application", "unknown")


def source_treatment(good: list[dict]) -> str:
    values = set()
    for line in good:
        text = simplify(line["text"])
        if "税込" in text:
            values.add("inclusive")
        if re.search(r"\b(?:tax|taxes|gst|vat|tva|iva|cgst|sgst|igst|utgst)\b", text):
            if re.search(r"\b(?:inclusive|included|includes|including|incl\.?|incluse|comprise)\b", text):
                values.add("inclusive")
            if re.search(r"\b(?:exclusive|excluded|excluding|excl\.?|before tax)\b", text):
                values.add("exclusive")
    if any(re.search(r"^total ttc\b", simplify(line["text"])) for line in good):
        values.add("inclusive")
    return next(iter(values)) if len(values) == 1 else "unknown"


def supported_metadata(extracted: Extraction, fields: dict, lines: list[dict]) -> dict:
    good = [line for line in lines if good_line(line)]
    refund = any(simplify(line["text"]).startswith(("refund total", "credit note")) for line in good)
    # Conflicting source document type remains out of spend even if the model claims receipt.
    kind = source_payment_kind(good) or extracted.document_kind
    if kind == "payment":
        return {
            "tax_schema": TAX_SCHEMA,
            "document_kind": kind,
            "source_payment": source_payment_state(good),
            "total_kind": "paid" if fields["total"]["status"] == "supported" else extracted.total_kind,
        }
    if refund and kind in ("receipt", "invoice", "refund"):
        kind = "refund"
    invoices = critical_candidates(good).get("invoice_number", [])
    if (
        kind not in ("payment", "history", "order_confirmation")
        and len({line["page"] for _, line in invoices}) > 1
        and len({simplify(value) for value, _ in invoices}) > 1
    ):
        kind = "multiple"
    inclusion = source_treatment(good)
    subtotal_quote = simplify(fields["subtotal"].get("quote") or "")
    basis = "unknown"
    if re.search(
        r"^sous[ -]?total ht\b|^net amount\b|^taxable (?:value|amount)\b|\b(?:before|excl\.?) (?:tax|vat|gst)\b",
        subtotal_quote,
    ):
        basis = "net"
    elif re.search(r"\b(?:after|incl\.?) (?:tax|vat|gst)\b", subtotal_quote) or any(
        re.match(r"^no additional charges[.!]?$", simplify(line["text"])) for line in good
    ):
        basis = "gross"
    if inclusion == "unknown" and basis == "net":
        inclusion = "exclusive"
    tax_parts = tax_entries(lines, source_money_currency(good))
    printed = next(
        (
            entry
            for entry in tax_parts
            if entry["aggregate"] and entry["line"]["id"] == fields["tax"].get("evidence_ref")
        ),
        None,
    )
    gst_subtotal = (
        printed
        and printed["label"] == "gst"
        and not re.search(r"\bcess\b", simplify(printed["line"]["text"]))
    )
    gst_with_other_levies = (
        gst_subtotal
        and not any(entry["label"] in GST_TYPES for entry in tax_parts)
        and any(not entry["aggregate"] and entry["label"] != "gst" for entry in tax_parts)
    )
    components = []
    for entry in tax_parts:
        include = (
            not entry["aggregate"]
            or entry.get("also_component")
            or (gst_with_other_levies and entry is printed)
        )
        if not include or len(components) >= 20:
            continue
        line = entry["line"]
        status = entry["status"]
        alternatives = []
        if status == "supported":
            source_label = TAX_LABEL.match(simplify(line["text"]))
            for proposal in extracted.tax_components:
                quoted_label = TAX_LABEL.match(simplify(proposal.amount.quote))
                proposed_amount = number(proposal.amount.value)
                if (
                    quoted_label
                    and source_label["label"] == quoted_label["label"]
                    and proposal.amount.page == line["page"]
                    and number(proposal.rate) == number(entry["rate"])
                    and proposed_amount is not None
                    and proposed_amount != number(entry["amount"])
                    and sum(
                        part["label"] == entry["label"] and part["rate"] == entry["rate"]
                        for part in tax_parts
                    )
                    == 1
                ):
                    status = "conflict"
                    alternatives.append(format(proposed_amount, "f"))
        components.append(
            {
                "id": line["id"],
                "label": entry["label"],
                "rate": entry["rate"],
                "amount": entry["amount"],
                "status": status,
                "alternatives": list(dict.fromkeys(alternatives)),
                "confidence": {"supported": "high", "weak": "medium", "conflict": "low"}.get(
                    status, "unknown"
                ),
                "evidence_ref": line["id"],
                "page": line["page"],
                "source_region": line.get("box"),
                "quote": line["text"],
                "also_component": entry.get("also_component", False),
            }
        )
    items = []
    line_math_conflict = False
    currency = fields["currency"]["value"]
    if currency:
        for line in good:
            if not (parsed := ITEM.fullmatch(line["text"].strip())):
                continue
            qty, price, amount = (number(parse_amount(part, currency)) for part in parsed.groups()[1:])
            if (
                qty is not None
                and price is not None
                and amount is not None
                and abs(qty * price - amount) > units(currency)
            ):
                line_math_conflict = True
                break
    for item in extracted.line_items:
        amount = number(item.amount)
        if amount is None:
            continue
        # Quantity and price are used only if explicitly in the OCR/PDF line as an equation.
        for line in good:
            parsed = ITEM.fullmatch(line["text"].strip())
            if not parsed or line["page"] != item.page or simplify(item.quote) != simplify(line["text"]):
                continue
            description, qty, unit_price, line_total = parsed.groups()
            printed_value = parse_amount(line_total)
            if printed_value is not None and same("total", item.amount, printed_value):
                items.append(
                    {
                        "description": description,
                        "quantity": parse_amount(qty),
                        "unit_price": parse_amount(unit_price),
                        "amount": printed_value,
                        "evidence_ref": line["id"],
                    }
                )
                break
    return {
        "tax_schema": TAX_SCHEMA,
        "document_kind": kind,
        "total_kind": "total" if fields["total"]["status"] == "supported" else extracted.total_kind,
        "refund_evidence": refund,
        "tax_inclusion": inclusion,
        "subtotal_basis": basis,
        "discount_application": discount_application(fields, {}),
        "line_basis": "gross" if inclusion == "inclusive" and items and basis != "net" else "unknown",
        "breakdown_complete": extracted.breakdown_complete,
        "unreadable_adjustments": [
            key
            for key in ("discount", *ADJUSTMENTS)
            if fields[key]["value"] is None
            and any(
                re.search(
                    LABELS[key]
                    + r"[\s:=-]*(?:inr|eur|usd|₹|€|\$)?[\s:=-]*(?:[?—–]+|illegible|unreadable)\s*$",
                    simplify(line["text"]),
                )
                for line in good
            )
        ],
        "line_items": items,
        "line_math_conflict": line_math_conflict,
        "tax_components": components,
        "printed_tax_type": printed["label"] if printed else None,
        "printed_tax_scope": "gst" if gst_subtotal else "all",
        "printed_tax_claim": printed["amount"] if printed else None,
    }


def complete_breakdown(fields: dict, metadata: dict) -> bool:
    if any(
        fields.get(key, {}).get("status") != "confirmed" for key in metadata.get("unreadable_adjustments", [])
    ):
        return False
    if not all(
        fields.get(key, {}).get("status", "missing") in ("missing", "supported", "confirmed")
        for key in ("subtotal", "discount", *ADJUSTMENTS)
    ):
        return False
    return bool(
        metadata.get("breakdown_complete")
        or fields.get("subtotal", {}).get("status") in ("supported", "confirmed")
    )


def financial_view(fields: dict, saved: dict, evidence: list[dict]) -> tuple[dict, dict]:
    # Older rows treated absent category as a spending blocker.
    flags = saved.get("flags", [])
    spending_flags = [flag for flag in flags if not flag.endswith("_CATEGORY")]
    if spending_flags != flags:
        saved = {**saved, "flags": spending_flags, "review": bool(spending_flags)}
    metadata = saved.get("metadata", {})
    if metadata.get("document_kind") == "payment" and "source_payment" not in metadata:
        metadata = {**metadata, "source_payment": source_payment_state(evidence)}
        if (
            fields.get("total", {}).get("status") == "supported"
            and source_payment_kind(evidence) == "payment"
        ):
            metadata["total_kind"] = "paid"
        result = finance(fields, metadata)
        return fields, {**saved, **result, "metadata": metadata, "review": bool(result["flags"])}
    if metadata.get("document_kind") == "payment" and metadata.get("payment_review"):
        result = finance(fields, metadata)
        return fields, {**saved, **result, "review": bool(result["flags"])}
    if not saved.get("extraction") or metadata.get("tax_schema") == TAX_SCHEMA:
        return fields, saved
    extraction = Extraction.model_validate(saved["extraction"])
    updated_fields = dict(fields)
    source_fields = match_fields(extraction, evidence, saved.get("source", "ocr"))
    for key in ("tax", "subtotal", "discount", *ADJUSTMENTS):
        if updated_fields.get(key, {}).get("source_kind") != "human":
            updated_fields[key] = {
                **source_fields[key],
                "revision": updated_fields.get(key, {}).get("revision", 0),
            }
    metadata = supported_metadata(extraction, {**updated_fields, "tax": source_fields["tax"]}, evidence)
    if updated_fields.get("total", {}).get("status") == "confirmed" and metadata["total_kind"] == "unknown":
        metadata["total_kind"] = "total"
    return updated_fields, {**saved, **finance(updated_fields, metadata), "metadata": metadata}
