import re
from calendar import monthrange
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from .finance import rounded
from .schema import QueryPlan, iso_date

MAX_QUESTIONS = 4
QUESTION_START = (
    r"(?:how|what|which|why|when|where|who|show|list|explain|compare|tell|calculate|identify|give|predict)\b"
)
CLAUSE_SPLIT = re.compile(
    rf"\?\s*|;\s*|,\s*(?:and\s+)?(?={QUESTION_START})|\s+and\s+(?={QUESTION_START})",
    re.IGNORECASE,
)

ALIASES = {
    "food": "food|dining|meals|restaurants",
    "travel": "travel|transport|transit",
    "accommodation": "accommodation|hotels|lodging",
    "shopping": "shopping|retail",
    "subscriptions": "subscriptions?",
    "office": "office|stationery",
    "other": "other",
}
PLANNER = """Convert the expense question into the supplied read-only query schema. Supported actions are
summary, receipts, flagged, fx and compare. Use unsupported for unclear requests, external information,
mutations, policies or questions outside the configured expense workspace. Never provide totals, code,
URLs, SQL, permissions or receipt IDs. Only map constraints actually in the question. If a question
contains a filter the schema cannot represent or asks for all spending in an unspecified relative period,
return unsupported. For an explicit merchant, use its exact phrase. Use only ISO dates."""


def question_parts(question: str) -> list[str]:
    return [part.strip() for part in CLAUSE_SPLIT.split(question) if part.strip()]


def local_plan(question: str) -> QueryPlan:
    text = question.lower().strip(" ?.!")
    text = re.sub(r"\bspend in total\b", "spend overall", text)
    if re.fullmatch(r"(?:(?:what is|show(?: me)?) (?:my |the )?)?(?:total )?verified spending", text):
        return QueryPlan(action="summary")
    if re.fullmatch(
        r"(?:which|what) merchant (?:contributed the most|had the (?:highest|most) spending|did i spend the most (?:at|with))",
        text,
    ):
        return QueryPlan(action="top_merchant")
    if re.fullmatch(
        r"(?:show|list|which|what are)(?: me)? (?:my |the )?(?:flagged receipts|receipts (?:need|that need) review)",
        text,
    ):
        return QueryPlan(action="flagged")
    category = next((name for name, rx in ALIASES.items() if re.search(rf"\b(?:{rx})\b", text)), None)
    scope = "|".join(ALIASES.values())
    grammar = rf"(?:(?:how much (?:did i |do i )?spend(?: on)?|show(?: me)? (?:my )?(?:total )?spending(?: on| for)?|total(?: spend(?:ing)?)?)(?: (?:{scope}|overall))?|(?:{scope}) spending)"
    relative = re.fullmatch(grammar + r" (this month|last month)", text)
    if relative:
        today = datetime.now(UTC).date()
        first = today.replace(day=1)
        if relative[1] == "last month":
            first = (first - timedelta(days=1)).replace(day=1)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        return QueryPlan(action="summary", category=category, start=first.isoformat(), end=last.isoformat())
    date_tail = r"(?: (?:from|between) (\d{4}-\d{2}-\d{2}) (?:to|and) (\d{4}-\d{2}-\d{2}))?"
    match = re.fullmatch(grammar + date_tail, text)
    if match and all(day is None or iso_date(day) for day in match.groups()):
        try:
            return QueryPlan(action="summary", category=category, start=match[1], end=match[2])
        except ValueError:
            pass
    if re.fullmatch(r"(?:show|list)(?: me)? (?:my |the )?(?:receipts|expenses)", text):
        return QueryPlan(action="receipts")
    if re.fullmatch(r"(?:show|explain)(?: me)? (?:the )?(?:historical )?(?:fx|exchange rates?)", text):
        return QueryPlan(action="fx")
    return QueryPlan(action="unsupported")


def ground_plan(question: str, plan: QueryPlan) -> QueryPlan:
    """Require the attributed category, merchant and date scope to appear in the question."""
    local = local_plan(question)
    if local.action != "unsupported":
        return local
    text = question.casefold()
    unsupported = QueryPlan(action="unsupported")
    if re.search(
        r"\b(?:except|excluding|without|before|after|yesterday|today|last|next|month|weekly|yearly|"
        r"delete|update|change|ignore|policy|compare by|group by)\b",
        text,
    ):
        return unsupported
    categories = {category for category, aliases in ALIASES.items() if re.search(rf"\b(?:{aliases})\b", text)}
    if categories != ({plan.category} if plan.category else set()):
        return unsupported
    if plan.merchant and plan.merchant.casefold() not in text:
        return unsupported
    ordered = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if plan.action == "compare" and ordered != [plan.start, plan.end, plan.compare_start, plan.compare_end]:
        return unsupported
    dates = set(ordered)
    if dates != {value for value in (plan.start, plan.end, plan.compare_start, plan.compare_end) if value}:
        return unsupported
    if (
        re.search(
            r"\b(?:january|february|march|april|may|june|july|august|september|october|november|"
            r"december)\b",
            text,
        )
        and not dates
    ):
        return unsupported
    return unsupported if plan.action == "top_merchant" else plan


def subset(plan: QueryPlan, source: list[dict], start: str | None, end: str | None) -> list[dict]:
    result = []
    for row in source:
        if row["inclusion"] == "outside_period":
            continue
        if plan.category and row["category"] != plan.category:
            continue
        if plan.merchant and plan.merchant.casefold() not in (row["merchant"] or "").casefold():
            continue
        if row["date"] and (start and row["date"] < start or end and row["date"] > end):
            continue
        result.append(row)
    return result


def answer(plan: QueryPlan, snapshot: dict, interpretation: str) -> dict:
    currency = snapshot["currency"]
    base = {
        "fingerprint": snapshot["fingerprint"],
        "interpretation": interpretation,
        "action": plan.action,
        "citations": [],
        "facts": None,
    }
    if plan.action == "unsupported":
        return {
            **base,
            "answer": "I couldn’t map that to a supported ledger question. Try asking for total "
            "spending, a category such as food or travel, exchange rates, or receipts that need review.",
        }
    if plan.action == "top_merchant":
        merchants = snapshot["dashboard"]["merchants"]
        if not merchants:
            return {**base, "answer": "There are no verified purchases in the current workspace period."}
        amount = merchants[0]["amount"]
        leaders = [merchant for merchant in merchants if merchant["amount"] == amount]
        ids = {receipt_id for merchant in leaders for receipt_id in merchant["receipt_ids"]}
        labels = ", ".join(merchant["label"] for merchant in leaders)
        return {
            **base,
            "answer": f"{labels} had the highest verified purchase spending at {currency} {amount}"
            f"{' each' if len(leaders) > 1 else ''} in the workspace period. This ranking uses purchases before refunds.",
            "facts": {
                "amount": amount,
                "currency": currency,
                "merchants": [merchant["label"] for merchant in leaders],
            },
            "citations": citations([row for row in snapshot["rows"] if row["id"] in ids]),
        }
    start = max(filter(None, (plan.start, snapshot["period_start"])), default=None)
    end = min(filter(None, (plan.end, snapshot["period_end"])), default=None)
    if start and end and start > end:
        return {**base, "answer": "The requested dates fall outside the workspace reporting period."}
    rows = subset(plan, snapshot["rows"], start, end)
    if plan.action == "flagged":
        rows = [
            row
            for row in rows
            if row["flags"]
            or row["inclusion"]
            in {"excluded", "possible_duplicate", "fx_pending", "unknown", "provisional", "payment_held"}
        ]
    if plan.action == "fx":
        rows = [row for row in rows if row["fx"]]
    verified = [row for row in rows if row["inclusion"] == "verified"]

    def spend(_rows):
        return rounded(
            sum((Decimal(row["converted"]) for row in _rows if row["inclusion"] == "verified"), Decimal(0)),
            currency,
        )

    amount = spend(verified)
    scope = plan.category or plan.merchant or "overall"
    period = "all dates" if not start and not end else f"{start or 'earliest'} to {end or 'latest'}"
    if plan.action == "summary":
        cited = verified
        sentence = f"Verified {scope} spending is {currency} {amount} for {period}."
    elif plan.action == "compare":
        if (snapshot["period_start"] and plan.compare_start < snapshot["period_start"]) or (
            snapshot["period_end"] and plan.compare_end > snapshot["period_end"]
        ):
            return {**base, "answer": "The comparison falls outside the workspace reporting period."}
        comparison = subset(plan, snapshot["rows"], plan.compare_start, plan.compare_end)
        compared = spend(comparison)
        cited = list(
            {
                row["id"]: row
                for row in [*verified, *[row for row in comparison if row["inclusion"] == "verified"]]
            }.values()
        )
        sentence = (
            f"Verified {scope} spending was {currency} {amount} from {period}, and "
            f"{currency} {compared} from {plan.compare_start} to {plan.compare_end}."
        )
    else:
        cited = rows
        summary = {
            "fx": "receipts have a supported historical rate",
            "flagged": "receipts need attention",
            "receipts": "receipts match the query",
        }[plan.action]
        sentence = f"{len(rows)} {summary} for {period}."
    unresolved = sum(row["inclusion"] not in ("verified", "excluded") for row in rows)
    if plan.action in ("summary", "compare") and unresolved:
        sentence += f" {unresolved} unverified or pending receipts in the first scope are outside that total."
    return {
        **base,
        "answer": sentence,
        "facts": {
            "amount": amount,
            "currency": currency,
            "unresolved": unresolved,
            "start": start,
            "end": end,
        },
        "citations": citations(cited),
    }


def citations(rows):
    return [
        {
            "id": row["id"],
            "merchant": row["merchant"] or row["filename"],
            "date": row["date"],
            "amount": row["converted"],
            "inclusion": row["inclusion"],
            "rate": row["fx"]["rate"] if row["fx"] else None,
            "rate_date": row["fx"]["observed_date"] if row["fx"] else None,
        }
        for row in rows[:100]
    ]
