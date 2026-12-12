from decimal import Decimal
from pathlib import Path

from fpdf import FPDF, FontFace

INK = (16, 24, 40)
BLUE = (7, 92, 202)
PAPER = (247, 249, 252)
FONT_ROOT = Path("/usr/share/fonts")
LABELS = {
    "verified": "Verified",
    "provisional": "Provisional",
    "unknown": "Missing fields",
    "fx_pending": "Awaiting FX",
    "possible_duplicate": "Possible duplicate",
    "excluded": "Excluded duplicate",
    "processing": "Processing",
    "outside_period": "Outside period",
    "payment_held": "Payment held",
}


class ExpenseReport(FPDF):
    def header(self):
        self.set_font("DejaVu", "B", 9)
        self.set_text_color(*BLUE)
        self.cell(text="RECEIPTOR AI  /  EXPENSE REPORT", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*BLUE)
        self.line(self.l_margin, self.get_y() + 2, self.w - self.r_margin, self.get_y() + 2)
        self.ln(8)
        self.set_text_color(*INK)

    def footer(self):
        self.set_y(-14)
        self.set_font("DejaVu", size=8)
        self.set_text_color(*BLUE)
        self.cell(text=f"Private workspace report  /  Page {self.page_no()}", align="R", w=self.epw)

    def paragraph(self, text: str, size: int = 9):
        self.set_font("DejaVu", size=size)
        self.multi_cell(self.epw, 5, text, new_x="LMARGIN", new_y="NEXT")

    def heading(self, text: str, size: int = 14):
        if self.will_page_break(45):
            self.add_page()
        self.ln(3)
        self.set_font("DejaVu", "B", size)
        self.cell(text=text, h=12, new_x="LMARGIN", new_y="NEXT")

    def grid(self, headings, rows, widths):
        self.set_font("DejaVu", size=8)
        self.set_draw_color(225, 231, 239)
        with self.table(
            col_widths=widths,
            text_align="LEFT",
            line_height=4.2,
            padding=(2, 2),
            borders_layout="HORIZONTAL_LINES",
            headings_style=FontFace(emphasis="B", color=INK, fill_color=(234, 242, 255)),
            cell_fill_color=PAPER,
            cell_fill_mode="ROWS",
        ) as table:
            table.row(headings)
            for row in rows:
                table.row(row)
        self.ln(4)


def report_fonts(pdf: ExpenseReport, rows: list[dict]):
    regular = FONT_ROOT / "truetype/dejavu/DejaVuSans.ttf"
    pdf.add_font("DejaVu", fname=regular)
    pdf.add_font("DejaVu", style="B", fname=regular.with_name("DejaVuSans-Bold.ttf"))
    names = "".join((row["merchant"] or "") + row["filename"] for row in rows)
    fallback = []
    for family, path, start, end in (
        ("Indic", "truetype/noto/NotoSansDevanagari-Regular.ttf", 0x0900, 0x097F),
        ("Arabic", "truetype/noto/NotoSansArabic-Regular.ttf", 0x0600, 0x06FF),
        ("CJK", "opentype/noto/NotoSansCJK-Regular.ttc", 0x3000, 0x9FFF),
        ("Hangul", "opentype/noto/NotoSansCJK-Regular.ttc", 0xAC00, 0xD7AF),
    ):
        if any(start <= ord(char) <= end for char in names):
            pdf.add_font(
                family, fname=FONT_ROOT / path, collection_font_number=1 if family == "Hangul" else 0
            )
            fallback.append(family)
    pdf.set_fallback_fonts(fallback, exact_match=False)
    pdf.set_text_shaping(True)


def expense_cells(row: dict, currency: str, reference: str) -> tuple[str, ...]:
    fx = row["fx"] or {}
    amount = f"{row['currency'] or ''} {row['total']}".strip() if row["total"] is not None else "Unknown"
    fx_details = "Unavailable"
    if fx:
        dates = fx["requested_date"]
        if fx["observed_date"] != dates:
            dates += f" / {fx['observed_date']}"
        fx_details = f"{fx['source']} · {fx['rate']}\n{dates}"
    return (
        row["date"] or "Unknown",
        row["merchant"] or row["filename"],
        amount,
        f"{currency} {row['converted']}",
        f"{currency} {row['converted_tax']}" if row["converted_tax"] is not None else "Unresolved",
        fx_details,
        reference,
    )


def render_pdf(snapshot: dict) -> bytes:
    rows, currency, counts = (snapshot[key] for key in ("rows", "currency", "counts"))
    verified = [row for row in rows if row["inclusion"] == "verified"]
    references = {row["id"]: f"R{index:03d}" for index, row in enumerate(rows, 1)}
    pdf = ExpenseReport(format="A4")
    pdf.set_margins(15, 13, 15)
    pdf.set_auto_page_break(True, margin=20)
    tax_review = [row for row in verified if row["tax_evidence"] in ("conflict", "partial")]
    pdf.set_title("Receiptor AI expense report")
    pdf.set_author("Receiptor AI")
    report_fonts(pdf, rows)
    pdf.add_page()

    pdf.heading("Spending statement", 25)
    start = snapshot["period_start"] or "Earliest date"
    end = snapshot["period_end"] or "Latest date"
    pdf.paragraph(f"{start} to {end}  /  Reporting currency {currency}")
    pdf.heading(f"{currency} {snapshot['totals']['verified']}", 21)
    pdf.paragraph(f"Verified net spending from {counts['verified']} source records")
    known_tax = snapshot["dashboard"]["tax"]["known"]
    pdf.grid(
        ("Verified refunds", "Known verified tax", "Outstanding review", "Excluded records"),
        [
            (
                f"{currency} {snapshot['totals']['refunds']}",
                f"{currency} {known_tax['amount']}" if known_tax else "Unknown",
                str(snapshot["dashboard"]["review"]),
                str(counts["excluded"] + counts["outside_period"]),
            )
        ],
        (1, 1, 1, 1),
    )
    pdf.paragraph(f"Snapshot fingerprint  {snapshot['fingerprint']}", 8)
    pdf.paragraph(f"Inclusion policy {snapshot['policy']}. Tax coverage includes supported or confirmed tax.")
    categories = snapshot["series"]["categories"]
    if categories:
        pdf.heading("Spending by category")
        pdf.grid(
            ("Category", f"Verified net spending ({currency})"),
            [(item["label"] or "Uncategorized", item["amount"]) for item in categories],
            (1, 1),
        )
    tax_months = snapshot["dashboard"]["tax"]["months"]
    if tax_months:
        pdf.heading("Known tax by month and type")
        pdf.grid(
            ("Month", "Tax type", f"Verified tax ({currency})"),
            [
                (month["label"], label.upper(), point["amount"])
                for month in tax_months
                for label, point in sorted(month["parts"].items())
            ],
            (1, 1, 1),
        )

    for heading, expenses in (
        ("Verified expenses", [row for row in verified if Decimal(row["total"]) >= 0]),
        ("Verified refunds", [row for row in verified if Decimal(row["total"]) < 0]),
    ):
        if expenses:
            pdf.heading(heading)
            pdf.grid(
                (
                    "Date",
                    "Merchant",
                    "Original",
                    "Reported",
                    "Known tax",
                    "FX source / rate / dates¹",
                    "Ref.",
                ),
                [expense_cells(row, currency, references[row["id"]]) for row in expenses],
                (21, 36, 25, 25, 24, 36, 13),
            )
    if verified:
        pdf.paragraph(
            "¹ FX dates show requested then observed date. One date indicates an observation on the requested date.",
            8,
        )
    tracked_payments = [row for row in verified if row.get("payment_state") in ("reconciled", "partial")]
    if tracked_payments:
        pdf.heading("Linked payment evidence")
        pdf.paragraph(
            "Balances are in each receipt's original currency. Linked payments are already represented by the expense total.",
            8,
        )
        pdf.grid(
            ("Source", "Currency", "Linked payments", "Unlinked balance", "Coverage"),
            [
                (
                    references[row["id"]],
                    row["currency"],
                    row["paid"],
                    row["due"],
                    row["payment_state"].capitalize(),
                )
                for row in tracked_payments
            ],
            (1, 1, 1.4, 1.4, 1.2),
        )
    for heading, subset in (
        (
            "Outstanding review",
            [row for row in rows if row["needs_review"] and row["inclusion"] != "verified"],
        ),
        (
            "Excluded and processing records",
            [row for row in rows if not row["needs_review"] and row["inclusion"] != "verified"],
        ),
    ):
        if subset:
            pdf.heading(heading)
            pdf.grid(
                ("Source document", "State", "Original claim", "Review notes", "Ref."),
                [
                    (
                        row["filename"],
                        LABELS[row["inclusion"]],
                        f"{row['currency'] or ''} {row['total']}".strip()
                        if row["total"] is not None
                        else "Unknown",
                        ", ".join(flag.replace("_", " ").capitalize() for flag in row["flags"])
                        or (row["job"]["error"] or "").replace("_", " "),
                        references[row["id"]],
                    )
                    for row in subset
                ],
                (50, 29, 28, 60, 13),
            )
    if tax_review:
        pdf.heading("Verified expenses with tax to review")
        pdf.grid(
            ("Source document", "Tax evidence", "Ref."),
            [
                (row["filename"], row["tax_evidence"].capitalize(), references[row["id"]])
                for row in tax_review
            ],
            (78, 40, 62),
        )
    if rows:
        pdf.heading("Source index")
        pdf.grid(
            ("Ref.", "Source ID", "Original filename", "Pages", "Rev."),
            [
                (references[row["id"]], row["id"], row["filename"], str(row["pages"]), str(row["revision"]))
                for row in rows
            ],
            (13, 76, 61, 14, 16),
        )
    return bytes(pdf.output())
