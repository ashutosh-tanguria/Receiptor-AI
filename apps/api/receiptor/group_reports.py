import csv
import io

from .ledger import csv_text
from .reports import ExpenseReport, report_fonts


def group_csv(view):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        (
            "section",
            "id",
            "label",
            "date",
            "currency",
            "amount",
            "secondary_amount",
            "balance",
            "status",
            "fingerprint",
        )
    )
    currency, fingerprint = view["currency"], view["fingerprint"]

    def row(section, identifier, label, date, amount, secondary="", balance="", status=""):
        writer.writerow(
            (
                section,
                identifier,
                csv_text(label),
                date,
                currency,
                amount,
                secondary,
                balance,
                status,
                fingerprint,
            )
        )

    row(
        "group",
        view["id"],
        view["name"],
        "",
        view["allocated_total"],
        view["unfunded"],
        status="review" if view["stale"] else "recorded",
    )
    for person in view["participants"]:
        balance = view["balances"][person["id"]]
        row("participant", person["id"], person["name"], "", balance["paid"], balance["owes"], balance["net"])
    for expense in view["allocations"]:
        row(
            "allocation",
            expense["receipt_id"],
            expense["merchant"],
            expense["date"],
            expense["amount"],
            expense["unfunded"],
            status="review" if expense["stale"] else "recorded",
        )
        for person in view["participants"]:
            identifier = person["id"]
            row(
                "share",
                expense["receipt_id"],
                person["name"],
                expense["date"],
                expense["shares"].get(identifier, ""),
                expense["paid"].get(identifier, ""),
            )
        if amount := expense["paid"].get("fund"):
            row("fund_payment", expense["receipt_id"], expense["merchant"], expense["date"], amount)
    for transfer in view["transfers"]:
        row(
            transfer["kind"],
            transfer["id"],
            transfer["note"],
            transfer["date"],
            transfer["amount"],
            status=transfer["status"],
        )
    for key, amount in view["fund"].items():
        row("fund", key, key, "", amount)
    return stream.getvalue()


def group_pdf(view):
    pdf = ExpenseReport(format="A4")
    pdf.set_margins(15, 13, 15)
    pdf.set_auto_page_break(True, margin=20)
    pdf.set_title("Receiptor AI group statement")
    people = {person["id"]: person["name"] for person in view["participants"]}
    strings = [view["name"], *people.values(), *(item["merchant"] for item in view["allocations"])]
    report_fonts(pdf, [{"merchant": item, "filename": ""} for item in strings])
    pdf.add_page()
    pdf.heading("Group statement", 25)
    pdf.paragraph(view["name"], 14)
    code = view["currency"]
    pdf.paragraph(
        f"Allocated expense total {code} {view['allocated_total']} · Unfunded {code} {view['unfunded']}"
    )
    pdf.paragraph(f"Group snapshot {view['fingerprint']}", 8)
    if view["stale"]:
        pdf.paragraph("Some receipt allocations require review. Balances reflect the recorded allocations.")
    pdf.heading("Participant balances")
    pdf.grid(
        ("Participant", "Paid to merchants", "Owed share", "Outstanding balance"),
        [
            (
                name,
                view["balances"][identifier]["paid"],
                view["balances"][identifier]["owes"],
                view["balances"][identifier]["net"],
            )
            for identifier, name in people.items()
        ],
        (1.35, 1, 1, 1),
    )
    pdf.paragraph(f"Positive balances are receivable. Negative balances are payable. Values in {code}.", 8)
    if view["allocations"]:
        references = {
            expense["receipt_id"]: f"R{index:03d}" for index, expense in enumerate(view["allocations"], 1)
        }
        pdf.heading("Receipt allocations")
        pdf.grid(
            ("Merchant and source", "Date", "Allocated", "Unfunded", "Status"),
            [
                (
                    f"{expense['merchant'] or 'Receipt'}\n{references[expense['receipt_id']]}",
                    expense["date"],
                    expense["amount"],
                    expense["unfunded"],
                    "Review" if expense["stale"] else "Recorded",
                )
                for expense in view["allocations"]
            ],
            (2.2, 1, 1, 1, 1),
        )
    pdf.heading("Shared funds")
    pdf.grid(
        ("Contributions", "Paid to merchants", "Funds returned", "Reimbursements", "Cash remaining"),
        [
            tuple(
                view["fund"][key] for key in ("contributions", "spent", "returned", "reimbursed", "remaining")
            )
        ],
        (1, 1, 1, 1, 1),
    )
    if view["transfers"]:
        pdf.heading("Recorded transfers")
        pdf.grid(
            ("Date", "Type", "Sender", "Receiver", "Amount", "Status"),
            [
                (
                    item["date"],
                    item["kind"].replace("_", " ").capitalize(),
                    people.get(item["sender"], "Group fund"),
                    people.get(item["receiver"], "Group fund"),
                    item["amount"],
                    item["status"].capitalize(),
                )
                for item in view["transfers"]
            ],
            (1, 1.12, 1.04, 1.04, 1, 0.85),
        )
    if view["allocations"]:
        pdf.heading("Source index")
        pdf.grid(
            ("Reference", "Receipt ID"),
            [(label, identifier) for identifier, label in references.items()],
            (1, 3),
        )
    return bytes(pdf.output())
