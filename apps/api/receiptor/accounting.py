"""Generate accounting files from verified canonical rows and explicit ledger mappings."""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal
from xml.etree import ElementTree as XML

from fastapi import Response
from pydantic import Field, model_validator
from sqlalchemy import select

from .accounts import Auth
from .db import Receipt
from .finance import rounded
from .ledger import csv_text, make_snapshot
from .schema import Category, StrictModel, exponent, iso_date

AccountFormat = Literal["generic", "zoho", "quickbooks", "tally"]


class AccountingInput(StrictModel):
    format: AccountFormat = "generic"
    start: str | None = Field(None, max_length=10)
    end: str | None = Field(None, max_length=10)
    currency: str | None = Field(None, max_length=3)
    include_refunds: bool = True
    category_ledgers: dict[Category | Literal["uncategorized"], str] = Field(
        default_factory=dict, max_length=8
    )
    offset_ledger: str = Field("", max_length=80)
    preview: bool = True
    fingerprint: str | None = Field(None, max_length=64)

    @model_validator(mode="after")
    def valid_scope(self):
        if (self.start and not iso_date(self.start)) or (self.end and not iso_date(self.end)):
            raise ValueError("Use YYYY-MM-DD for export dates")
        if self.start and self.end and self.start > self.end:
            raise ValueError("The start date must precede the end date")
        if self.currency and exponent(self.currency) is None:
            raise ValueError("Choose a supported reporting currency")
        if any(
            not value.strip() or len(value) > 80 or not value.isprintable()
            for value in self.category_ledgers.values()
        ):
            raise ValueError("Enter one valid ledger name per category")
        if self.offset_ledger and not self.offset_ledger.isprintable():
            raise ValueError("Enter a valid counterpart ledger")
        return self


@dataclass
class AccountingExport:
    snapshot: dict
    options: AccountingInput
    rows: list[dict]
    errors: list[str]

    def total(self):
        return rounded(
            sum((Decimal(row["converted"]) for row in self.rows), Decimal(0)), self.snapshot["currency"]
        )

    def make_csv(self):
        result = io.StringIO(newline="")
        writer = csv.writer(result)
        target = self.options.format
        if target == "quickbooks":
            writer.writerow(("Date", "Description", "Amount"))
        elif target == "zoho":
            writer.writerow(
                (
                    "Date",
                    "Vendor",
                    "Expense Account",
                    "Paid Through",
                    "Amount",
                    "Currency",
                    "Reference Number",
                )
            )
        else:
            writer.writerow(
                (
                    "Date",
                    "Merchant",
                    "Category",
                    "Ledger",
                    "Counterpart ledger",
                    "Entry",
                    "Original currency",
                    "Original amount",
                    "Reporting currency",
                    "Reporting amount",
                    "Known tax in reporting currency",
                    "Tax evidence",
                    "Reference",
                    "Receipt ID",
                    "Snapshot fingerprint",
                )
            )
        for row in self.rows:
            if target == "quickbooks":
                day = "/".join(reversed(row["date"].split("-")))
                writer.writerow(
                    (
                        day,
                        csv_text(row["merchant"]),
                        rounded(-Decimal(row["converted"]), self.snapshot["currency"]),
                    )
                )
            elif target == "zoho":
                writer.writerow(
                    (
                        row["date"],
                        csv_text(row["merchant"]),
                        csv_text(row["ledger"]),
                        csv_text(self.options.offset_ledger),
                        row["converted"],
                        self.snapshot["currency"],
                        csv_text(row["reference"]),
                    )
                )
            else:
                writer.writerow(
                    (
                        row["date"],
                        csv_text(row["merchant"]),
                        row["category"],
                        csv_text(row["ledger"]),
                        csv_text(self.options.offset_ledger),
                        "refund" if Decimal(row["converted"]) < 0 else "expense",
                        row["currency"],
                        row["total"],
                        self.snapshot["currency"],
                        row["converted"],
                        row["converted_tax"],
                        row["tax_evidence"],
                        csv_text(row["reference"]),
                        row["id"],
                        self.snapshot["fingerprint"],
                    )
                )
        return result.getvalue()

    def make_tally(self):
        envelope = XML.Element("ENVELOPE")
        header = XML.SubElement(envelope, "HEADER")
        XML.SubElement(header, "TALLYREQUEST").text = "Import Data"
        body = XML.SubElement(XML.SubElement(envelope, "BODY"), "IMPORTDATA")
        description = XML.SubElement(body, "REQUESTDESC")
        XML.SubElement(description, "REPORTNAME").text = "Vouchers"
        data = XML.SubElement(body, "REQUESTDATA")
        for row in self.rows:
            message = XML.SubElement(data, "TALLYMESSAGE")
            voucher = XML.SubElement(message, "VOUCHER", VCHTYPE="Journal", ACTION="Create")
            XML.SubElement(voucher, "DATE").text = row["date"].replace("-", "")
            XML.SubElement(voucher, "VOUCHERTYPENAME").text = "Journal"
            XML.SubElement(voucher, "GUID").text = row["id"]
            tax = row["converted_tax"] if row["converted_tax"] is not None else "Unknown"
            XML.SubElement(
                voucher, "NARRATION"
            ).text = f"{row['merchant']} / Receiptor {row['id']} / Tax: {tax} / {row['reference'] or ''}"
            amount = Decimal(row["converted"])
            for ledger, entry in ((row["ledger"], -amount), (self.options.offset_ledger, amount)):
                posting = XML.SubElement(voucher, "ALLLEDGERENTRIES.LIST")
                XML.SubElement(posting, "LEDGERNAME").text = ledger
                XML.SubElement(posting, "ISDEEMEDPOSITIVE").text = "Yes" if entry < 0 else "No"
                XML.SubElement(posting, "AMOUNT").text = rounded(entry, self.snapshot["currency"])
        return XML.tostring(envelope, encoding="utf-8", xml_declaration=True)


def register_accounting(api, db, owner, error):
    @api.post("/api/workspaces/{workspace_id}/accounting-export")
    def accounting_export(workspace_id: str, body: AccountingInput, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            scope = SimpleNamespace(
                id=workspace.id,
                currency=body.currency or workspace.currency,
                period_start=body.start,
                period_end=body.end,
            )
            canonical = make_snapshot(session, workspace)
            snapshot = (
                canonical
                if (scope.currency, scope.period_start, scope.period_end)
                == (workspace.currency, workspace.period_start, workspace.period_end)
                else make_snapshot(session, scope)
            )
            eligible = [
                row
                for row in snapshot["rows"]
                if row["inclusion"] == "verified" and (body.include_refunds or Decimal(row["converted"]) >= 0)
            ]
            records = {
                receipt.id: receipt
                for receipt in session.scalars(
                    select(Receipt).where(
                        Receipt.workspace_id == workspace.id, Receipt.id.in_([row["id"] for row in eligible])
                    )
                )
            }
            rows = []
            for row in eligible:
                receipt = records[row["id"]]
                payment_reference = (
                    receipt.result.get("metadata", {}).get("payment_review", {}).get("reference")
                )
                rows.append(
                    {
                        **row,
                        "ledger": body.category_ledgers.get(row["category"] or "uncategorized", "").strip(),
                        "reference": payment_reference
                        or receipt.fields.get("invoice_number", {}).get("value"),
                    }
                )
        errors = []
        if not rows:
            errors.append("There are no verified eligible records in this scope.")
        if any(row["inclusion"] == "fx_pending" and row["financial_ready"] for row in snapshot["rows"]):
            errors.append(
                "Historical FX is missing. Set this reporting currency in Settings and wait for rates."
            )
        if body.format in ("tally", "zoho"):
            if not body.offset_ledger:
                errors.append("Enter the counterpart or Paid Through account.")
            if missing := sorted({row["category"] or "uncategorized" for row in rows if not row["ledger"]}):
                errors.append("Map expense ledgers for " + ", ".join(missing) + ".")
            if any(row["ledger"].casefold() == body.offset_ledger.casefold() for row in rows):
                errors.append("An expense ledger cannot also be its own counterpart.")
        if body.format == "zoho" and any(Decimal(row["converted"]) < 0 for row in rows):
            errors.append(
                "The Zoho expenses template requires positive expenses. Export refunds separately as generic CSV."
            )
        if body.format == "tally" and any(not str(row["merchant"] or "").isprintable() for row in rows):
            errors.append("Review merchant text containing control characters before exporting XML.")
        generated = AccountingExport(snapshot, body, rows, errors)
        if body.preview:
            return {
                "fingerprint": snapshot["fingerprint"],
                "currency": scope.currency,
                "count": len(rows),
                "total": generated.total(),
                "errors": errors,
                "sample": [
                    {key: row[key] for key in ("date", "merchant", "ledger", "converted", "converted_tax")}
                    for row in rows[:8]
                ],
            }
        if body.fingerprint != snapshot["fingerprint"]:
            error(409, "stale_export", "The export scope changed. Preview before downloading.")
        if errors:
            error(422, "invalid_export", " ".join(errors))
        xml = body.format == "tally"
        ext = "xml" if xml else "csv"
        return Response(
            generated.make_tally() if xml else generated.make_csv(),
            media_type="application/xml" if xml else "text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="receiptor-{body.format}.{ext}"',
                "X-Receipt-Fingerprint": snapshot["fingerprint"],
            },
        )
