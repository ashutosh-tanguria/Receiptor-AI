import csv
import io
import os
import shutil
import subprocess
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import Settings
from .evidence import simplify, source_money_currency, tax_entries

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
    settings: Settings, page: Page, *, languages: str | None = None, psm: str = "6", timeout: int = 12
) -> list[dict]:
    command = [
        settings.ocr_binary,
        "stdin",
        "stdout",
        "-l",
        languages or settings.ocr_languages,
        "--psm",
        psm,
        "tsv",
    ]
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


def evidence(settings: Settings, pages: list[Page]) -> list[dict]:
    lines = []
    remaining = 2
    for page in pages:
        page_lines = ocr(settings, page)
        remaining -= reread_french_tax(settings, page, page_lines, remaining)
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
