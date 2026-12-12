import re
import unicodedata
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .schema import CATEGORIES, CORE, FIELDS, Claim, Extraction, exponent, normalize, number

MONEY_DIGITS = (
    r"(?:\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{1,2})?|(?:\d{1,3}(?:[., \u202f\xa0]\d{3})+|\d+)(?:[.,]\d{1,3})?)"
)
AMOUNT = re.compile(rf"(?<![\w\d.,])(?:\(\s*{MONEY_DIGITS}\s*\)|(?:[-−]\s*)?{MONEY_DIGITS})(?![\d.,])")
LABELS = {
    "total": r"^(?:(?:grand|invoice|refund|order|receipt|receipt\s+grand|amount)\s+total|"
    r"total(?:\s+(?:ttc|general|général))?)(?=\s|[:=₹€£$]|$)|^税込\s*合計|^合計|^कुल",
    "subtotal": r"^(?:sub[ -]?total|sous[ -]?total|net amount|taxable (?:value|amount))(?=\s|[:=]|$)",
    "discount": r"^(?:discount(?: amount)?|remise)(?=\s|:|$)",
    "tip": r"^(?:tip|gratuity)(?=\s|:|$)",
    "service_charge": r"^service\s+(?:charge|fee)(?=\s|:|$)",
    "shipping": r"^(?:shipping|delivery (?:fee|charge)|handling fee)(?=\s|:|$)",
    "rounding": r"^(?:round(?:ing)?(?: adjustment|[ -]off)?)(?=\s|:|$)",
}
DATE_LABEL = r"^(?:date(?:\s+(?:of purchase|d'achat))?|invoice date|日\s*付|तारीख)(?=\s|:|\d|$)"
INVOICE = (
    r"^(?:invoice(?:\s+(?:number|no\.?|#))?|facture|credit note|領\s*収\s*書)\s*[:#]?\s*([\w-]*\d[\w-]*)"
)
MONEY_FIELDS = (*LABELS, "tax")
RISKY_TOTAL = r"\b(?:savings|discount|paid|balance|due|cashback|vat|tva|iva|igst|cgst|sgst|utgst|cess|gst|tax|before|change|items|quantity)\b"
SYMBOLS = {"₹": "INR", "€": "EUR", "£": "GBP"}
INR_PREFIX = re.compile(r"(?<!\w)(?:inr|rs\.?)\s*(?=[+−-]?\s*\d)", re.IGNORECASE)
PAYMENT_METHOD = re.compile(
    r"^(?:payment (?:method|mode)|paid (?:by|via|with))\s*[:=]?\s*"
    r"(upi|cash|credit card|debit card|card|bank transfer|net banking)(?:\b|$)"
)
PAYMENT_AMOUNT_LABEL = re.compile(
    r"^(?:amount(?: paid| received| sent| credited| debited)?|payment amount|transfer amount|"
    r"refund amount|total paid)(?:\s*[:=]\s*|\s+)",
    re.IGNORECASE,
)
MONEY_LINE = re.compile(
    rf"(?P<prefix>₹|€|£|rs\.?|[a-z]{{3}})?\s*(?P<amount>[+−-]?\s*{MONEY_DIGITS})"
    r"\s*(?P<suffix>₹|€|£|rs\.?|[a-z]{3})?",
    re.IGNORECASE,
)
CATEGORY_HINTS = {
    "food": r"cafe|café|restaurant|pizza|bakery|bistro|coffee|lunch|diner|burger|canteen|grocery",
    "travel": r"\brail\b|transit|taxi|airline|parking|metro|bus ticket|train ticket|fuel",
    "accommodation": r"hotel|hôtel|lodg|guesthouse|resort|hostel",
    "shopping": r"shop\b|outfitters|market|clothing|文\s*具\s*店|retail",
    "subscriptions": r"subscription|software|monthly plan|membership",
    "office": r"stationery|office supplies|printing",
}
ITEM = re.compile(r"^(.{1,100}?)\s*[x×]\s*([\d.,]+)\s*@\s*([\d.,]+)\s*=\s*([\d.,]+)\s*$", re.IGNORECASE)
PAYMENT_HEADING = re.compile(
    r"^(?:payment|transaction|upi transfer|bank transfer) (?:confirmation|successful|succeeded|completed|failed|pending|declined)\b"
)
HISTORY_HEADING = re.compile(r"^(?:payment|transaction) history\b")
HISTORY_ROW = re.compile(r"\b(?:debit|credit)[^a-z]{1,6}(?:success(?:ful)?|failed|pending)\b")
ORDER_HEADING = re.compile(r"^order (?:confirmation|placed|cancelled|canceled|confirmed)\b")


def simplify(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def parse_amount(token: str, currency: str | None = None) -> str | None:
    value = re.sub(r"\s", "", token.replace("−", "-"))
    if value.startswith("(") and value.endswith(")"):
        value = "-" + value[1:-1]
    if currency == "INR" and re.fullmatch(r"[+-]?(?:\d{1,3}|\d{1,2}(?:,\d{2})+),\d{3}(?:\.\d{1,2})?", value):
        value = value.replace(",", "")
    elif re.fullmatch(r"[+-]?\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{1,2})?", value):
        return None
    if "," in value and "." in value:
        separator = "," if value.rfind(",") > value.rfind(".") else "."
        value = value.replace("." if separator == "," else ",", "").replace(separator, ".")
    elif "," in value or "." in value:
        separator = "," if "," in value else "."
        parts = value.split(separator)
        if len(parts) > 2:
            if not all(len(part) == 3 for part in parts[1:]):
                return None
            value = "".join(parts)
        elif len(parts[-1]) == 3 and exponent(currency) != 3:
            # An unlabeled single thousands/decimal separator can represent either value.
            return None
        else:
            value = value.replace(",", ".")
    val = number(value)
    return format(val, "f") if val is not None else None


def money_currency(text: str) -> str | None:
    codes = {
        code
        for code in re.findall(r"\b[A-Z]{3}\b", text.upper())
        if code != "ALL" and exponent(code) is not None
    }
    codes.update(code for symbol, code in SYMBOLS.items() if symbol in text)
    if INR_PREFIX.search(text) or re.search(r"(?<=\d)\s+rs\.?\s*$", text, re.IGNORECASE):
        codes.add("INR")
    return next(iter(codes)) if len(codes) == 1 else None


def payment_money_line(text: str, *, history: bool = False) -> tuple[str | None, str] | None:
    label = PAYMENT_AMOUNT_LABEL.match(text)
    residual = text[label.end() :] if label else text
    if history:
        residual = re.split(
            r"\s*[|·]\s*(?=(?:debit|credit|success|failed|pending)\b)", residual, 1, flags=re.IGNORECASE
        )[0]
    match = MONEY_LINE.fullmatch(residual.strip())
    if not match:
        return None
    markers = [part for part in (match["prefix"], match["suffix"]) if part]
    currencies = {("INR" if part.lower().rstrip(".") == "rs" else money_currency(part)) for part in markers}
    if None in currencies or len(currencies) > 1 or (not markers and not label):
        return None
    currency = next(iter(currencies), None)
    amount = parse_amount(match["amount"], currency)
    return (currency, amount) if amount is not None else None


def payment_money_claims(lines: list[dict], *, history: bool = False):
    previous = {}
    for line in lines:
        text = line["text"].strip()
        before = previous.get((line["page"], line["kind"]), "")
        previous[(line["page"], line["kind"])] = simplify(text).rstrip(":")
        if not PAYMENT_AMOUNT_LABEL.match(text) and re.fullmatch(
            r"(?:(?:available|closing|opening|account|wallet|remaining) )?balance|"
            r"(?:service |transfer |processing )?fees?|(?:cashback|rewards?|discount|offers?)(?: (?:up to|earned|available))?|tax",
            before,
        ):
            continue
        if claim := payment_money_line(text, history=history):
            yield claim, line


def source_date(text: str) -> str | None:
    for rx in (
        r"(?<!\d)(\d{4})[-/.年]\s*(\d{1,2})[-/.月]\s*(\d{1,2})(?!\d)",
        r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)",
    ):
        matches = re.search(rx, text)
        if not matches:
            continue
        a, b, c = map(int, matches.groups())
        if len(matches[1]) == 4:
            year, month, day = a, b, c
        elif a > 12 or b > 12 or a == b:
            year, month, day = c, min(a, b), max(a, b)
        else:
            return None
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    for match in re.finditer(r"\b(?:(\d{1,2})\s+([a-zéû.]+)|([a-zéû.]+)\s+(\d{1,2})),?\s+(\d{4})\b", text):
        m = (match[2] or match[3]).rstrip(".")
        months = (
            "jan/ janvier",
            "feb/fév/février",
            "mar/mars",
            "apr/avr/avril",
            "may/mai",
            "jun/juin",
            "jul/juil/juillet",
            "aug/août",
            "sep/sept/septembre",
            "oct/octobre",
            "nov/novembre",
            "dec/déc/décembre",
        )
        idx = next(
            (
                i
                for i, names in enumerate(months, 1)
                if m[:3] in names.replace(" ", "").split("/") or m in names.split("/")
            ),
            None,
        )
        if idx:
            try:
                return date(int(match[5]), idx, int(match[1] or match[4])).isoformat()
            except ValueError:
                return None
    return None


def payment_names(lines):
    for label in lines:
        if not good_line(label):
            continue
        label_text = label["text"].strip()
        inline = re.match(
            r"^(?:paid to|sent to|received from|payee|merchant)\s*:?\s+(.+)$", label_text, re.IGNORECASE
        )
        if inline:
            yield inline[1][:120], label
        elif re.fullmatch(
            r"(?:paid to|sent to|received from|payee|merchant)\s*:?", label_text, re.IGNORECASE
        ) and label.get("box"):
            x, y, _, height = label["box"]
            choices = [
                line
                for line in lines
                if good_line(line)
                and line.get("box")
                and line["page"] == label["page"]
                and x - height <= line["box"][0] <= x + height * 6
                and y < line["box"][1] <= y + height * 5
                and re.fullmatch(r"[^\W\d_][\w .'’&-]{1,95}", line["text"].strip())
                and not re.search(
                    r"^(?:debited|credited|transaction|payment|bank|UPI|transfer details)\b",
                    line["text"],
                    re.IGNORECASE,
                )
            ]
            if choices:
                line = min(choices, key=lambda item: item["box"][1])
                yield line["text"].strip(), line


def critical_candidates(lines: list[dict]) -> dict[str, list[tuple[str, dict]]]:
    found = defaultdict(list)
    currency = source_money_currency(lines)
    payment = source_payment_kind(lines) == "payment"
    for line in lines:
        text = simplify(line["text"])
        if not text:
            continue
        for field, label in LABELS.items():
            start = re.search(label, text)
            if not start:
                continue
            residual = text[start.end() :]
            if field == "total":
                residual = re.sub(
                    r"\(?\b(?:incl\.?|including|excl\.?|excluding)\s+(?:tax|vat|gst)\b\)?", " ", residual
                )
                if re.search(RISKY_TOTAL, residual):
                    continue
                if payment:
                    continue  # Payment evidence uses its own labels and standalone amount layout.
            # Percentages identify tax rates, not tax amounts.
            residual = re.sub(r"\(?\s*\d+(?:[.,]\d+)?\s*%\s*\)?", " ", residual)
            tokens = AMOUNT.findall(INR_PREFIX.sub(" ", residual))
            if len(tokens) == 1 and (value := parse_amount(tokens[0], currency)) is not None:
                found[field].append((value, line))
        if (re.search(DATE_LABEL, text) or payment and re.match(r"^(?:on\s+)?\d", text)) and (
            parsed_date := source_date(text)
        ):
            found["date"].append((parsed_date, line))
        document_currency = re.search(r"^(?:currency|devise|通\s*貨|मुद्रा)\s*[:=]?\s*(.*)", text)
        if document_currency or re.search(LABELS["total"], text):
            scope = document_currency[1] if document_currency else text
            if code := money_currency(scope):
                found["currency"].append((code, line))
    if payment:
        found["merchant"] = list(payment_names(lines))
        for (code, amount), line in payment_money_claims(lines):
            found["total"].append((amount, line))
            if code:
                found["currency"].append((code, line))
    for line in lines:
        invoice = re.search(INVOICE, line["text"], re.IGNORECASE)
        if invoice:
            found["invoice_number"].append((invoice[1], line))
    entries = tax_entries(lines, currency)
    aggregates = [entry for entry in entries if entry["aggregate"] and entry["status"] == "supported"]
    general = [entry for entry in aggregates if entry["label"] == "tax"]
    found["tax"] = [(entry["amount"], entry["line"]) for entry in general or aggregates]
    if not found["tax"]:
        del found["tax"]
    return found


def good_line(line: dict) -> bool:
    return line["kind"] == "pdf_text" or line.get("score", 0) >= 65


def source_payment_method(lines: list[dict]) -> str | None:
    methods = {
        match[1]
        for line in lines
        if good_line(line)
        if (match := PAYMENT_METHOD.match(simplify(line["text"])))
    }
    if len(methods) == 1:
        method = methods.pop()
        return method.upper() if method == "upi" else method.title()
    return None


def source_payment_kind(lines: list[dict]) -> str | None:
    text = {simplify(line["text"]) for line in lines if good_line(line)}
    if (
        any(HISTORY_HEADING.match(line) for line in text)
        or sum(bool(HISTORY_ROW.search(line) and AMOUNT.search(line)) for line in text) >= 2
    ):
        return "history"
    invoice_title = any(re.match(r"^tax invoice\b|^invoice (?:no|number)\b", line) for line in text)
    if any(ORDER_HEADING.match(line) for line in text) and (
        not invoice_title or any(re.match(r"^order cancelle?d\b", line) for line in text)
    ):
        return "order_confirmation"
    payment_heading = any(PAYMENT_HEADING.match(line) for line in text)
    reference = any(
        re.match(r"^(?:upi transaction id|utr|transaction id|reference(?: number)?)\b", line) for line in text
    )
    transfer = any(
        re.match(
            r"^(?:paid to|received from|sent to|credit(?:ed)?|debit(?:ed)?|payment (?:successful|failed|pending))\b",
            line,
        )
        for line in text
    )
    invoice = any(re.match(r"^(?:tax invoice|invoice (?:no|number)|gstin|subtotal)\b", line) for line in text)
    refund_notice = any(
        re.match(r"^refund (?:confirmation|processed|credited|received|successful|completed)\b", line)
        for line in text
    )
    transfer_heading = any(
        re.match(
            r"^(?:money |payment |transfer )?(?:received|sent|credited|debited)(?: successfully)?[.!]?$", line
        )
        for line in text
    )
    if not invoice and (
        payment_heading
        or refund_notice
        or reference
        and transfer
        or transfer_heading
        and any(payment_money_line(line) for line in text)
    ):
        return "payment"
    return None


def context_quote(quote: str, line: str) -> bool:
    return (
        not quote
        or simplify(quote) in simplify(line)
        or simplify(quote).replace(" ", "") in simplify(line).replace(" ", "")
    )


def same(name: str, first: str, second: str) -> bool:
    if name == "discount":
        return abs(Decimal(first)) == abs(Decimal(second))
    if name in MONEY_FIELDS:
        return Decimal(first) == Decimal(second)
    return (
        simplify(first).replace(" ", "") == simplify(second).replace(" ", "")
        if name == "merchant"
        else (simplify(first) == simplify(second))
    )


def field_status(value=None, confidence="unknown", status="missing", reason="", **data) -> dict:
    return {
        "value": value,
        "confidence": confidence,
        "status": status,
        "reasons": [reason] if reason else [],
        "raw_text": None,
        "quote": None,
        "page": None,
        "source_kind": None,
        "evidence_ref": None,
        "alternatives": [],
        "revision": 0,
        **data,
    }


def match_fields(extraction: Extraction, lines: list[dict], provider: str) -> dict:
    candidates = critical_candidates(lines)
    fields = {}
    payment = source_payment_kind(lines) == "payment"
    for name in FIELDS:
        field = getattr(extraction, name)
        if (name in MONEY_FIELDS and name != "total") or (
            payment and name in ("total", "currency", "date", "merchant")
        ):
            readings = [(value, line) for value, line in candidates.get(name, []) if good_line(line)]
            if (
                readings
                and all(same(name, readings[0][0], value) for value, _ in readings)
                and (
                    field is None
                    or normalize(name, field.value) is None
                    or same(name, readings[0][0], field.value)
                )
            ):
                printed, line = readings[0]
                field = Claim(value=printed, raw_text=printed, quote=line["text"][:300], page=line["page"])
        value = normalize(name, field.value) if field else None
        if value is None:
            fields[name] = field_status(
                reason="No category inferred" if name == "category" else "No unambiguous source value"
            )
            continue
        meta = {
            "raw_text": field.raw_text or field.quote,
            "quote": field.quote,
            "page": field.page,
            "source_kind": provider,
        }
        if name == "category":
            fields[name] = field_status(value, "medium", "inferred", "Inferred expense category", **meta)
            continue
        options = candidates.get(name, [])
        if name == "merchant" and not options:
            options = [
                (line["text"], line)
                for line in lines
                if line["page"] == field.page and same(name, value, line["text"])
            ]
        correct = [
            line
            for candidate, line in options
            if same(name, value, candidate)
            and line["page"] == field.page
            and context_quote(field.quote, line["text"])
        ]
        conflict = [
            candidate for candidate, line in options if good_line(line) and not same(name, value, candidate)
        ]
        if conflict:
            fields[name] = field_status(
                None,
                "low",
                "conflict",
                "Source and proposed value disagree or multiple readings exist",
                **meta,
                alternatives=list(dict.fromkeys([value, *conflict]))[:8],
            )
        elif correct:
            source = next((line for line in correct if line["kind"] == "ocr" and good_line(line)), correct[0])
            confidence = "high" if good_line(source) else "medium"
            fields[name] = field_status(
                value,
                confidence,
                "supported" if confidence == "high" else "weak",
                "Matched source evidence" if confidence == "high" else "OCR legibility needs review",
                **{
                    **meta,
                    "quote": source["text"],
                    "source_kind": source["kind"],
                    "evidence_ref": source["id"],
                },
            )
        else:
            # A model-only proposal remains visible as an alternative, never as an admitted printed claim.
            fields[name] = field_status(
                None,
                "low",
                "unsupported",
                "No matching labeled source evidence",
                **meta,
                alternatives=[value],
            )
    return fields


TAX_LABEL = re.compile(
    r"^(?P<total>total\s+)?(?:(?:including|includes|incl\.?|of which)\s+)?"
    r"(?P<label>cgst|sgst|igst|utgst|(?:gst\s+)?cess|gst|vat|tva|iva|sales[ -]tax|tax)\b"
    r"(?!\s+(?:invoice|registration|identification|id|number|breakdown|code)\b)"
)
PERCENT = re.compile(r"(?<![\d.,])\d+(?:[.,]\d+)?\s*%")


def source_money_currency(lines: list[dict]) -> str | None:
    codes = {
        code
        for line in lines
        if good_line(line)
        and (
            re.search(LABELS["total"], simplify(line["text"]))
            or re.match(r"^(?:currency|devise)\b", simplify(line["text"]))
        )
        if (code := money_currency(line["text"]))
    }
    return next(iter(codes)) if len(codes) == 1 else None


def tax_entries(lines: list[dict], currency: str | None = None) -> list[dict]:
    entries = defaultdict(list)
    for line in lines:
        text = simplify(line["text"])
        match = TAX_LABEL.match(text)
        if not match:
            continue
        label = match["label"].replace("-", " ")
        label = {"tva": "vat", "iva": "vat", "gst cess": "cess"}.get(label, label)
        residual = text[match.end() :]
        rates = PERCENT.findall(residual)
        rate = rates[0].rstrip(" %").replace(",", ".") if len(rates) == 1 else None
        amount_text = PERCENT.sub(" ", residual)
        tokens = AMOUNT.findall(amount_text)
        if (
            len(tokens) == 2
            and rate
            and re.search(
                r"\b(?:on|sur|base)\s*[:=]?\s*(?:[a-z]{3}\s+)?$", amount_text[: amount_text.find(tokens[0])]
            )
        ):
            # An explicitly labeled base precedes the tax amount.
            tokens = tokens[1:]
        amount = parse_amount(tokens[0], currency) if len(tokens) == 1 and len(rates) <= 1 else None
        # A statement about tax treatment, with no numeric field, is not a tax charge.
        if (
            amount is None
            and not rates
            and not tokens
            and re.fullmatch(
                r"[\s:()=-]*(?:inclusive|exclusive|included|excluded|applies|comprise dans le total|incluse dans le total)?[\s:()=-]*",
                residual,
            )
            and not re.search(r"[:=]", residual)
        ):
            continue
        status = (
            "supported"
            if amount is not None and good_line(line)
            else "weak"
            if amount is not None
            else "missing"
        )
        key = (label, bool(match["total"]), Decimal(rate) if rate else None, number(amount))
        entries[key].append(
            {
                "label": label,
                "rate": rate,
                "amount": amount,
                "line": line,
                "status": status,
                "aggregate": bool(match["total"]) or label == "tax",
            }
        )
    result = []
    for candidates in entries.values():
        ranked = sorted(
            candidates,
            key=lambda part: (part["status"] == "supported", bool(part["line"].get("box"))),
            reverse=True,
        )
        primary = ranked[0]
        result.append(primary)
        distinct = [primary["line"]]
        for part in ranked[1:]:
            line = part["line"]
            box = line.get("box")
            if part["aggregate"] or part["status"] != "supported" or not box or not distinct[0].get("box"):
                continue
            if any(
                prev["page"] == line["page"]
                and min(prev["box"][1] + prev["box"][3], box[1] + box[3]) > max(prev["box"][1], box[1])
                for prev in distinct
            ):
                continue
            result.append(part)
            distinct.append(line)
    gst_parts = any(entry["label"] in {"cgst", "sgst", "igst", "utgst"} for entry in result)
    labels = {entry["label"] for entry in result if not entry["aggregate"]}
    for entry in result:
        label = entry["label"]
        if label == "gst" and gst_parts:
            entry["aggregate"] = True
        elif (
            labels == {label}
            and label in {"gst", "vat", "sales tax"}
            and sum(part["label"] == label and not part["aggregate"] for part in result) == 1
        ):
            # A single named tax also serves as the printed total if no other tax is itemized.
            entry["aggregate"] = True
            entry["also_component"] = True
    return result


def local_extract(lines: list[dict]) -> Extraction:
    candidates = critical_candidates(lines)
    claims = {}
    for field, options in candidates.items():
        selected = next(((value, line) for value, line in options if good_line(line)), options[0])
        value, line = selected
        claims[field] = Claim(value=value, quote=line["text"][:300], raw_text=value, page=line["page"])
    first_page = [line for line in lines if line["page"] == 1]
    first_page.sort(key=lambda line: line["kind"] != "pdf_text")
    source_kind = source_payment_kind(lines)
    for line in first_page[:12] if source_kind != "payment" else ():
        text = simplify(line["text"])
        if (
            not re.search(r"receipt|synthetic|invoice|facture|tax invoice|credit note|total|sample\s*-", text)
            and not re.search(DATE_LABEL, text)
            and not re.search(r"[:=]|\d{2,}", text)
            and re.search(r"[^\W\d_]", text)
            and len(text) >= 4
        ):
            raw = line["text"][:180]
            merchant = re.sub(r"(?<=[一-龯ぁ-んァ-ン])\s+(?=[一-龯ぁ-んァ-ン])", "", raw)
            claims["merchant"] = Claim(value=merchant, quote=raw, raw_text=raw, page=1)
            break
    text = " ".join(simplify(line["text"]) for line in lines if good_line(line))
    if not text:
        return Extraction()
    merchant_text = claims["merchant"].value if "merchant" in claims else ""
    cat = next(
        (
            category
            for category in CATEGORIES
            if category in CATEGORY_HINTS and re.search(CATEGORY_HINTS[category], simplify(merchant_text))
        ),
        None,
    )
    if cat:
        claims["category"] = Claim(value=cat)
    refund = any(
        re.search(r"^refund\s+total|^credit\s+note", simplify(line["text"])) and good_line(line)
        for line in lines
    )
    invoice = any(
        re.match(r"^(?:tax invoice|invoice (?:no|number))\b", simplify(line["text"]))
        for line in lines
        if good_line(line)
    )
    kind = source_kind or (
        "refund" if refund else "invoice" if invoice else "receipt" if claims else "unknown"
    )
    tax_lines = " ".join(simplify(line["text"]) for _, line in candidates.get("tax", []))
    components = [
        entry
        for entry in tax_entries(lines, source_money_currency(lines))
        if entry["status"] == "supported" and (not entry["aggregate"] or entry.get("also_component"))
    ]
    inclusive = ("inclusive" in tax_lines or "税込" in text) and "exclusive" not in tax_lines
    exclusive = ("sous-total ht" in text and "total ttc" in text) or "tax exclusive" in tax_lines
    tax_inclusion = "inclusive" if inclusive else "exclusive" if exclusive else "unknown"
    seen = set()
    items = []
    for line in lines:
        match = ITEM.fullmatch(line["text"].strip())
        if not match or not good_line(line):
            continue
        description, quantity, price, amount = match.groups()
        amount = parse_amount(amount)
        if amount is None or (line["page"], simplify(description)) in seen:
            continue
        seen.add((line["page"], simplify(description)))
        items.append(
            {
                "description": description,
                "quantity": parse_amount(quantity),
                "unit_price": parse_amount(price),
                "amount": amount,
                "quote": line["text"][:300],
                "page": line["page"],
            }
        )
    return Extraction.model_validate(
        {
            **claims,
            "document_kind": kind,
            "total_kind": "total" if "total" in claims else "unknown",
            "tax_inclusion": tax_inclusion,
            "line_items": items[:60],
            "line_basis": "gross" if inclusive else "unknown",
            "breakdown_complete": "subtotal" in claims and ("tax" in claims or bool(components)),
            "tax_components": [
                {
                    "label": item["label"],
                    "rate": item["rate"],
                    "amount": Claim(
                        value=item["amount"],
                        quote=item["line"]["text"][:300],
                        raw_text=item["amount"],
                        page=item["line"]["page"],
                    ),
                }
                for item in components
            ],
        }
    )


def unresolved(fields: dict) -> list[str]:
    return [name for name in CORE if fields[name]["status"] not in ("supported", "confirmed")]
