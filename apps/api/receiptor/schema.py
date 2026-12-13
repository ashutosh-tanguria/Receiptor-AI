from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from iso4217 import Currency
from pydantic import BaseModel, ConfigDict, Field, model_validator

CORE = ("merchant", "date", "total", "currency")
CATEGORIES = ("food", "travel", "accommodation", "shopping", "subscriptions", "office", "other")
MONEY = ("total", "tax", "subtotal", "discount", "tip", "service_charge", "shipping", "rounding")
FIELDS = (
    *CORE,
    "category",
    "tax",
    "subtotal",
    "discount",
    "tip",
    "service_charge",
    "shipping",
    "rounding",
    "invoice_number",
)
Category = Literal["food", "travel", "accommodation", "shopping", "subscriptions", "office", "other"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Claim(StrictModel):
    value: str = Field(max_length=180)
    quote: str = Field("", max_length=300)
    raw_text: str = Field("", max_length=180)
    page: int = Field(1, ge=1, le=5)


class LineItem(StrictModel):
    description: str = Field(max_length=160)
    quantity: str | None = Field(None, max_length=24)
    unit_price: str | None = Field(None, max_length=24)
    amount: str = Field(max_length=24)
    quote: str = Field(max_length=300)
    page: int = Field(1, ge=1, le=5)


class TaxComponent(StrictModel):
    label: str = Field(max_length=32)
    rate: str | None = Field(None, max_length=16)
    amount: Claim


class Extraction(StrictModel):
    merchant: Claim | None = None
    date: Claim | None = None
    currency: Claim | None = None
    total: Claim | None = None
    tax: Claim | None = None
    category: Claim | None = None
    invoice_number: Claim | None = None
    subtotal: Claim | None = None
    discount: Claim | None = None
    tip: Claim | None = None
    service_charge: Claim | None = None
    shipping: Claim | None = None
    rounding: Claim | None = None
    document_kind: Literal[
        "receipt", "invoice", "refund", "order_confirmation", "payment", "history", "multiple", "unknown"
    ] = "unknown"
    total_kind: Literal["total", "paid", "balance", "unknown"] = "unknown"
    tax_inclusion: Literal["inclusive", "exclusive", "unknown"] = "unknown"
    discount_application: Literal["already_applied", "subtract", "unknown"] = "unknown"
    line_basis: Literal["net", "gross", "unknown"] = "unknown"
    breakdown_complete: bool = False
    tax_components: list[TaxComponent] = Field(default_factory=list, max_length=10)
    line_items: list[LineItem] = Field(default_factory=list, max_length=60)


class Verification(StrictModel):
    merchant: Claim | None = None
    date: Claim | None = None
    currency: Claim | None = None
    total: Claim | None = None
    tax: Claim | None = None
    category: Claim | None = None


def number(value: str | None) -> Decimal | None:
    if value is None or not isinstance(value, str) or len(value) > 22 or "e" in value.lower():
        return None
    try:
        parsed = Decimal(value)
        if parsed.is_finite() and abs(parsed) <= 1_000_000_000_000 and parsed.as_tuple().exponent >= -8:
            return parsed
    except InvalidOperation:
        pass
    return None


def exponent(code: str | None) -> int | None:
    try:
        return Currency(code).exponent
    except (ValueError, TypeError):
        return None


def iso_date(value: str | None) -> date | None:
    try:
        if value is not None and len(value) == 10:
            result = date.fromisoformat(value)
            return result if result.isoformat() == value else None
    except ValueError:
        pass
    return None


def normalize(name: str, value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if name in MONEY:
        result = number(value)
        return format(result, "f") if result is not None else None
    if name == "date":
        return value if iso_date(value) else None
    if name == "currency":
        value = value.upper()
        return value if exponent(value) is not None else None
    if name == "category":
        value = value.lower()
        return value if value in CATEGORIES else None
    return value if value.isprintable() else None


class WorkspaceInput(StrictModel):
    name: str = Field("My workspace", min_length=1, max_length=60)
    reporting_currency: str = "INR"
    period_start: str | None = None
    period_end: str | None = None
    demo: bool = False

    @model_validator(mode="after")
    def valid_scope(self):
        if exponent(self.reporting_currency) is None:
            raise ValueError("Choose an ISO 4217 reporting currency with a minor unit")
        if any(value and not iso_date(value) for value in (self.period_start, self.period_end)):
            raise ValueError("Use ISO dates")
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValueError("Period end must be on or after start")
        return self


class WorkspaceUpdate(WorkspaceInput):
    revision: int = Field(ge=0)


class ManualExpense(StrictModel):
    request_key: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    merchant: str = Field(min_length=1, max_length=120)
    date: str = Field(min_length=10, max_length=10)
    currency: str = Field(min_length=3, max_length=3)
    total: str = Field(min_length=1, max_length=22)
    category: Category = "other"
    tax: str | None = Field(None, max_length=22)


class TaxEdit(StrictModel):
    amount: str | None
    rate: str | None

    @model_validator(mode="after")
    def valid_values(self):
        if self.amount is not None and number(self.amount) is None:
            raise ValueError("Invalid component amount")
        if self.rate is not None and ((rate := number(self.rate)) is None or not 0 <= rate <= 100):
            raise ValueError("Invalid component rate")
        return self


class ClassificationEdit(StrictModel):
    document_kind: (
        Literal[
            "receipt", "invoice", "refund", "payment", "history", "order_confirmation", "multiple", "unknown"
        ]
        | None
    ) = None
    total_kind: Literal["total", "paid", "balance", "unknown"] | None = None
    direction: Literal["outgoing", "incoming", "unknown"] | None = None
    status: (
        Literal["successful", "pending", "failed", "refunded", "partially_refunded", "reversed", "unknown"]
        | None
    ) = None
    purpose: Literal["merchant_expense", "personal_transfer", "refund", "unknown"] | None = None
    method: str | None = Field(None, max_length=40)
    reference: str | None = Field(None, max_length=80, pattern=r"^(?:[A-Za-z0-9][A-Za-z0-9 /.-]*)?$")


class Correction(StrictModel):
    revision: int = Field(ge=0)
    changes: dict[str, str | None] = Field(default_factory=dict)
    confirmations: list[str] = Field(default_factory=list, max_length=len(FIELDS))
    complete: bool = False

    classification: ClassificationEdit | None = None
    tax_components: dict[str, TaxEdit] = Field(default_factory=dict, max_length=20)

    @model_validator(mode="after")
    def valid_edits(self):
        if (
            not self.changes
            and not self.confirmations
            and not self.tax_components
            and not self.complete
            and not (self.classification and self.classification.model_dump(exclude_none=True))
        ):
            raise ValueError("Select a field to edit or confirm")
        for key, value in self.changes.items():
            if (
                key not in FIELDS
                or value is not None
                and (len(value) > 180 or (value.strip() and normalize(key, value) is None))
            ):
                raise ValueError("Invalid field or value")
        if any(key not in FIELDS for key in self.confirmations):
            raise ValueError("Invalid confirmation")
        return self


class ReprocessDocument(StrictModel):
    revision: int = Field(ge=0)


class DuplicateDecision(StrictModel):
    revision: int = Field(ge=0)
    candidate_id: str = Field(min_length=32, max_length=36)
    action: Literal["confirm", "keep_both", "restore"]


class QueryPlan(StrictModel):
    action: Literal["summary", "receipts", "flagged", "fx", "compare", "top_merchant", "unsupported"]
    category: Category | None = None
    start: str | None = None
    end: str | None = None
    compare_start: str | None = None
    compare_end: str | None = None
    merchant: str | None = Field(None, max_length=100)

    @model_validator(mode="after")
    def valid_period(self):
        for start, end in ((self.start, self.end), (self.compare_start, self.compare_end)):
            if any(value is not None and not iso_date(value) for value in (start, end)):
                raise ValueError("Use ISO dates")
            if start and end and start > end:
                raise ValueError("Period is reversed")
        if self.action == "compare" and not all((self.start, self.end, self.compare_start, self.compare_end)):
            raise ValueError("Comparison requires two bounded periods")
        return self


class Question(StrictModel):
    question: str = Field(min_length=3, max_length=400)
    refresh_plan: QueryPlan | None = None
    local_only: bool = False
