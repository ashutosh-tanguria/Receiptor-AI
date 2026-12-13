import io
import math
import os
import re
import shutil
import subprocess
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, UnidentifiedImageError

from .config import Settings
from .evidence import (
    LABELS,
    PAYMENT_AMOUNT_TITLE,
    PAYMENT_HEADING,
    PAYMENT_NOISE,
    PAYMENT_SECTION,
    TAX_LABEL,
    critical_candidates,
    good_line,
    local_extract,
    match_fields,
    payment_money_line,
    simplify,
    source_date,
    source_money_currency,
    source_payment_kind,
    tax_entries,
    unresolved,
)

PDF_LOCK = Lock()  # PDFium must never be entered from two threads.
MAX_PIXELS = 16_000_000
PREVIEW_EDGE = 1850


class DocumentError(ValueError):
    pass


@dataclass
class Page:
    index: int
    image: bytes
    width: int
    height: int
    text: str


def clean_filename(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable()).strip()[:160] or "receipt"


def inspect_document(data: bytes, max_pages: int) -> tuple[str, int]:
    if data.startswith(b"%PDF-"):
        try:
            with PDF_LOCK, pdfium.PdfDocument(data) as pdf:
                count = len(pdf)
                if not 0 < count <= max_pages:
                    raise DocumentError(f"PDF must contain 1–{max_pages} pages")
                if any(
                    not 0 < min(pdf.get_page_size(i)) <= max(pdf.get_page_size(i)) <= 3600
                    for i in range(count)
                ):
                    raise DocumentError("PDF page dimensions exceed the processing limit")
                return "application/pdf", count
        except pdfium.PdfiumError as error:
            raise DocumentError("Unreadable or encrypted PDF") from error
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as image:
            if image.width * image.height > MAX_PIXELS or min(image.size) < 32:
                raise DocumentError("Image dimensions exceed the processing limits")
            if getattr(image, "n_frames", 1) != 1:
                raise DocumentError("Animated images are unsupported")
            mime = Image.MIME[image.format]
            image.verify()
            return mime, 1
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise DocumentError("Upload a readable JPG, PNG, or PDF") from error


def preview(image: Image.Image, index: int, text: str = "") -> Page:
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
    while True:
        output = io.BytesIO()
        image.save(output, "JPEG", quality=86, optimize=True)
        payload = output.getvalue()
        if len(payload) <= 150_000:
            return Page(index, payload, image.width, image.height, text[:24000])
        image.thumbnail((int(image.width * 0.8), int(image.height * 0.8)), Image.Resampling.LANCZOS)


def prepare(data: bytes, mime: str) -> list[Page]:
    if mime != "application/pdf":
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
            return [preview(image, 1)]
    pages = []
    with PDF_LOCK, pdfium.PdfDocument(data) as pdf:
        for index in range(len(pdf)):
            with closing(pdf[index]) as page:
                with closing(page.get_textpage()) as text:
                    layer = text.get_text_bounded()
                scale = min(2.8, PREVIEW_EDGE / max(page.get_size()))
                with closing(page.render(scale=scale)) as bitmap:
                    pages.append(preview(bitmap.to_pil(), index + 1, layer))
    return pages


def ocr(
    settings: Settings,
    page: Page,
    *,
    languages: str | None = None,
    psm: str = "6",
    timeout: int = 12,
    digits_only: bool = False,
) -> list[dict]:
    command = [
        settings.ocr_binary,
        "stdin",
        "stdout",
        "-l",
        languages or settings.ocr_languages,
        "--psm",
        psm,
    ]
    if digits_only:
        command.extend(("-c", "tessedit_char_whitelist=0123456789.,"))
    command.append("tsv")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    try:
        result = subprocess.run(
            command,
            input=page.image,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=True,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    groups: dict[tuple[str, ...], list[dict]] = {}
    # TSV text is unquoted. A literal quote in a word must not consume subsequent rows.
    for row in result.stdout.decode(errors="replace").splitlines()[1:]:
        cols = row.split("\t", 11)
        if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
            continue
        region = dict(zip(("left", "top", "width", "height"), map(int, cols[6:10]), strict=True))
        groups.setdefault(tuple(cols[2:5]), []).append(
            {"text": cols[11].strip(), "box": region, "score": float(cols[10])}
        )
    lines = []
    for words in groups.values():
        x = min(w["box"]["left"] for w in words)
        y = min(w["box"]["top"] for w in words)
        right = max(w["box"]["left"] + w["box"]["width"] for w in words)
        bottom = max(w["box"]["top"] + w["box"]["height"] for w in words)
        lines.append(
            {
                "page": page.index,
                "kind": "ocr",
                "text": " ".join(w["text"] for w in words),
                "box": [x, y, right - x, bottom - y],
                "score": round(sum(w["score"] for w in words) / len(words)),
            }
        )
    return lines[:300]


def reread_french_tax(settings: Settings, page: Page, lines: list[dict], budget: int) -> int:
    if not budget or "fra" not in settings.ocr_languages.split("+"):
        return 0
    currency = source_money_currency(lines)
    candidates = [
        line
        for line in lines
        if line["kind"] == "ocr"
        and simplify(line["text"]).startswith(("tva ", "total tva "))
        and any(char.isdecimal() for char in line["text"])
    ][:budget]
    if not candidates:
        return 0
    with Image.open(io.BytesIO(page.image)) as image:
        for line in candidates:
            x, y, width, height = line["box"]
            left, top = max(0, x - 10), max(0, y - 5)
            crop = image.crop(
                (left, top, min(image.width, x + width + 10), min(image.height, y + height + 5))
            )
            gray = ImageOps.autocontrast(ImageOps.grayscale(crop))
            enlarged = gray.resize((gray.width * 2, gray.height * 2), Image.Resampling.LANCZOS)
            readings = []
            for variant, scale, languages in ((gray, 1, "fra"), (enlarged, 2, "fra+eng")):
                output = io.BytesIO()
                variant.save(output, "PNG")
                hits = ocr(
                    settings,
                    Page(page.index, output.getvalue(), variant.width, variant.height, ""),
                    languages=languages,
                    psm="7",
                    timeout=4,
                )
                entries = tax_entries(hits, currency)
                if len(entries) == 1 and entries[0]["status"] == "supported":
                    readings.append((entries[0], scale))
            if len(readings) != 2:
                continue
            first, second = (reading for reading, _ in readings)
            if any(first[key] != second[key] for key in ("label", "amount", "rate")):
                continue
            hit, scale = second["line"], readings[1][1]
            bx, by, bw, bh = hit["box"]
            line.update(
                original_ocr=line["text"],
                text=hit["text"],
                score=min(first["line"]["score"], hit["score"]),
                box=[
                    left + bx // scale,
                    top + by // scale,
                    (bw + scale - 1) // scale,
                    (bh + scale - 1) // scale,
                ],
            )
    return len(candidates)


@lru_cache(maxsize=1)
def currency_templates():
    templates = []
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        for size in (22, 25, 29, 36, 44):
            try:
                font = ImageFont.truetype(path, size)
            except OSError:
                break
            for char in "₹€£$¥=+%RFr0123456789":
                mask = Image.new("L", (64, 64))
                ImageDraw.Draw(mask).text((4, 4), char, font=font, fill=255)
                mask = mask.point(lambda value: 255 if value >= 128 else 0)
                if mask.getbbox():
                    templates.append((char, glyph_mask(mask)))
    return templates


def glyph_mask(mask):
    return mask.crop(mask.getbbox()).resize((24, 32)).point(lambda value: 255 if value >= 128 else 0, "1")


def rupee_glyph(mask, *, contextual=False) -> bool:
    glyph = glyph_mask(mask)
    scores = {}
    for char, template in currency_templates():
        overlap = ImageChops.logical_and(glyph, template).histogram()[-1]
        union = ImageChops.logical_or(glyph, template).histogram()[-1]
        scores[char] = max(scores.get(char, 0), overlap / union)
    other = max((score for char, score in scores.items() if char != "₹"), default=1)
    minimum, margin = (0.68, 0.15) if contextual else (0.79, 0.12)
    return scores.get("₹", 0) >= max(minimum, other + margin)


def wallet_gray(image):
    gray = ImageOps.grayscale(image)
    if gray.resize((1, 1)).getpixel((0, 0)) < 128:
        gray = ImageOps.invert(gray)
    return ImageOps.autocontrast(gray, cutoff=1)


def wallet_ocr(settings, page, region, *, psm, scale=2, left=0, top=0, digits_only=False):
    if scale != 1:
        region = region.resize((region.width * scale, region.height * scale), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    border = 8 if psm == "7" else 0
    ImageOps.expand(region, border=border, fill=255).save(output, "PNG")
    lines = ocr(
        settings,
        Page(page.index, output.getvalue(), region.width, region.height, ""),
        psm=psm,
        languages="eng",
        timeout=4,
        digits_only=digits_only,
    )
    for line in lines:
        x, y, width, height = line["box"]
        x1, y1 = max(0, x - border), max(0, y - border)
        x2, y2 = min(region.width, x - border + width), min(region.height, y - border + height)
        line["box"] = [
            left + x1 // scale,
            top + y1 // scale,
            (x2 + scale - 1) // scale - x1 // scale,
            (y2 + scale - 1) // scale - y1 // scale,
        ]
    return lines


def ink_runs(mask, *, vertical=False):
    # Projection keeps the amount row separate from the icon or menu below it.
    if vertical:
        mask = mask.transpose(Image.Transpose.TRANSPOSE)
    start = None
    for x in range(mask.width + 1):
        ink = x < mask.width and mask.crop((x, 0, x + 1, mask.height)).getbbox()
        if ink and start is None:
            start = x
        elif not ink and start is not None:
            yield start, x
            start = None


def wallet_amount(settings, page, image, label, lines):
    x, y, width, height = label["box"]
    # The section starts at the left label. Search its right column, above the next card.
    left, top = max(x + width + height, page.width * 2 // 3), y
    right, bottom = page.width - height // 2, min(page.height, y + 5 * height)
    if right <= left or bottom <= top:
        return None
    region = wallet_gray(image.crop((left, top, right, bottom)))
    ink = ImageOps.invert(region).point(lambda value: 255 if value > 128 else 0)
    for y1, y2 in ink_runs(ink, vertical=True):
        if not height * 0.6 <= y2 - y1 <= height * 2.5:
            continue
        if any(
            line["box"][0] < left
            and abs(line["box"][1] - (top + y1)) <= height // 2
            and PAYMENT_NOISE.match(simplify(line["text"]))
            for line in lines
        ):
            continue
        row = ink.crop((0, y1, ink.width, y2))
        runs = list(ink_runs(row))
        if len(runs) < 2 or len(runs) > 14:
            continue
        x1, glyph_end = runs[0]
        x2 = runs[-1][1]
        if not (
            x2 - x1 <= height * 8 and rupee_glyph(row.crop((x1, 0, glyph_end, row.height)), contextual=True)
        ):
            continue
        digits = region.crop((glyph_end, y1, x2, y2))
        readings = []
        scale, cut = (2, 120) if digits.height < 18 else (3, 155)
        for variant in (digits, digits.point(lambda value, threshold=cut: 255 if value >= threshold else 0)):
            hits = wallet_ocr(settings, page, variant, psm="7", scale=scale, digits_only=True)
            if len(hits) == 1 and good_line(hits[0]):
                claim = payment_money_line("₹ " + hits[0]["text"])
                if claim:
                    readings.append((claim, hits[0]))
        if len(readings) == 2 and readings[0][0] == readings[1][0]:
            return {
                "page": page.index,
                "kind": "ocr",
                "text": "₹ " + readings[0][1]["text"],
                "box": [left + x1, top + y1, x2 - x1, y2 - y1],
                "score": min(hit["score"] for _, hit in readings),
            }
    return None


def wallet_page_lines(settings, page, lines):
    if source_payment_kind(lines) != "payment":
        return lines
    readings = critical_candidates(lines)
    sections = [
        line
        for line in lines
        if good_line(line)
        and PAYMENT_SECTION.fullmatch(line["text"])
        and not PAYMENT_SECTION.fullmatch(line["text"])["value"]
    ]
    if not sections and all(readings.get(key) for key in ("merchant", "total", "currency", "date")):
        return lines
    with Image.open(io.BytesIO(page.image)) as image:
        gray = wallet_gray(image)
        sparse = wallet_ocr(settings, page, gray, psm="11", scale=2 if page.width <= 500 else 1)
        if source_payment_kind(sparse) == "payment":
            lines = sparse
        labels = [
            line
            for line in lines
            if good_line(line)
            and PAYMENT_SECTION.fullmatch(line["text"])
            and not PAYMENT_SECTION.fullmatch(line["text"])["value"]
        ][:4]
        if labels and not any(good_line(line) and source_date(simplify(line["text"])) for line in lines):
            first = min(labels, key=lambda line: line["box"][1])
            _, y, _, height = first["box"]
            top, bottom = max(0, y - 6 * height), max(0, y - height)
            if top < bottom:
                header = wallet_gray(image.crop((0, top, page.width, bottom)))
                for variant in (header, header.point(lambda value: 255 if value >= 145 else 0)):
                    hits = wallet_ocr(settings, page, variant, psm="6", top=top)
                    trusted = [
                        line
                        for line in hits
                        if good_line(line)
                        and (
                            PAYMENT_HEADING.match(simplify(line["text"]))
                            or source_date(simplify(line["text"]))
                        )
                    ]
                    if any(PAYMENT_HEADING.match(simplify(line["text"])) for line in trusted):
                        lines.extend(trusted)
                        break
        for label in labels:
            if reading := wallet_amount(settings, page, image, label, lines):
                x, y, width, height = reading["box"]
                previous = next(
                    (
                        line
                        for line in lines
                        if abs(line["box"][1] - y) <= height // 2
                        and abs(line["box"][0] - x) <= width // 2
                        and line["box"][2] <= width * 2
                    ),
                    None,
                )
                if previous is None:
                    lines.append(reading)
                elif good_line(previous) and payment_money_line(previous["text"]):
                    if payment_money_line(previous["text"]) != payment_money_line(reading["text"]):
                        lines.append(reading)
                else:
                    previous.update(reading, original_ocr=previous["text"])
    return sorted(lines, key=lambda line: (line["box"][1], line["box"][0]))


def reread_wallet_currency(settings: Settings, page: Page, lines: list[dict], budget: int) -> int:
    if not budget or (
        source_payment_kind(lines) != "payment"
        and not any(
            re.match(r"^(?:received|sent|credited|debited)(?: successfully)?[.!]?$", simplify(line["text"]))
            for line in lines
        )
    ):
        return 0
    candidates = [
        line
        for line in lines
        if line["kind"] == "ocr"
        and re.fullmatch(r"[^a-z0-9]{0,5}[0-9][0-9\s.,:;]{0,12}", simplify(line["text"]))
        and not payment_money_line(line["text"].strip())
    ][:budget]
    if not candidates:
        return 0
    with Image.open(io.BytesIO(page.image)) as image:
        gray = ImageOps.grayscale(image)
        for line in candidates:
            x, y, width, height = line["box"]
            left, top = max(0, x - height), max(0, y - 3)
            region = gray.crop((left, top, min(gray.width, x + width + 4), min(gray.height, y + height + 3)))
            region = ImageOps.autocontrast(region)
            if region.resize((1, 1)).getpixel((0, 0)) < 128:
                region = ImageOps.invert(region)
            ink = ImageOps.invert(region).point(lambda v: 255 if v > 128 else 0)
            box = ink.getbbox()
            if not box:
                continue
            start = box[0]
            end = next(
                (
                    col
                    for col in range(start + 1, box[2])
                    if not ink.crop((col, 0, col + 1, ink.height)).getbbox()
                ),
                box[2],
            )
            if end == box[2] or not rupee_glyph(ink.crop((start, 0, end, ink.height))):
                continue
            # Read only the adjacent digits after identifying the visible glyph.
            digits = region.crop((end, 0, region.width, region.height))
            if digits.height < 26:
                digits = digits.resize((digits.width * 2, digits.height * 2), Image.Resampling.LANCZOS)
            digits = ImageOps.expand(digits, border=6, fill=255)
            readings = []
            normalized = ImageOps.autocontrast(digits)
            # Once the glyph is identified, compare two contrast thresholds
            # on the digit crop. Both readings must meet the OCR floor.
            for threshold in (120, 155):
                variant = normalized.point(lambda value, cut=threshold: 255 if value >= cut else 0)
                output = io.BytesIO()
                variant.save(output, "PNG")
                hits = ocr(
                    settings,
                    Page(page.index, output.getvalue(), variant.width, variant.height, ""),
                    languages="eng",
                    psm="7",
                    timeout=3,
                    digits_only=True,
                )
                if len(hits) == 1 and hits[0]["score"] >= 65:
                    reading = hits[0]["text"]
                    if claim := payment_money_line(f"₹ {reading}"):
                        readings.append((claim, reading, hits[0]["score"]))
            if len(readings) == 2 and readings[0][0] == readings[1][0]:
                line.update(
                    original_ocr=line["text"],
                    text=f"₹ {readings[0][1]}",
                    score=min(item[2] for item in readings),
                    box=[left + start, top, box[2] - start, region.height],
                )
    return len(candidates)


def join_amount_columns(lines: list[dict]) -> list[dict]:
    """Join an eligible printed label to a unique amount on the same OCR row."""
    amounts = [
        line
        for line in lines
        if line.get("box") and good_line(line) and payment_money_line(f"Amount: {line['text']}")
    ]
    joined = []
    used = set()
    for label in lines:
        text = simplify(label["text"]).rstrip(" :=.")
        tax = TAX_LABEL.match(text)
        is_label = (
            any(
                (match := re.match(pattern, text)) and match.end() == len(text) for pattern in LABELS.values()
            )
            or re.fullmatch(PAYMENT_AMOUNT_TITLE, text)
            or tax
            and re.fullmatch(r"\s*\(?\d*(?:[.,]\d+)?\s*%?\)?", text[tax.end() :])
        )
        if not (is_label and label.get("box") and good_line(label)):
            continue
        x, y, w, h = label["box"]
        aligned = [
            line
            for line in amounts
            if line["page"] == label["page"]
            and id(line) not in used
            and x + w <= line["box"][0] <= x + w + h * 38
            and abs(y + h / 2 - line["box"][1] - line["box"][3] / 2) <= h * 0.45
        ]
        if len(aligned) != 1:
            continue
        amount = aligned[0]
        ax, ay, aw, ah = amount["box"]
        top = min(y, ay)
        joined.append(
            {
                **label,
                "text": f"{label['text']} {amount['text']}",
                "score": min(label["score"], amount["score"]),
                "box": [x, top, ax + aw - x, max(y + h, ay + ah) - top],
            }
        )
        used.update((id(label), id(amount)))
    return sorted(
        [line for line in lines if id(line) not in used] + joined,
        key=lambda line: (
            line["page"],
            line["box"][1],
            line["box"][0],
        ),
    )


def recovery_angle(gray: Image.Image) -> int:
    """Estimate small camera tilt using the concentration of ink in text rows."""
    probe = gray.copy()
    probe.thumbnail((340, 340))
    mask = probe.point(lambda value: 255 if value < 135 else 0)
    scores = {}
    for angle in (0, -3, 3, -6, 6, -9, 9, -12, 12):
        rotated = mask.rotate(angle, expand=True)
        pixels = rotated.tobytes()
        counts = [sum(pixels[i : i + rotated.width]) for i in range(0, len(pixels), rotated.width)]
        scores[angle] = sum((b - a) ** 2 for a, b in pairwise(counts))
    best = max(scores, key=scores.get)
    return best if scores[best] > scores[0] * 1.25 else 0


def recovered_page(settings: Settings, page: Page, lines: list[dict]) -> list[dict]:
    with Image.open(io.BytesIO(page.image)) as image:
        gray = wallet_gray(image)
    # A blurred local background removes uneven lighting before sharpening.
    background = gray.filter(ImageFilter.GaussianBlur(max(8, min(gray.size) // 30)))
    shadows = ImageChops.subtract(background, gray).point(lambda value: max(0, value - 18))
    gray = ImageOps.invert(ImageOps.autocontrast(shadows, ignore=0))
    angle = recovery_angle(gray)
    if not angle:
        gray = gray.filter(ImageFilter.UnsharpMask(radius=1.2, percent=115, threshold=3))
    rotated = gray.rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    scale = min(2.5, 1850 / max(rotated.size))
    image = rotated.resize(tuple(round(n * scale) for n in rotated.size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    sparse = not angle and (len(lines) < 6 or page.height > page.width * 1.8)
    found = ocr(settings, Page(page.index, buf.getvalue(), *image.size, ""), psm="11" if sparse else "6")
    found = join_amount_columns(found)
    cosine, sine = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    for line in found:
        x, y, w, h = line["box"]
        corners = []
        for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
            dx = px * rotated.width / image.width - rotated.width / 2
            dy = py * rotated.height / image.height - rotated.height / 2
            corners.append(
                (page.width / 2 + dx * cosine - dy * sine, page.height / 2 + dx * sine + dy * cosine)
            )
        left = max(0, math.floor(min(p[0] for p in corners)))
        right = min(page.width, math.ceil(max(p[0] for p in corners)))
        top = max(0, math.floor(min(p[1] for p in corners)))
        bottom = min(page.height, math.ceil(max(p[1] for p in corners)))
        line["box"] = [left, top, right - left, bottom - top]
    return [line for line in found if min(line["box"][2:]) > 0]


def ocr_coverage(lines, *, payment=None):
    # IDs are assigned to retained evidence below. Coverage only uses the status.
    candidates = [dict(line, id=str(index)) for index, line in enumerate(lines)]
    extracted = local_extract(candidates)
    fields = match_fields(extracted, candidates, "ocr")
    missing = set(unresolved(fields))
    if payment or extracted.document_kind in ("payment", "history"):
        tax = set()
    else:
        tax = {
            (entry["label"], entry["rate"], entry["amount"])
            for entry in tax_entries(candidates, source_money_currency(candidates))
            if entry["status"] == "supported"
        }
    return fields, missing, tax


def evidence(settings: Settings, pages: list[Page], *, payment_image: bool = True) -> list[dict]:
    lines = []
    remaining = 2
    wallet_remaining = 2
    recovery_remaining = 2
    for page in pages:
        page_lines = ocr(settings, page)
        if payment_image:
            page_lines = wallet_page_lines(settings, page, page_lines)
        page_lines = join_amount_columns(page_lines)
        remaining -= reread_french_tax(settings, page, page_lines, remaining)
        wallet_remaining -= reread_wallet_currency(settings, page, page_lines, wallet_remaining)
        native = [
            {"page": page.index, "kind": "pdf_text", "text": line.strip(), "box": None}
            for line in page.text.splitlines()[:300]
            if line.strip()
        ]
        payment = source_payment_kind(page_lines + native)
        if recovery_remaining and payment not in ("payment", "history"):
            fields, missing, tax = ocr_coverage(page_lines + native)
            tax_incomplete = any(
                entry["status"] != "supported"
                for entry in tax_entries(page_lines + native, source_money_currency(page_lines + native))
            )
            if missing or tax_incomplete:
                recovery_remaining -= 1
                restored = recovered_page(settings, page, page_lines)
                restored_kind = source_payment_kind(restored + native)
                if payment_image and restored_kind == "payment":
                    restored = wallet_page_lines(settings, page, restored)
                    wallet_remaining -= reread_wallet_currency(settings, page, restored, wallet_remaining)
                proposed, unresolved_after, new_tax = ocr_coverage(restored + native)
                # Prefer a coherent pass only if it preserves established labels.
                # A different legible reading stays visible to the evidence matcher.
                preserved = fields.keys() - {"category"}
                disagreements = {
                    key
                    for key in preserved
                    if fields[key]["status"] == "supported"
                    and proposed[key]["status"] == "supported"
                    and fields[key]["value"] != proposed[key]["value"]
                }
                complete = all(
                    fields[key]["status"] != "supported" or proposed[key]["status"] == "supported"
                    for key in preserved
                )
                if (
                    not disagreements
                    and complete
                    and tax <= new_tax
                    and (
                        unresolved_after < missing
                        or new_tax > tax
                        or payment is None
                        and restored_kind in ("payment", "history")
                    )
                ):
                    page_lines = restored
                elif disagreements & {"total", "date", "currency"}:
                    refs = {proposed[key]["evidence_ref"] for key in disagreements - {"merchant"}}
                    page_lines.extend(line for i, line in enumerate(restored) if str(i) in refs)
        lines.extend(page_lines)
        lines.extend(native)
    return [dict(line, id=str(uuid4()), text=line["text"][:400]) for line in lines]


def ocr_installed(settings: Settings) -> bool:
    return shutil.which(settings.ocr_binary) is not None
