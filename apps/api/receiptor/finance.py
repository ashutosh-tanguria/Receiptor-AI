from decimal import ROUND_HALF_UP, Decimal

from .evidence import (
    ITEM,
    critical_candidates,
    good_line,
    parse_amount,
    same,
    simplify,
    source_payment_kind,
    tax_components,
)
from .schema import CORE, MONEY, Extraction, exponent, number


def units(code: str) -> Decimal:
    places = exponent(code)
    if places is None:
        raise ValueError("Unsupported currency")
    return Decimal(1).scaleb(-places)


def rounded(amount: Decimal, code: str) -> str:
    return format(amount.quantize(units(code), rounding=ROUND_HALF_UP), "f")


def finance(fields: dict, metadata: dict) -> dict:
    amounts = {field: number(fields.get(field, {}).get("value")) for field in MONEY}
    total, tax, subtotal = (amounts[key] for key in ("total", "tax", "subtotal"))
    currency = fields.get("currency", {}).get("value")
    minor = units(currency) if currency else None
    flags = []
    result = {"arithmetic": "unavailable", "expected": None, "flags": flags}
    for key in CORE:
        field = fields.get(key, {})
        if field.get("status") == "conflict":
            flags.append(f"CONFLICT_{key.upper()}")
        elif field.get("value") is None:
            flags.append(f"MISSING_{key.upper()}")
        elif field.get("status") not in ("confirmed", "supported", "inferred"):
            flags.append(f"UNVERIFIED_{key.upper()}")
    if metadata["document_kind"] not in ("receipt", "refund"):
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
    for item in items:
        qty, price, amount = (number(item[key]) for key in ("quantity", "unit_price", "amount"))
        if qty is not None and price is not None and amount is not None and abs(qty * price - amount) > minor:
            flags.append("LINE_ITEM_MISMATCH")
            break
    if not metadata.get("breakdown_complete") or metadata["document_kind"] == "refund":
        return result
    if subtotal is None and items and metadata["line_basis"] in ("net", "gross"):
        line_amounts = [number(item["amount"]) for item in items]
        if all(amount is not None for amount in line_amounts):
            subtotal = sum(line_amounts, Decimal(0))
    if subtotal is None:
        return result
    components = metadata.get("tax_components", [])
    labels = {item["label"] for item in components}
    if labels in ({"cgst", "sgst"}, {"cgst", "utgst"}, {"igst"}):
        component_total = sum((number(item["amount"]) for item in components), Decimal(0))
        if tax is None:
            tax = component_total
        elif abs(tax - component_total) > minor:
            flags.append("TAX_COMPONENT_MISMATCH")
    if (tax is None and metadata["tax_inclusion"] != "inclusive") or (
        tax not in (None, 0) and metadata["tax_inclusion"] == "unknown"
    ):
        return result
    if amounts["discount"] and metadata["discount_application"] == "unknown":
        return result
    if (
        items
        and all(number(item["amount"]) is not None for item in items)
        and metadata["line_basis"] in ("net", "gross")
        and abs(sum((number(item["amount"]) for item in items), Decimal(0)) - subtotal) > minor
    ):
        flags.append("LINE_SUM_MISMATCH")
    expected = subtotal
    if tax is not None and metadata["tax_inclusion"] == "exclusive":
        expected += tax
    if metadata["discount_application"] == "subtract" and amounts["discount"] is not None:
        expected -= abs(amounts["discount"])
    expected += sum(
        (
            amounts[key]
            for key in ("tip", "service_charge", "shipping", "rounding")
            if amounts[key] is not None
        ),
        Decimal(0),
    )
    mismatch = abs(expected - total) > minor
    if mismatch:
        flags.append("TOTAL_MISMATCH")
    result.update(
        arithmetic="fail" if mismatch or any("MISMATCH" in flag for flag in flags) else "pass",
        expected=rounded(expected, currency),
    )
    return result


def supported_metadata(extracted: Extraction, fields: dict, lines: list[dict]) -> dict:
    good = [line for line in lines if good_line(line)]
    text = " ".join(simplify(line["text"]) for line in good)
    refund = any(simplify(line["text"]).startswith(("refund total", "credit note")) for line in good)
    # Conflicting source document type remains out of spend even if the model claims receipt.
    kind = source_payment_kind(good) or extracted.document_kind
    if refund and kind in ("receipt", "refund"):
        kind = "refund"
    invoices = critical_candidates(good).get("invoice_number", [])
    if (
        kind not in ("payment", "history")
        and len({line["page"] for _, line in invoices}) > 1
        and len({simplify(value) for value, _ in invoices}) > 1
    ):
        kind = "multiple"
    components = tax_components(good)
    tax_line = (
        simplify(fields["tax"].get("quote") or "")
        + " "
        + " ".join(simplify(item["line"]["text"]) for item in components)
    )
    if "sous-total ht" in text and "total ttc" in text or "exclusive" in tax_line:
        inclusion = "exclusive"
    elif "inclusive" in tax_line or "税込" in text:
        inclusion = "inclusive"
    else:
        inclusion = "unknown"
    discount_quote = simplify(fields["discount"].get("quote") or "")
    discount = (
        "already_applied"
        if "included" in discount_quote
        else (
            "subtract"
            if fields["discount"]["status"] == "supported" and fields["discount"]["value"].startswith("-")
            else "unknown"
        )
    )
    items = []
    for item in extracted.line_items:
        amount = number(item.amount)
        if amount is None:
            continue
        # Quantity and price are used only if explicitly in the OCR/PDF line as an equation.
        for line in good:
            parsed = ITEM.fullmatch(line["text"].strip())
            if not parsed or line["page"] != item.page or simplify(item.quote) != simplify(line["text"]):
                continue
            description, qty, unit_price, printed = parsed.groups()
            printed_value = parse_amount(printed)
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
    uncertain_components = any(
        fields[key]["status"] not in ("missing", "supported", "confirmed")
        for key in ("tax", "subtotal", "discount", "tip", "shipping", "service_charge", "rounding")
    )
    printed_subtotal_and_tax = (
        fields["subtotal"]["status"] == "supported"
        and fields["tax"]["status"] == "supported"
        and (inclusion != "unknown" or number(fields["tax"]["value"]) == 0)
    )
    return {
        "document_kind": kind,
        "total_kind": "total" if fields["total"]["status"] == "supported" else extracted.total_kind,
        "refund_evidence": refund,
        "tax_inclusion": inclusion,
        "discount_application": discount,
        "line_basis": "gross" if inclusion == "inclusive" and items else "unknown",
        "breakdown_complete": (extracted.breakdown_complete or printed_subtotal_and_tax)
        and not uncertain_components,
        "line_items": items,
        "tax_components": [
            {"label": item["label"], "amount": item["amount"], "evidence_ref": item["line"]["id"]}
            for item in components
        ],
    }
