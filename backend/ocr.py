"""
ocr.py -- Medical bill OCR pipeline (free, local, no API keys)

Pipeline:
  preprocess_image() -> run_ocr() -> parse_line_items()

Supported input: JPG, PNG, PDF (via pdf2image/poppler)
OCR engine:      Tesseract (pytesseract wrapper)
Image prep:      OpenCV -- grayscale, denoise, threshold, deskew, upscale
"""

import gc
import os

# Limit native thread pools before importing OpenCV/NumPy/RapidOCR/ONNXRuntime.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import re
import shutil
import subprocess
import sys
import logging
import tempfile
from functools import lru_cache
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

# Ensure poppler and tesseract are in PATH
poppler_path = r"C:\poppler\poppler-26.02.0\Library\bin"
tesseract_path = r"C:\Program Files\Tesseract-OCR"
for path in [poppler_path, tesseract_path]:
    if path not in os.environ.get("PATH", ""):
        os.environ["PATH"] = path + ";" + os.environ.get("PATH", "")

import cv2
import numpy as np
import pytesseract
from rapidfuzz import fuzz, process
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 15
MAX_RASTER_EDGE = 3500
MAX_IMAGE_PIXELS = 20_000_000
MAX_INPUT_PIXELS = 80_000_000
OCR_TARGET_EDGE = 2600
OCR_MIN_WIDTH = 1200


class ExtractionLimitError(ValueError):
    """An upload exceeds the supported page or image bounds."""


class OCREngineError(RuntimeError):
    """Tesseract is missing or cannot process the installed language data."""


# ---------------------------------------------------------------------------
# Image preprocessing
# ---------------------------------------------------------------------------

def _load_oriented_image(image_input):
    if isinstance(image_input, (str, Path)):
        with Image.open(image_input) as original:
            if original.width * original.height > MAX_INPUT_PIXELS:
                raise ExtractionLimitError("Image exceeds the 80-megapixel input limit.")
            original.draft("RGB", (OCR_TARGET_EDGE, OCR_TARGET_EDGE))
            image = ImageOps.exif_transpose(original)
            image.load()
    elif isinstance(image_input, Image.Image):
        if image_input.width * image_input.height > MAX_INPUT_PIXELS:
            raise ExtractionLimitError("Image exceeds the 80-megapixel input limit.")
        image = ImageOps.exif_transpose(image_input)
    else:
        return image_input
    if image.width * image.height > MAX_IMAGE_PIXELS:
        # Keep the upload memory bound; downsample large photos before OpenCV.
        image.thumbnail((OCR_TARGET_EDGE, OCR_TARGET_EDGE), Image.Resampling.LANCZOS)
    return image


def _readable_grayscale(image_input):
    image = _load_oriented_image(image_input)
    if isinstance(image, Image.Image):
        gray = np.array(image.convert("L"))
    elif image.ndim == 2:
        gray = image
    else:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    scale = min(OCR_TARGET_EDGE / max(height, width), max(1.0, OCR_MIN_WIDTH / width))
    if scale != 1.0:
        interpolation = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=interpolation)
    return gray


def preprocess_image(image_input):
    """
    Prepare an image for Tesseract.
    Accepts: file path (str/Path) or PIL Image.
    Returns: processed grayscale numpy array with gentle local contrast.

    Steps applied:
      1. Grayscale conversion
      2. Scale proportionally into an OCR-readable range
      3. CLAHE local contrast and gentle Gaussian denoise
      5. Deskew               (correct tilts from hand-held photos)
    """
    gray = _readable_grayscale(image_input)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    enhanced = cv2.GaussianBlur(enhanced, (3, 3), 0)
    return _deskew(enhanced)


def _clean_grayscale(image_input):
    gray = _readable_grayscale(image_input)
    return np.array(ImageOps.autocontrast(Image.fromarray(gray), cutoff=1))


def _deskew(image: np.ndarray) -> np.ndarray:
    """Rotate image to correct small tilts (up to +-15 degrees)."""
    coords = np.column_stack(np.where(image < 128))
    if len(coords) < 100:
        return image

    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = 90 + angle
    # Only correct small tilts; large angles are usually mis-detected
    if abs(angle) > 15:
        return image

    height, width = image.shape
    center = (width // 2, height // 2)
    rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        image, rotation_matrix, (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------

# PSM 6: assume a single uniform block of text — works well for bill tables.
# OEM 3: default Tesseract engine (LSTM + legacy).
_TESS_CONFIG = "--psm 6 --oem 3"


@lru_cache(maxsize=1)
def _medical_vocabulary() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Cache indexed names for correction and word tokens for Tesseract."""
    import json

    data_dir = Path(__file__).parent.parent / "data"
    procedures = json.loads((data_dir / "extracted_schedule13_enriched.json").read_text(encoding="utf-8"))["data"]
    drugs = json.loads((data_dir / "drug_prices.json").read_text(encoding="utf-8"))["items"]
    names = {
        value.strip() for item in procedures for value in
        [item.get("procedure_name_en"), *(item.get("aliases") or [])]
        if isinstance(value, str) and len(value.strip()) >= 6
    }
    names.update(
        value.strip() for item in drugs for value in
        [item.get("drug_name"), *(item.get("aliases") or [])]
        if isinstance(value, str) and len(value.strip()) >= 6
    )
    words = {word.lower() for name in names for word in re.findall(r"[A-Za-z]{4,}", name)}
    return tuple(sorted(names)), tuple(sorted(words))


@lru_cache(maxsize=1)
def _tesseract_user_words_path() -> str:
    """Materialise a local, non-sensitive vocabulary file once per process."""
    _, words = _medical_vocabulary()
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="medsure_ocr_",
                                     suffix=".txt", delete=False) as file:
        file.write("\n".join(words) + "\n")
        return file.name


def _tesseract_config() -> str:
    return f'{_TESS_CONFIG} --user-words "{_tesseract_user_words_path()}"'


@lru_cache(maxsize=1)
def _rapid_engine():
    try:
        from rapidocr import RapidOCR
    except ImportError:
        logger.info("RapidOCR not installed; using Tesseract for raster pages")
        return None
    try:
        return RapidOCR(params={
            "Det.limit_side_len": 736,
            "Det.limit_type": "max",
            "EngineConfig.onnxruntime.enable_cpu_mem_arena": False,
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })
    except Exception:
        logger.exception("RapidOCR initialization failed; using Tesseract")
        return None


def _rapid_lines(result) -> tuple[str, dict[int, float]]:
    """Group detected boxes by nearby vertical centres, then left-to-right."""
    if result is None or result.boxes is None or not result.txts:
        return "", {}
    detected = []
    for box, text, score in zip(result.boxes, result.txts, result.scores):
        if not text or not text.strip():
            continue
        points = np.asarray(box)
        left, top = float(points[:, 0].min()), float(points[:, 1].min())
        height = max(1.0, float(np.ptp(points[:, 1])))
        detected.append((top + height / 2, left, height, text.strip(), float(score)))
    detected.sort(key=lambda part: (part[0], part[1]))
    groups = []
    for part in detected:
        if groups and abs(part[0] - groups[-1][0][0]) <= max(part[2], groups[-1][0][2]) * 0.6:
            groups[-1].append(part)
        else:
            groups.append([part])
    lines = [" ".join(part[3] for part in sorted(group, key=lambda part: part[1])) for group in groups]
    confidences = {i: round(min(part[4] for part in group), 2) for i, group in enumerate(groups, 1)}
    return "\n".join(lines), confidences


def _run_rapid_ocr(processed_image: np.ndarray) -> tuple[str, dict[int, float]] | None:
    engine = _rapid_engine()
    if engine is None:
        return None
    result = None
    try:
        result = engine(processed_image)
        return _rapid_lines(result)
    except Exception:
        logger.exception("RapidOCR inference failed; using Tesseract")
        return None
    finally:
        del result
        gc.collect()


def _tesseract_lang() -> str:
    """Use eng+msa if Malay language pack is installed, else eng only."""
    try:
        available = pytesseract.get_languages()
        return "eng+msa" if "msa" in available else "eng"
    except pytesseract.TesseractNotFoundError as error:
        raise OCREngineError("Tesseract is not installed or not on PATH. Install the Tesseract binary and restart MedSure.") from error
    except pytesseract.TesseractError as error:
        raise OCREngineError(f"Tesseract language check failed: {error}") from error


def run_ocr(processed_image: np.ndarray) -> str:
    """
    Run Tesseract on a preprocessed numpy image.
    Returns raw OCR text string.
    """
    lang = _tesseract_lang()
    pil_img = Image.fromarray(processed_image)
    try:
        return pytesseract.image_to_string(pil_img, lang=lang, config=_tesseract_config())
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError) as error:
        raise OCREngineError(f"Tesseract OCR failed: {error}") from error


# ---------------------------------------------------------------------------
# PDF support
# ---------------------------------------------------------------------------

def pdf_page_count(pdf_path: str) -> int:
    from pdf2image import pdfinfo_from_path
    count = int(pdfinfo_from_path(pdf_path, timeout=15)["Pages"])
    if count < 1 or count > MAX_PDF_PAGES:
        raise ExtractionLimitError(f"PDF must contain 1–{MAX_PDF_PAGES} pages.")
    return count


def embedded_page_text(pdf_path: str, page_number: int) -> str:
    """Read one selectable page with Poppler; leave image-only pages to OCR."""
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("Poppler pdftotext is required for PDF text extraction.")
    result = subprocess.run(
        [executable, "-layout", "-f", str(page_number), "-l", str(page_number),
         pdf_path, "-"], capture_output=True, timeout=15, check=True,
    )
    return result.stdout.decode("utf-8", errors="replace").strip()


def _meaningful_pdf_text(text: str) -> bool:
    return len(re.findall(r"[A-Za-z0-9]", text)) >= 25


def pdf_to_images(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> list:
    """
    Convert every PDF page to a PIL Image at 300 DPI.
    Requires: pdf2image + poppler installed on the system.
    Returns a non-empty list; raises if conversion yields nothing.
    """
    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise ImportError(
            "pdf2image not installed. Run: pip install pdf2image\n"
            "Also install poppler: https://poppler.freedesktop.org/"
        )
    count = pdf_page_count(pdf_path)
    end_page = count if last_page is None else last_page
    if first_page < 1 or end_page > count or first_page > end_page:
        raise ExtractionLimitError("Invalid PDF page range.")
    images = convert_from_path(
        pdf_path, dpi=300, first_page=first_page, last_page=end_page,
        size=MAX_RASTER_EDGE, timeout=45,
    )
    if any(image.width * image.height > MAX_IMAGE_PIXELS for image in images):
        raise ExtractionLimitError("Rasterised PDF page exceeds the pixel limit.")
    if not images:
        raise RuntimeError(f"pdf2image returned no pages for: {pdf_path}")
    return images


def _ocr_line_confidences(processed_image: np.ndarray, raw_text: str) -> dict[int, float]:
    """Mean Tesseract word confidence per OCR text line (0–1)."""
    data = pytesseract.image_to_data(
        Image.fromarray(processed_image), lang=_tesseract_lang(),
        config=_tesseract_config(), output_type=pytesseract.Output.DICT,
    )
    groups = defaultdict(list)
    for index, token in enumerate(data["text"]):
        if not token.strip():
            continue
        try:
            confidence = float(data["conf"][index])
        except (TypeError, ValueError):
            continue
        if confidence >= 0:
            key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
            groups[key].append((token.strip(), confidence))
    confidence_by_line = {}
    for number, raw_line in enumerate(raw_text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        matches = [
            (SequenceMatcher(None, raw_line.casefold(), " ".join(word for word, _ in words).casefold()).ratio(), words)
            for words in groups.values()
        ]
        if not matches:
            continue
        similarity, words = max(matches, key=lambda match: match[0])
        if similarity >= 0.6:
            confidence_by_line[number] = round(sum(score for _, score in words) / len(words) / 100, 2)
    return confidence_by_line


# ---------------------------------------------------------------------------
# Line item parser
# ---------------------------------------------------------------------------

# Matches price-like tokens: 1,234.56 / 123.50 / 1234
_PRICE_RE = re.compile(
    r"\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
)

# Matches an "RM"-prefixed monetary amount -- the only thing we treat as a
# price. Bare numbers (dates, quantities, percentages) are never prices.
_RM_PRICE_RE = re.compile(
    r"RM[_\s]*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_NOISY_RM_PRICE_RE = re.compile(r"\bRM[\s_]*([0-9OolIS][0-9OolIS,.]*\.[0-9OolIS]{2})\b", re.IGNORECASE)
_PRICE_GLYPHS = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5"})


def repair_rm_prices(raw_text: str) -> tuple[str, set[int]]:
    """Repair only decimal tokens immediately after RM; retain original lines."""
    repaired_lines, changed = [], set()
    for number, line in enumerate(raw_text.splitlines(), 1):
        fixed = _NOISY_RM_PRICE_RE.sub(
            lambda match: match.group(0)[:match.start(1) - match.start()] + match.group(1).translate(_PRICE_GLYPHS),
            line,
        )
        if fixed != line:
            changed.add(number)
        repaired_lines.append(fixed)
    return "\n".join(repaired_lines), changed


def correct_medical_term(name: str) -> str:
    """Correct only an unambiguous near-exact indexed term, never a vague label."""
    if not name or len(name) < 8:
        return name
    names, _ = _medical_vocabulary()
    matches = process.extract(name, names, scorer=fuzz.ratio, limit=2, score_cutoff=94)
    if not matches:
        return name
    best, score, _ = matches[0]
    runner_up = matches[1][1] if len(matches) > 1 else 0
    return best if score > runner_up + 3 else name

# Some Malaysian bills put "(RM)" only in the column heading. In that
# layout a decimal amount at the end of a row is a price, but a bare number
# elsewhere (date, item code, percentage) is not.
_BARE_AMOUNT_RE = re.compile(r"(?<![\w.,-])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?![\d.])")
_BARE_SUMMARY_RE = re.compile(
    r"^[\s|\[\]]*(?:sub\s*total|summary|grand\s*total|total|rounding|discount|tax)\b",
    re.IGNORECASE,
)


def _has_charged_amount_column(raw_text: str) -> bool:
    """Detect tables that distinguish cost from the amount actually charged.

    Unlike an ordinary single-price bill, these tables can contain several
    prices per row. The final amount column, not the hospital's cost, is the
    patient's charge. Require both a charged-amount and another money column.
    """
    header = " ".join(raw_text.splitlines()[:40]).lower()
    return bool(
        re.search(r"amaun|amount|charged|dikenakan", header)
        and re.search(r"catatan|remarks|notes", header)
    )


def _parse_charged_amount_row(line: str):
    """Read a multi-amount row conservatively; never infer missing values."""
    if _BARE_SUMMARY_RE.search(line) or _is_skip_line(line) or re.search(
        r"^\s*(?:jumlah|amaun|amount|deposit|bayaran)\b", line, re.IGNORECASE
    ):
        return None
    amounts = list(_BARE_AMOUNT_RE.finditer(line))
    if len(amounts) < 2:
        return None
    prefix = line[:amounts[0].start()].strip()
    prefix = re.sub(r"\s+\d{1,5}[,.]\d{2,4}(?:/\d+)?\s*$", "", prefix)
    # Numeric column noise can remain between amounts; only a recognisable
    # description before the first amount is suitable for manual review.
    name = _extract_item_name(prefix)
    if name is None:
        return None
    # The printed charged amount is the rightmost clean decimal value. Reject
    # rows where another unparsed money-like token follows it.
    tail = line[amounts[-1].end():]
    if re.search(r"\d+[.,]\d{2}", tail):
        return None
    return name, None, None, _clean_price(amounts[-1].group())


def _has_rm_column_header(raw_text: str) -> bool:
    header = " ".join(raw_text.splitlines()[:5])
    return bool(
        re.search(r"\bR?RM\b", header, re.IGNORECASE)
        and re.search(r"item|name|desc|price|total|charges", header, re.IGNORECASE)
    )


def _has_discount_columns(raw_text: str) -> bool:
    header = " ".join(raw_text.splitlines()[:5])
    return bool(
        re.search(r"unit\s*price", header, re.IGNORECASE)
        and re.search(r"discount", header, re.IGNORECASE)
        and re.search(r"total\s*price", header, re.IGNORECASE)
    )


def _parse_bare_column_line(line: str, has_discount_columns: bool):
    """Return (name, quantity, unit, total) only for an RM-column row."""
    if _BARE_SUMMARY_RE.search(line) or re.search(
        r"\b(?:sub\s*total|payment\s*type)\b", line, re.IGNORECASE
    ):
        return None

    amounts = list(_BARE_AMOUNT_RE.finditer(line))
    if not amounts or not re.fullmatch(r"[\s|\[\]{}):;,.]*", line[amounts[-1].end():]):
        return None

    total = _clean_price(amounts[-1].group())
    if total is None:
        return None

    prefix = line[:amounts[0].start()]
    if re.search(r"\btotal\s*$", prefix, re.IGNORECASE):
        return None
    quantity = None
    unit_price = None
    if has_discount_columns and len(amounts) >= 3:
        quantity_match = re.search(r"\s+(\d{1,3})\s+\d{1,2}\s*%\s*$", prefix)
        if quantity_match:
            candidate_quantity = int(quantity_match.group(1))
            candidate_unit = _clean_price(amounts[-3].group())
            discount = _clean_price(amounts[-2].group())
            if candidate_unit is not None and discount is not None:
                expected = candidate_quantity * candidate_unit - discount
                if 1 <= candidate_quantity <= 999 and abs(expected - total) <= 0.10:
                    quantity = candidate_quantity
                    unit_price = candidate_unit
            prefix = prefix[:quantity_match.start()]

    # The first table cell may contain a printed row number and border.
    prefix = re.sub(r"^[\s|]*\d{1,2}(?:\s+|[\[|]\s*)", "", prefix)
    prefix = re.sub(r"^\s*\d{1,2}[./-]\d{1,2}[./-]\d{4}\s+", "", prefix)
    if not has_discount_columns and len(amounts) >= 2:
        prefix = re.sub(r"\s+\d{1,3}\s*$", "", prefix)
    prefix = prefix.strip(" |{}:;,.")
    name = _extract_item_name(prefix)
    if name is None:
        return None
    return name, quantity, unit_price, total

# Lines that are almost certainly headers / footers / totals — skip them
_SKIP_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        # generic table headers (schedule / gazette style)
        r"^item\s+desc",
        r"^no\.?\s+item",
        r"^butiran",
        r"^tatacara",
        r"^bil\s+item",
        r"^unit\s+price",
        r"^harga\s+seunit",
        r"^jumlah",
        r"^page\s+\d",
        r"^\s*$",
        # decorative separator lines -- only =, -, ─, ═, whitespace
        r"^[\s=\-─═_]+$",
        # patient / invoice metadata headers
        r"invoice\s+date",
        r"patient\s+id",
        r"patient\s+name",
        r"bill\s+number",
        r"admission\s+date",
        r"discharge\s+date",
        r"length\s+of\s+stay",
        r"payment\s+method",
        r"payment\s+status",
        r"date\s+paid",
        r"patient\s+signature",
        # Section subtotal/summary lines: category name followed by only an
        # RM amount. Accept damaged punctuation such as "3,210..00" here so
        # OCR noise cannot turn a subtotal into a chargeable item. The rule
        # stays anchored, preserving real items like "Nursing Care RM 200".
        r"^\s*(professional\s+fees|ward\s*&?\s*accommodation|diagnostic\s+investigations|"
        r"medications?(\s*&?\s*supplies)?|nursing(\s*&?\s*ancillary\s+services)?|"
        r"subtotal|summary)\s*:?\s*RM[_\s]*\d[\d,.\s]*$",
        # bill total / tax lines
        r"total\s+amount\s+due",
        r"^total\b",
        r"^grand\s+total",
        r"^amount\s+due",
        r"sales\s*&?\s*service\s+tax",
        r"^gst\b|^sst\b|^tax\b",
    ]
]


def _is_skip_line(line: str) -> bool:
    return any(p.search(line.strip()) for p in _SKIP_PATTERNS)


def _clean_price(token: str) -> Optional[float]:
    """Parse RM amounts, including explicitly listed zero-price services."""
    try:
        value = float(token.replace(",", ""))
        # Sane bounds: RM 0.00 to RM 99,999. A zero-price included service
        # is still an itemised row and must not vanish from the bill record.
        if 0.00 <= value <= 99999:
            return round(value, 2)
    except (ValueError, AttributeError):
        pass
    return None


def _extract_rm_prices(line: str) -> list:
    """
    Return all RM-prefixed monetary amounts found in a line, in order,
    as (value, match_start_index) tuples. Bare numbers (dates, percentages,
    quantities) are never picked up -- only tokens explicitly prefixed
    with "RM" are considered a price.
    """
    out = []
    for m in _RM_PRICE_RE.finditer(line):
        value = _clean_price(m.group(1))
        if value is not None:
            out.append((value, m.start()))
    return out


# Quantity patterns, tried in priority order against the WHOLE line (not just
# a prefix) so that a quantity followed by other words -- e.g. "3 nights @
# RM 600/night" -- is found even though it isn't adjacent to the price token.
_QTY_TIERS = [
    # "N x RM" / "N × RM" -- explicit multiply format immediately before a price
    re.compile(r"(\d{1,3})\s*[x×]\s*(?=RM\b)", re.IGNORECASE),
    # "N nights" / "N days" / "N bags" / "N capsules" / "N tablets" / "N pairs" / "N packs"
    re.compile(
        r"(\d{1,3})\s*(?:nights?|days?|bags?|capsules?|tablets?|pairs?|packs?|"
        r"units?|pcs?|bottles?|btl)\b",
        re.IGNORECASE,
    ),
    # "x N" / "× N" -- multiplier prefix before a bare quantity number
    re.compile(r"[x×]\s*(\d{1,3})\b", re.IGNORECASE),
]


def _extract_quantity_and_span(line: str):
    """
    Scan the whole line for a quantity expression using _QTY_TIERS, tried
    in priority order. Returns (quantity, (start, end)) for the first match,
    or (None, None) if nothing plausible is found.
    """
    for pattern in _QTY_TIERS:
        m = pattern.search(line)
        if m:
            q = int(m.group(1))
            if 1 <= q <= 999:
                return q, m.span()
    return None, None


def _extract_item_name(line: str) -> Optional[str]:
    """
    Strip RM-prefixed price tokens and return the remainder as item name.
    `line` is expected to already have any quantity expression removed by
    the caller. Returns None if nothing meaningful remains (< 3 alphabetic
    chars).
    """
    cleaned = _RM_PRICE_RE.sub("", line)
    cleaned = re.sub(r"[\s.\-|,:x]+$", "", cleaned).strip()
    cleaned = re.sub(r"^\d{1,3}[.)]\s*", "", cleaned)  # strip leading "1."

    # Clean up artifacts left behind by quantity/price extraction. Trailing
    # dashes, "@", and "/unit" fragments can nest (e.g. "Room - @ /night"),
    # so trim repeatedly until the string stops changing.
    cleaned = re.sub(r"\(\s*\)", "", cleaned)  # empty parens: "Foo ()" -> "Foo "
    while True:
        trimmed = re.sub(r"^[\s\-]+", "", cleaned)
        trimmed = re.sub(r"[\s\-@]+$", "", trimmed)       # trailing dashes/@/spaces
        trimmed = re.sub(r"/\s*\w*\s*$", "", trimmed)     # trailing "/night", "/unit"
        if trimmed == cleaned:
            break
        cleaned = trimmed

    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()  # collapse multiple spaces

    if len(re.findall(r"[a-zA-Z]", cleaned)) >= 3:
        return cleaned
    return None


def parse_line_items(raw_text: str, page_number: Optional[int] = None) -> list:
    """
    Parse raw OCR text into structured line items.

    Returns list of dicts:
      {
        "page_number":  int | null, -- source page (None for single-image input)
        "line_number":  int,        -- 1-indexed line in raw_text for this page
        "raw_text":     str,        -- exact OCR line
        "item_name":    str | null, -- extracted description
        "quantity":     int | null, -- extracted quantity
        "unit_price":   float|null, -- price per unit
        "total_price":  float|null, -- line total
      }

    Decision rules:
    - Only "RM"-prefixed tokens are treated as prices; bare numbers
      (dates, percentages, quantities) never are.
    - Lines with no RM-prefixed price are skipped entirely.
    - Quantity is extracted from anywhere in the line (e.g. "3 nights",
      "x 20", "14 capsules") via _extract_quantity_and_span, independent
      of price count, and stripped out before the item name is built.
    - Exactly one RM value on a line: unit_price=null, total_price=that
      value (quantity may still be populated from the text, but no unit
      price is derived without a second price to divide by).
    - Two (or more) RM values on a line: unit_price=first, total_price=
      second.
    - If quantity and unit_price are both present, quantity x unit_price
      must be within 5% of total_price -- otherwise quantity and
      unit_price are cleared and only total_price is kept.
    """
    results = []
    has_rm_column = _has_rm_column_header(raw_text)
    has_discount_columns = _has_discount_columns(raw_text)
    has_charged_column = _has_charged_amount_column(raw_text)

    for i, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()

        if not line or _is_skip_line(line):
            continue

        prices = _extract_rm_prices(line)
        if not prices:
            if has_rm_column:
                bare_row = _parse_bare_column_line(line, has_discount_columns)
            elif has_charged_column:
                bare_row = _parse_charged_amount_row(line)
            else:
                continue
            if bare_row is None:
                continue
            name, quantity, unit_price, total_price = bare_row
            results.append({
                "page_number": page_number,
                "line_number": i,
                "raw_text": raw_line,
                "item_name": name,
                "quantity": quantity,
                "unit_price": unit_price,
                "total_price": total_price,
            })
            continue

        quantity, qty_span = _extract_quantity_and_span(line)
        unit_price: Optional[float] = None
        total_price: Optional[float] = None

        if len(prices) == 1:
            total_price = prices[0][0]
        else:
            unit_price, total_price = prices[0][0], prices[1][0]

            if quantity and unit_price:
                computed = quantity * unit_price
                tolerance = max(0.10, total_price * 0.05)
                if abs(computed - total_price) > tolerance:
                    quantity = None
                    unit_price = None

        name_source = line
        if qty_span:
            start, end = qty_span
            name_source = name_source[:start] + name_source[end:]

        results.append({
            "page_number":  page_number,
            "line_number":  i,
            "raw_text":     raw_line,
            "item_name":    _extract_item_name(name_source),
            "quantity":     quantity,
            "unit_price":   unit_price,
            "total_price":  total_price,
        })

    return results


# ---------------------------------------------------------------------------
# Spatial fallback for photo tables without RM on each row
# ---------------------------------------------------------------------------

_LAYOUT_MONEY_RE = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)[.]\d{2}$|^\d+[,]\d{2}$")
_LAYOUT_NON_ITEM_RE = re.compile(
    r"\b(?:sub\s*total|grand\s*total|total\s+(?:bill|amount|payable)|"
    r"discount|rounding|deposit|payment|tax\s+amount|invoice|debtor|"
    r"patient|hospital\s+charges|consultant\s*:|description|"
    r"medical\s+centre|specialist\s+hospital|[a-z]*ospital)\b",
    re.IGNORECASE,
)


def _layout_money(token: str) -> Optional[float]:
    """Accept only complete two-decimal OCR tokens; never repair digits."""
    value = token.strip("|[]{}:_ ")
    if not _LAYOUT_MONEY_RE.fullmatch(value):
        return None
    if value.count(",") == 1 and "." not in value:
        value = value.replace(",", ".")
    return _clean_price(value)


def _layout_rows(ocr_data: dict) -> list[dict]:
    """Group Tesseract word boxes into visual text lines, preserving x/y."""
    groups = defaultdict(list)
    for index, token in enumerate(ocr_data["text"]):
        if not token.strip():
            continue
        try:
            confidence = float(ocr_data["conf"][index])
        except (ValueError, TypeError):
            confidence = -1
        if confidence < 0:
            continue
        key = (
            ocr_data["block_num"][index], ocr_data["par_num"][index],
            ocr_data["line_num"][index],
        )
        groups[key].append({
            "text": token.strip(), "x": ocr_data["left"][index],
            "y": ocr_data["top"][index],
        })
    return [
        {"words": sorted(words, key=lambda word: word["x"]),
         "y": min(word["y"] for word in words)}
        for words in sorted(groups.values(), key=lambda group: min(w["y"] for w in group))
    ]


def _spatial_candidates(rows: list[dict], width: int, height: int) -> list[dict]:
    """Separate description, amount, and payable columns by word position."""
    candidates = []
    for row_index, row in enumerate(rows):
        if row["y"] < height * 0.30 or row["y"] > height * 0.90:
            continue
        words = row["words"]
        description_words = [w["text"] for w in words if w["x"] < width * 0.50]
        description = " ".join(description_words).strip(" |:-")
        if not description or _LAYOUT_NON_ITEM_RE.search(description):
            continue
        if len(re.findall(r"[A-Za-z]", description)) < 4:
            continue
        amount_words = [w for w in words if width * 0.50 <= w["x"] < width * 0.70]
        payable_words = [w for w in words if w["x"] >= width * 0.75]
        amount_values = [_layout_money(w["text"]) for w in amount_words]
        payable_values = [_layout_money(w["text"]) for w in payable_words]
        amount_values = [value for value in amount_values if value is not None]
        payable_values = [value for value in payable_values if value is not None]
        if not amount_values and not payable_values:
            continue
        candidates.append({
            "name": description,
            "amount": amount_values[-1] if len(amount_values) == 1 else None,
            "payable": payable_values[-1] if len(payable_values) == 1 else None,
            "raw_text": " ".join(w["text"] for w in words),
            "y": row["y"],
            "row_index": row_index,
        })
    return candidates


def _attach_clear_continuations(candidates: list[dict], rows: list[dict], width: int, height: int) -> None:
    """Join only unmistakable wrapped fragments, never section headings."""
    candidate_indices = {candidate["row_index"] for candidate in candidates}
    for candidate in candidates:
        next_index = candidate["row_index"] + 1
        if next_index >= len(rows) or next_index in candidate_indices:
            continue
        following = rows[next_index]
        if following["y"] - candidate["y"] > height * 0.018:
            continue
        left_words = [w for w in following["words"] if w["x"] < width * 0.50]
        if not left_words or any(_layout_money(w["text"]) is not None for w in following["words"]):
            continue
        continuation = " ".join(w["text"] for w in left_words).strip()
        if _LAYOUT_NON_ITEM_RE.search(continuation):
            continue
        if not (
            candidate["name"].rstrip().endswith(("-", "/", "&", "("))
            or continuation.startswith(("(", "-", "/", "&"))
        ):
            continue
        candidate["name"] = f"{candidate['name']} {continuation}".strip()
        candidate["raw_text"] += " " + continuation


def parse_layout_line_items(processed_image: np.ndarray, page_number: int) -> list[dict]:
    """Conservative coordinate fallback when the line-based parser finds none.

    Requires repeated separate amount/payable columns. A patient charge is
    emitted only when both printed columns are unambiguous and equal (the
    no-tax case). Otherwise total_price stays null for manual review.
    """
    height, width = processed_image.shape
    data = pytesseract.image_to_data(
        Image.fromarray(processed_image), lang=_tesseract_lang(),
        config=_TESS_CONFIG, output_type=pytesseract.Output.DICT,
    )
    rows = _layout_rows(data)
    candidates = _spatial_candidates(rows, width, height)
    _attach_clear_continuations(candidates, rows, width, height)
    # A handful of isolated prices on a header or receipt is not an item table.
    if len(candidates) < 5:
        return []
    paired = sum(c["amount"] is not None and c["payable"] is not None for c in candidates)
    if paired < 4:
        return []

    # A price-only line directly above the first description indicates that
    # perspective/line segmentation may have shifted the amount columns. In
    # that case, show names but require manual confirmation of every price.
    first_y = candidates[0]["y"]
    orphan_amounts = any(
        first_y - height * 0.06 <= row["y"] < first_y
        and any(w["x"] >= width * 0.75 and _layout_money(w["text"]) is not None
                for w in row["words"])
        and not any(width * 0.50 <= w["x"] < width * 0.70
                    and _layout_money(w["text"]) is not None for w in row["words"])
        for row in rows
    )

    items = []
    for line_number, candidate in enumerate(candidates, start=1):
        amount, payable = candidate["amount"], candidate["payable"]
        total = None
        if not orphan_amounts and amount is not None and payable is not None:
            if abs(amount - payable) <= 0.01:
                total = payable
        items.append({
            "page_number": page_number,
            "line_number": line_number,
            "raw_text": candidate["raw_text"],
            "item_name": candidate["name"],
            "quantity": None,
            "unit_price": None,
            "total_price": total,
        })
    return items


def parse_relaxed_raster_lines(raw_text: str, page_number: int) -> list[dict]:
    """Keep readable OCR lines for manual review when column parsing fails.

    A single terminal decimal can be a candidate charge; multiple values are
    ambiguous and deliberately left without a price. These are never trusted
    automatically: every returned row carries needs_review=True.
    """
    items = []
    for number, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()
        if _is_skip_line(line) or len(re.findall(r"[A-Za-z]", line)) < 4:
            continue
        amounts = list(_BARE_AMOUNT_RE.finditer(line))
        total = None
        name_source = line
        if len(amounts) == 1 and not line[amounts[0].end():].strip(" .|,;:"):
            total = _clean_price(amounts[0].group())
            name_source = line[:amounts[0].start()]
        name = _extract_item_name(name_source)
        if name is None:
            continue
        items.append({
            "page_number": page_number, "line_number": number, "raw_text": raw_line,
            "item_name": name, "quantity": None, "unit_price": None,
            "total_price": total, "needs_review": True,
        })
    return items


def parse_skewed_layout_line_items(processed_image: np.ndarray, page_number: int) -> list[dict]:
    """Pair nearby description/amount OCR lines without fixed column bands."""
    data = pytesseract.image_to_data(
        Image.fromarray(processed_image), lang=_tesseract_lang(),
        config=_TESS_CONFIG, output_type=pytesseract.Output.DICT,
    )
    rows = _layout_rows(data)
    height, width = processed_image.shape
    results = []
    for index, row in enumerate(rows):
        words = row["words"]
        prices = [(word, _layout_money(word["text"])) for word in words]
        prices = [(word, value) for word, value in prices if value is not None and word["x"] > width * 0.35]
        if len(prices) != 1:
            continue
        price_word, value = prices[0]
        description = " ".join(word["text"] for word in words if word["x"] < price_word["x"])
        if len(re.findall(r"[A-Za-z]", description)) < 4 and index:
            previous = rows[index - 1]
            if row["y"] - previous["y"] <= height * 0.025:
                description = " ".join(word["text"] for word in previous["words"])
        if _is_skip_line(description) or _BARE_SUMMARY_RE.search(description):
            continue
        name = _extract_item_name(description)
        if name is None:
            continue
        results.append({
            "page_number": page_number, "line_number": index + 1,
            "raw_text": f"{description} {price_word['text']}", "item_name": name,
            "quantity": None, "unit_price": None, "total_price": value,
            "needs_review": True,
        })
    return results


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

def deduplicate_line_items(line_items: list, keep_potential_duplicates: bool = True) -> list:
    """
    Remove repeated headers/footers that appear across multiple pages.

    Strategy: items with no quantity are candidates for deduplication
    (quantities indicate real charges; header rows never have quantities).
    A (normalised_name, total_price) pair is a repeat candidate once its key
    has already been seen.

    keep_potential_duplicates controls what happens to a repeat:
      - True (default): only removed when it appears on a DIFFERENT page
        than the first occurrence -- the genuine repeated-header/footer
        case (e.g. hospital letterhead reprinted at the top of every page).
        A repeat on the SAME page is left in place, since it may be a real
        duplicate charge (e.g. a lab test billed twice) that downstream
        fraud-flagging logic (flagging.py) needs to see intact.
      - False: removed regardless of page, matching a plain
        first-occurrence-wins dedup.
    """
    first_seen_page: dict = {}
    result = []

    for item in line_items:
        if item["quantity"] is None and item["item_name"] is not None:
            key = (item["item_name"].lower().strip(), item["total_price"])
            if key in first_seen_page:
                same_page = first_seen_page[key] == item.get("page_number")
                if not keep_potential_duplicates or not same_page:
                    continue
            else:
                first_seen_page[key] = item.get("page_number")
        result.append(item)

    return result


# ---------------------------------------------------------------------------
# Multi-page pipeline
# ---------------------------------------------------------------------------

def process_multi_page_bill(file_path: str) -> dict:
    """
    Full multi-page pipeline: file -> per-page preprocess/OCR/parse -> merge.

    Accepts JPG, PNG, or PDF. For images, behaves as a single-page PDF.
    Returns:
      {
        "page_count":           int,
        "pages":                list[dict],  -- per-page raw_text and line_items
        "line_items":           list[dict],  -- merged, deduplicated across all pages
        "total_lines_extracted":int,         -- item count before deduplication
      }

    Each line item carries a "page_number" field for tracing back to source.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    is_pdf = path.suffix.lower() == ".pdf"

    page_count = pdf_page_count(str(path)) if is_pdf else 1
    pages = []
    all_items: list = []

    for page_num in range(1, page_count + 1):
        raw_text = embedded_page_text(str(path), page_num) if is_pdf else ""
        source = "embedded_pdf_text" if _meaningful_pdf_text(raw_text) else "ocr_raster"
        if source == "embedded_pdf_text":
            items = parse_line_items(raw_text, page_number=page_num)
            line_confidences = {}
        else:
            if is_pdf:
                pil_img = pdf_to_images(str(path), first_page=page_num, last_page=page_num)[0]
            else:
                pil_img = Image.open(str(path))
            try:
                preprocessed = preprocess_image(pil_img)
                rapid_result = _run_rapid_ocr(preprocessed)
                rapid_text, rapid_confidences = rapid_result if rapid_result is not None else ("", {})
                used_rapid = len(rapid_text.strip()) >= 20
                if used_rapid:
                    raw_text, line_confidences = rapid_text, rapid_confidences
                else:
                    if rapid_result is not None:
                        logger.warning("RapidOCR found fewer than 20 characters on page %d; trying Tesseract", page_num)
                    raw_text = run_ocr(preprocessed)
                    if len(raw_text.strip()) < 20:
                        logger.warning("OCR primary pass returned %d characters on page %d; trying clean grayscale", len(raw_text.strip()), page_num)
                        clean_image = _clean_grayscale(pil_img)
                        second_text = run_ocr(clean_image)
                        if len(second_text.strip()) > len(raw_text.strip()):
                            preprocessed, raw_text = clean_image, second_text
            finally:
                pil_img.close()
            if not raw_text.strip():
                logger.error("OCR returned zero characters on page %d of %s", page_num, path.name)
            parsing_text, repaired_lines = repair_rm_prices(raw_text)
            items = parse_line_items(parsing_text, page_number=page_num)
            if used_rapid and not items:
                logger.info("RapidOCR text produced no structured rows on page %d; checking Tesseract", page_num)
                tesseract_text = run_ocr(preprocessed)
                tesseract_parsing_text, tesseract_repairs = repair_rm_prices(tesseract_text)
                tesseract_items = parse_line_items(tesseract_parsing_text, page_number=page_num)
                if not tesseract_items:
                    tesseract_items = parse_layout_line_items(preprocessed, page_number=page_num)
                    tesseract_items = [{**row, "needs_review": True} for row in tesseract_items]
                if tesseract_items:
                    raw_text, parsing_text, repaired_lines = tesseract_text, tesseract_parsing_text, tesseract_repairs
                    items, used_rapid = tesseract_items, False
            if len(items) < 3:
                layout_items = parse_layout_line_items(preprocessed, page_number=page_num)
                if layout_items:
                    items = [{**row, "needs_review": True} for row in layout_items]
            if not items and raw_text.strip():
                logger.warning("OCR read %d characters on page %d but structured parsers found zero rows; returning text for review", len(raw_text), page_num)
                items = parse_skewed_layout_line_items(preprocessed, page_num)
                if not items:
                    items = parse_relaxed_raster_lines(raw_text, page_num)
            if not used_rapid:
                line_confidences = _ocr_line_confidences(preprocessed, raw_text)
            original_lines = raw_text.splitlines()
            for item in items:
                number = item["line_number"]
                if number in repaired_lines and number <= len(original_lines):
                    item["raw_text"] = original_lines[number - 1]
                    item["price_repaired"] = True
                    item["needs_review"] = True
                name = item.get("item_name")
                corrected = correct_medical_term(name) if name else name
                if corrected != name:
                    item["item_name_original"] = name
                    item["item_name"] = corrected
                    item["needs_review"] = True
            del preprocessed
            if "clean_image" in locals():
                del clean_image
            gc.collect()
        for item in items:
            confidence = 1.0 if source == "embedded_pdf_text" else line_confidences.get(item["line_number"])
            item["extraction_source"] = source
            item["ocr_engine"] = ("rapidocr" if used_rapid else "tesseract") if source == "ocr_raster" else None
            item["extraction_confidence"] = confidence
            item["needs_review"] = bool(item.get("needs_review")) or (source == "ocr_raster" and (confidence is None or confidence < 0.80 or item["total_price"] is None))
        pages.append({
            "page":       page_num,
            "raw_text":   raw_text,
            "line_items": items,
            "extraction_source": source,
        })
        all_items.extend(items)

    total_lines_extracted = len(all_items)
    deduped = deduplicate_line_items(all_items)

    return {
        "page_count":            page_count,
        "pages":                 pages,
        "line_items":            deduped,
        "total_lines_extracted": total_lines_extracted,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def process_bill(file_path: str) -> dict:
    """
    Full pipeline: file -> preprocessed image(s) -> OCR -> parsed items.

    Accepts JPG, PNG, or PDF. Multi-page PDFs are processed page-by-page
    with deduplication applied across pages.

    Returns:
      {
        "file":                  str,
        "pages":                 int,
        "raw_text":              str,        -- concatenated OCR from all pages
        "line_items":            list[dict], -- parsed, deduplicated items
        "per_page":              list[dict], -- [{"page", "raw_text", "item_count"}]
        "total_lines_extracted": int,        -- item count before deduplication
      }
    """
    multi = process_multi_page_bill(file_path)

    raw_text = "\n".join(p["raw_text"] for p in multi["pages"])

    return {
        "file":                  file_path,
        "pages":                 multi["page_count"],
        "raw_text":              raw_text,
        "line_items":            multi["line_items"],
        "per_page":              [
            {
                "page":       p["page"],
                "raw_text":   p["raw_text"],
                "extraction_source": p["extraction_source"],
                "item_count": len(p["line_items"]),
            }
            for p in multi["pages"]
        ],
        "total_lines_extracted": multi["total_lines_extracted"],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python ocr.py <image_or_pdf_path>")
        sys.exit(1)
    import json
    result = process_bill(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))
