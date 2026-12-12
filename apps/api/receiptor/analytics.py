from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .finance import rounded
from .schema import number

ZERO = Decimal(0)
REVIEW = ("unknown", "provisional", "possible_duplicate", "fx_pending", "payment_held")


def reporting_tax(tax: dict, total: str, fx: dict) -> tuple[str | None, dict]:
    effective = number(tax.get("effective"))
    if effective is None:
        return None, {}
    direction = -1 if Decimal(total) < 0 else 1
    if direction == -1:
        effective = -abs(effective)
    rate = Decimal(fx["rate"])
    currency = fx["quote"]
    canonical = rounded(effective * rate, currency)
    parts = defaultdict(Decimal)
    unique = {
        (item["label"], number(item.get("rate")), number(item["amount"])): item
        for item in tax.get("components", [])
        if item["status"] in ("supported", "confirmed")
    }
    for part in unique.values():
        amount = number(part.get("amount"))
        if amount is not None and part["status"] in ("supported", "confirmed"):
            parts[part["label"]] += -abs(amount) if direction == -1 else amount
    if not parts or sum(parts.values(), ZERO) != effective:
        parts = {tax.get("printed_type") or "tax": effective}
    converted = {label: Decimal(rounded(amount * rate, currency)) for label, amount in parts.items()}
    # Allocate any FX rounding residual to the largest converted tax component.
    largest = max(sorted(parts), key=lambda label: abs(parts[label]))
    converted[largest] += Decimal(canonical) - sum(converted.values(), ZERO)
    return canonical, {key: rounded(amount, currency) for key, amount in converted.items()}


def daily_plot(points: list[dict], currency: str) -> list[dict]:
    plot = []
    for point in points:
        if plot:
            previous_day = date.fromisoformat(plot[-1]["label"])
            current_day = date.fromisoformat(point["label"])
            if (current_day - previous_day).days > 1:
                for day in sorted({previous_day + timedelta(days=1), current_day - timedelta(days=1)}):
                    plot.append(
                        {"label": day.isoformat(), "amount": rounded(ZERO, currency), "receipt_ids": []}
                    )
        plot.append(point)
    return plot


def dashboard_data(rows: list[dict], currency: str, counts: dict) -> dict:
    def point(label, entries, key="converted", code=currency):
        return {
            "label": label,
            "amount": rounded(sum((Decimal(row[key]) for row in entries), ZERO), code),
            "receipt_ids": [row["id"] for row in entries],
        }

    def tax_point(label, entries, key):
        return {
            **point(label, entries, key),
            "contributions": {row["id"]: row[key] for row in entries},
        }

    def grouped(entries, label_for, *, sort_by_amount=False):
        groups = defaultdict(list)
        for row in entries:
            groups[label_for(row)].append(row)
        points = [point(label, group) for label, group in sorted(groups.items())]
        return sorted(points, key=lambda item: -Decimal(item["amount"])) if sort_by_amount else points

    visible = [row for row in rows if row["inclusion"] != "outside_period"]
    verified = [row for row in visible if row["inclusion"] == "verified"]
    purchases = [row for row in verified if Decimal(row["total"]) >= ZERO]
    refunds = [row for row in verified if Decimal(row["total"]) < ZERO]
    provisional = [row for row in visible if row["inclusion"] == "provisional"]
    tax_rows = [row for row in verified if row["converted_tax"] is not None]
    largest = max(purchases, key=lambda row: Decimal(row["converted"]), default=None)

    tax_groups = defaultdict(list)
    for row in tax_rows:
        tax_groups[row["date"][:7]].append(row)
    tax_months = []
    for month, entries in sorted(tax_groups.items()):
        groups = defaultdict(list)
        for row in entries:
            for label, amount in row["converted_tax_parts"].items():
                groups[label].append({"id": row["id"], "amount": amount})
        tax_months.append(
            {
                **tax_point(month, entries, "converted_tax"),
                "parts": {label: tax_point(label, values, "amount") for label, values in groups.items()},
            }
        )

    currency_groups = defaultdict(list)
    for row in verified:
        currency_groups[row["currency"]].append(row)
    currencies = [
        {
            **point(code, entries),
            "count": len(entries),
            "original": point(code, entries, "total", code)["amount"],
        }
        for code, entries in sorted(currency_groups.items())
    ]
    return {
        "processed": sum(row["job"]["state"] not in ("queued", "processing") for row in visible),
        "review": sum(counts[status] for status in REVIEW),
        "average": rounded(
            sum((Decimal(row["converted"]) for row in purchases), ZERO) / len(purchases), currency
        )
        if purchases
        else None,
        "largest": point(largest["merchant"] or "Unspecified merchant", [largest]) if largest else None,
        "tax": {
            "known": tax_point("Known tax", tax_rows, "converted_tax") if tax_rows else None,
            "covered": len(tax_rows),
            "eligible": len(verified),
            "confirmed": sum(row["tax_evidence"] == "confirmed" for row in tax_rows),
            "months": tax_months,
        },
        "trend": daily_plot(grouped(verified, lambda row: row["date"]), currency),
        "monthly": grouped(verified, lambda row: row["date"][:7]),
        "categories": grouped(purchases, lambda row: row["category"] or "Uncategorized", sort_by_amount=True),
        "merchants": grouped(
            purchases, lambda row: row["merchant"] or "Unspecified merchant", sort_by_amount=True
        ),
        "currencies": currencies,
        "coverage": [
            point("Verified purchases", purchases),
            point("Verified refunds", refunds),
            point("Provisional", provisional),
        ],
    }
