import csv
import io
import os
import re
import shutil
import subprocess
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .config import Settings
from .evidence import payment_money_line, simplify, source_money_currency, source_payment_kind, tax_entries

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
    for row in csv.DictReader(io.StringIO(result.stdout.decode(errors="replace")), delimiter="\t"):
        if row["level"] != "5" or not row["text"] or not row["text"].strip():
            continue
        region = {key: int(row[key]) for key in ("left", "top", "width", "height")}
        groups.setdefault(tuple(row[k] for k in ("block_num", "par_num", "line_num")), []).append(
            {"text": row["text"].strip(), "box": region, "score": float(row["conf"])}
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


def rupee_glyph(mask) -> bool:
    glyph = glyph_mask(mask)
    scores = {}
    for char, template in currency_templates():
        overlap = ImageChops.logical_and(glyph, template).histogram()[-1]
        union = ImageChops.logical_or(glyph, template).histogram()[-1]
        scores[char] = max(scores.get(char, 0), overlap / union)
    other = max((score for char, score in scores.items() if char != "₹"), default=1)
    return scores.get("₹", 0) >= max(0.79, other + 0.12)


def wallet_page_lines(settings, page, lines):
    if min(page.width, page.height) > 600 or source_payment_kind(lines) != "payment":
        return lines
    with Image.open(io.BytesIO(page.image)) as image:
        grayscale = ImageOps.grayscale(image)
        if grayscale.getextrema()[0] == grayscale.getextrema()[1]:
            return lines
        gray = ImageOps.autocontrast(grayscale, cutoff=1)
        if gray.resize((1, 1)).getpixel((0, 0)) > 112:
            return lines
        enlarged = gray.resize((page.width * 2, page.height * 2), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    enlarged.save(output, "PNG")
    expanded_page = Page(page.index, output.getvalue(), enlarged.width, enlarged.height, "")
    sparse = ocr(settings, expanded_page, psm="11", languages="eng", timeout=4)
    for line in sparse:
        line["box"] = [coordinate // 2 for coordinate in line["box"]]
    if source_payment_kind(sparse) != "payment":
        return lines

    # Keep the sparse layout when it locates a high-confidence transaction reference missed by block OCR.
    def has_reference(page_lines):
        return any(
            line["score"] >= 65 and re.match(r"^utr\s*:?\s*\d{8,}\b", simplify(line["text"]))
            for line in page_lines
        )

    has_payment_amount = any(
        line["score"] >= 65 and payment_money_line(line["text"].strip()) for line in lines
    )
    return sparse if has_reference(sparse) and (not has_reference(lines) or not has_payment_amount) else lines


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
            for variant in (
                digits,
                ImageOps.autocontrast(digits).point(lambda value: 255 if value >= 155 else 0),
            ):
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


def evidence(settings: Settings, pages: list[Page]) -> list[dict]:
    lines = []
    remaining = 2
    wallet_remaining = 2
    for page in pages:
        page_lines = wallet_page_lines(settings, page, ocr(settings, page))
        remaining -= reread_french_tax(settings, page, page_lines, remaining)
        wallet_remaining -= reread_wallet_currency(settings, page, page_lines, wallet_remaining)
        lines.extend(page_lines)
        if page.text:
            lines.extend(
                {"page": page.index, "kind": "pdf_text", "text": line.strip(), "box": None}
                for line in page.text.splitlines()[:300]
                if line.strip()
            )
    return [dict(line, id=str(uuid4()), text=line["text"][:400]) for line in lines]


def ocr_installed(settings: Settings) -> bool:
    return shutil.which(settings.ocr_binary) is not None
