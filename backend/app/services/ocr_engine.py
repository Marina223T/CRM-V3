"""
Phase 2K — Local Self-Hosted OCR Engine & Preprocessing Service

Architecture:
- 100% Local & Privacy-First: Zero external cloud OCR APIs or third-party AI calls.
- Multi-engine local extraction:
  1. PDF text & layout extraction via PyMuPDF (fitz) with per-page scanned fallback.
  2. Local image OCR via EasyOCR (Arabic + English, CPU) and/or Tesseract (if binary installed).
  3. OpenCV + Pillow preprocessing: EXIF orientation, upscaling, denoising, deskewing, CLAHE contrast.
  4. Layout-aware row reconstruction from OCR bounding boxes + bilingual (AR/EN) parser.
  5. Explicit dependency verification: raises actionable RuntimeError if OCR dependencies are missing.
"""

from __future__ import annotations

import copy
import io
import logging
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]

try:
    from PIL import Image, ImageEnhance, ImageOps
except ImportError:
    Image = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]

logger = logging.getLogger("navigen.ocr_engine")

# ─── Numerals & Text Normalization ────────────────────────────────────────────

EASTERN_TO_WESTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")


def normalize_text_numerals(text: str) -> str:
    """Translates Eastern Arabic/Persian numerals and separators to standard Western notation."""
    if not text:
        return ""
    res = text.translate(EASTERN_TO_WESTERN_DIGITS).replace("٪", "%")
    # EasyOCR occasionally reads Arabic decimal point in prices/balances as Arabic comma (U+060C)
    return re.sub(r"(?<=\d)\u060c(?=\d{1,4}\b)", ".", res).replace("\u060c", "")


_AMOUNT_JUNK = re.compile(r"[^\d.,\-]")


def _canonical_amount_str(raw: str) -> Optional[str]:
    """
    Single amount normalizer: returns a plain string with '.' as the only decimal separator
    and no thousands separators, or None.

    Rules (after Arabic-Indic digits -> Western):
      - both ',' and '.' present: the LAST one is the decimal separator ("46,773.75", "1.234,50")
      - only ',': several commas -> thousands ("1,234,567"); a single comma followed by exactly
        3 digits -> thousands ("1,234" = 1234); otherwise (",dd", ",d") -> decimal ("٣٥٩٧٣,٧٥" = 35973.75)
        (a leading "0," is always a decimal)
      - only '.': several dots -> thousands; a single dot is the decimal separator
    """
    if not raw:
        return None
    s = normalize_text_numerals(str(raw)).strip()
    s = re.sub(r"(?<=\d)[Oo]|[Oo](?=\d|[.,])", "0", s)
    s = _AMOUNT_JUNK.sub("", s)
    neg = s.startswith("-")
    s = s.replace("-", "")
    s = s.strip(".,")
    if not s or not re.search(r"\d", s):
        return None

    if "," in s and "." in s:
        dec_sep = "," if s.rfind(",") > s.rfind(".") else "."
        thou_sep = "." if dec_sep == "," else ","
        s = s.replace(thou_sep, "").replace(dec_sep, ".")
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2:
            s = "".join(parts)
        else:
            left, right = parts
            if len(right) == 3 and left != "0" and left != "":
                s = left + right
            else:
                s = f"{left or '0'}.{right}"
    elif s.count(".") > 1:
        s = s.replace(".", "")
    if s.count(".") > 1 or not re.fullmatch(r"\d*\.?\d*", s) or s in {"", "."}:
        return None
    return ("-" if neg else "") + s


def parse_amount(raw: str) -> Optional[Decimal]:
    """Parses a printed amount (Arabic-Indic or Western digits, comma/dot as decimal or thousands) to Decimal."""
    canon = _canonical_amount_str(raw)
    if canon is None:
        return None
    try:
        return Decimal(canon)
    except (InvalidOperation, ValueError, TypeError):
        return None


def clean_amount_str(raw: str) -> Optional[Decimal]:
    """Cleans currency symbols, commas, common 0/O OCR confusions, and preserves 2-4 decimal precision."""
    canon = _canonical_amount_str(raw)
    if canon is None:
        return None
    try:
        val = Decimal(canon)
        if "." in canon:
            frac_len = len(canon.split(".", 1)[1])
            if frac_len == 3:
                return val.quantize(Decimal("0.001"))
            if frac_len >= 4:
                q4 = val.quantize(Decimal("0.0001")).normalize()
                return q4 if q4 != val.quantize(Decimal("0.001")) else val.quantize(Decimal("0.001"))
        return val.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _clean_merged_numeric_seps(text: str) -> str:
    """Splits or strips EasyOCR cell-border artifacts (e.g. ^, |, ~) attached to numeric tokens."""
    s = re.sub(r"(?<=\d)[\^|~]+(?=\d)", "  ", text)
    s = re.sub(r"(?<=\d)[\^|~]+(?=\s|$)", " ", s)
    s = re.sub(r"(?:^|(?<=\s))[\^|~]+(?=\d)", "", s)
    return s


_ARABIC_LABEL_REPLACEMENTS: Dict[str, str] = {
    "رفم": "رقم",
    "رققم": "رقم",
    "ااسم": "اسم",
    "وفت": "وقت",
    "السسورد": "المورد",
    "المسورد": "المورد",
    "تاربخ": "تاريخ",
    "التاربخ": "التاريخ",
    "الستاربخ": "التاريخ",
    "الستاريخ": "التاريخ",
    "الكمبه": "الكميه",
    "السعر الجمهور": "سعر الجمهور",
    "السر": "السعر",
    "خمم": "خصم",
    "نراء": "شراء",
    "الترربد": "التوريد",
    "التوربد": "التوريد",
    "ئىركه": "شركه",
    "ئيركه": "شركه",
    "ىركه": "شركه",
    "فترره": "فاتوره",
    "فتوره": "فاتوره",
    "الفانوره": "الفاتوره",
    "اللاترره": "الفاتوره",
    "الصلاحبه": "الصلاحيه",
    "التشغبله": "التشغيله",
    "الشغبله": "التشغيله",
    "الشغيله": "التشغيله",
    "التشغليه": "التشغيله",
    "السبد": "السيد",
    "السبده": "السيده",
    "اصنان": "اصناف",
    "حملى": "اجمالي",
    "اجمالى": "اجمالي",
    "دانن": "دائن",
    "الدالي": "الحالي",
    "الدلي": "الحالي",
    "الداي": "الحالي",
    "الحاي": "الحالي",
    "الموفع": "الموقع",
    "موفع": "موقع",
    "المرظف": "الموظف",
    "الموصف": "الموظف",
    "الرظذ": "الموظف",
    "الوظف": "الموظف",
    "رانس": "واتس",
    "المررد": "المورد",
    "فانوره": "فاتوره",
    "الفنوره": "الفاتوره",
    "اجماتي": "اجمالي",
    "وئت": "وقت",
    "مغزن": "مخزن",
    "صبدليه": "صيدليه",
}

from app.services.ocr_patches import build_label_replacer  # noqa: E402

_LABEL_REPLACER = build_label_replacer(_ARABIC_LABEL_REPLACEMENTS)


def _arabic_label_normalize(text: str) -> str:
    """
    Creates an OCR-tolerant Arabic matching copy (for header/column label matching only).
    Never used to overwrite extracted names/descriptions or raw_text.
    """
    t = normalize_text_numerals(text)
    t = t.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))
    return _LABEL_REPLACER(t)


def clean_discount_cell(raw: Any) -> Tuple[Optional[str], bool]:
    """
    Sanitizes an OCR discount cell: normalizes Arabic-Indic digits, strips '-', '—', '–', '?', '؟', '|'
    and non-numeric noise, keeping only digits, at most one '.', and optional trailing '%'.
    Returns (cleaned_str_or_None, is_percent).
    """
    if raw is None:
        return None, False
    s = normalize_text_numerals(str(raw)).strip()
    is_pct = "%" in s or "٪" in str(raw)
    s = re.sub(r"[\-\u2014\u2013?\u061f|\s%٪]", "", s)
    s = s.replace(",", ".")
    s = re.sub(r"[^\d.]", "", s)
    if s.count(".") > 1:
        parts = s.split(".")
        s = "".join(parts[:-1]) + "." + parts[-1]
    s = s.strip(".")
    if not s or not re.search(r"\d", s):
        return None, False
    return (f"{s}%" if is_pct else s), is_pct


def clean_qty_str(raw: str) -> Optional[Decimal]:
    """Parses quantity string to Decimal (up to 4 decimal places)."""
    if not raw:
        return None
    normalized = normalize_text_numerals(raw)
    cleaned = re.sub(r"[^\d.\-]", "", normalized.replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        return Decimal(cleaned)
    except (InvalidOperation, ValueError, TypeError):
        return None


def generate_numeric_candidates(raw: Optional[str]) -> List[Tuple[str, Decimal]]:
    """
    Generates candidate numeric values from a raw/fragmented OCR numeric string:
    - direct cleaned form
    - decimal-merged form (e.g. '1031 .40' -> 1031.40, '80 226.' -> 226.80, '1031 40' -> 1031.40)
    - space-stripped form (e.g. '1 2' -> 12, '80 226.' -> 80226)
    Deduplicates by Decimal value while preserving priority order.
    """
    if not raw:
        return []
    s = normalize_text_numerals(str(raw)).strip()
    if not s or not re.search(r"\d", s):
        return []

    raw_forms: List[Tuple[str, str]] = []
    pieces = [p for p in re.split(r"\s+", s) if p]
    if len(pieces) == 1:
        raw_forms.append(("direct", pieces[0]))
    else:
        # 1. Decimal-merged forms
        dm1 = re.sub(r"(\d+)\s+([.,]\d+)", r"\1\2", s)
        dm1 = re.sub(r"(\d+[.,])\s+(\d+)", r"\1\2", dm1)
        if dm1 != s:
            raw_forms.append(("decimal_merged", dm1))
        if len(pieces) == 2:
            p0, p1 = pieces[0], pieces[1]
            # e.g. "80 226." (RTL split of "226.80") -> "226.80"
            if p1.endswith((".", ",")) and re.fullmatch(r"\d{1,3}", p0):
                raw_forms.append(("decimal_merged_rtl", f"{p1}{p0}"))
            elif re.fullmatch(r"\d+", p0.replace(",", "")) and re.fullmatch(r"\d{1,3}", p1):
                raw_forms.append(("decimal_merged_pair", f"{p0}.{p1}"))
        # 2. Space-stripped form
        raw_forms.append(("space_stripped", re.sub(r"\s+", "", s)))
        # 3. Individual whitespace-separated tokens (never guessed unless arithmetic reconciles)
        for p in pieces:
            if re.search(r"\d", p):
                raw_forms.append(("split_token", p))

    out: List[Tuple[str, Decimal]] = []
    seen: set[Decimal] = set()
    for kind, form in raw_forms:
        val = clean_amount_str(form.rstrip("%"))
        if val is not None and val not in seen:
            seen.add(val)
            out.append((kind, val))
    return out


def preprocess_cell_crop_3x_otsu(
    rgb_arr: np.ndarray,
    bbox: List[float],
) -> Optional[Tuple[bytes, int, int]]:
    """
    Crops `bbox` from `rgb_arr` with small padding, upscales 3x with LANCZOS,
    converts to grayscale, applies Otsu binarization, and returns (png_bytes, w, h).
    """
    if rgb_arr is None or not bbox or len(bbox) != 4:
        return None
    import cv2

    ih, iw = rgb_arr.shape[:2]
    x0, y0, x1, y1 = [float(v) for v in bbox]
    ch = max(1.0, y1 - y0)
    cw = max(1.0, x1 - x0)
    pad_y = max(4.0, ch * 0.18)
    pad_x = max(4.0, min(16.0, cw * 0.12))
    ix0 = max(0, int(x0 - pad_x))
    iy0 = max(0, int(y0 - pad_y))
    ix1 = min(iw, int(x1 + pad_x))
    iy1 = min(ih, int(y1 + pad_y))
    if ix1 <= ix0 or iy1 <= iy0:
        return None

    crop = rgb_arr[iy0:iy1, ix0:ix1]
    up = cv2.resize(crop, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_LANCZOS4)
    gray = cv2.cvtColor(up, cv2.COLOR_RGB2GRAY)
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    otsu_rgb = cv2.cvtColor(otsu, cv2.COLOR_GRAY2RGB)
    buf = io.BytesIO()
    Image.fromarray(otsu_rgb).save(buf, format="PNG")
    oh, ow = otsu_rgb.shape[:2]
    return buf.getvalue(), ow, oh


# ─── Extracted Data Structures ───────────────────────────────────────────────

@dataclass
class OCRToken:
    text: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    y_mid: float
    conf: float
    page: int = 1


@dataclass
class ExtractedLineItem:
    line_number: int
    description: str
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    location: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit_of_measure: Optional[str] = None
    unit_price: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    discount_percent: Optional[Decimal] = None
    discount_value: Optional[Decimal] = None
    discount_type: Optional[str] = None
    tax_rate: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    line_subtotal: Optional[Decimal] = None
    line_total: Optional[Decimal] = None
    confidence: Decimal = Decimal("0.00")
    extra_fields: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.product_name and self.description:
            self.product_name = self.description
        elif not self.description and self.product_name:
            self.description = self.product_name


@dataclass
class ExtractedInvoiceData:
    raw_text: str
    order_number: Optional[str] = None
    supplier_id: str = "NAVIGEN_PHARM"
    supplier_name: str = "Navigen Pharm"
    supply_date: Optional[date] = None
    employee_name: Optional[str] = None
    whatsapp: Optional[str] = None
    customer_name: Optional[str] = None
    previous_account_balance: Optional[Decimal] = None
    current_account_balance: Optional[Decimal] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    seller_name: Optional[str] = None
    seller_tax_id: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_tax_id: Optional[str] = None
    currency: str = "EGP"
    payment_terms: Optional[str] = None
    purchase_order_ref: Optional[str] = None
    subtotal: Optional[Decimal] = None
    discount_total: Optional[Decimal] = None
    taxable_amount: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    additional_charges: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None
    amount_paid: Optional[Decimal] = None
    remaining_balance: Optional[Decimal] = None
    lines: List[ExtractedLineItem] = field(default_factory=list)
    field_confidences: Dict[str, float] = field(default_factory=dict)
    overall_confidence: Decimal = Decimal("0.00")
    engine_used: str = "unknown"
    page_count: int = 1
    validation_errors: List[str] = field(default_factory=list)
    validation_warnings: List[str] = field(default_factory=list)
    extra_fields: Dict[str, Any] = field(default_factory=dict)
    raw_extraction: Optional[Dict[str, Any]] = None


# ─── Image Preprocessor ──────────────────────────────────────────────────────

class ImagePreprocessor:
    """Performs EXIF orientation correction, upscaling, denoising, deskewing, and contrast enhancement."""

    @staticmethod
    def preprocess_image(image_bytes: bytes) -> Image.Image:
        """Returns a preprocessed grayscale PIL Image (used by Tesseract and fallback)."""
        img_rgb, _ = ImagePreprocessor.preprocess_for_ocr(image_bytes)
        return Image.fromarray(img_rgb).convert("L")

    @staticmethod
    def preprocess_for_ocr(image_bytes: bytes) -> Tuple[np.ndarray, Dict[str, Any]]:
        """
        Preprocesses raw image bytes into an enhanced RGB numpy array for local OCR.
        Returns (rgb_array, metadata_dict).
        """
        img = Image.open(io.BytesIO(image_bytes))
        try:
            img = ImageOps.exif_transpose(img)
        except (OSError, ValueError, AttributeError) as exc:
            logger.debug("EXIF transpose skipped: %s", exc)

        if img.mode != "RGB":
            img = img.convert("RGB")

        arr = np.array(img)
        long_orig = max(img.width, img.height)
        meta: Dict[str, Any] = {
            "original_size": (img.width, img.height),
            "skew_angle": 0.0,
            "low_resolution": long_orig < 1600,
            "low_resolution_tier": "severe" if long_orig < 1200 else ("moderate" if long_orig < 1600 else "none"),
        }

        try:
            import cv2
            from app.core.config import settings
            from app.services.ocr_patches import resize_to_long_side

            # 1. Single resize to long side == OCR_MAX_SIDE (avoids multi-step lossy resizing)
            arr = resize_to_long_side(arr, cv2, settings.OCR_MAX_SIDE)
            h, w = arr.shape[:2]

            # 2. Check sharpness, contrast & skew before applying aggressive smoothing/CLAHE
            gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
            p5, p85, p95 = np.percentile(gray, [5, 85, 95])
            skew_angle = ImagePreprocessor._estimate_skew_angle(gray, cv2)

            if (p95 - p5) >= 100 and p85 >= 165 and abs(skew_angle) < 0.4:
                # High-contrast, bright, crisp image (e.g. ERP invoice capture): preserve exact strokes
                meta["clahe_skipped"] = True
                return arr, meta

            # 3. Mild bilateral denoising (preserves character edges on noisy scans)
            gray = cv2.bilateralFilter(gray, d=5, sigmaColor=40, sigmaSpace=40)

            # 4. Deskewing (bounded to [-15, +15] degrees)
            if abs(skew_angle) >= 0.4:
                gh, gw = gray.shape[:2]
                center = (gw // 2, gh // 2)
                mat = cv2.getRotationMatrix2D(center, skew_angle, 1.0)
                gray = cv2.warpAffine(
                    gray,
                    mat,
                    (gw, gh),
                    flags=cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                meta["skew_angle"] = round(skew_angle, 2)

            # 5. CLAHE local contrast enhancement (handles uneven mobile lighting)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)

            # Convert back to 3-channel RGB for EasyOCR compatibility
            rgb_out = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2RGB)
            return rgb_out, meta
        except ImportError:
            # Fallback to pure Pillow if cv2 is unavailable
            pil_gray = Image.fromarray(arr).convert("L")
            pil_gray = ImageEnhance.Contrast(pil_gray).enhance(1.6)
            pil_gray = ImageEnhance.Sharpness(pil_gray).enhance(1.4)
            if pil_gray.width < 1600:
                ratio = 1600.0 / float(pil_gray.width)
                pil_gray = pil_gray.resize(
                    (1600, max(1, int(pil_gray.height * ratio))),
                    Image.Resampling.LANCZOS,
                )
            return np.array(pil_gray.convert("RGB")), meta

    @staticmethod
    def _estimate_skew_angle(gray: np.ndarray, cv2_mod: Any) -> float:
        """
        Estimates document skew angle in degrees using fast downscaled Hough line detection.
        Falls back gracefully to 0.0.
        """
        try:
            from app.services.ocr_patches import estimate_skew_fast

            return estimate_skew_fast(gray, cv2_mod)
        except (ImportError, RuntimeError, ValueError) as exc:
            logger.debug("Skew estimation skipped: %s", exc)
            return 0.0


# ─── OCR Engine Implementation ────────────────────────────────────────────────

_EASYOCR_LOCK = threading.Lock()
_EASYOCR_INFERENCE_LOCK = threading.Lock()
_OCR_CONCURRENCY_SEM = threading.BoundedSemaphore(value=2)
_EASYOCR_READER: Any = None
_SELFTEST_STATUS: Dict[str, Any] = {"ok": True, "status": "pending", "failures": []}

# Per-request engine context (thread-local: extract_document and _process_image share one thread).
_ENGINE_CTX = threading.local()


def _ctx_reset() -> None:
    _ENGINE_CTX.d = {"fallback_reasons": [], "worker_info": None, "engine_version": None}


def _ctx() -> Dict[str, Any]:
    if not hasattr(_ENGINE_CTX, "d"):
        _ctx_reset()
    return _ENGINE_CTX.d


def _engine_version(engine_used: str) -> str:
    """Real installed package version for the engine that produced the text."""
    import importlib.metadata

    base = (engine_used or "").split("(", 1)[0].split("+", 1)[-1].strip().lower()
    pkg_map = {
        "paddleocr": "paddleocr",
        "paddle": "paddleocr",
        "easyocr": "easyocr",
        "pymupdf": "pymupdf",
        "tesseract": "pytesseract",
    }
    pkg = pkg_map.get(base)
    if pkg:
        try:
            return importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            pass
    if base.startswith("paddle"):
        wi = _ctx().get("worker_info") or {}
        if wi.get("paddleocr"):
            return str(wi["paddleocr"])
    return "unknown"


class OCREngine:
    """Authoritative 100% local OCR engine supporting Arabic, English, images, and multi-page PDFs."""

    @classmethod
    def check_dependencies(cls, engine_preference: str = "local") -> Dict[str, Any]:
        """Verifies which local OCR engines and PDF tools are available."""
        info: Dict[str, Any] = {
            "pymupdf": False,
            "opencv": False,
            "easyocr": False,
            "tesseract": False,
            "tesseract_cmd": None,
        }
        try:
            import pymupdf as fitz  # noqa: F401
            info["pymupdf"] = True
        except ImportError:
            pass

        try:
            import cv2  # noqa: F401
            info["opencv"] = True
        except ImportError:
            pass

        try:
            import easyocr  # noqa: F401
            info["easyocr"] = True
        except ImportError:
            pass

        tess_cmd = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
        if tess_cmd and os.path.exists(tess_cmd):
            try:
                import pytesseract  # noqa: F401
                info["tesseract"] = True
                info["tesseract_cmd"] = tess_cmd
            except ImportError:
                pass

        if engine_preference == "tesseract" and not info["tesseract"] and not info["easyocr"]:
            raise RuntimeError(
                "No local OCR engine available: 'tesseract' binary not found in PATH/TESSERACT_CMD "
                "and 'easyocr' is not installed."
            )
        if not info["easyocr"] and not info["tesseract"]:
            raise RuntimeError(
                "Missing local OCR dependencies: neither EasyOCR nor Tesseract binary is available."
            )
        return info

    @classmethod
    def _get_easyocr_reader(cls) -> Any:
        global _EASYOCR_READER
        if _EASYOCR_READER is None:
            with _EASYOCR_LOCK:
                if _EASYOCR_READER is None:
                    import easyocr
                    import torch
                    from app.core.config import settings

                    try:
                        import psutil
                        phys_cnt = psutil.cpu_count(logical=False) or 4
                    except (ImportError, OSError):
                        phys_cnt = min(4, os.cpu_count() or 4)
                    torch.set_num_threads(max(1, phys_cnt))
                    langs = [l.strip() for l in settings.OCR_LANGUAGES.split(",") if l.strip()]
                    if not langs:
                        langs = ["ar", "en"]
                    _EASYOCR_READER = easyocr.Reader(
                        langs,
                        gpu=False,
                        quantize=False,
                        verbose=False,
                    )
        return _EASYOCR_READER

    @classmethod
    def warmup(cls) -> bool:
        """Preloads the local OCR reader(s) at server startup so first upload avoids cold-start delay."""
        warmed = False
        try:
            from app.core.config import settings
            if settings.OCR_ENGINE in ("local", "easyocr", "paddle"):
                deps = cls.check_dependencies(settings.OCR_ENGINE)
                if deps.get("easyocr"):
                    cls._get_easyocr_reader()
                    warmed = True
            if settings.OCR_ENGINE == "paddle":
                try:
                    from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter
                    buf = io.BytesIO()
                    Image.new("RGB", (64, 32), "white").save(buf, format="PNG")
                    w_res = PaddleWorkerAdapter.run_ocr(buf.getvalue(), suffix=".png", lang="ar", timeout_s=45)
                    wi = w_res.get("worker_info") or {}
                    logger.info(
                        "OCR_STARTUP engine=paddle worker_reachable=True lang=%s pid=%s paddleocr=%s paddlepaddle=%s",
                        w_res.get("lang", "ar"),
                        wi.get("pid"),
                        wi.get("paddleocr"),
                        wi.get("paddlepaddle"),
                    )
                    warmed = True
                except (OSError, RuntimeError, TimeoutError, ValueError) as pexc:
                    logger.warning(f"PaddleOCR warmup skipped: {pexc}")
            cls.run_startup_selftest()
        except Exception as exc:
            logger.warning(f"OCR warmup skipped: {exc}")
        return warmed

    @classmethod
    def get_selftest_status(cls) -> Dict[str, Any]:
        return dict(_SELFTEST_STATUS)

    @classmethod
    def run_startup_selftest(cls) -> Dict[str, Any]:
        """Runs the tiny bundled sample through the real OCR engine and flags health red on drop."""
        global _SELFTEST_STATUS
        import json
        from pathlib import Path
        from app.core.config import settings

        sample_dir = Path(__file__).resolve().parent / "invoice_ocr"
        img_path = sample_dir / "selftest_sample.png"
        exp_path = sample_dir / "selftest_expected.json"
        if not img_path.exists() or not exp_path.exists():
            _SELFTEST_STATUS = {"ok": False, "status": "unhealthy", "failures": ["selftest sample missing"]}
            logger.warning("OCR_SELFTEST_FAILED reason=selftest_sample_missing")
            return dict(_SELFTEST_STATUS)

        t0 = time.perf_counter()
        failures: List[str] = []
        engine_used = "unknown"
        try:
            exp = json.loads(exp_path.read_text(encoding="utf-8"))
            parsed = cls.extract_document(
                file_bytes=img_path.read_bytes(),
                mime_type="image/png",
                filename="selftest_sample.png",
                bypass_cache=True,
            )
            ef = parsed.extra_fields or {}
            engine_used = parsed.engine_used or settings.OCR_ENGINE
            if ef.get("fallback_reason"):
                failures.append(f"fallback_used:{ef['fallback_reason']}")
            if (parsed.order_number or parsed.invoice_number) != exp.get("order_number"):
                failures.append(f"order_number:{parsed.order_number}!={exp.get('order_number')}")
            if exp.get("total_amount") is not None:
                if parsed.total_amount is None or Decimal(str(parsed.total_amount)) != Decimal(str(exp["total_amount"])):
                    failures.append(f"total_amount:{parsed.total_amount}!={exp['total_amount']}")
            if len(parsed.lines) != int(exp["line_count"]):
                failures.append(f"line_count:{len(parsed.lines)}!={exp['line_count']}")
            elif parsed.lines:
                ln = parsed.lines[0]
                if exp.get("line1_qty") is not None and (ln.quantity is None or Decimal(str(ln.quantity)) != Decimal(str(exp["line1_qty"]))):
                    failures.append(f"line1_qty:{ln.quantity}!={exp['line1_qty']}")
                if exp.get("line1_unit_price") is not None and (ln.unit_price is None or Decimal(str(ln.unit_price)) != Decimal(str(exp["line1_unit_price"]))):
                    failures.append(f"line1_unit_price:{ln.unit_price}!={exp['line1_unit_price']}")
                if exp.get("line1_total") is not None and (ln.line_total is None or Decimal(str(ln.line_total)) != Decimal(str(exp["line1_total"]))):
                    failures.append(f"line1_total:{ln.line_total}!={exp['line1_total']}")
        except Exception as exc:
            failures.append(f"exception:{type(exc).__name__}:{str(exc)[:120]}")

        dt_ms = int((time.perf_counter() - t0) * 1000)
        ok = len(failures) == 0
        _SELFTEST_STATUS = {
            "ok": ok,
            "status": "healthy" if ok else "unhealthy",
            "engine_configured": settings.OCR_ENGINE,
            "engine_used": engine_used,
            "latency_ms": dt_ms,
            "failures": failures,
        }
        if not ok:
            logger.warning(
                "OCR_SELFTEST_FAILED engine=%s engine_used=%s failures=%s",
                settings.OCR_ENGINE,
                engine_used,
                ";".join(failures),
            )
        return dict(_SELFTEST_STATUS)

    @classmethod
    def extract_document(
        cls,
        file_bytes: bytes,
        mime_type: str,
        filename: str,
        bypass_cache: bool = False,
    ) -> ExtractedInvoiceData:
        """
        Extracts structured invoice data 100% locally. Never calls external/cloud APIs.
        Raises RuntimeError on missing dependencies or unreadable documents.
        """
        from app.core.config import settings
        from app.services.ocr_patches import OCR_CACHE, cache_key

        key = cache_key(file_bytes, settings.OCR_ENGINE, settings_obj=settings)
        if not bypass_cache:
            hit = OCR_CACHE.get(key)
            if hit is not None:
                return copy.deepcopy(hit)

        is_csv = mime_type in ("text/csv", "application/csv") or filename.lower().endswith(".csv")
        is_xlsx = (
            mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            or filename.lower().endswith(".xlsx")
        )
        if is_csv or is_xlsx:
            parsed_struct = cls._parse_structured_spreadsheet(file_bytes, is_xlsx=is_xlsx, filename=filename)
            OCR_CACHE.put(key, copy.deepcopy(parsed_struct))
            return parsed_struct

        token_confidences: List[float] = []
        tokens: List[OCRToken] = []
        page_count = 1
        engine_used = "unknown"

        t_start = time.perf_counter()
        with _OCR_CONCURRENCY_SEM:
            _ctx_reset()
            deps = cls.check_dependencies(settings.OCR_ENGINE)
            is_pdf = mime_type == "application/pdf" or filename.lower().endswith(".pdf")

            t_ocr0 = time.perf_counter()
            if is_pdf:
                raw_text, page_count, engine_used, token_confidences, tokens = cls._process_pdf(
                    file_bytes=file_bytes,
                    deps=deps,
                    max_pages=settings.OCR_PDF_MAX_PAGES,
                    dpi=settings.OCR_PDF_DPI,
                    prefer_tesseract=(settings.OCR_ENGINE == "tesseract" and deps["tesseract"]),
                )
                rgb_for_reread = None
            else:
                raw_text, engine_used, token_confidences, tokens, rgb_for_reread, img_meta = cls._process_image(
                    image_bytes=file_bytes,
                    deps=deps,
                    prefer_tesseract=(settings.OCR_ENGINE == "tesseract" and deps["tesseract"]),
                    return_rgb=True,
                    run_refine=False,
                )
                two_pass_data: Optional[Tuple[str, str, List[float], List[OCRToken]]] = None
                if (
                    settings.OCR_ENGINE == "paddle"
                    and getattr(settings, "OCR_PADDLE_TWO_PASS", False)
                    and engine_used.startswith("paddle")
                    and rgb_for_reread is not None
                ):
                    _buf_2000 = io.BytesIO()
                    Image.fromarray(rgb_for_reread).save(_buf_2000, format="PNG")
                    two_pass_data = cls._process_image(
                        image_bytes=_buf_2000.getvalue(),
                        deps=deps,
                        prefer_tesseract=False,
                        return_rgb=False,
                        run_refine=False,
                    )
            ocr_ms = int((time.perf_counter() - t_ocr0) * 1000)

        if not raw_text or not raw_text.strip():
            raise RuntimeError(
                f"Local OCR ({engine_used}) completed but extracted no readable text from '{filename}'."
            )

        t_parse0 = time.perf_counter()
        if not is_pdf and two_pass_data is not None and two_pass_data[0] and two_pass_data[0].strip():
            raw_text_2000, _, confs_2000, tokens_2000 = two_pass_data
            header_parsed = cls._parse_invoice_text(
                raw_text,
                token_confidences=token_confidences,
                tokens=tokens,
            )
            parsed = cls._parse_invoice_text(
                raw_text_2000,
                token_confidences=confs_2000,
                tokens=tokens_2000,
            )
            for _hf in (
                "seller_name",
                "customer_name",
                "buyer_name",
                "order_number",
                "invoice_number",
                "invoice_date",
                "supply_date",
                "previous_account_balance",
                "current_account_balance",
            ):
                setattr(parsed, _hf, getattr(header_parsed, _hf))
                if _hf in header_parsed.field_confidences:
                    parsed.field_confidences[_hf] = header_parsed.field_confidences[_hf]
                else:
                    parsed.field_confidences.pop(_hf, None)
            for _ek in ("supplier_code", "previous_account_balance_side", "print_date", "print_time"):
                if _ek in header_parsed.extra_fields:
                    parsed.extra_fields[_ek] = header_parsed.extra_fields[_ek]
                else:
                    parsed.extra_fields.pop(_ek, None)
            parsed.extra_fields["paddle_two_pass"] = True
            from app.services.invoice_validator import apply_validation
            apply_validation(
                parsed,
                review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
                critical_conf_threshold=settings.OCR_CRITICAL_FIELD_CONF_THRESHOLD,
            )
        else:
            parsed = cls._parse_invoice_text(
                raw_text,
                token_confidences=token_confidences,
                tokens=tokens,
            )
        if not is_pdf and img_meta.get("low_resolution"):
            parsed.extra_fields["low_resolution"] = True
            parsed.extra_fields["low_resolution_tier"] = img_meta.get("low_resolution_tier", "moderate")
            from app.services.invoice_validator import apply_validation
            apply_validation(
                parsed,
                review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
                critical_conf_threshold=settings.OCR_CRITICAL_FIELD_CONF_THRESHOLD,
            )
            parsed.validation_warnings.append(
                f"low_resolution ({parsed.extra_fields['low_resolution_tier']}): image long side < 1600px (compressed photo); upload original file for best accuracy."
            )
        ocr_pass = "fast"

        # Local barcode decode & cross-check (independent second read on invoice number)
        if not is_pdf and rgb_for_reread is not None:
            try:
                import cv2
                from app.services.ocr_patches import decode_invoice_barcode

                bc_img = rgb_for_reread
                if engine_used.startswith("paddle"):
                    bc_img = np.array(Image.open(io.BytesIO(file_bytes)).convert("RGB"))
                bc_val = decode_invoice_barcode(bc_img, cv2)
                if bc_val:
                    parsed.extra_fields["barcode_value"] = bc_val
                    if not (parsed.order_number or parsed.invoice_number):
                        parsed.order_number = bc_val
                        parsed.invoice_number = bc_val
            except (ImportError, OSError, ValueError, RuntimeError) as exc:
                logger.warning("Barcode scan skipped: %s", exc)

        if not is_pdf and rgb_for_reread is not None and settings.OCR_REREAD_FLAGGED:
            from app.services.invoice_validator import apply_validation
            cls._reread_failed_line_cells(parsed, rgb_for_reread)
            apply_validation(
                parsed,
                review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
                critical_conf_threshold=settings.OCR_CRITICAL_FIELD_CONF_THRESHOLD,
            )

        # Two-pass strategy: run batched targeted rereads when enabled & flagged
        ef = parsed.extra_fields or {}
        has_bad_loc = any(
            ln.location and not re.fullmatch(r"^[A-Z]-\d{1,3}-\d{1,3}$", str(ln.location).strip())
            for ln in parsed.lines
        )
        has_bad_num = any(
            ln.quantity is None
            or ln.quantity <= 0
            or ln.unit_price is None
            or ln.unit_price <= 0
            or ln.line_total is None
            or ln.line_total <= 0
            for ln in parsed.lines
        )
        ord_digits = re.sub(r"\D", "", str(parsed.order_number or parsed.invoice_number or ""))
        needs_targeted = (
            ef.get("totals_reconciled") is not True
            or ef.get("balance_reconciled") is False
            or bool(parsed.validation_errors)
            or bool(ef.get("format_issues"))
            or bool(ef.get("low_confidence_critical_fields"))
            or has_bad_loc
            or has_bad_num
            or not ef.get("supplier_code")
            or len(re.sub(r"\D", "", str(ef.get("supplier_code") or ""))) < 3
            or len(ord_digits) < 5
            or any(
                (ln.batch_number and re.fullmatch(r"\d{1,3}", str(ln.batch_number).strip()))
                for ln in parsed.lines
            )
        )
        if not is_pdf and rgb_for_reread is not None and needs_targeted and settings.OCR_REREAD_FLAGGED:
            ocr_pass = "heavy"
            if tokens and deps.get("easyocr"):
                cls._apply_targeted_rereads(
                    parsed,
                    rgb_for_reread,
                    tokens,
                    orig_bytes=None,
                )

        bc_val = parsed.extra_fields.get("barcode_value")
        ord_val = parsed.order_number or parsed.invoice_number
        if bc_val and ord_val and str(bc_val).strip() != str(ord_val).strip():
            msg = f"Invoice number '{ord_val}' disagrees with decoded barcode '{bc_val}'"
            if msg not in parsed.validation_errors:
                parsed.validation_errors.append(msg)
            parsed.extra_fields["needs_review"] = True
            parsed.overall_confidence = min(parsed.overall_confidence, Decimal("65.00"))
        parsed.extra_fields["ocr_pass"] = ocr_pass
        parse_ms = int((time.perf_counter() - t_parse0) * 1000)
        parsed.engine_used = engine_used
        parsed.page_count = page_count
        parsed.extra_fields["timings_ms"] = {
            "ocr": ocr_ms,
            "parse_validate": parse_ms,
            "total": int((time.perf_counter() - t_start) * 1000),
        }
        cls._attach_engine_metadata(parsed, engine_used)
        active_tokens = (
            two_pass_data[3]
            if (not is_pdf and two_pass_data is not None and two_pass_data[0] and two_pass_data[0].strip())
            else tokens
        )
        if is_pdf:
            preproc_params: Dict[str, Any] = {
                "is_pdf": True,
                "dpi": settings.OCR_PDF_DPI,
                "max_pages": settings.OCR_PDF_MAX_PAGES,
            }
        else:
            preproc_params = {
                **dict(img_meta or {}),
                "is_pdf": False,
                "max_side": settings.OCR_MAX_SIDE,
                "two_pass": bool(two_pass_data is not None),
            }
        parsed.raw_extraction = cls._build_raw_extraction(
            tokens=active_tokens,
            parsed=parsed,
            engine_name=engine_used,
            engine_version=parsed.extra_fields.get("engine_version") or _engine_version(engine_used),
            preprocessing=preproc_params,
            raw_text=raw_text,
            page_count=page_count,
        )
        OCR_CACHE.put(key, copy.deepcopy(parsed))
        return parsed

    @classmethod
    def clear_cache(cls) -> int:
        from app.services.ocr_patches import OCR_CACHE
        return OCR_CACHE.clear()

    @classmethod
    def _build_raw_extraction(
        cls,
        tokens: List[OCRToken],
        parsed: ExtractedInvoiceData,
        engine_name: str,
        engine_version: Optional[str],
        preprocessing: Dict[str, Any],
        raw_text: str,
        page_count: int,
    ) -> Dict[str, Any]:
        """Builds a self-contained raw extraction payload for future re-parsing without re-upload."""
        cell_label_map: Dict[Tuple[str, Tuple[float, ...]], str] = {}
        for ln in parsed.lines or []:
            assignments = (ln.extra_fields or {}).get("cell_assignments") or {}
            for role, cells in assignments.items():
                for c in cells or []:
                    bbox = c.get("bbox")
                    txt = str(c.get("text") or "").strip()
                    if bbox and len(bbox) == 4 and txt:
                        key = (txt, tuple(round(float(v), 2) for v in bbox))
                        cell_label_map[key] = f"cell:{role}"

        blocks: List[Dict[str, Any]] = []
        for tok in tokens or []:
            bbox = [float(tok.x_min), float(tok.y_min), float(tok.x_max), float(tok.y_max)]
            key = (tok.text.strip(), tuple(round(v, 2) for v in bbox))
            label = cell_label_map.get(key)
            if label is None:
                hdr_role = cls._classify_col_header(tok.text)
                if hdr_role:
                    label = f"header:{hdr_role}"
            blocks.append(
                {
                    "text": tok.text,
                    "label": label,
                    "bbox": bbox,
                    "page": int(tok.page),
                    "confidence": float(tok.conf),
                }
            )
        return {
            "engine_name": engine_name,
            "engine_version": engine_version,
            "preprocessing": preprocessing,
            "page_count": page_count,
            "raw_text": raw_text,
            "blocks": blocks,
        }

    @classmethod
    def _attach_engine_metadata(cls, parsed: ExtractedInvoiceData, engine_used: str) -> None:
        """Phase 0.3/0.4: record which engine really produced the text, and force review on fallback."""
        ctx = _ctx()
        ef = parsed.extra_fields
        reasons = list(dict.fromkeys(ctx.get("fallback_reasons") or []))
        ef["engine_used"] = engine_used
        ef["engine_version"] = _engine_version(engine_used)
        ef["fallback_reason"] = "; ".join(reasons) if reasons else None
        ef["external_used"] = False
        wi = ctx.get("worker_info")
        if wi:
            ef["engine_worker_info"] = {
                k: wi.get(k) for k in ("pid", "python", "paddleocr", "paddlepaddle", "venv") if k in wi
            }
        if reasons:
            ef["needs_review"] = True
            msg = f"fallback engine used: {ef['fallback_reason']}"
            if msg not in parsed.validation_warnings:
                parsed.validation_warnings.append(msg)

    @classmethod
    def _parse_structured_spreadsheet(
        cls,
        file_bytes: bytes,
        is_xlsx: bool,
        filename: str,
    ) -> ExtractedInvoiceData:
        """
        Parses structured ERP export files (CSV / XLSX) directly into ExtractedInvoiceData
        without running OCR, then applies full invoice validation.
        """
        import csv
        from app.core.config import settings
        from app.services.invoice_validator import apply_validation

        t0 = time.perf_counter()
        rows: List[Dict[str, str]] = []
        if is_xlsx:
            import zipfile
            import xml.etree.ElementTree as ET

            with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
                shared: List[str] = []
                if "xl/sharedStrings.xml" in zf.namelist():
                    ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in ss_root.findall(".//{*}si"):
                        shared.append("".join(t.text or "" for t in si.findall(".//{*}t")))
                sheet_name = next(
                    (n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")),
                    None,
                )
                if not sheet_name:
                    raise RuntimeError(f"XLSX file '{filename}' contains no worksheets.")
                sh_root = ET.fromstring(zf.read(sheet_name))
                table_rows: List[List[str]] = []
                for row_el in sh_root.findall(".//{*}sheetData/{*}row"):
                    vals: List[str] = []
                    for c_el in row_el.findall("{*}c"):
                        ctype = c_el.attrib.get("t", "")
                        v_el = c_el.find("{*}v")
                        is_el = c_el.find("{*}is/{*}t")
                        if is_el is not None:
                            vals.append((is_el.text or "").strip())
                        elif v_el is not None and v_el.text is not None:
                            if ctype == "s" and v_el.text.isdigit() and int(v_el.text) < len(shared):
                                vals.append(shared[int(v_el.text)].strip())
                            else:
                                vals.append(v_el.text.strip())
                        else:
                            vals.append("")
                    if any(vals):
                        table_rows.append(vals)
                if not table_rows:
                    raise RuntimeError(f"Structured file '{filename}' contains no invoice rows.")
                headers = table_rows[0]
                for r in table_rows[1:]:
                    rows.append({headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))})
        else:
            txt = None
            for enc in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
                try:
                    txt = file_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if txt is None:
                raise RuntimeError(f"Could not decode CSV file '{filename}'.")
            reader = csv.DictReader(io.StringIO(txt))
            for r in reader:
                if any((v or "").strip() for v in r.values()):
                    rows.append({(k or "").strip(): (v or "").strip() for k, v in r.items()})

        if not rows:
            raise RuntimeError(f"Structured file '{filename}' contains no invoice rows.")

        alias_map = {
            "invoice_number": ("invoice_number", "order_number", "رقم الفاتورة", "رقم الطلب"),
            "supplier_name": ("supplier_name", "المورد", "اسم المورد"),
            "supplier_code": ("supplier_code", "كود المورد", "رقم المورد"),
            "buyer_name": ("buyer_name", "customer_name", "العميل", "المشتري"),
            "employee_name": ("employee_name", "الموظف", "المندوب"),
            "invoice_date": ("invoice_date", "supply_date", "تاريخ الفاتورة", "تاريخ التوريد"),
            "currency": ("currency", "العملة"),
            "total_amount": ("total_amount", "grand_total", "الاجمالي", "الإجمالي"),
            "tax_amount": ("tax_amount", "ضريبة", "ض.م"),
            "previous_account_balance": ("previous_account_balance", "الحساب السابق"),
            "current_account_balance": ("current_account_balance", "الحساب الحالي"),
            "description": ("description", "product_name", "الصنف", "اسم الصنف"),
            "product_code": ("product_code", "sku", "كود الصنف"),
            "quantity": ("quantity", "qty", "الكمية"),
            "unit_price": ("unit_price", "price", "السعر"),
            "discount_percent": ("discount_percent", "نسبة الخصم", "الخصم %"),
            "discount": ("discount", "discount_amount", "قيمة الخصم", "الخصم"),
            "line_total": ("line_total", "net_amount", "صافي الصنف", "اجمالي الصنف"),
            "batch_number": ("batch_number", "batch", "التشغيلة"),
            "expiry_date": ("expiry_date", "expiry", "الصلاحية"),
            "location": ("location", "الموقع"),
        }

        def _get(row: Dict[str, str], field: str) -> Optional[str]:
            lower_row = {k.lower(): v for k, v in row.items()}
            for key in alias_map.get(field, (field,)):
                val = lower_row.get(key.lower())
                if val is not None and str(val).strip() != "":
                    return str(val).strip()
            return None

        first = rows[0]
        inv_num = _get(first, "invoice_number")
        sup_code = _get(first, "supplier_code")
        inv_date_s = _get(first, "invoice_date")
        inv_date = None
        if inv_date_s:
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                try:
                    inv_date = datetime.strptime(inv_date_s, fmt).date()
                    break
                except ValueError:
                    continue

        lines: List[ExtractedLineItem] = []
        for idx, r in enumerate(rows, start=1):
            desc = _get(r, "description") or f"Item {idx}"
            qty = parse_amount(_get(r, "quantity") or "")
            price = parse_amount(_get(r, "unit_price") or "")
            disc_pct = parse_amount((_get(r, "discount_percent") or "").replace("%", ""))
            disc_amt = parse_amount(_get(r, "discount") or "")
            ltot = parse_amount(_get(r, "line_total") or "")
            exp_s = _get(r, "expiry_date")
            exp_dt = None
            if exp_s:
                for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%Y"):
                    try:
                        exp_dt = datetime.strptime(exp_s, fmt).date()
                        break
                    except ValueError:
                        continue
            gross = (qty * price).quantize(Decimal("0.01")) if (qty is not None and price is not None) else None
            d_val = None
            d_type = None
            if disc_pct is not None:
                d_type = "percentage"
                d_val = disc_pct.quantize(Decimal("0.01"))
                if gross is not None and disc_amt is None:
                    disc_amt = (gross * d_val / Decimal("100")).quantize(Decimal("0.01"))
            elif disc_amt is not None:
                d_type = "amount"
                d_val = disc_amt.quantize(Decimal("0.01"))

            lines.append(
                ExtractedLineItem(
                    line_number=idx,
                    description=desc,
                    product_name=desc,
                    product_code=_get(r, "product_code"),
                    quantity=qty,
                    unit_price=price,
                    discount=disc_amt,
                    discount_value=d_val,
                    discount_type=d_type,
                    discount_percent=disc_pct.quantize(Decimal("0.01")) if disc_pct is not None else None,
                    line_subtotal=gross,
                    line_total=ltot.quantize(Decimal("0.01")) if ltot is not None else None,
                    batch_number=_get(r, "batch_number"),
                    expiry_date=exp_dt,
                    location=_get(r, "location"),
                    confidence=Decimal("100.00"),
                )
            )

        total_amt = parse_amount(_get(first, "total_amount") or "")
        tax_amt = parse_amount(_get(first, "tax_amount") or "")
        prev_bal = parse_amount(_get(first, "previous_account_balance") or "")
        curr_bal = parse_amount(_get(first, "current_account_balance") or "")

        parsed = ExtractedInvoiceData(
            raw_text="\n".join(",".join(r.values()) for r in rows),
            order_number=inv_num,
            invoice_number=inv_num,
            supplier_name=_get(first, "supplier_name") or "شركة نافيجين",
            buyer_name=_get(first, "buyer_name"),
            customer_name=_get(first, "buyer_name"),
            employee_name=_get(first, "employee_name"),
            invoice_date=inv_date,
            supply_date=inv_date,
            currency=(_get(first, "currency") or "EGP").upper(),
            total_amount=total_amt.quantize(Decimal("0.01")) if total_amt is not None else None,
            tax_amount=tax_amt.quantize(Decimal("0.01")) if tax_amt is not None else None,
            previous_account_balance=prev_bal.quantize(Decimal("0.01")) if prev_bal is not None else None,
            current_account_balance=curr_bal.quantize(Decimal("0.01")) if curr_bal is not None else None,
            lines=lines,
            field_confidences={
                "invoice_number": 100.0,
                "total_amount": 100.0,
                "invoice_date": 100.0,
            },
            overall_confidence=Decimal("100.00"),
            engine_used="structured_xlsx" if is_xlsx else "structured_csv",
            page_count=1,
            extra_fields={
                "supplier_code": sup_code,
                "structured_import": True,
                "ocr_pass": "structured",
                "timings_ms": {"ocr": 0, "parse_validate": int((time.perf_counter() - t0) * 1000), "total": int((time.perf_counter() - t0) * 1000)},
            },
        )
        return apply_validation(
            parsed,
            review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
            critical_conf_threshold=settings.OCR_CRITICAL_FIELD_CONF_THRESHOLD,
        )

    @staticmethod
    def _find_label_crop(
        target_rgb: np.ndarray,
        tokens: List[OCRToken],
        label_keywords: Tuple[str, ...],
        span_ratio: float = 0.16,
        min_span: int = 160,
    ) -> Optional[np.ndarray]:
        """Find a label token (or adjacent pair) and crop the RTL value region to its left."""
        ih, iw = target_rgb.shape[:2]
        matched_tok = next(
            (t for t in tokens if any(kw in _arabic_label_normalize(t.text).lower() for kw in label_keywords)),
            None,
        )
        if matched_tok is None:
            sorted_t = sorted(tokens, key=lambda t: (t.y_mid, t.x_min))
            for i in range(len(sorted_t) - 1):
                t1, t2 = sorted_t[i], sorted_t[i + 1]
                if abs(t1.y_mid - t2.y_mid) <= max(14.0, (t1.y_max - t1.y_min) * 0.8):
                    pair_rtl = _arabic_label_normalize(f"{t2.text} {t1.text}").lower()
                    pair_ltr = _arabic_label_normalize(f"{t1.text} {t2.text}").lower()
                    if any(kw in pair_rtl or kw in pair_ltr for kw in label_keywords):
                        matched_tok = OCRToken(
                            text=f"{t2.text} {t1.text}",
                            x_min=min(t1.x_min, t2.x_min),
                            x_max=max(t1.x_max, t2.x_max),
                            y_min=min(t1.y_min, t2.y_min),
                            y_max=max(t1.y_max, t2.y_max),
                            y_mid=(t1.y_mid + t2.y_mid) / 2.0,
                            conf=min(t1.conf, t2.conf),
                            page=t1.page,
                        )
                        break
        if matched_tok is None:
            return None
        th = max(12.0, matched_tok.y_max - matched_tok.y_min)
        y0 = max(0, int(matched_tok.y_min - th * 0.5))
        y1 = min(ih, int(matched_tok.y_max + th * 0.5))
        span_w = max(min_span, int(iw * span_ratio))
        if not re.search(r"[\u0600-\u06FF]", matched_tok.text or ""):
            x0 = max(0, int(matched_tok.x_max - 4))
            x1 = min(iw, int(matched_tok.x_max + span_w))
        else:
            x0 = max(0, int(matched_tok.x_min - span_w))
            x1 = min(iw, int(matched_tok.x_min + 4))
        if x1 - x0 < 16 or y1 - y0 < 8:
            return None
        return target_rgb[y0:y1, x0:x1]

    @classmethod
    def _reread_failed_line_cells(
        cls,
        parsed: ExtractedInvoiceData,
        rgb_arr: np.ndarray,
        recogniser_fn: Optional[Any] = None,
    ) -> bool:
        """
        Cell-level 3x LANCZOS + grayscale + Otsu reread, triggered ONLY on lines
        that fail `check_line(ln)`. Capped at 1 retry per (line_number, role) per invoice.
        Accepts a candidate ONLY when it makes `check_line` pass (or fits the
        header-derived VAT rate across all lines); never writes non-reconciling values.
        """
        import copy
        import itertools
        from app.core.config import settings
        from app.services.invoice_validator import MAX_LINE_QUANTITY, check_line, LINE_TOL

        if not parsed.lines:
            return False

        # Skip lines if the whole invoice already passes VAT-inclusive check
        ef_doc = parsed.extra_fields or {}
        if ef_doc.get("totals_reconciled") is True:
            return False

        if recogniser_fn is None:
            if settings.OCR_ENGINE not in ("paddle", "hybrid"):
                return False
            from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter

            def _default_rec(png_bytes: bytes, w: int, h: int) -> Tuple[str, float]:
                res = PaddleWorkerAdapter.recognize_crops(png_bytes, [[0.0, 0.0, float(w), float(h)]], lang="en")
                if not res:
                    return "", 0.0
                return str(res[0].get("text") or "").strip(), float(res[0].get("conf") or 0.0)

            recogniser_fn = _default_rec

        col_bounds: Dict[str, List[float]] = ef_doc.get("table_column_bounds") or {}
        retried: set[Tuple[int, str]] = set()
        recovered_log: List[Dict[str, Any]] = []
        unrecovered_log: List[Dict[str, Any]] = []
        any_changed = False

        # Optional header VAT rate for VAT-inclusive line checks
        vat_rate: Optional[Decimal] = None
        if parsed.tax_amount is not None and parsed.subtotal is not None and parsed.subtotal > 0 and parsed.tax_amount > 0:
            r_try = parsed.tax_amount / parsed.subtotal
            if Decimal("0") < r_try < Decimal("0.50"):
                vat_rate = r_try

        def _line_passes(cand_ln: Any) -> bool:
            if not check_line(cand_ln):
                return True
            if vat_rate is not None:
                q = cand_ln.quantity
                p = cand_ln.unit_price
                t = cand_ln.line_total
                if q is not None and p is not None and t is not None and q > 0 and p > 0:
                    g = (q * p).quantize(Decimal("0.01"))
                    d = cand_ln.discount or Decimal("0.00")
                    if abs(((g - d) * (Decimal("1") + vat_rate)).quantize(Decimal("0.01")) - t) <= LINE_TOL:
                        return True
            return False

        role_to_attr = (
            ("qty", "quantity"),
            ("unit_price", "unit_price"),
            ("discount", "discount"),
            ("total", "line_total"),
        )

        for ln in parsed.lines:
            if _line_passes(ln):
                continue

            l_ef = ln.extra_fields if isinstance(ln.extra_fields, dict) else {}
            assigns = l_ef.get("cell_assignments") or {}
            all_bboxes = [
                c.get("bbox")
                for cl in assigns.values()
                for c in (cl or [])
                if isinstance(c, dict) and isinstance(c.get("bbox"), list) and len(c.get("bbox")) == 4
            ]
            row_y0 = min((float(b[1]) for b in all_bboxes), default=None)
            row_y1 = max((float(b[3]) for b in all_bboxes), default=None)

            cands_by_role: Dict[str, List[Tuple[str, Decimal]]] = {}
            for role, attr in role_to_attr:
                key = (int(ln.line_number), role)
                if key in retried:
                    continue
                retried.add(key)

                # Determine bounding box from cell assignment or column_bounds + row y-range
                cell_list = assigns.get(role) or []
                bboxes = [
                    c.get("bbox")
                    for c in cell_list
                    if isinstance(c, dict) and isinstance(c.get("bbox"), list) and len(c.get("bbox")) == 4
                ]
                bbox: Optional[List[float]] = None
                if bboxes:
                    bbox = [
                        min(float(b[0]) for b in bboxes),
                        min(float(b[1]) for b in bboxes),
                        max(float(b[2]) for b in bboxes),
                        max(float(b[3]) for b in bboxes),
                    ]
                elif role in col_bounds and row_y0 is not None and row_y1 is not None:
                    lb, rb = col_bounds[role]
                    if lb > 0.0 and rb < 1e8 and rb > lb:
                        bbox = [float(lb), row_y0, float(rb), row_y1]

                role_cands: List[Tuple[str, Decimal]] = []
                # Existing fragment candidates if any
                raw_num = (l_ef.get("raw_numeric_strings") or {}).get(
                    "line_total" if role == "total" else ("quantity" if role == "qty" else role)
                )
                if raw_num:
                    role_cands.extend(generate_numeric_candidates(str(raw_num)))

                if bbox is not None:
                    prep = preprocess_cell_crop_3x_otsu(rgb_arr, bbox)
                    if prep is not None:
                        png_bytes, ow, oh = prep
                        try:
                            rr_txt, rr_conf = recogniser_fn(png_bytes, ow, oh)
                        except Exception:
                            rr_txt, rr_conf = "", 0.0
                        if rr_txt:
                            for kind, d_val in generate_numeric_candidates(rr_txt):
                                if role == "qty" and (d_val <= 0 or d_val > MAX_LINE_QUANTITY):
                                    continue
                                if not any(existing == d_val for _, existing in role_cands):
                                    role_cands.append((f"reread_3x_{kind}", d_val))

                if role_cands:
                    cands_by_role[role] = role_cands

            # Try 1-cell then 2-cell replacements; accept ONLY if _line_passes(cand_ln) is True
            accepted = False
            role_opts: List[Tuple[str, str, List[Tuple[Optional[str], Optional[Decimal]]]]] = []
            for role, attr in role_to_attr:
                cur_val = getattr(ln, attr)
                opts: List[Tuple[Optional[str], Optional[Decimal]]] = [(None, cur_val)]
                for kind, d_val in cands_by_role.get(role, []):
                    if d_val != cur_val:
                        opts.append((kind, d_val))
                role_opts.append((role, attr, opts))

            best_combo = None
            best_changes = 99
            for combo in itertools.product(*(opts for _, _, opts in role_opts)):
                n_chg = sum(1 for k, _ in combo if k is not None)
                if n_chg == 0 or n_chg > 2:
                    continue
                cand_ln = copy.copy(ln)
                cand_ln.extra_fields = dict(l_ef)
                cand_ln.extra_fields.pop("missing_fields", None)
                cand_ln.extra_fields.pop("quantity_out_of_range", None)
                for (role, attr, _), (kind, val) in zip(role_opts, combo):
                    if kind is not None:
                        setattr(cand_ln, attr, val)
                        if role == "discount":
                            cand_ln.discount_value = val
                            cand_ln.discount_percent = val if (val is not None and val <= Decimal("100")) else None
                if _line_passes(cand_ln):
                    if n_chg < best_changes:
                        best_changes = n_chg
                        best_combo = combo

            if best_combo is not None:
                for (role, attr, _), (kind, val) in zip(role_opts, best_combo):
                    if kind is not None:
                        old_v = getattr(ln, attr)
                        setattr(ln, attr, val)
                        if role == "discount":
                            ln.discount_value = val
                            g = (ln.quantity * ln.unit_price).quantize(Decimal("0.01")) if (ln.quantity and ln.unit_price) else None
                            if val is not None and g is not None and val <= Decimal("100"):
                                if ln.line_total is not None and abs(g * (1 - val / Decimal("100")) - ln.line_total) <= LINE_TOL:
                                    ln.discount_type = "percentage"
                                    ln.discount_percent = val
                                    ln.discount = (g * val / Decimal("100")).quantize(Decimal("0.01"))
                                else:
                                    ln.discount_type = "fixed"
                                    ln.discount_percent = None
                        if ln.quantity is not None and ln.unit_price is not None:
                            ln.line_subtotal = (ln.quantity * ln.unit_price).quantize(Decimal("0.01"))
                        if isinstance(ln.extra_fields, dict):
                            ln.extra_fields.pop("quantity_out_of_range", None)
                            ln.extra_fields.pop("missing_fields", None)
                        recovered_log.append({
                            "line": ln.line_number,
                            "role": role,
                            "old": str(old_v),
                            "new": str(getattr(ln, attr)),
                            "method": kind,
                        })
                        any_changed = True
                accepted = True

            if not accepted:
                unrecovered_log.append({
                    "line": ln.line_number,
                    "tried_roles": list(cands_by_role.keys()),
                    "errors": check_line(ln),
                })

        if isinstance(parsed.extra_fields, dict):
            parsed.extra_fields["cell_reread_3x"] = {
                "recovered": recovered_log,
                "unrecovered": unrecovered_log,
            }
        return any_changed

    @classmethod
    def _apply_targeted_rereads(
        cls,
        parsed: ExtractedInvoiceData,
        rgb_arr: np.ndarray,
        tokens: List[OCRToken],
        orig_bytes: Optional[bytes] = None,
    ) -> None:
        """
        Batched consensus re-read: collects crops ONLY for flagged cells (failed format,
        low confidence, or failed arithmetic/balance), runs ONE batched EasyOCR
        recognition-only call (`batched_recognize_crops`), and reconciles primary vs
        secondary candidates via format + arithmetic constraints.
        """
        t_cons0 = time.perf_counter()
        try:
            import cv2
            import torch
            from app.core.config import settings
            from app.services.invoice_validator import apply_validation, check_balances
            from app.services.ocr_patches import batched_recognize_crops

            target_rgb = rgb_arr
            if orig_bytes is not None:
                orig_pil = Image.open(io.BytesIO(orig_bytes)).convert("RGB")
                target_rgb = np.array(orig_pil)

            ih, iw = target_rgb.shape[:2]
            ef = parsed.extra_fields or {}
            low_crit = set(ef.get("low_confidence_critical_fields") or [])
            numeric_crops: List[Tuple[str, np.ndarray]] = []
            text_crops: List[Tuple[str, np.ndarray]] = []
            code_crops: List[Tuple[str, np.ndarray]] = []

            sup_code = ef.get("supplier_code")
            if (
                not sup_code
                or len(re.sub(r"\D", "", str(sup_code))) < 3
                or re.search(r"[A-Za-z]", str(sup_code))
                or "supplier_code" in low_crit
            ):
                c = cls._find_label_crop(
                    target_rgb, tokens,
                    ("رقم المورد", "كود المورد", "المورد", "supplier no", "vendor code"),
                )
                if c is not None:
                    numeric_crops.append(("supplier_code", c))

            ord_num = parsed.order_number or parsed.invoice_number
            ord_digits_len = len(re.sub(r"\D", "", str(ord_num or "")))
            if (
                not ord_num
                or ord_digits_len < 5
                or "order_number" in low_crit
                or "invoice_number" in low_crit
            ):
                c = cls._find_label_crop(
                    target_rgb, tokens,
                    ("رقم الفاتوره", "رقم الطلب", "امر التوريد", "invoice no", "order no", "po no"),
                )
                if c is not None:
                    numeric_crops.append(("order_number", c))

            if parsed.total_amount is None or ef.get("totals_reconciled") is False or "total_amount" in low_crit:
                c = cls._find_label_crop(
                    target_rgb, tokens,
                    ("الاجمالي النهائي", "اجمالي الطلب", "اجمالي الفاتوره", "grand total"),
                )
                if c is not None:
                    numeric_crops.append(("total_amount", c))

            if (
                parsed.tax_amount is None
                or (
                    parsed.tax_amount > Decimal("0")
                    and ef.get("totals_recipe") == "sum_lines"
                    and parsed.tax_amount < Decimal("20")
                )
                or "tax_amount" in low_crit
            ):
                c = cls._find_label_crop(target_rgb, tokens, ("ض.م", "م.ض", "ضريبه"), span_ratio=0.14, min_span=140)
                if c is not None:
                    numeric_crops.append(("tax_amount", c))

            if ef.get("balance_reconciled") is False or parsed.previous_account_balance is None or "previous_account_balance" in low_crit:
                c = cls._find_label_crop(
                    target_rgb, tokens,
                    ("دانن", "دائن", "مدين", "الحساب السابق", "السابق"),
                    span_ratio=0.15, min_span=180,
                )
                if c is not None:
                    numeric_crops.append(("previous_account_balance", c))

            if ef.get("balance_reconciled") is False or parsed.current_account_balance is None or "current_account_balance" in low_crit:
                c = cls._find_label_crop(
                    target_rgb, tokens,
                    ("الحساب الحالي", "الرصيد الحالي", "رصيد حالي"),
                    span_ratio=0.15, min_span=180,
                )
                if c is not None:
                    numeric_crops.append(("current_account_balance", c))

            pt = str(ef.get("print_time") or "")
            if not pt or not re.search(r"(?:AM|PM|ص|م)\s*$", pt, re.IGNORECASE):
                c = cls._find_label_crop(target_rgb, tokens, ("وقت الطباعه", "وقت"), span_ratio=0.16, min_span=150)
                if c is not None:
                    text_crops.append(("print_time", c))

            be_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "batch_expiry"), None)
            disc_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "discount"), None)
            loc_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "location"), None)
            qty_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "qty"), None)
            price_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "price"), None)
            total_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "total"), None)
            item_hdr = next((t for t in tokens if cls._classify_col_header(t.text) == "item"), None)

            def _crop_cell_generous(
                cell_assigns: Dict[str, Any],
                role_key: str,
                hdr_tok: Optional[OCRToken],
                row_y_tok: Optional[OCRToken],
                fallback_tok: Optional[OCRToken] = None,
                extra_left: float = 0.0,
                avoid_date_tokens: bool = False,
            ) -> Optional[np.ndarray]:
                assigned = cell_assigns.get(role_key) or []
                col_lb = 0.0
                col_rb = float(iw)
                target_items = assigned
                if avoid_date_tokens and assigned:
                    non_date = [c for c in assigned if not re.search(r"\d{1,2}[/\-.]\d{1,2}", str(c.get("text") or ""))]
                    if non_date:
                        target_items = non_date
                if target_items:
                    bi = target_items[0].get("band_interval") or []
                    if len(bi) == 2:
                        col_lb = max(0.0, float(bi[0]))
                        col_rb = min(float(iw), float(bi[1]))
                if avoid_date_tokens and assigned:
                    for c in assigned:
                        txt_c = str(c.get("text") or "")
                        bb = c.get("bbox")
                        if bb and re.search(r"\d{1,2}[/\-.]\d{1,2}", txt_c):
                            # Exclude sibling date token inside batch_expiry column, but allow padding into gap
                            tx_mid = sum(float(x.get("bbox", [0, 0, 0, 0])[0]) for x in target_items) / max(1, len(target_items))
                            if float(bb[2]) <= tx_mid:
                                col_lb = max(0.0, min(col_lb, float(bb[2]) + 2.0), float(bb[2]) + 2.0)
                            elif float(bb[0]) >= tx_mid:
                                col_rb = min(float(iw), max(col_rb, float(bb[0]) - 2.0), float(bb[0]) - 2.0)
                if target_items:
                    xs0 = [float(c["bbox"][0]) for c in target_items if c.get("bbox")]
                    ys0 = [float(c["bbox"][1]) for c in target_items if c.get("bbox")]
                    xs1 = [float(c["bbox"][2]) for c in target_items if c.get("bbox")]
                    ys1 = [float(c["bbox"][3]) for c in target_items if c.get("bbox")]
                    if xs0 and xs1 and ys0 and ys1:
                        x0, y0, x1, y1 = min(xs0), min(ys0), max(xs1), max(ys1)
                        pad_x = max(28.0, (x1 - x0) * 0.65)
                        pad_l = max(pad_x, extra_left)
                        cx0 = max(int(col_lb), int(x0 - pad_l))
                        cx1 = min(int(col_rb), int(x1 + pad_x))
                        cy0, cy1 = max(0, int(y0 - 8)), min(ih, int(y1 + 8))
                        if cx1 - cx0 >= 12 and cy1 - cy0 >= 8:
                            return target_rgb[cy0:cy1, cx0:cx1]
                if fallback_tok is not None:
                    pad_x = max(28.0, (fallback_tok.x_max - fallback_tok.x_min) * 0.65)
                    pad_l = max(pad_x, extra_left)
                    cx0 = max(int(col_lb), int(fallback_tok.x_min - pad_l))
                    cx1 = min(int(col_rb), int(fallback_tok.x_max + pad_x))
                    cy0 = max(0, int(fallback_tok.y_min - 8))
                    cy1 = min(ih, int(fallback_tok.y_max + 8))
                    if cx1 - cx0 >= 12 and cy1 - cy0 >= 8:
                        return target_rgb[cy0:cy1, cx0:cx1]
                if hdr_tok is not None and row_y_tok is not None:
                    cx0 = max(int(col_lb), int(hdr_tok.x_min - 28))
                    cx1 = min(int(col_rb), int(hdr_tok.x_max + 28))
                    cy0 = max(0, int(row_y_tok.y_min - 10))
                    cy1 = min(ih, int(row_y_tok.y_max + 10))
                    if cx1 - cx0 >= 12 and cy1 - cy0 >= 8:
                        return target_rgb[cy0:cy1, cx0:cx1]
                return None

            def _line_arith_ok(q: Optional[Decimal], p: Optional[Decimal], d_pct: Optional[Decimal], d_amt: Optional[Decimal], t: Optional[Decimal]) -> bool:
                if q is None or p is None or t is None or q <= 0 or p <= 0 or t <= 0:
                    return False
                gross = q * p
                if d_pct is not None and d_pct > 0:
                    return abs(gross * (Decimal("1") - d_pct / Decimal("100")) - t) <= Decimal("2.0")
                if d_amt is not None and d_amt > 0:
                    return abs(gross - d_amt - t) <= Decimal("2.0")
                return abs(gross - t) <= Decimal("2.0")

            for idx, ln in enumerate(parsed.lines):
                ln_ef = getattr(ln, "extra_fields", None) or {}
                cell_assigns = ln_ef.get("cell_assignments") or {}
                row_y_tok = None
                for cand_t in (
                    next((t for t in tokens if ln.line_total is not None and str(int(ln.line_total)) in (t.text or "")), None),
                    next((t for t in tokens if ln.quantity is not None and str(int(ln.quantity)) == (t.text or "").strip()), None),
                ):
                    if cand_t is not None:
                        row_y_tok = cand_t
                        break

                row_bad_arith = not _line_arith_ok(ln.quantity, ln.unit_price, ln.discount_percent, ln.discount, ln.line_total)
                cell_specs = [
                    ("batch", "batch_expiry", ln.batch_number, r"^[A-Za-z0-9\-]{4,16}$", be_hdr, "num"),
                    ("location", "location", ln.location, r"^[A-Z]-\d{1,3}-\d{1,3}$", loc_hdr, "code"),
                    ("qty", "qty", ln.quantity, r"^[1-9]\d*(?:\.\d+)?$", qty_hdr, "num"),
                    ("unit_price", "unit_price", ln.unit_price, r"^\d{2,}(?:\.\d+)?$", price_hdr, "num"),
                    ("line_total", "total", ln.line_total, r"^\d{2,}(?:\.\d+)?$", total_hdr, "num"),
                ]
                for c_name, role_key, cur_val, fmt_pat, hdr_t, kind in cell_specs:
                    val_str = "" if cur_val is None else str(cur_val).strip()
                    fails_fmt = (not val_str) or (not re.fullmatch(fmt_pat, val_str))
                    if c_name in ("qty", "unit_price", "line_total") and not row_bad_arith and cur_val is not None and cur_val > 0:
                        fails_fmt = False
                    if c_name == "batch" and not val_str:
                        fails_fmt = False
                    if c_name == "location" and not val_str and loc_hdr is None:
                        fails_fmt = False
                    fb_tok = None
                    if val_str:
                        fb_tok = next((t for t in tokens if val_str in (t.text or "")), None)
                    if not fails_fmt and fb_tok is not None and fb_tok.conf >= 80.0:
                        continue
                    if not fails_fmt and not (c_name in ("qty", "unit_price", "line_total") and row_bad_arith):
                        continue
                    crop = _crop_cell_generous(
                        cell_assigns,
                        role_key,
                        hdr_t,
                        row_y_tok,
                        fallback_tok=fb_tok,
                        extra_left=48.0 if c_name == "location" else 0.0,
                        avoid_date_tokens=(c_name == "batch"),
                    )
                    if crop is not None:
                        if kind == "code":
                            code_crops.append((f"line_{idx}_{c_name}", crop))
                        else:
                            numeric_crops.append((f"line_{idx}_{c_name}", crop))

                if (ln.discount is None or ln.discount == Decimal("0.00")) and ln.quantity and ln.unit_price and ln.line_total:
                    gross = (ln.quantity * ln.unit_price).quantize(Decimal("0.01"))
                    if abs(gross - ln.line_total) > Decimal("0.50"):
                        crop = _crop_cell_generous(cell_assigns, "discount", disc_hdr, row_y_tok)
                        if crop is not None:
                            numeric_crops.append((f"line_{idx}_discount", crop))

                if ln.description:
                    anchor_toks = [t for t in tokens if any(w in (t.text or "") for w in ln.description.split()[:2])]
                    if anchor_toks:
                        ay = sum(t.y_mid for t in anchor_toks) / len(anchor_toks)
                        left_lim = (item_hdr.x_min - 180) if item_hdr else min(t.x_min for t in anchor_toks) - 180
                        right_lim = (item_hdr.x_max + 220) if item_hdr else max(t.x_max for t in anchor_toks) + 80
                        cell_toks = [
                            t for t in tokens
                            if abs(t.y_mid - ay) <= 20.0 and left_lim <= (t.x_min + t.x_max) / 2.0 <= right_lim
                            and re.search(r"[\u0600-\u06FF]", t.text or "")
                        ]
                        if cell_toks and min(t.conf for t in cell_toks) < 75.0:
                            rx0 = max(0, int(min(t.x_min for t in cell_toks) - 8))
                            rx1 = min(iw, int(max(t.x_max for t in cell_toks) + 8))
                            ry0 = max(0, int(min(t.y_min for t in cell_toks) - 6))
                            ry1 = min(ih, int(max(t.y_max for t in cell_toks) + 6))
                            if rx1 - rx0 >= 24 and ry1 - ry0 >= 10:
                                text_crops.append((f"line_{idx}_desc", target_rgb[ry0:ry1, rx0:rx1]))

            if not numeric_crops and not text_crops and not code_crops:
                return

            logger.info(
                "REREAD_BATCH engine=easyocr numeric=%d text=%d code=%d",
                len(numeric_crops), len(text_crops), len(code_crops),
            )
            reader = cls._get_easyocr_reader()
            num_res: Dict[str, Tuple[str, float]] = {}
            txt_res: Dict[str, Tuple[str, float]] = {}
            code_res: Dict[str, Tuple[str, float]] = {}
            with _EASYOCR_INFERENCE_LOCK, torch.inference_mode():
                if numeric_crops:
                    num_res = batched_recognize_crops(
                        reader, numeric_crops, cv2, allowlist="0123456789.,:/%+-", scale=3
                    )
                if text_crops:
                    txt_res = batched_recognize_crops(reader, text_crops, cv2, allowlist=None, scale=3)
                if code_crops:
                    code_res = batched_recognize_crops(
                        reader, code_crops, cv2, allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-", scale=4
                    )

            consensus_log: Dict[str, Dict[str, Any]] = dict(ef.get("consensus") or {})
            money_flags: Dict[str, Dict[str, Any]] = dict(ef.get("money_disagreement_flags") or {})
            agreed_all = True
            disagreed_any = False
            changed = False

            def _to_pct(c: Optional[float]) -> Optional[float]:
                if c is None:
                    return None
                v = float(c)
                return round(v * 100.0 if 0.0 <= v <= 1.0 else v, 2)

            def _record(
                field: str,
                primary_val: Any,
                sec_val: Any,
                chosen_val: Any,
                rule: str,
                primary_conf: Optional[float] = None,
                secondary_conf: Optional[float] = None,
            ) -> None:
                nonlocal agreed_all, disagreed_any
                p_s = "" if primary_val is None else str(primary_val).strip()
                s_s = "" if sec_val is None else str(sec_val).strip()
                if p_s and s_s and p_s != s_s:
                    agreed_all = False
                    disagreed_any = True
                entry: Dict[str, Any] = {
                    "primary": p_s or None,
                    "secondary": s_s or None,
                    "chosen": "" if chosen_val is None else str(chosen_val),
                    "rule": rule,
                }
                if primary_conf is not None:
                    entry["primary_confidence"] = primary_conf
                if secondary_conf is not None:
                    entry["secondary_confidence"] = secondary_conf
                consensus_log[field] = entry

            def _clear_disagreed_money(field: str, prim_val: Any, sec_val: Any, sec_conf_raw: Optional[float]) -> None:
                nonlocal changed
                prim_conf = (parsed.field_confidences or {}).get(field)
                sec_conf = _to_pct(sec_conf_raw)
                setattr(parsed, field, None)
                changed = True
                _record(
                    field,
                    prim_val,
                    sec_val,
                    None,
                    "disagree_clear",
                    primary_conf=prim_conf,
                    secondary_conf=sec_conf,
                )
                money_flags[field] = {
                    "primary": str(prim_val),
                    "primary_confidence": prim_conf,
                    "secondary": str(sec_val),
                    "secondary_confidence": sec_conf,
                    "message": (
                        f"Disagreement on {field}: primary={prim_val} (conf={prim_conf}) "
                        f"vs secondary={sec_val} (conf={sec_conf}); cleared for reviewer input."
                    ),
                }
                parsed.extra_fields["needs_review"] = True

            if "supplier_code" in num_res:
                sec_txt, _ = num_res["supplier_code"]
                sec_digits = re.sub(r"\D", "", normalize_text_numerals(sec_txt))
                prim_digits = re.sub(r"\D", "", str(sup_code or ""))
                if sec_digits == prim_digits and len(sec_digits) >= 3:
                    _record("supplier_code", sup_code, sec_digits, prim_digits, "agree")
                elif 3 <= len(sec_digits) <= 6 and (len(prim_digits) < 3 or re.search(r"[A-Za-z]", str(sup_code or ""))):
                    parsed.extra_fields["supplier_code"] = sec_digits
                    _record("supplier_code", sup_code, sec_digits, sec_digits, "format_secondary")
                    changed = True
                else:
                    _record("supplier_code", sup_code, sec_digits or sec_txt, sup_code, "disagree_keep_primary")

            if "order_number" in num_res:
                sec_txt, _ = num_res["order_number"]
                sec_digits = re.sub(r"\D", "", normalize_text_numerals(sec_txt))
                prim_digits = re.sub(r"\D", "", str(ord_num or ""))
                cur_sup = str((parsed.extra_fields or {}).get("supplier_code") or "")
                if sec_digits == prim_digits and len(sec_digits) >= 3:
                    _record("order_number", ord_num, sec_digits, prim_digits, "agree")
                elif len(sec_digits) >= 3 and sec_digits != cur_sup and (len(prim_digits) < 3 or len(sec_digits) > len(prim_digits)):
                    parsed.order_number = sec_digits
                    parsed.invoice_number = sec_digits
                    _record("order_number", ord_num, sec_digits, sec_digits, "format_secondary")
                    changed = True
                else:
                    _record("order_number", ord_num, sec_digits or sec_txt, ord_num, "disagree_keep_primary")

            if "total_amount" in num_res:
                sec_txt, sec_conf = num_res["total_amount"]
                sec_val = clean_amount_str(sec_txt)
                if sec_val is not None and parsed.total_amount is not None and abs(sec_val - parsed.total_amount) <= Decimal("0.05"):
                    _record("total_amount", parsed.total_amount, sec_val, parsed.total_amount, "agree")
                elif sec_val is not None and parsed.total_amount is None:
                    parsed.total_amount = sec_val.quantize(Decimal("0.01"))
                    _record("total_amount", None, parsed.total_amount, parsed.total_amount, "missing_primary")
                    changed = True
                elif sec_val is not None:
                    _clear_disagreed_money("total_amount", parsed.total_amount, sec_val.quantize(Decimal("0.01")), sec_conf)

            if "tax_amount" in num_res:
                sec_txt, sec_conf = num_res["tax_amount"]
                m_t = re.search(r"\b(\d+\.\d{2})\b", normalize_text_numerals(sec_txt))
                sec_val = clean_amount_str(m_t.group(1)) if m_t else clean_amount_str(sec_txt)
                if sec_val is not None and sec_val < Decimal("1000"):
                    if parsed.tax_amount is not None and abs(sec_val - parsed.tax_amount) <= Decimal("0.05"):
                        _record("tax_amount", parsed.tax_amount, sec_val, parsed.tax_amount, "agree")
                    elif parsed.tax_amount is None or (sec_val == Decimal("0.00") and ef.get("totals_recipe") == "sum_lines"):
                        _record("tax_amount", parsed.tax_amount, sec_val, sec_val, "arithmetic_secondary")
                        parsed.tax_amount = sec_val.quantize(Decimal("0.01"))
                        changed = True
                    else:
                        _clear_disagreed_money("tax_amount", parsed.tax_amount, sec_val.quantize(Decimal("0.01")), sec_conf)

            if "previous_account_balance" in num_res:
                sec_txt, sec_conf = num_res["previous_account_balance"]
                m_num = re.search(r"[\d٠-٩۰-۹]+(?:[.,،٫][\d٠-٩۰-۹]{1,2})?", sec_txt)
                sec_val = parse_amount(m_num.group(0)) if m_num else None
                if sec_val is not None:
                    sec_q = sec_val.quantize(Decimal("0.01"))
                    if parsed.previous_account_balance is not None and abs(sec_q - parsed.previous_account_balance) <= Decimal("0.05"):
                        _record("previous_account_balance", parsed.previous_account_balance, sec_q, parsed.previous_account_balance, "agree")
                    else:
                        from types import SimpleNamespace
                        bal_res = check_balances(
                            SimpleNamespace(
                                previous_account_balance=sec_q,
                                total_amount=parsed.total_amount,
                                current_account_balance=parsed.current_account_balance,
                            )
                        )
                        bal_ok = bal_res.get("ok") is True
                        if bal_ok or parsed.previous_account_balance is None:
                            _record("previous_account_balance", parsed.previous_account_balance, sec_q, sec_q, "balance_secondary")
                            parsed.previous_account_balance = sec_q
                            changed = True
                        else:
                            _clear_disagreed_money("previous_account_balance", parsed.previous_account_balance, sec_q, sec_conf)

            if "current_account_balance" in num_res:
                sec_txt, sec_conf = num_res["current_account_balance"]
                m_num = re.search(r"[\d٠-٩۰-۹]+(?:[.,،٫][\d٠-٩۰-۹]{1,2})?", sec_txt)
                sec_val = parse_amount(m_num.group(0)) if m_num else None
                if sec_val is not None:
                    sec_q = sec_val.quantize(Decimal("0.01"))
                    if parsed.current_account_balance is not None and abs(sec_q - parsed.current_account_balance) <= Decimal("0.05"):
                        _record("current_account_balance", parsed.current_account_balance, sec_q, parsed.current_account_balance, "agree")
                    else:
                        from types import SimpleNamespace
                        bal_res = check_balances(
                            SimpleNamespace(
                                previous_account_balance=parsed.previous_account_balance,
                                total_amount=parsed.total_amount,
                                current_account_balance=sec_q,
                            )
                        )
                        bal_ok = bal_res.get("ok") is True
                        if bal_ok or parsed.current_account_balance is None:
                            _record("current_account_balance", parsed.current_account_balance, sec_q, sec_q, "balance_secondary")
                            parsed.current_account_balance = sec_q
                            changed = True
                        else:
                            _clear_disagreed_money("current_account_balance", parsed.current_account_balance, sec_q, sec_conf)

            if "print_time" in txt_res:
                sec_txt, _ = txt_res["print_time"]
                m_tm = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|ص|م)?)", normalize_text_numerals(sec_txt), re.IGNORECASE)
                if m_tm:
                    cand_tm = m_tm.group(1).strip()
                    if not pt or (re.search(r"(?:AM|PM|ص|م)$", cand_tm, re.IGNORECASE) and not re.search(r"(?:AM|PM|ص|م)$", pt, re.IGNORECASE)):
                        _record("print_time", pt or None, cand_tm, cand_tm, "format_secondary")
                        parsed.extra_fields["print_time"] = cand_tm
                        changed = True

            for idx, ln in enumerate(parsed.lines):
                b_key = f"line_{idx}_batch"
                if b_key in num_res:
                    sec_txt, _ = num_res[b_key]
                    m_b = re.search(r"\b(\d{4,8})\b", normalize_text_numerals(sec_txt))
                    if m_b:
                        _record(b_key, ln.batch_number, m_b.group(1), m_b.group(1), "format_secondary")
                        ln.batch_number = m_b.group(1)
                        changed = True

                d_key = f"line_{idx}_discount"
                if d_key in num_res and ln.quantity and ln.unit_price:
                    sec_txt, _ = num_res[d_key]
                    d_num = clean_amount_str(sec_txt.replace("%", ""))
                    if d_num is not None and Decimal("0") < d_num <= Decimal("100"):
                        gross = (ln.quantity * ln.unit_price).quantize(Decimal("0.01"))
                        disc_amt = (gross * d_num / Decimal("100")).quantize(Decimal("0.01"))
                        _record(d_key, ln.discount_percent or ln.discount, d_num, d_num, "arithmetic_secondary")
                        ln.discount_value = d_num
                        ln.discount_percent = d_num.quantize(Decimal("0.01"))
                        ln.discount_type = "percentage"
                        ln.discount = disc_amt
                        changed = True

                t_key = f"line_{idx}_desc"
                if t_key in txt_res:
                    sec_txt, conf = txt_res[t_key]
                    if sec_txt and float(conf) >= 0.70 and len(sec_txt.strip()) >= 6:
                        _record(t_key, ln.description, sec_txt.strip(), sec_txt.strip(), "low_conf_secondary")
                        ln.description = sec_txt.strip()[:500]
                        ln.product_name = ln.description
                        changed = True

                loc_key = f"line_{idx}_location"
                if loc_key in code_res:
                    sec_txt, _ = code_res[loc_key]
                    cand_loc = re.sub(r"\s+", "", (sec_txt or "").strip().upper())
                    if re.fullmatch(r"^[0-9]-\d{1,3}-\d{1,3}$", cand_loc):
                        _loc_lead = {"8": "B", "4": "A", "0": "D", "6": "G", "5": "S", "1": "I", "2": "Z"}
                        cand_loc = _loc_lead.get(cand_loc[0], cand_loc[0]) + cand_loc[1:]
                    if re.fullmatch(r"^[A-Z]-\d{1,3}-\d{1,3}$", cand_loc):
                        _record(loc_key, ln.location, cand_loc, cand_loc, "code_cell_secondary")
                        ln.location = cand_loc
                        changed = True
                    else:
                        _record(loc_key, ln.location, cand_loc or None, ln.location, "code_cell_keep_raw")

                # Joint row-level arithmetic acceptance across (qty, unit_price, line_total)
                from app.services.invoice_ocr.table_understanding import parse_compound_quantity
                rec_map: Dict[str, Optional[Decimal]] = {}
                rec_bonus_qty: Optional[Decimal] = None
                rec_raw_qty: Optional[str] = None
                for col_name, attr in (("qty", "quantity"), ("unit_price", "unit_price"), ("line_total", "line_total")):
                    m_key = f"line_{idx}_{col_name}"
                    if m_key in num_res:
                        sec_txt, _ = num_res[m_key]
                        if col_name == "qty":
                            bq, bon_q = parse_compound_quantity(sec_txt)
                            if bq is not None and bq > 0:
                                recovered = bq
                                rec_bonus_qty = bon_q
                                rec_raw_qty = sec_txt.strip()
                            else:
                                recovered = clean_qty_str(sec_txt)
                        else:
                            recovered = clean_amount_str(sec_txt)
                        if recovered is not None and recovered > 0:
                            rec_map[attr] = recovered

                if rec_map:
                    if not _line_arith_ok(ln.quantity, ln.unit_price, ln.discount_percent, ln.discount, ln.line_total):
                        import itertools
                        def _cands(attr: str) -> List[Tuple[Optional[Decimal], bool]]:
                            cur = getattr(ln, attr)
                            out_c: List[Tuple[Optional[Decimal], bool]] = []
                            if cur is not None and cur > 0:
                                out_c.append((cur, False))
                            if attr in rec_map and rec_map[attr] != cur:
                                out_c.append((rec_map[attr], True))
                            if not out_c:
                                out_c.append((cur, False))
                            return out_c

                        best_combo = None
                        best_changes = 99
                        for (qc, q_chg), (pc, p_chg), (tc, t_chg) in itertools.product(
                            _cands("quantity"), _cands("unit_price"), _cands("line_total")
                        ):
                            n_chg = int(q_chg) + int(p_chg) + int(t_chg)
                            if n_chg == 0:
                                continue
                            if _line_arith_ok(qc, pc, ln.discount_percent, ln.discount, tc):
                                if n_chg < best_changes:
                                    best_changes = n_chg
                                    best_combo = ((qc, q_chg), (pc, p_chg), (tc, t_chg))
                        if best_combo is not None:
                            for (attr, col_name), (val_c, is_chg) in zip(
                                (("quantity", "qty"), ("unit_price", "unit_price"), ("line_total", "line_total")),
                                best_combo,
                            ):
                                if is_chg and val_c is not None:
                                    old_v = getattr(ln, attr)
                                    setattr(ln, attr, val_c)
                                    if attr == "quantity" and rec_bonus_qty is not None:
                                        ln.extra_fields["paid_quantity"] = str(val_c)
                                        ln.extra_fields["bonus_quantity"] = str(rec_bonus_qty)
                                        ln.extra_fields["raw_quantity"] = rec_raw_qty
                                    _record(f"line_{idx}_{col_name}", old_v, val_c, val_c, "joint_arithmetic_reread")
                                    changed = True
                    # Never write a non-reconciling reread value into a line cell
                    pass

            parsed.extra_fields["consensus"] = consensus_log
            if money_flags:
                parsed.extra_fields["money_disagreement_flags"] = money_flags
            parsed.extra_fields["consensus_agreed"] = agreed_all and bool(consensus_log)
            parsed.extra_fields["consensus_disagreed"] = disagreed_any
            parsed.extra_fields["consensus_ms"] = int((time.perf_counter() - t_cons0) * 1000)

            if changed or disagreed_any:
                apply_validation(
                    parsed,
                    review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
                    critical_conf_threshold=settings.OCR_CRITICAL_FIELD_CONF_THRESHOLD,
                )
        except (ImportError, OSError, RuntimeError) as exc:
            logger.warning("Targeted reread skipped due to engine/IO error: %s", exc)

    @classmethod
    def _process_pdf(
        cls,
        file_bytes: bytes,
        deps: Dict[str, Any],
        max_pages: int = 20,
        dpi: int = 220,
        prefer_tesseract: bool = False,
    ) -> Tuple[str, int, str, List[float], List[OCRToken]]:
        """Extracts selectable text per page via PyMuPDF, falling back to local OCR on scanned pages."""
        if not deps["pymupdf"]:
            raise RuntimeError("PyMuPDF (pymupdf) is required for PDF extraction but is not installed.")

        import pymupdf as fitz

        doc = fitz.open(stream=file_bytes, filetype="pdf")
        try:
            total_pages = len(doc)
            if total_pages == 0:
                raise RuntimeError("PDF document contains 0 pages.")

            pages_to_read = min(total_pages, max_pages)
            page_texts: List[str] = []
            all_confs: List[float] = []
            all_tokens: List[OCRToken] = []
            used_text_layer = False
            used_ocr = False
            ocr_engine_name = "easyocr"

            for page_idx in range(pages_to_read):
                page = doc[page_idx]
                extracted_text, page_tokens = cls._extract_pdf_page_rows(page, page_num=page_idx + 1)

                if len(extracted_text.strip()) >= 30:
                    used_text_layer = True
                    page_texts.append(extracted_text)
                    # Native PDF text layer has deterministic character extraction
                    all_confs.append(98.0)
                    all_tokens.extend(page_tokens)
                else:
                    # Scanned page or image-only page: render at high DPI and run local OCR
                    scale = float(dpi) / 72.0
                    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                    img_bytes = pix.tobytes("png")
                    ocr_text, ocr_engine_name, page_confs, ocr_tokens = cls._process_image(
                        image_bytes=img_bytes,
                        deps=deps,
                        prefer_tesseract=prefer_tesseract,
                        page_num=page_idx + 1,
                    )
                    if ocr_text.strip():
                        used_ocr = True
                        page_texts.append(ocr_text)
                        all_confs.extend(page_confs)
                        all_tokens.extend(ocr_tokens)

            if used_text_layer and used_ocr:
                engine = f"pymupdf+{ocr_engine_name}"
            elif used_ocr:
                engine = f"pymupdf_render+{ocr_engine_name}"
            else:
                engine = "pymupdf"

            return "\n".join(page_texts), total_pages, engine, all_confs, all_tokens
        finally:
            doc.close()

    @staticmethod
    def _extract_pdf_page_rows(page: Any, page_num: int = 1) -> Tuple[str, List[OCRToken]]:
        """Reconstructs horizontal table rows and token coordinates from PyMuPDF word coordinates."""
        words = page.get_text("words")
        if not words:
            return page.get_text("text", sort=True) or "", []

        # words: (x0, y0, x1, y1, word, block_no, line_no, word_no)
        sorted_words = sorted(words, key=lambda w: ((w[1] + w[3]) / 2.0, w[0]))
        tokens: List[OCRToken] = []
        rows: List[List[Tuple[float, str]]] = []
        current_row: List[Tuple[float, str]] = []
        current_y: Optional[float] = None

        for w in sorted_words:
            y_mid = (w[1] + w[3]) / 2.0
            h = max(4.0, w[3] - w[1])
            tokens.append(
                OCRToken(
                    text=str(w[4]).strip(),
                    x_min=float(w[0]),
                    x_max=float(w[2]),
                    y_min=float(w[1]),
                    y_max=float(w[3]),
                    y_mid=float(y_mid),
                    conf=98.0,
                    page=page_num,
                )
            )
            if current_y is None or abs(y_mid - current_y) <= max(5.0, h * 0.55):
                current_row.append((w[0], w[4]))
                current_y = y_mid if current_y is None else (current_y * 0.7 + y_mid * 0.3)
            else:
                rows.append(sorted(current_row, key=lambda item: item[0]))
                current_row = [(w[0], w[4])]
                current_y = y_mid

        if current_row:
            rows.append(sorted(current_row, key=lambda item: item[0]))

        return "\n".join("  ".join(tok for _, tok in r) for r in rows), tokens

    @classmethod
    def _process_image(
        cls,
        image_bytes: bytes,
        deps: Dict[str, Any],
        prefer_tesseract: bool = False,
        page_num: int = 1,
        return_rgb: bool = False,
        run_refine: bool = True,
    ) -> Any:
        """Runs local preprocessing + EasyOCR or Tesseract on an image."""
        rgb_arr, img_meta = ImagePreprocessor.preprocess_for_ocr(image_bytes)

        def _ret(res_tuple):
            if return_rgb:
                return (*res_tuple, rgb_arr, img_meta)
            return res_tuple

        from app.core.config import settings
        if settings.OCR_ENGINE in ("paddle", "hybrid"):
            try:
                from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter
                if settings.OCR_ENGINE in ("paddle", "hybrid"):
                    pre_buf = io.BytesIO()
                    Image.fromarray(rgb_arr).save(pre_buf, format="PNG")
                    paddle_input = pre_buf.getvalue()
                    _ctx()["paddle_rgb_png"] = paddle_input
                else:
                    paddle_input = image_bytes
                res = PaddleWorkerAdapter.run_ocr(paddle_input, suffix=".png", lang="ar", timeout_s=45)
                _ctx()["worker_info"] = res.get("worker_info") or _ctx().get("worker_info")
                if settings.OCR_ENGINE == "hybrid" and deps["easyocr"]:
                    return _ret(cls._run_hybrid_from_paddle(rgb_arr, res, page_num=page_num))
                p_tokens: List[OCRToken] = []
                p_confs: List[float] = []
                for tok in res.get("tokens", []):
                    poly = tok.get("bbox") or []
                    if len(poly) >= 4:
                        xs = [float(pt[0]) for pt in poly]
                        ys = [float(pt[1]) for pt in poly]
                        x0, x1 = min(xs), max(xs)
                        y0, y1 = min(ys), max(ys)
                    else:
                        x0 = x1 = y0 = y1 = 0.0
                    c_pct = round(float(tok.get("conf", 0.0)) * 100.0, 2)
                    p_confs.append(c_pct)
                    tok_txt = tok.get("normalized_text") or tok.get("text") or ""
                    # Fix PaddleOCR Arabic RTL reversal of comma-thousands numbers (e.g. "800.00,10" -> "10,800.00")
                    m_rev = re.fullmatch(r"(\d{3}\.\d{2}),(\d{1,3})", tok_txt.strip())
                    if m_rev:
                        tok_txt = f"{m_rev.group(2)},{m_rev.group(1)}"
                    p_tokens.append(
                        OCRToken(
                            text=tok_txt,
                            x_min=x0,
                            x_max=x1,
                            y_min=y0,
                            y_max=y1,
                            y_mid=(y0 + y1) / 2.0,
                            conf=c_pct,
                            page=page_num,
                        )
                    )
                if p_tokens:
                    # Group PaddleOCR tokens into horizontal bands (same as EasyOCR) so same-row labels/values align
                    heights = [max(8.0, t.y_max - t.y_min) for t in p_tokens]
                    y_tol = max(10.0, float(np.median(heights)) * 0.6)
                    sorted_t = sorted(p_tokens, key=lambda t: t.y_mid)
                    bands: List[List[OCRToken]] = []
                    cur_band: List[OCRToken] = [sorted_t[0]]
                    cur_y = sorted_t[0].y_mid
                    for tok in sorted_t[1:]:
                        if abs(tok.y_mid - cur_y) <= y_tol:
                            cur_band.append(tok)
                            cur_y = sum(x.y_mid for x in cur_band) / len(cur_band)
                        else:
                            bands.append(cur_band)
                            cur_band = [tok]
                            cur_y = tok.y_mid
                    bands.append(cur_band)
                    line_strs: List[str] = []
                    for band in bands:
                        ar_cnt = sum(1 for x in band if re.search(r"[\u0600-\u06FF]", x.text))
                        ordered = (
                            sorted(band, key=lambda x: x.x_min, reverse=True)
                            if ar_cnt >= len(band) / 2.0
                            else sorted(band, key=lambda x: x.x_min)
                        )
                        line_strs.append(" ".join(x.text for x in ordered if x.text))
                    return _ret(("\n".join(line_strs), "paddleocr", p_confs, p_tokens))
                paddle_failure = "paddle returned no tokens"
            except Exception as exc:
                paddle_failure = f"{type(exc).__name__}: {str(exc)[:160]}"
            # Loud, never silent: log (no document content), record reason, force review downstream.
            import logging
            logging.getLogger("navigen.ocr").warning(
                "ENGINE_FALLBACK %s -> easyocr reason=%s", settings.OCR_ENGINE, paddle_failure
            )
            _ctx()["fallback_reasons"].append(f"{settings.OCR_ENGINE} unavailable ({paddle_failure}); easyocr used")
            if deps["easyocr"]:
                txt, _, confs, toks = cls._run_easyocr(rgb_arr, page_num=page_num, run_refine=run_refine)
                return _ret((txt, "easyocr(fallback)", confs, toks))
        if prefer_tesseract and deps["tesseract"]:
            return _ret(cls._run_tesseract(rgb_arr, deps["tesseract_cmd"]))

        if deps["easyocr"]:
            return _ret(cls._run_easyocr(rgb_arr, page_num=page_num, run_refine=run_refine))

        if deps["tesseract"]:
            return _ret(cls._run_tesseract(rgb_arr, deps["tesseract_cmd"]))

        raise RuntimeError("No local OCR engine available to process image.")

    @classmethod
    def reread_flagged_cells_with_easyocr(
        cls,
        image_bytes: bytes,
        flagged_boxes: List[Tuple[int, str, List[float]]],
    ) -> Tuple[Dict[Tuple[int, str], Tuple[str, float]], float]:
        """
        Task 4: Recognition-only EasyOCR re-read on primary (PaddleOCR) detected boxes
        for flagged/missing cells in one batched call (no full-page detection).
        Returns ({(row_index, role): (text, confidence)}, latency_seconds).
        """
        if not flagged_boxes:
            return {}, 0.0
        import cv2
        import time
        import torch

        t0 = time.perf_counter()
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None:
            return {}, 0.0
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]

        horiz_list: List[List[int]] = []
        meta: List[Tuple[int, str]] = []
        for row_idx, role, bbox in flagged_boxes:
            if len(bbox) != 4:
                continue
            x0 = max(0, int(bbox[0]) - 4)
            y0 = max(0, int(bbox[1]) - 4)
            x1 = min(w, int(bbox[2]) + 4)
            y1 = min(h, int(bbox[3]) + 4)
            if x1 > x0 and y1 > y0:
                horiz_list.append([x0, x1, y0, y1])
                meta.append((row_idx, role))

        if not horiz_list:
            return {}, 0.0

        reader = cls._get_easyocr_reader()
        out: Dict[Tuple[int, str], Tuple[str, float]] = {}
        with _EASYOCR_INFERENCE_LOCK, torch.inference_mode():
            rec_results = reader.recognize(
                rgb,
                horizontal_list=horiz_list,
                free_list=[],
                detail=1,
            )
        for idx, res in enumerate(rec_results):
            if idx >= len(meta):
                break
            _, text, conf = res
            if text and str(text).strip():
                out[meta[idx]] = (str(text).strip(), round(float(conf) * 100.0, 2))
        return out, round(time.perf_counter() - t0, 3)

    @classmethod
    def _run_hybrid_from_paddle(
        cls,
        rgb_arr: np.ndarray,
        paddle_res: Dict[str, Any],
        page_num: int = 1,
    ) -> Tuple[str, str, List[float], List[OCRToken]]:
        """Phase 2.3 Hybrid: Paddle detection boxes (padded) + one batched EasyOCR recognition call."""
        import gc
        import torch
        from app.core.config import settings
        from app.services.ocr_patches import pad_detection_box

        h, w = rgb_arr.shape[:2]
        pad_ratio = float(getattr(settings, "OCR_BOX_PAD_RATIO", 0.12))
        h_boxes: List[List[int]] = []
        for tok in paddle_res.get("tokens", []):
            poly = tok.get("bbox") or []
            if len(poly) < 4:
                continue
            xs = [float(pt[0]) for pt in poly]
            ys = [float(pt[1]) for pt in poly]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            txt = (tok.get("normalized_text") or tok.get("text") or "").strip()
            is_num_or_code = bool(re.search(r"[\d٠-٩۰-۹A-Za-z]", txt))
            bx0, bx1, by0, by1 = pad_detection_box(
                x0, x1, y0, y1, w, h, is_numeric_or_code=is_num_or_code, pad_ratio=pad_ratio
            )
            if bx1 - bx0 >= 4 and by1 - by0 >= 4:
                h_boxes.append([bx0, bx1, by0, by1])

        if not h_boxes:
            return "", "hybrid(paddle_det+easyocr_rec)", [], []

        reader = cls._get_easyocr_reader()
        with _EASYOCR_INFERENCE_LOCK, torch.inference_mode():
            results = reader.recognize(rgb_arr, horizontal_list=h_boxes, free_list=[], batch_size=64, detail=1)
        gc.collect()

        tokens: List[OCRToken] = []
        confs: List[float] = []
        for bbox, text, conf in results or []:
            clean_txt = (text or "").strip()
            if not clean_txt:
                continue
            xs = [float(pt[0]) for pt in bbox]
            ys = [float(pt[1]) for pt in bbox]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            cp = round(float(conf) * 100.0, 2)
            confs.append(cp)
            tokens.append(
                OCRToken(
                    text=clean_txt,
                    x_min=x0,
                    x_max=x1,
                    y_min=y0,
                    y_max=y1,
                    y_mid=(y0 + y1) / 2.0,
                    conf=cp,
                    page=page_num,
                )
            )
        if not tokens:
            return "", "hybrid(paddle_det+easyocr_rec)", [], []

        heights = [max(8.0, t.y_max - t.y_min) for t in tokens]
        y_tol = max(10.0, float(np.median(heights)) * 0.6)
        sorted_t = sorted(tokens, key=lambda t: t.y_mid)
        bands: List[List[OCRToken]] = []
        cur_band: List[OCRToken] = [sorted_t[0]]
        cur_y = sorted_t[0].y_mid
        for tok in sorted_t[1:]:
            if abs(tok.y_mid - cur_y) <= y_tol:
                cur_band.append(tok)
                cur_y = sum(x.y_mid for x in cur_band) / len(cur_band)
            else:
                bands.append(cur_band)
                cur_band = [tok]
                cur_y = tok.y_mid
        bands.append(cur_band)
        line_strs: List[str] = []
        for band in bands:
            ar_cnt = sum(1 for x in band if re.search(r"[\u0600-\u06FF]", x.text))
            ordered = (
                sorted(band, key=lambda x: x.x_min, reverse=True)
                if ar_cnt >= len(band) / 2.0
                else sorted(band, key=lambda x: x.x_min)
            )
            line_strs.append(" ".join(x.text for x in ordered if x.text))
        return "\n".join(line_strs), "hybrid(paddle_det+easyocr_rec)", confs, tokens

    @classmethod
    def _run_easyocr(
        cls,
        rgb_arr: np.ndarray,
        page_num: int = 1,
        run_refine: bool = True,
    ) -> Tuple[str, str, List[float], List[OCRToken]]:
        """Runs EasyOCR (crop margins + detect-low/recognize-high) and groups bounding boxes into rows."""
        import cv2
        import gc
        import torch

        from app.core.config import settings
        from app.services.ocr_patches import (
            crop_blank_margins,
            refine_numeric_results,
        )

        if rgb_arr.size == 0 or int(rgb_arr.max()) - int(rgb_arr.min()) < 8:
            return "", "easyocr", [], []

        work_arr = crop_blank_margins(rgb_arr, cv2)
        reader = cls._get_easyocr_reader()
        with _EASYOCR_INFERENCE_LOCK, torch.inference_mode():
            results = reader.readtext(
                work_arr,
                detail=1,
                paragraph=False,
                batch_size=64,
                canvas_size=settings.OCR_MAX_SIDE,
                mag_ratio=1.0,
                width_ths=0.55,
                ycenter_ths=0.25,
                height_ths=0.35,
            )
            if results and run_refine:
                try:
                    results = refine_numeric_results(reader, work_arr, results)
                except (RuntimeError, ValueError, OSError) as exc:
                    logger.warning("EasyOCR numeric refinement skipped: %s", exc)
        gc.collect()
        if not results:
            return "", "easyocr", [], []

        boxes: List[Tuple[float, float, float, float, float, float, str, float]] = []
        heights: List[float] = []
        confs: List[float] = []
        tokens: List[OCRToken] = []

        for bbox, text, conf in results:
            clean_txt = (text or "").strip()
            if not clean_txt:
                continue
            ys = [float(pt[1]) for pt in bbox]
            xs = [float(pt[0]) for pt in bbox]
            y_min, y_max = min(ys), max(ys)
            x_min, x_max = min(xs), max(xs)
            y_mid = (y_min + y_max) / 2.0
            h = max(8.0, y_max - y_min)
            heights.append(h)
            c_pct = round(float(conf) * 100.0, 2)
            confs.append(c_pct)
            boxes.append((y_mid, x_min, x_max, y_min, y_max, h, clean_txt, c_pct))
            tokens.append(
                OCRToken(
                    text=clean_txt,
                    x_min=x_min,
                    x_max=x_max,
                    y_min=y_min,
                    y_max=y_max,
                    y_mid=y_mid,
                    conf=c_pct,
                    page=page_num,
                )
            )

        if not boxes:
            return "", "easyocr", [], []

        median_h = float(np.median(heights)) if heights else 20.0
        y_tol = max(10.0, median_h * 0.6)

        boxes.sort(key=lambda b: (b[0], b[1]))
        rows: List[List[Tuple[float, float, str]]] = []
        curr_row: List[Tuple[float, float, str]] = []
        curr_y: Optional[float] = None

        for y_mid, x_min, x_max, _, _, _, txt, _ in boxes:
            if curr_y is None or abs(y_mid - curr_y) <= y_tol:
                curr_row.append((x_min, x_max, txt))
                curr_y = y_mid if curr_y is None else (curr_y * 0.7 + y_mid * 0.3)
            else:
                rows.append(sorted(curr_row, key=lambda t: t[0]))
                curr_row = [(x_min, x_max, txt)]
                curr_y = y_mid

        if curr_row:
            rows.append(sorted(curr_row, key=lambda t: t[0]))

        rendered_rows: List[str] = []
        num_like = re.compile(r"^[\d.,Oo]+$")
        has_ar = re.compile(r"[\u0600-\u06FF]")
        phrase_gap_limit = max(16.0, median_h * 0.65)

        for row in rows:
            # Group tight adjacent Arabic phrase boxes into RTL reading order (rightmost word first)
            # without reordering separated table columns or numeric fields.
            reordered: List[Tuple[float, float, str, bool]] = []
            i = 0
            while i < len(row):
                if has_ar.search(row[i][2]) and not num_like.match(row[i][2]):
                    j = i
                    while (
                        j + 1 < len(row)
                        and has_ar.search(row[j + 1][2])
                        and not num_like.match(row[j + 1][2])
                        and (row[j + 1][0] - row[j][1]) <= phrase_gap_limit
                    ):
                        j += 1
                    if j > i:
                        cluster = list(reversed(row[i : j + 1]))
                        merged_txt = " ".join(t[2] for t in cluster)
                        reordered.append((row[i][0], row[j][1], merged_txt, True))
                    else:
                        reordered.append((row[i][0], row[i][1], row[i][2], False))
                    i = j + 1
                else:
                    reordered.append((row[i][0], row[i][1], row[i][2], False))
                    i += 1

            parts: List[str] = []
            prev_x_max: Optional[float] = None
            prev_txt = ""
            for x_min, x_max, txt, _ in reordered:
                if prev_x_max is None:
                    parts.append(txt)
                else:
                    gap = x_min - prev_x_max
                    if gap <= median_h * 0.9 and num_like.match(prev_txt) and num_like.match(txt):
                        parts.append(txt)
                    elif gap > median_h * 1.1:
                        parts.append("  " + txt)
                    else:
                        parts.append(" " + txt)
                prev_x_max = x_max
                prev_txt = txt
            rendered_rows.append("".join(parts))

        reconstructed = "\n".join(rendered_rows)
        return reconstructed, "easyocr", confs, tokens

    @classmethod
    def _run_tesseract(cls, rgb_arr: np.ndarray, tesseract_cmd: Optional[str]) -> Tuple[str, str, List[float], List[OCRToken]]:
        """Runs local Tesseract OCR with word-level confidence extraction."""
        import pytesseract

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

        pil_img = Image.fromarray(rgb_arr).convert("L")
        langs = "ara+eng"
        try:
            avail = pytesseract.get_languages(config="")
            if "ara" not in avail:
                langs = "eng"
        except (OSError, RuntimeError):
            langs = "eng"

        data = pytesseract.image_to_data(pil_img, lang=langs, output_type=pytesseract.Output.DICT)
        confs: List[float] = []
        for c in data.get("conf", []):
            try:
                val = float(c)
                if val >= 0:
                    confs.append(val)
            except (ValueError, TypeError):
                pass

        text = pytesseract.image_to_string(pil_img, lang=langs)
        return text, "tesseract", confs, []

    # ─── Pattern Matching & Bilingual Parser ─────────────────────────────────

    ORDER_NUMBER_MIN_CONF = 75.0
    ORDER_NUMBER_MIN_DIGITS = 2

    @classmethod
    def _extract_order_number_from_tokens(
        cls,
        tokens: List[OCRToken],
        supplier_code: Optional[str],
        date_like_re: re.Pattern,
        phone_like_re: re.Pattern,
        time_like_re: re.Pattern,
    ) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
        """Find invoice/order number by matching candidate labels (tolerant of word order and minor OCR typos)
        and picking the nearest valid numeric/code token on the same horizontal row.
        Rejects candidates below ORDER_NUMBER_MIN_CONF or with fewer than ORDER_NUMBER_MIN_DIGITS digits,
        returning rejection metadata for review flagging instead of storing a likely-corrupted number."""
        po_label_re = re.compile(
            r"(?:"
            r"p\.?o\.?\s*(?:no\.?|number|#)?|"
            r"purchase\s*order|order\s*(?:no\.?|#)|"
            r"امر\s*(?:التوريد|الشراء)|"
            r"طلب\s*(?:شراء?|توريد)(?:\s*رقم)?|"
            r"رقم\s*[:#\-]?\s*الط[لنت]ب|"
            r"الط[لنت]ب\s*رقم"
            r")",
            re.IGNORECASE,
        )
        inv_label_re = re.compile(
            r"(?:"
            r"invoice\s*(?:no\.?|number|#)|inv\.?\s*#|"
            r"رقم\s*[:#\-]?\s*(?:الفاتور[هة]|فات[وت]ه(?:\s*المشتريات)?|الايصال)|"
            r"(?:الفاتور[هة]|فات[وت]ه)\s*(?:ضريبي[هة]\s*)?رقم"
            r")",
            re.IGNORECASE,
        )
        exclude_label_re = re.compile(
            r"(?:تاريخ|المورد|supplier|vendor|واتس|هاتف|تليفون|موبايل|س\.?\s*ت|ب\.?\s*ض|رخصه|العميل|الموظف|شركه|اتوريد|التوريد\s*تاريخ)",
            re.IGNORECASE,
        )
        intervening_label_re = re.compile(
            r"(?:تاريخ|المورد|واتس|هاتف|تليفون|موبايل|شركه|اتوريد|الموظف|العميل|مخزن|الكاتب)",
            re.IGNORECASE,
        )

        # Group tokens into horizontal rows per page
        rows_by_page: Dict[int, List[List[OCRToken]]] = {}
        for tok in sorted(tokens, key=lambda t: (t.page, t.y_mid, t.x_min)):
            page_rows = rows_by_page.setdefault(tok.page, [])
            placed = False
            for r in page_rows:
                row_y = sum(t.y_mid for t in r) / len(r)
                row_h = max(12.0, sum((t.y_max - t.y_min) for t in r) / len(r))
                if abs(tok.y_mid - row_y) <= max(14.0, row_h * 0.7):
                    r.append(tok)
                    placed = True
                    break
            if not placed:
                page_rows.append([tok])

        best_inv: Optional[Tuple[float, str]] = None
        best_po: Optional[Tuple[float, str]] = None
        best_rejected: Optional[Tuple[float, Dict[str, Any]]] = None

        for page_rows in rows_by_page.values():
            for row in page_rows:
                row_sorted = sorted(row, key=lambda t: t.x_min)
                n = len(row_sorted)
                for i in range(n):
                    for span_len in (3, 2, 1):
                        if i + span_len > n:
                            continue
                        span = row_sorted[i : i + span_len]
                        ltr_text = _arabic_label_normalize(" ".join(t.text for t in span)).strip(" :-\t.")
                        rtl_text = _arabic_label_normalize(" ".join(t.text for t in reversed(span))).strip(" :-\t.")
                        # Clean stray colons inside joined span
                        ltr_clean = re.sub(r"\s*:\s*", " ", ltr_text).strip()
                        rtl_clean = re.sub(r"\s*:\s*", " ", rtl_text).strip()

                        if exclude_label_re.search(ltr_clean) or exclude_label_re.search(rtl_clean):
                            continue

                        is_inv = bool(inv_label_re.search(ltr_clean) or inv_label_re.search(rtl_clean))
                        is_po = bool(po_label_re.search(ltr_clean) or po_label_re.search(rtl_clean))
                        if not is_inv and not is_po:
                            continue

                        lx1 = min(t.x_min for t in span)
                        lx2 = max(t.x_max for t in span)
                        span_indices = set(range(i, i + span_len))

                        for j, cand_tok in enumerate(row_sorted):
                            if j in span_indices:
                                continue
                            # Check for intervening unrelated field label between span and cand_tok
                            lo, hi = (min(j, i), max(j, i + span_len - 1))
                            blocked = False
                            for k in range(lo + 1, hi):
                                if k in span_indices:
                                    continue
                                mid_norm = _arabic_label_normalize(row_sorted[k].text)
                                if intervening_label_re.search(mid_norm):
                                    blocked = True
                                    break
                            if blocked:
                                continue

                            cand = normalize_text_numerals(cand_tok.text).strip(" :#.\t\r\n-")
                            if not cand or not re.fullmatch(r"[A-Za-z0-9\-\/]{1,25}", cand):
                                continue
                            if not any(ch.isdigit() for ch in cand):
                                continue
                            if (
                                date_like_re.match(cand)
                                or time_like_re.match(cand)
                                or phone_like_re.match(cand)
                                or re.fullmatch(r"1[0125]\d{8}", cand)
                                or cand == supplier_code
                            ):
                                continue

                            gap = max(0.0, max(cand_tok.x_min - lx2, lx1 - cand_tok.x_max))
                            tok_conf = float(getattr(cand_tok, "conf", 0.0) or 0.0)
                            digit_count = sum(1 for ch in cand if ch.isdigit())
                            if tok_conf < cls.ORDER_NUMBER_MIN_CONF or digit_count < cls.ORDER_NUMBER_MIN_DIGITS:
                                reasons = []
                                if tok_conf < cls.ORDER_NUMBER_MIN_CONF:
                                    reasons.append(f"confidence {tok_conf:.2f} < {cls.ORDER_NUMBER_MIN_CONF:.0f}")
                                if digit_count < cls.ORDER_NUMBER_MIN_DIGITS:
                                    reasons.append(f"digit_count {digit_count} < {cls.ORDER_NUMBER_MIN_DIGITS}")
                                rej_info = {
                                    "rejected_text": cand,
                                    "confidence": round(tok_conf, 2),
                                    "digit_count": digit_count,
                                    "reason": "; ".join(reasons),
                                    "message": f"Candidate order number '{cand}' rejected ({'; '.join(reasons)})",
                                }
                                if best_rejected is None or gap < best_rejected[0]:
                                    best_rejected = (gap, rej_info)
                                continue

                            if is_inv and (best_inv is None or gap < best_inv[0]):
                                best_inv = (gap, cand)
                            if is_po and (best_po is None or gap < best_po[0]):
                                best_po = (gap, cand)

        if best_inv is None and best_po is None and best_rejected is None and tokens:
            # Top-right header fallback: e.g. '139916' printed next to clipped 'رقم الفاتورة'
            max_x = max((t.x_max for t in tokens), default=0.0)
            max_y = max((t.y_max for t in tokens), default=0.0)
            if max_x > 0 and max_y > 0:
                for tok in sorted(tokens, key=lambda t: (t.page, t.y_mid, -t.x_min)):
                    if tok.x_min < max_x * 0.68 or tok.y_mid > max_y * 0.45:
                        continue
                    cand = normalize_text_numerals(tok.text).strip(" :#.\t\r\n-")
                    if (
                        re.fullmatch(r"\d{5,8}", cand)
                        and not phone_like_re.match(cand)
                        and not re.fullmatch(r"1[0125]\d{8}", cand)
                        and cand != supplier_code
                        and float(getattr(tok, "conf", 0.0) or 0.0) >= cls.ORDER_NUMBER_MIN_CONF
                    ):
                        best_inv = (0.0, cand)
                        break

        return (
            best_inv[1] if best_inv else None,
            best_po[1] if best_po else None,
            best_rejected[1] if (best_inv is None and best_po is None and best_rejected is not None) else None,
        )

    @classmethod
    def _parse_invoice_text(
        cls,
        raw_text: str,
        token_confidences: Optional[List[float]] = None,
        tokens: Optional[List[OCRToken]] = None,
    ) -> ExtractedInvoiceData:
        normalized = normalize_text_numerals(raw_text)
        label_norm = _arabic_label_normalize(raw_text)
        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        norm_lines = [line.strip() for line in label_norm.splitlines() if line.strip()]

        # Base engine confidence from real OCR token confidences (or 75.0 for deterministic PDF text)
        base_ocr_conf = (
            round(sum(token_confidences) / len(token_confidences), 2)
            if token_confidences
            else 75.0
        )

        confidences: Dict[str, float] = {}
        doc_extra_fields: Dict[str, Any] = {}

        def _score(pattern_bonus: float) -> float:
            return round(min(99.0, max(10.0, (base_ocr_conf * 0.65) + (pattern_bonus * 0.35))), 2)

        # Detect table header line indices so header column labels (e.g. "الاجمالي")
        # are never confused with document-level grand total.
        table_header_line_indices: set[int] = set()
        first_table_line_idx: Optional[int] = None
        for idx, lnorm in enumerate(norm_lines):
            low = lnorm.lower()
            cols_hit = sum([
                any(k in low for k in ("الصنف", "الاصناف", "اسم الصنف", "description", "product", "item")),
                any(k in low for k in ("الكميه", "qty", "quantity")),
                any(k in low for k in ("السعر", "سعر الجمهور", "unit price", "price")),
                any(k in low for k in ("الاجمالي", "total")),
            ])
            if cols_hit >= 2:
                table_header_line_indices.add(idx)
                if first_table_line_idx is None:
                    first_table_line_idx = idx

        # Build header/footer text excluding BOTH table headers AND line-item rows
        # so line-item amounts inside the table grid can never be picked as header/footer totals.
        footer_start_idx: Optional[int] = None
        if first_table_line_idx is not None:
            footer_stop_re = re.compile(
                r"(?:الاجمالي\s*قبل|المجموع\s*الفرعي|اجمالي\s*الفاتور|الصافي\s*المستحق|ضريبه\s*القيمه|صنريبه\s*القيمه|الحساب\s*السابق|الحساب\s*الحالي|grand\s*total|subtotal|amount\s*paid|balance)",
                re.IGNORECASE,
            )
            for idx in range(first_table_line_idx + 1, len(norm_lines)):
                if footer_stop_re.search(norm_lines[idx]):
                    footer_start_idx = idx
                    break
        non_table_header_norm = "\n".join(
            ln for idx, ln in enumerate(norm_lines)
            if idx not in table_header_line_indices
            and not (
                first_table_line_idx is not None
                and footer_start_idx is not None
                and first_table_line_idx < idx < footer_start_idx
            )
        )

        date_like_re = re.compile(r"^\d{1,4}[/\-]\d{1,2}[/\-]\d{1,4}$")
        phone_like_re = re.compile(r"^(?:\+?2)?01[0125]\d{8}$")

        # 0. Supplier Number / Code (e.g. "رقم المورد 7782") must NEVER become order_number (same-line only)
        sup_code_match = re.search(
            r"(?:Supplier[ \t]*(?:No\.?|Code|#)|Vendor[ \t]*Code|رقم[ \t]*المورد)[ \t]*[:#\-]?[ \t]*([A-Za-z0-9\-\/]+)",
            label_norm,
            re.IGNORECASE,
        )
        if not sup_code_match:
            sup_code_match = re.search(
                r"\b([A-Za-z0-9\-\/]{2,20})[ \t]*[:#.\-]?[ \t]*(?:رقم[ \t]*المورد|كود[ \t]*المورد)",
                label_norm,
                re.IGNORECASE,
            )
        supplier_code: Optional[str] = None
        if sup_code_match:
            cand_sup = sup_code_match.group(1).strip()
            if any(ch.isdigit() for ch in cand_sup) and not date_like_re.match(cand_sup) and not phone_like_re.match(cand_sup):
                supplier_code = cand_sup
                doc_extra_fields["supplier_code"] = supplier_code

        # 1. Purchase Order Reference & Invoice Number
        # Prefer spatial same-row nearest-token matching when OCR tokens are available,
        # so reordered or slightly noisy labels like "طلب شراء رقم" / "طلب شاء رقم" / "رقم :الطنب"
        # still bind to the nearest numeric/code token on the same horizontal row.
        po_ref = None
        inv_num = None
        time_like_re = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")

        tok_rejected: Optional[Dict[str, Any]] = None
        if tokens:
            tok_inv, tok_po, tok_rejected = cls._extract_order_number_from_tokens(
                tokens=tokens,
                supplier_code=supplier_code,
                date_like_re=date_like_re,
                phone_like_re=phone_like_re,
                time_like_re=time_like_re,
            )
            if tok_po:
                po_ref = tok_po
                confidences["purchase_order_ref"] = _score(88.0)
            if tok_inv and tok_inv != po_ref:
                inv_num = tok_inv
                confidences["invoice_number"] = _score(92.0)
            if not tok_po and not tok_inv and tok_rejected is not None:
                doc_extra_fields["needs_review"] = True
                doc_extra_fields["order_number_review_flag"] = tok_rejected

        if not po_ref and tok_rejected is None:
            po_match = re.search(
                r"(?:P\.?O\.?[ \t]*(?:No\.?|Number|#)?|Purchase[ \t]*Order|Order[ \t]*(?:No\.?|#)|امر[ \t]*(?:التوريد|الشراء)|طلب[ \t]*شراء?[ \t]*رقم|رقم[ \t]*[:#\-]?[ \t]*الط[لنت]ب)[ \t]*[:#\-]?[ \t]*([A-Za-z0-9\-\/]+)",
                label_norm,
                re.IGNORECASE,
            )
            if not po_match:
                po_match = re.search(
                    r"\b([A-Za-z0-9\-\/]{2,25})[ \t]*[:#.\-]?[ \t]*(?:رقم[ \t]*[:#\-]?[ \t]*الط[لنت]ب|الطلب[ \t]*رقم|طلب[ \t]*شراء?)",
                    label_norm,
                    re.IGNORECASE,
                )
            if po_match:
                candidate_po = po_match.group(1).strip()
                if (
                    any(ch.isdigit() for ch in candidate_po)
                    and not date_like_re.match(candidate_po)
                    and not phone_like_re.match(candidate_po)
                    and not time_like_re.match(candidate_po)
                    and candidate_po != supplier_code
                ):
                    po_ref = candidate_po
                    confidences["purchase_order_ref"] = _score(88.0)

        # 2. Invoice Number -> mapped to canonical order_number (never supplier_code or phone)
        if not inv_num and tok_rejected is None:
            inv_match = re.search(
                r"(?:Invoice[ \t]*(?:No\.?|Number|#)|Inv\.?[ \t]*#|رقم[ \t]*[:#\-]?[ \t]*(?:الفاتور[هة]|فات[وت]ه(?:[ \t]*المشتريات)?|الايصال)|فاتور[هة][ \t]*(?:ضريبي[هة][ \t]*)?رقم)[ \t]*[:#\-]?[ \t]*([A-Za-z0-9\-\/]+)",
                label_norm,
                re.IGNORECASE,
            )
            if not inv_match:
                inv_match = re.search(
                    r"\b([A-Za-z0-9\-\/]{3,25})[ \t]+(?:(?:(?:اسم|كود)[ \t]+)?المورد[ \t]+)?(?:رقم[ \t]*[:#\-]?[ \t]*الفاتوره|فاتوره[ \t]*رقم|رقم[ \t]*الايصال)",
                    label_norm,
                    re.IGNORECASE,
                )
            if inv_match:
                candidate = inv_match.group(1).strip()
                if (
                    any(ch.isdigit() for ch in candidate)
                    and not date_like_re.match(candidate)
                    and not phone_like_re.match(candidate)
                    and not time_like_re.match(candidate)
                    and candidate != po_ref
                    and candidate != supplier_code
                ):
                    inv_num = candidate
                    confidences["invoice_number"] = _score(92.0)

        if not inv_num and tok_rejected is None:
            fallback_inv = re.search(r"\b((?:INV|FAT|SI)-[A-Za-z0-9\-]+)\b", normalized, re.IGNORECASE)
            if fallback_inv:
                inv_num = fallback_inv.group(1).strip()
                confidences["invoice_number"] = _score(80.0)

        order_number = inv_num or po_ref
        if order_number:
            confidences["order_number"] = _score(92.0)
            if inv_num and not po_ref:
                doc_extra_fields["order_number_source"] = "invoice_number_as_order_number"

        if re.search(r"طلب[ \t]*شراء|purchase[ \t]*order", label_norm, re.IGNORECASE) and not inv_num:
            doc_extra_fields["document_type"] = "purchase_order"

        # 3. Supply / Invoice Date (explicitly excluding print dates)
        inv_date = None
        due_date = None
        non_print_norm = "\n".join(
            ln for ln in norm_lines
            if not re.search(r"تاريخ\s*الطباعه|print\s*date|printed\s*on", ln, re.IGNORECASE)
        )
        date_patterns = [
            r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b",
            r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{4})\b",
        ]
        found_dates: List[Tuple[date, bool]] = []
        for pat in date_patterns:
            for m in re.finditer(pat, non_print_norm or normalized):
                parsed_d = cls._parse_date_safe(m.group(1))
                if parsed_d:
                    found_dates.append((parsed_d, False))
        if not found_dates:
            for m in re.finditer(r"(?<!\d)(\d{1,2}[-/]\d{1,2}(?:[-/]\d{1,3})?)(?!\d)", non_print_norm or normalized):
                parsed_d, inf_y = cls._complete_partial_date(m.group(1), is_expiry=False)
                if parsed_d:
                    found_dates.append((parsed_d, inf_y))

        inv_date_match = re.search(
            r"(?:(?:Invoice\s*Date|Supply\s*Date|Issue\s*Date|Date|تاريخ\s*(?:الفاتوره|التوريد)|التاريخ)\s*[:\-]?\s*)(\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?)",
            non_print_norm,
            re.IGNORECASE,
        )
        if not inv_date_match:
            inv_date_match = re.search(
                r"(\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?)\s+(?:تاريخ\s*(?:الفاتوره|التوريد)|التاريخ)",
                non_print_norm,
                re.IGNORECASE,
            )
        inv_date_inferred = False
        if inv_date_match:
            parsed_d, inf_y = cls._complete_partial_date(inv_date_match.group(1), is_expiry=False)
            if parsed_d:
                inv_date = parsed_d
                inv_date_inferred = inf_y
                confidences["invoice_date"] = _score(78.0 if inf_y else 90.0)
                confidences["supply_date"] = _score(78.0 if inf_y else 90.0)

        if not inv_date and found_dates:
            inv_date, inv_date_inferred = found_dates[0]
            confidences["invoice_date"] = _score(68.0 if inv_date_inferred else 70.0)
            confidences["supply_date"] = _score(68.0 if inv_date_inferred else 70.0)
        if inv_date_inferred:
            doc_extra_fields["invoice_date_year_inferred"] = True
            doc_extra_fields["supply_date_year_inferred"] = True

        due_date_match = re.search(
            r"(?:(?:Due\s*Date|Payment\s*Due|تاريخ\s*الاستحقاق|الاستحقاق)\s*[:\-]?\s*)(\d{1,4}[-/]\d{1,2}[-/]\d{1,4})",
            label_norm,
            re.IGNORECASE,
        )
        if not due_date_match:
            due_date_match = re.search(
                r"(\d{1,4}[-/]\d{1,2}[-/]\d{1,4})\s+(?:تاريخ\s*الاستحقاق|الاستحقاق)",
                label_norm,
                re.IGNORECASE,
            )
        if due_date_match:
            parsed_d = cls._parse_date_safe(due_date_match.group(1))
            if parsed_d:
                due_date = parsed_d
                confidences["due_date"] = _score(88.0)

        # 3B. Print Date & Print Time (stored in extra_fields, never used as invoice_date)
        print_date_match = re.search(
            r"(?:تاريخ\s*الطباعه|print\s*date)\s*[:.\-]?\s*(\d{1,4}[-/]\d{1,2}[-/]\d{1,4})",
            label_norm,
            re.IGNORECASE,
        )
        if not print_date_match:
            print_date_match = re.search(
                r"(\d{1,4}[-/]\d{1,2}[-/]\d{1,4})\s*[:.\-]?\s*(?:تاريخ\s*الطباعه|print\s*date)",
                label_norm,
                re.IGNORECASE,
            )
        if print_date_match:
            pd = cls._parse_date_safe(print_date_match.group(1))
            if pd:
                doc_extra_fields["print_date"] = pd.isoformat()

        print_time_match = re.search(
            r"(?:وقت\s*الطباعه|print\s*time)\s*[:.\-]?\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*([مص]|AM|PM)?",
            label_norm,
            re.IGNORECASE,
        )
        if not print_time_match:
            print_time_match = re.search(
                r"(\d{1,2}:\d{2}(?::\d{2})?)\s*([مص]|AM|PM)?\s*[:.\-]?\s*(?:وقت\s*الطباعه|print\s*time)",
                label_norm,
                re.IGNORECASE,
            )
        if print_time_match:
            t_raw = print_time_match.group(1)
            mer = (print_time_match.group(2) or "").strip().upper()
            parts = [int(p) for p in t_raw.split(":")]
            hh, mm = parts[0], parts[1]
            ss = parts[2] if len(parts) > 2 else 0
            if mer in ("م", "PM") and hh < 12:
                hh += 12
            elif mer in ("ص", "AM") and hh == 12:
                hh = 0
            doc_extra_fields["print_time"] = f"{hh:02d}:{mm:02d}:{ss:02d}"

        # 3B. Employee ("الموظف") and WhatsApp ("واتس")
        employee_name = None
        emp_ltr_pat = re.compile(
            r"(?:Employee|Sales[ \t]*Rep|الموظف|المندوب)[ \t]*[:\-]?[ \t]*([^\n\r]+)",
            re.IGNORECASE,
        )
        emp_rtl_pat = re.compile(
            r"([^\n\r]+?)[ \t]+(?:الموظف|المندوب)\b",
            re.IGNORECASE,
        )

        def _clean_emp_cand(seg_text: str) -> Optional[str]:
            c = re.split(
                r"\s{2,}|\b(?:تاريخ|شركه|رقم[ \t]*المورد|واتس|الهاتف|العميل|مخزن|التاريخ|وقت)\b",
                seg_text,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip(" :-\t\r\n.")
            c = re.sub(r"\d{1,4}[/\-]\d{1,2}[/\-]\d{1,4}", "", c)
            c = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", "", c).strip(" :-\t\r\n.")
            # Normalize OCR "داشيرين" -> "د/شيرين" and Paddle RTL "شيرين/د على" -> "د/شيرين على"
            c = re.sub(r"^د[ا|](?=[\u0600-\u06FF]{2,})", "د/", c)
            c = re.sub(r"^([\u0600-\u06FF]+)\s*/\s*د\b", r"د/\1", c)
            if c and re.search(r"[A-Za-z\u0600-\u06FF]", c) and len(c) >= 2:
                return c[:255]
            return None

        for raw_ln, norm_ln in zip(lines, norm_lines):
            cand_e: Optional[str] = None
            m_e = emp_ltr_pat.search(norm_ln)
            if m_e:
                cand_e = _clean_emp_cand(cls._slice_line_span(raw_ln, m_e.group(1)))
            if not cand_e:
                m_e_rtl = emp_rtl_pat.search(norm_ln)
                if m_e_rtl:
                    seg = re.split(
                        r"^(?:.*?\b(?:تاريخ[ \t]*(?:الطباعه|التوريد|الفاتوره)?|وقت[ \t]*الطباعه|شركه[ \t]*التوريد|رقم[ \t]*المورد|واتس|رقم[ \t]*الطلب)\b[ \t]*[:\-]?[ \t]*)",
                        m_e_rtl.group(1),
                        maxsplit=1,
                        flags=re.IGNORECASE,
                    )[-1]
                    cand_e = _clean_emp_cand(cls._slice_line_span(raw_ln, seg))
            if cand_e:
                employee_name = cand_e
                confidences["employee_name"] = _score(84.0)
                break

        whatsapp = None
        wa_match = re.search(
            r"[:#.\-]?[ \t]*(?:WhatsApp|واتساب|واتس|انس|رانس)[ \t]*[:#.\-]?[ \t]*(\+?2?01[0125]\d{8}|1[0125]\d{8})\b",
            label_norm,
            re.IGNORECASE,
        )
        if not wa_match:
            wa_match = re.search(
                r"\b(\+?2?01[0125]\d{8}|1[0125]\d{8})[ \t]*[:#.\-]?[ \t]*(?:WhatsApp|واتساب|واتس|انس|رانس)",
                label_norm,
                re.IGNORECASE,
            )
        if wa_match:
            raw_wa = wa_match.group(1).strip()
            if re.fullmatch(r"1[0125]\d{8}", raw_wa):
                raw_wa = "0" + raw_wa
            whatsapp = raw_wa[:50]
            confidences["whatsapp"] = _score(88.0)

        # 4. Payment Terms (extracted early so inline parenthetical terms can also populate it)
        payment_terms = None
        terms_match = re.search(
            r"(?:(?:Payment\s*Terms|Terms|شروط\s*الدفع|طريقة\s*السداد)\s*[:\-]\s*)([^\n\r]+)",
            normalized,
            re.IGNORECASE,
        )
        if terms_match:
            payment_terms = terms_match.group(1).strip()[:100]
            confidences["payment_terms"] = _score(84.0)

        # 5. Seller & Buyer Names (LTR + RTL label_norm matching + spatial header fallbacks)
        seller_name = None
        seller_ltr_pat = re.compile(
            r"(?:Seller|Vendor|Supplier|From|Company|اسم\s*المورد|المورد|البائع|الشركه\s*المورده|شركه\s*التوريد|الشركه)\s*[:\-]?\s*([^\n\r]+)",
            re.IGNORECASE,
        )
        seller_rtl_pat = re.compile(
            r"([^\n\r]+?)\s+(?:شركه\s*التوريد|الشركه\s*المورده|اسم\s*المورد|المورد|البائع)\b",
            re.IGNORECASE,
        )
        for raw_ln, norm_ln in zip(lines, norm_lines):
            m_s = seller_ltr_pat.search(norm_ln)
            candidate_raw: Optional[str] = None
            if m_s:
                candidate_raw = cls._slice_line_span(raw_ln, m_s.group(1))
            else:
                m_rtl = seller_rtl_pat.search(norm_ln)
                if m_rtl:
                    seg = m_rtl.group(1)
                    if re.search(r"\bCR\b", seg, re.IGNORECASE):
                        doc_extra_fields["stray_supplier_token"] = "CR"
                        seg = re.split(r"^.*?\bCR\b\s*[:\-|]?\s*", seg, maxsplit=1, flags=re.IGNORECASE)[-1]
                    # Cut off unrelated left-side label or license tokens on the same horizontal row
                    seg = re.split(
                        r"^(?:.*?(?:\b(?:تاريخ\s*الفاتوره|تاريخ\s*التوريد|تاريخ|التاريخ|رقم\s*الطلب|الموظف|واتس|س\.?\s*ت|رخصه|ب\.?\s*ض|CR)\b|\b[A-Za-z]{1,2}\b)\s*[:\-|]?\s*)",
                        seg,
                        maxsplit=1,
                        flags=re.IGNORECASE,
                    )[-1]
                    candidate_raw = cls._slice_line_span(raw_ln, seg)
            if candidate_raw:
                if re.search(r"\bCR\b", candidate_raw, re.IGNORECASE):
                    doc_extra_fields["stray_supplier_token"] = "CR"
                cleaned_seller, extracted_terms = cls._clean_seller_and_terms(candidate_raw)
                if cleaned_seller and not re.fullmatch(r"(?:اإسم|إسم|اسم|المورد)", _arabic_label_normalize(cleaned_seller)):
                    seller_name = cleaned_seller
                    confidences["seller_name"] = _score(85.0)
                    if extracted_terms and not payment_terms:
                        payment_terms = extracted_terms[:100]
                        confidences["payment_terms"] = _score(78.0)
                    break

        buyer_name = None
        buyer_ltr_pat = re.compile(
            r"(?:Buyer|Customer|Client|Distributor|Bill\s*To|Sold\s*To|Ship\s*To|العميل|اسم\s*العميل|الموزع|المشتري|مطلوب\s*من\s*السيد(?:ه)?|مطلوب\s*من)\b\s*[:\-]?\s*([^\n\r]+)",
            re.IGNORECASE,
        )
        buyer_rtl_pat = re.compile(
            r"([^\n\r]+?)\s+(?:اسم\s*العميل|العميل|الموزع|المشتري|مطلوب\s*من\s*السيد(?:ه)?|مطلوب\s*من)\b",
            re.IGNORECASE,
        )
        for raw_ln, norm_ln in zip(lines, norm_lines):
            m_b = buyer_ltr_pat.search(norm_ln)
            cand_buyer: Optional[str] = None
            if m_b:
                cand_buyer = cls._clean_party_name(cls._slice_line_span(raw_ln, m_b.group(1)))
            else:
                m_b_rtl = buyer_rtl_pat.search(norm_ln)
                if m_b_rtl:
                    seg = m_b_rtl.group(1)
                    seg = re.split(
                        r"^(?:.*?\b(?:تاريخ|العنوان|الموظف|واتس|رقم\s*الطلب)\b\s*[:\-]?\s*)",
                        seg,
                        maxsplit=1,
                        flags=re.IGNORECASE,
                    )[-1]
                    cand_buyer = cls._clean_party_name(cls._slice_line_span(raw_ln, seg))
            if cand_buyer and len(cand_buyer.strip()) >= 4 and not re.search(r"^(?:الموظف|المندوب|واتس|طلب\s*شراء)\b", _arabic_label_normalize(cand_buyer)):
                buyer_name = cand_buyer
                confidences["buyer_name"] = _score(85.0)
                break

        # Header establishment fallback for Purchase Orders/Invoices without explicit "العميل:" label
        if not buyer_name:
            header_limit = first_table_line_idx if first_table_line_idx is not None else min(len(lines), 8)
            estab_pat = re.compile(
                r"\b((?:مخزن|صيدليه|مستشفي|مستودع|عياده|مركز|شركه)[ \t]+[\u0600-\u06FF\w \t]{2,80})",
                re.IGNORECASE,
            )
            for idx in range(header_limit):
                norm_ln = norm_lines[idx]
                raw_ln = lines[idx]
                if any(excl in norm_ln for excl in ("شركه التوريد", "لا يعتد")):
                    continue
                for m_est in estab_pat.finditer(norm_ln):
                    cleaned_est = re.split(
                        r"\s{2,}|(?:\s|^)(?:طلب[ \t]*شراء|فاتوره(?:[ \t]*شراء)?|رقم[ \t]*الطلب|تاريخ|س[ \t]*ت|رحصه|رخصه|CR\b|الاسم\b)|[ \t]+ب[ \t]*ض[0-9\s]*",
                        cls._slice_line_span(raw_ln, m_est.group(1)),
                        maxsplit=1,
                        flags=re.IGNORECASE,
                    )[0].strip()
                    cleaned_est = cls._clean_party_name(cleaned_est) or ""
                    c_norm = _arabic_label_normalize(cleaned_est).lower()
                    if (
                        cleaned_est
                        and len(cleaned_est) >= 4
                        and cleaned_est != seller_name
                        and not any(sup in c_norm for sup in ("نافيجين", "نافوجين", "نافبجين", "navigen"))
                    ):
                        buyer_name = cleaned_est[:255]
                        confidences["buyer_name"] = _score(76.0)
                        break
                if buyer_name:
                    break

        # Phone / WhatsApp fallback from header lines when label was on an adjacent line
        if not whatsapp:
            header_limit = first_table_line_idx if first_table_line_idx is not None else min(len(lines), 8)
            for idx in range(header_limit):
                m_ph = re.search(r"(?<!\d)(?:\+?2)?(01[0125]\d{8})(?!\d)", normalize_text_numerals(lines[idx]))
                if m_ph:
                    whatsapp = m_ph.group(1)
                    confidences["whatsapp"] = _score(80.0)
                    break

        # Letterhead / footer company fallback for Seller when no explicit "Seller:" label exists
        if not seller_name:
            company_pat = re.compile(
                r"(?:pharmaceut\w*|pharma\b|medical\b|distribut\w*|\bco\.?\b|\bltd\.?\b|\bllc\b|شركه\s+[\u0600-\u06FF]+|للادويه)",
                re.IGNORECASE,
            )
            for idx, (raw_ln, norm_ln) in enumerate(zip(lines, norm_lines)):
                if idx in table_header_line_indices:
                    continue
                if buyer_name and buyer_name in raw_ln:
                    continue
                if any(excl in norm_ln for excl in ("مطلوب من", "العنوان", "لا يعتد", "بختم الشركه", "طلب شراء")):
                    continue
                if company_pat.search(norm_ln) and len(raw_ln.strip()) >= 5:
                    cand_s = cls._clean_party_name(raw_ln)
                    if cand_s and cand_s != buyer_name:
                        seller_name = cand_s
                        confidences["seller_name"] = _score(74.0)
                        break

        # 6. Tax Identification Numbers (Seller & Buyer)
        seller_tax_id = None
        stax_match = re.search(
            r"(?:(?:Seller\s*Tax\s*[I|1l]D|Tax\s*[I|1l]D|VAT\s*(?:Reg|ID|No\.?)|TRN|الرقم\s*الضريبي|البطاقة\s*الضريبية)\s*[:\-]?\s*)([0-9\-]{6,25})",
            normalized,
            re.IGNORECASE,
        )
        if stax_match:
            seller_tax_id = stax_match.group(1).strip()
            confidences["seller_tax_id"] = _score(88.0)

        buyer_tax_id = None
        btax_match = re.search(
            r"(?:(?:Buyer\s*Tax\s*ID|Customer\s*Tax\s*ID|الرقم\s*الضريبي\s*للعميل)\s*[:\-]?\s*)([0-9\-]{6,25})",
            normalized,
            re.IGNORECASE,
        )
        if btax_match:
            buyer_tax_id = btax_match.group(1).strip()
            confidences["buyer_tax_id"] = _score(88.0)

        # 6B. Extract Line Items first so candidate invoice totals can be reconciled against sum of line totals
        extracted_lines: List[ExtractedLineItem] = []
        table_flags: Dict[str, Any] = {}
        if tokens:
            extracted_lines = cls._parse_table_from_tokens(tokens, base_ocr_conf=base_ocr_conf, out_flags=table_flags)
            if table_flags.get("unfamiliar_layout"):
                doc_extra_fields["unfamiliar_layout"] = True
                doc_extra_fields["needs_review"] = True
        if not extracted_lines and not table_flags.get("unfamiliar_layout"):
            extracted_lines = cls._parse_table_lines(lines, base_ocr_conf=base_ocr_conf)

        # 7. Financial Totals (supports 1-4 decimal places, comma/dot decimal, LTR + RTL, excludes table headers)
        amt_pat = r"([0-9Oo]+(?:[.,][0-9Oo]+)*)"

        def _extract_amt(
            label_regex: str,
            field_key: str,
            bonus: float,
            rtl_regex: Optional[str] = None,
            source_text: str = non_table_header_norm,
        ) -> Optional[Decimal]:
            m = re.search(
                rf"(?:{label_regex})\s*[:\-]?\s*(?:EGP|USD|EUR|SAR|AED|ج[.٠]?\s*م[.٠]?|م\.\.?ج)?\s*{amt_pat}",
                source_text,
                re.IGNORECASE,
            )
            if not m and rtl_regex:
                m = re.search(
                    rf"{amt_pat}(?:\s+\d)?\s+(?:(?:EGP|USD|EUR|SAR|AED|ج[.٠]?\s*م[.٠]?|م\.\.?ج)\s+)?(?:{rtl_regex})",
                    source_text,
                    re.IGNORECASE,
                )
            if m:
                val = clean_amount_str(m.group(1))
                # If matched a tiny single-digit noise token (< 10) while a real amount >= 10 precedes it on the same line, prefer the larger amount
                if val is not None and val < Decimal("10") and rtl_regex:
                    for src_ln in source_text.splitlines():
                        if re.search(rtl_regex, src_ln, re.IGNORECASE):
                            cands = [clean_amount_str(x) for x in re.findall(amt_pat, src_ln)]
                            big = [c for c in cands if c is not None and c >= Decimal("10")]
                            if big:
                                val = big[-1]
                                break
                if val is not None:
                    confidences[field_key] = _score(bonus)
                    return val
            return None

        subtotal = _extract_amt(
            r"Subtotal|Sub[\s\-]*Total|المجموع\s*الفرعي|الاجمالي\s*الفرعي|الصافي\s*قبل\s*الضريبه|الاجمالي\s*قبل\s*(?:الضريبه|الصريبه)",
            "subtotal",
            90.0,
            rtl_regex=r"المجموع\s*الفرعي|الاجمالي\s*الفرعي|الاجمالي\s*قبل\s*(?:الضريبه|الصريبه)",
        )
        discount_total = _extract_amt(
            r"Total\s*Discount|Discount\s*Total|Discount|اجمالي\s*الخصم|الخصم",
            "discount_total",
            85.0,
            rtl_regex=r"اجمالي\s*الخصم",
        )
        taxable_amount = _extract_amt(
            r"Taxable\s*Amount|المبلغ\s*الخاضع\s*للضريبه|الخاضع\s*للضريبه",
            "taxable_amount",
            86.0,
        )
        tax_amount = _extract_amt(
            r"VAT\s*(?:\(\d+%?\))?|Sales\s*Tax|Tax\s*Amount|Tax|(?:ضريبه|صنريبه)\s*القيمه\s*المضافه(?:\s*(?:\d{1,2}\s*%?|\d{1,2}\s+\d{1,2}))?|ضريبه\s*المبيعات|(?<!قبل\s)الضريبه|ض\.?\s*م|م\.?\s*ض",
            "tax_amount",
            88.0,
            rtl_regex=r"(?:ضريبه|صنريبه)\s*القيمه\s*المضافه|(?<!قبل\s)الضريبه",
        )
        additional_charges = _extract_amt(
            r"Additional\s*Charges|Shipping|Delivery\s*Fee|رسوم\s*اضافيه|مصاريف\s*الشحن",
            "additional_charges",
            84.0,
        )
        def _collect_amt_candidates(
            label_regex: str,
            rtl_regex: Optional[str] = None,
            source_text: str = non_table_header_norm,
        ) -> List[Decimal]:
            cands: List[Decimal] = []
            for m in re.finditer(
                rf"(?:{label_regex})\s*[:\-]?\s*(?:EGP|USD|EUR|SAR|AED|ج[.٠]?\s*م[.٠]?|م\.\.?ج)?\s*{amt_pat}",
                source_text,
                re.IGNORECASE,
            ):
                v = clean_amount_str(m.group(1))
                if v is not None:
                    cands.append(v)
            if rtl_regex:
                for m in re.finditer(
                    rf"{amt_pat}(?:\s+\d)?\s+(?:(?:EGP|USD|EUR|SAR|AED|ج[.٠]?\s*م[.٠]?|م\.\.?ج)\s+)?(?:{rtl_regex})",
                    source_text,
                    re.IGNORECASE,
                ):
                    v = clean_amount_str(m.group(1))
                    if v is not None and v >= Decimal("10"):
                        cands.append(v)
            return cands

        total_cands_primary = _collect_amt_candidates(
            r"Grand\s*Total|Total\s*Amount\s*(?:Due|Du|Ue)?|Toal\s*Amount\s*(?:Due|Du|Ue)?|Net\s*Total|Net\s*Payable|Invoice\s*Total|المبلغ\s*الاجمالي|المجموع\s*الكلي|الاجمالي\s*النهائي|اجمالي\s*الطلب|اجمالي\s*الفاتور[هة]?|المطلوب\s*سداده|الصافي\s*المستحق",
            rtl_regex=r"اجمالي\s*الطلب|الطلب\s*اجمالي|اجمالي\s*الفاتور[هة]?|الفاتور[هة]?\s*اجمالي|المبلغ\s*الاجمالي|المجموع\s*الكلي|الاجمالي\s*النهائي|الصافي\s*المستحق",
        )
        total_cands_fallback = _collect_amt_candidates(
            r"(?<!Sub)(?<!Sub\s)(?<!Sub\-)\bTotal\b|الاجمالي|(?<!رقم\s)(?<!رقم\s:\s)الفاتور[هة]",
            rtl_regex=r"الاجمالي|(?<!رقم\s)الفاتور[هة]",
        )
        all_total_cands = total_cands_primary + [c for c in total_cands_fallback if c not in total_cands_primary]
        line_tots = [ln.line_total for ln in extracted_lines if ln.line_total is not None]
        sum_lines = sum(line_tots, Decimal("0")) if line_tots else Decimal("0")

        total_amount: Optional[Decimal] = None
        if all_total_cands:
            if line_tots and sum_lines > 0:
                tx = tax_amount or Decimal("0")
                dt_amt = discount_total or Decimal("0")
                ch = additional_charges or Decimal("0")
                tol = max(Decimal("1.00"), sum_lines * Decimal("0.01"))
                sum_gross = sum(
                    ((ln.quantity * ln.unit_price).quantize(Decimal("0.01")) for ln in extracted_lines if ln.quantity is not None and ln.unit_price is not None),
                    Decimal("0"),
                )
                has_line_disc = extracted_lines and all(ln.quantity is not None and ln.unit_price is not None for ln in extracted_lines) and abs(sum_gross - sum_lines) >= Decimal("0.01")
                computed_grand = (sum_lines + tx + ch).quantize(Decimal("0.01")) if has_line_disc else (sum_lines + tx - dt_amt + ch).quantize(Decimal("0.01"))
                lines_self_consistent = (
                    len(line_tots) == len(extracted_lines)
                    and all(
                        ln.quantity is not None and ln.unit_price is not None and ln.line_total is not None
                        and not (ln.extra_fields or {}).get("arith_error")
                        for ln in extracted_lines
                    )
                )
                matched_tot = next(
                    (
                        c for c in all_total_cands
                        if abs(c - sum_lines) <= tol
                        or abs(c - (sum_lines + tx - dt_amt + ch)) <= tol
                    ),
                    None,
                )
                if matched_tot is not None:
                    total_amount = matched_tot
                    confidences["total_amount"] = _score(95.0)
                else:
                    cand_tot = all_total_cands[0]
                    ratio = (
                        max(cand_tot, computed_grand) / min(cand_tot, computed_grand)
                        if cand_tot > 0 and computed_grand > 0
                        else Decimal("999")
                    )
                    if lines_self_consistent and computed_grand > 0 and (cand_tot <= 0 or ratio > Decimal("2.0")):
                        total_amount = computed_grand
                        confidences["total_amount"] = _score(82.0)
                        doc_extra_fields["needs_review"] = True
                        doc_extra_fields["implausible_header_total_flag"] = {
                            "header_total": str(cand_tot),
                            "computed_total": str(computed_grand),
                            "ratio": float(round(ratio, 2)),
                            "message": (
                                f"Discarded implausible header total ({cand_tot}) in favor of "
                                f"self-consistent computed total ({computed_grand}; ratio {float(round(ratio, 2))}x)."
                            ),
                        }
                    else:
                        total_amount = cand_tot
                        confidences["total_amount"] = _score(80.0)
                        doc_extra_fields["total_amount_unverified"] = True
            else:
                total_amount = all_total_cands[0]
                confidences["total_amount"] = _score(95.0 if all_total_cands[0] in total_cands_primary else 90.0)
        if tax_amount is not None and tax_amount >= Decimal("1000") and total_amount is not None and tax_amount == total_amount:
            tax_amount = None
        # Fragment resolution on tax_amount line (e.g. "80 226." -> 226.80) when subtotal & total_amount are known
        if subtotal is not None and total_amount is not None and total_amount > subtotal:
            expected_tax = (total_amount - subtotal).quantize(Decimal("0.01"))
            if tax_amount is None or abs(tax_amount - expected_tax) > Decimal("1.00"):
                for src_ln in non_table_header_norm.splitlines():
                    if re.search(r"(?:ضريبه|صنريبه)\s*القيمه\s*المضافه|VAT|Tax", src_ln, re.IGNORECASE):
                        # Collect numeric fragment segments on this line and test candidates
                        frag_matches = re.findall(r"\d+(?:[.,]\d+)?(?:\s+[.,]?\d+[.,]?)*", src_ln)
                        for fm in frag_matches:
                            for _, cand_d in generate_numeric_candidates(fm):
                                if abs(cand_d - expected_tax) <= Decimal("0.50"):
                                    tax_amount = cand_d
                                    confidences["tax_amount"] = _score(90.0)
                                    break
                            if tax_amount is not None and abs(tax_amount - expected_tax) <= Decimal("0.50"):
                                break
        amount_paid = _extract_amt(
            r"Amount\s*Paid|Paid\s*Amount|المدفوع|المبلغ\s*المدفوع",
            "amount_paid",
            85.0,
        )
        remaining_balance = _extract_amt(
            r"Remaining\s*Balance|Balance\s*Due|المتبقي|الرصيد\s*المتبقي",
            "remaining_balance",
            85.0,
        )

        # 7B. Account Statement Balances (same-line only, never crosses newlines)
        def _extract_account_bal(label_pat: str, key: str) -> Optional[Decimal]:
            signed_amt_pat = r"(-?\s*[0-9Oo]+(?:[.,][0-9Oo]+)*)"
            for src_line in non_table_header_norm.splitlines():
                m_ltr = re.search(
                    rf"(?:{label_pat})(?:[ \t]*\([^)]+\))?[ \t]*:?[ \t]*{signed_amt_pat}",
                    src_line,
                    re.IGNORECASE,
                )
                if m_ltr:
                    raw_s = m_ltr.group(1)
                    val = clean_amount_str(raw_s)
                    if val is not None:
                        if "." not in raw_s and "," not in raw_s and abs(val) >= Decimal("100000"):
                            doc_extra_fields[f"raw_{key}"] = raw_s
                            doc_extra_fields[f"{key}_warning"] = (
                                f"{key} raw value '{raw_s}' has no decimal separator and is unusually large; requires manual confirmation."
                            )
                            return None
                        confidences[key] = _score(88.0)
                        return val
                m_rtl = re.search(
                    rf"(?:\b(\d{{2}})[ \t]+(\d{{3,}})\b|{signed_amt_pat})[ \t]+(?:{label_pat})(?:[ \t]*\([^)]+\))?",
                    src_line,
                    re.IGNORECASE,
                )
                if m_rtl:
                    if m_rtl.group(1) and m_rtl.group(2):
                        raw_s = f"{m_rtl.group(2)}.{m_rtl.group(1)}"
                        val = clean_amount_str(raw_s)
                    else:
                        raw_s = m_rtl.group(3)
                        val = clean_amount_str(raw_s)
                    if val is not None:
                        if "." not in raw_s and "," not in raw_s and abs(val) >= Decimal("100000"):
                            doc_extra_fields[f"raw_{key}"] = raw_s
                            doc_extra_fields[f"{key}_warning"] = (
                                f"{key} raw value '{raw_s}' has no decimal separator and is unusually large; requires manual confirmation."
                            )
                            return None
                        confidences[key] = _score(86.0)
                        return val
            return None

        direct_previous_balance = _extract_account_bal(
            r"Previous\s*(?:Account\s*)?Balance|(?:الحساب\s*)?السابق(?:\s*(?:دائن|مدين))?",
            "previous_account_balance",
        )
        prev_side_m = re.search(r"الحساب\s*السابق[^\n\r]*(دائن|مدين)|(دائن|مدين)[^\n\r]*الحساب\s*السابق", non_table_header_norm)
        if prev_side_m:
            doc_extra_fields["previous_account_balance_side"] = prev_side_m.group(1) or prev_side_m.group(2)
        elif re.search(r"الحساب\s*السابق[^\n\r]*دان\d", non_table_header_norm):
            doc_extra_fields["previous_account_balance_side"] = "دائن"
        current_account_balance = _extract_account_bal(
            r"Current\s*(?:Account\s*)?Balance|الحساب\s*الحالي|اجمال[يى]\s*الحساب",
            "current_account_balance",
        )
        prev_side = doc_extra_fields.get("previous_account_balance_side")
        derived_prev: Optional[Decimal] = None
        if (
            current_account_balance is not None
            and total_amount is not None
            and prev_side != "مدين"
            and current_account_balance >= total_amount
        ):
            derived_prev = (current_account_balance - total_amount).quantize(Decimal("0.01"))
            doc_extra_fields["previous_account_balance_derived_value"] = str(derived_prev)

        if direct_previous_balance is not None:
            # Never overwrite a directly extracted OCR value with a derived value
            previous_account_balance = direct_previous_balance
            doc_extra_fields["previous_account_balance_derived"] = False
            doc_extra_fields["previous_account_balance_raw_ocr"] = str(direct_previous_balance)
            if derived_prev is not None and abs(direct_previous_balance - derived_prev) > Decimal("0.05"):
                doc_extra_fields["previous_account_balance_discrepancy"] = (
                    f"derived previous_account_balance ({derived_prev}) disagrees with direct OCR read ({direct_previous_balance})"
                )
        elif derived_prev is not None:
            previous_account_balance = derived_prev
            doc_extra_fields["previous_account_balance_derived"] = True
            doc_extra_fields["previous_account_balance_raw_ocr"] = None
            confidences["previous_account_balance"] = round(
                min(
                    confidences.get("current_account_balance", 85.0),
                    confidences.get("total_amount", 85.0),
                ),
                2,
            )
        else:
            previous_account_balance = None

        doc_extra_fields["field_provenance"] = {
            "total_amount": {
                "raw_ocr_value": str(total_amount) if total_amount is not None else None,
                "source": "read" if total_amount is not None else "missing",
                "confidence": confidences.get("total_amount"),
            },
            "previous_account_balance": {
                "raw_ocr_value": str(direct_previous_balance) if direct_previous_balance is not None else None,
                "derived_value": str(derived_prev) if derived_prev is not None else None,
                "source": (
                    "read"
                    if direct_previous_balance is not None
                    else ("derived" if derived_prev is not None else "missing")
                ),
                "confidence": confidences.get("previous_account_balance"),
            },
            "current_account_balance": {
                "raw_ocr_value": str(current_account_balance) if current_account_balance is not None else None,
                "source": "read" if current_account_balance is not None else "missing",
                "confidence": confidences.get("current_account_balance"),
            },
        }

        # 8. Currency (never let a stray '$' inside an alphanumeric code like '21-$9-R1' override EGP)
        from app.services.ocr_patches import EGP_EVIDENCE

        currency = "EGP"
        has_egp_evidence = bool(EGP_EVIDENCE.search(normalized))
        if not has_egp_evidence and re.search(r"\bUSD\b|(?:^|\s)\$\s*\d+(?:[.,]\d+)?(?:\s|$)", normalized):
            currency = "USD"
        elif re.search(r"\bEUR\b|€", normalized):
            currency = "EUR"
        elif re.search(r"\bSAR\b|ريال", normalized):
            currency = "SAR"
        elif re.search(r"\bAED\b|درهم", normalized):
            currency = "AED"
        elif re.search(r"\bGBP\b|£", normalized):
            currency = "GBP"

        # 9. Line Items were extracted in step 6B above

        # 10. Invoice-level arithmetic validation & honest weakest-link confidence
        from app.core.config import settings
        from app.services.invoice_validator import apply_validation

        result = ExtractedInvoiceData(
            raw_text=raw_text,
            order_number=order_number,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=inv_date,
            employee_name=employee_name,
            whatsapp=whatsapp,
            customer_name=buyer_name,
            previous_account_balance=previous_account_balance,
            current_account_balance=current_account_balance,
            invoice_number=inv_num,
            invoice_date=inv_date,
            due_date=due_date,
            seller_name=seller_name,
            seller_tax_id=seller_tax_id,
            buyer_name=buyer_name,
            buyer_tax_id=buyer_tax_id,
            currency=currency,
            payment_terms=payment_terms,
            purchase_order_ref=po_ref,
            subtotal=subtotal,
            discount_total=discount_total,
            taxable_amount=taxable_amount,
            tax_amount=tax_amount,
            additional_charges=additional_charges,
            total_amount=total_amount,
            amount_paid=amount_paid,
            remaining_balance=remaining_balance,
            lines=extracted_lines,
            field_confidences=confidences,
            overall_confidence=Decimal(str(base_ocr_conf)),
            extra_fields=doc_extra_fields,
        )
        validated = apply_validation(
            result,
            review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD,
        )
        if doc_extra_fields.get("previous_account_balance_discrepancy"):
            validated.validation_warnings.append(doc_extra_fields["previous_account_balance_discrepancy"])
        if doc_extra_fields.get("unfamiliar_layout"):
            validated.extra_fields["unfamiliar_layout"] = True
            validated.extra_fields["needs_review"] = True
            unfam_msg = "unfamiliar layout: header band yielded fewer than three recognised column roles"
            if unfam_msg not in validated.validation_warnings:
                validated.validation_warnings.append(unfam_msg)
        return validated

    @staticmethod
    def _slice_line_span(raw_line: str, matched_norm: str) -> str:
        """
        Recovers clean substring from raw_line corresponding to matched_norm,
        or returns matched_norm cleaned of leading/trailing punctuation.
        """
        cand = matched_norm.strip(" :-\t\r\n")
        if not raw_line or not cand:
            return cand
        raw_clean = raw_line.strip()
        norm_full = _arabic_label_normalize(raw_clean)
        pos = norm_full.find(cand)
        if pos >= 0 and len(norm_full) == len(raw_clean):
            return raw_clean[pos : pos + len(cand)].strip(" :-\t\r\n")
        # Word-aligned fallback when label replacements earlier/later in the line differ by 1 char
        raw_words = raw_clean.split()
        norm_words = norm_full.split()
        cand_words = cand.split()
        if cand_words and len(raw_words) == len(norm_words):
            k = len(cand_words)
            for idx in range(0, len(norm_words) - k + 1):
                if norm_words[idx : idx + k] == cand_words:
                    return " ".join(raw_words[idx : idx + k]).strip(" :-\t\r\n")
        return cand

    @classmethod
    def _clean_seller_and_terms(cls, raw_val: str) -> Tuple[Optional[str], Optional[str]]:
        """Separates inline parenthetical payment terms (e.g. '( تحصيل يوم 21') from supplier name."""
        val = cls._clean_party_name(raw_val) or ""
        if not val:
            return None, None
        terms: Optional[str] = None
        m_terms = re.search(
            r"(?:(?:^|\s)م\s*[\)\(]\s*|[\(\[]\s*)?((?:تحصيل|تعصبل|سداد|شروط|net)\s*(?:يوم\s*)?(?:\d{1,3}\b)?)",
            val,
            re.IGNORECASE,
        )
        if m_terms:
            terms = m_terms.group(1).strip(" ()[]")
            val = (val[: m_terms.start()] + " " + val[m_terms.end() :]).strip(" ()[]-:")
            val = re.sub(r"\s+", " ", val).strip(" ()[]-:")
        return (val[:255] if val else None), terms

    @staticmethod
    def _clean_party_name(raw_val: str) -> Optional[str]:
        val = raw_val.strip(" :-\t\r\n.")
        # Strip embedded time patterns (e.g. "9.51:21", "09:51:21 ص") and print/clerk labels
        val = re.sub(r"\b(?:[01]?\d|2[0-3])[.:][0-5]\d(?::[0-5]\d)?\s*(?:AM|PM|ص|م)?\b", " ", val, flags=re.IGNORECASE)
        val = re.sub(r"\b(?:كتابه|طباعه|الكاتب)\b", " ", val, flags=re.IGNORECASE)
        # Strip embedded 5+ digit invoice/order numbers swallowed into party name
        val = re.sub(r"\b\d{5,}\b", " ", val)
        # Strip stray commercial-register tokens (CR / R) and trailing single-digit/time-suffix OCR noise
        val = re.sub(r"\s+", " ", val).strip(" :-\t\r\n.")
        val = re.sub(r"^(?:CR|R)\s+", "", val, flags=re.IGNORECASE)
        val = re.sub(r"\s+(?:CR|R|ص|م)$", "", val, flags=re.IGNORECASE)
        val = re.sub(r"\s+\d$", "", val)
        # Cut off if another label or commercial-register / license token starts on the same line
        val = re.split(
            r"\s{2,}(?:Invoice|Date|Tax|VAT|TRN|CR|License|Reg|Buyer|Customer|رقم|تاريخ|الرقم|العميل|العنوان|الموظف|واتس|هاتف|تليفون|موبايل)|\s+(?:س\.?\s*ت|ست|رخصه|ب\.?\s*ض|السجل\s*التجاري|البطاقه\s*الضريبيه|رقم\s*الترخيص|ترخيص)\b",
            val,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        val = re.sub(r"\s+", " ", val).strip(" :-\t\r\n.")
        return val[:255] if val else None

    @staticmethod
    def _classify_col_header(text: str) -> Optional[str]:
        """Classifies an OCR table header cell into a canonical column role."""
        low = _arabic_label_normalize(text).strip().lower()
        if not low:
            return None
        if any(k in low for k in ("سعر الجمهور", "سعر الوحده", "سعر البيع", "سعر الصنف", "ثمن الوحده", "السعر", "سعر", "unit price", "price")):
            return "price"
        if any(k in low for k in ("الصنف", "الاصناف", "اسم الصنف", "اسم المنتج", "البيان", "الوصف", "description", "product name", "item")):
            return "item"
        if any(k in low for k in ("الموقع", "موقع", "location", "bin", "rack")):
            return "location"
        if any(k in low for k in ("الشركه", "شركه", "company", "vendor")):
            return "company"
        if any(k in low for k in ("الكميه", "كميه", "الكميه المطلوبه", "العدد", "عدد", "qty", "quantity")):
            return "qty"
        if any(k in low for k in ("الخصم", "خصم", "نسبه الخصم", "discount", "disc")) or low in {"خص", "الخص"}:
            return "discount"
        if any(k in low for k in ("الضريبه", "ضريبه", "tax", "vat")):
            return "tax"
        if any(k in low for k in ("اجمالي الصنف", "اجمالي السطر", "الصافي بعد الخصم", "الاجمالي", "اجمالي", "القيمه", "الصافي", "line total", "total", "amount")):
            return "total"
        if any(k in low for k in ("التشغيله", "الصلاحيه", "التسجيل", "الباتش", "batch", "expiry", "exp", "registration", "reg. no")):
            return "batch_expiry"
        if low in {"م", "#", "no", "no.", "sr"}:
            return "row_index"
        return None

    @classmethod
    def _parse_table_from_tokens(
        cls,
        tokens: List[OCRToken],
        base_ocr_conf: float = 80.0,
        out_flags: Optional[Dict[str, Any]] = None,
    ) -> List[ExtractedLineItem]:
        """
        Coordinate-aware table parser using actual detected column header X-coordinates.
        Never assumes LTR vs RTL column ordering without header coordinate evidence.
        Splits merged cell tokens (e.g. '25.000^ 360.000') across adjacent column boundaries.
        """
        if not tokens:
            return []

        from app.core.config import settings
        if settings.OCR_TABLE_PARSER == "new":
            from app.services.invoice_ocr.table_understanding import (
                extract_table_rows,
                parse_compound_quantity,
            )
            tu_res = extract_table_rows(tokens)
            if tu_res.column_bounds and out_flags is not None:
                out_flags["table_column_bounds"] = {r: [lb, rb] for r, lb, rb in tu_res.column_bounds}
            if tu_res.unfamiliar_layout:
                if out_flags is not None:
                    out_flags["unfamiliar_layout"] = True
                    out_flags["table_warnings"] = list(tu_res.warnings or [])
                return []
            if tu_res.rows:
                # Per-cell recogniser split by column role: numeric columns use lang="en"
                paddle_png = _ctx().get("paddle_rgb_png")
                if paddle_png and settings.OCR_ENGINE in ("paddle", "hybrid"):
                    numeric_roles = {"qty", "unit_price", "public_price", "total", "discount"}
                    crop_targets: List[Tuple[Any, str, Any]] = []
                    crop_boxes: List[List[float]] = []
                    for r in tu_res.rows:
                        for role in numeric_roles:
                            for cell in r.cells.get(role, []):
                                if cell.bbox and len(cell.bbox) == 4:
                                    crop_targets.append((r, role, cell))
                                    crop_boxes.append([float(v) for v in cell.bbox])
                    if crop_boxes:
                        try:
                            from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter
                            from app.services.invoice_ocr.table_understanding import _norm_digits
                            en_results = PaddleWorkerAdapter.recognize_crops(paddle_png, crop_boxes, lang="en")
                            for (_, _, cell), en_res in zip(crop_targets, en_results):
                                en_txt = str(en_res.get("text") or "").strip()
                                en_conf = float(en_res.get("conf") or 0.0)
                                if en_txt and en_conf >= 0.50 and re.search(r"\d", en_txt):
                                    cell.original_text = en_txt
                                    cell.normalized_text = _norm_digits(en_txt).strip()
                                    cell.confidence = round(en_conf * 100.0, 2)
                                    cell.assigned_by = f"{cell.assigned_by}+en_rec"
                        except Exception as exc:
                            logger.warning("Role-based EN crop recognition failed, keeping primary: %s", exc)

                mapped: List[ExtractedLineItem] = []
                for r in tu_res.rows:
                    desc = r.joined_text("item") or ""
                    if not desc:
                        continue
                    qty_raw = r.joined_text("qty")
                    paid_q, bonus_q = parse_compound_quantity(qty_raw)
                    from app.services.invoice_validator import MAX_LINE_QUANTITY
                    qty_out_of_range = False
                    raw_qty_oob: Optional[str] = None
                    if paid_q is not None and (paid_q <= 0 or paid_q > MAX_LINE_QUANTITY):
                        qty_out_of_range = True
                        raw_qty_oob = str(paid_q)
                        paid_q = None
                        r.needs_review = True
                        r.cell_warnings["qty"] = f"quantity '{raw_qty_oob}' is out of domain bounds [1, {MAX_LINE_QUANTITY}]"
                    price_raw = r.joined_text("unit_price")
                    # Strip any date-like token (e.g. "101/2027") that bled into unit_price from adjacent expiry column
                    extra_expiry_tokens: List[str] = []
                    if price_raw:
                        kept_p: List[str] = []
                        for p_tok in re.split(r"\s+", price_raw.strip()):
                            if re.match(r"^\d{1,3}/\d{2,4}$", p_tok):
                                extra_expiry_tokens.append(p_tok)
                            else:
                                kept_p.append(p_tok)
                        price_raw = " ".join(kept_p) if kept_p else None
                    pub_raw = r.joined_text("public_price")
                    disc_raw = r.joined_text("discount")
                    tot_raw = r.joined_text("total")

                    def _split_num_pieces(raw_s: Optional[str]) -> List[str]:
                        if not raw_s:
                            return []
                        return [p for p in re.split(r"\s+", raw_s.strip()) if p]

                    def _try_single_or_split(raw_s: Optional[str]) -> Tuple[Optional[Decimal], Optional[Decimal], List[str]]:
                        pieces = _split_num_pieces(raw_s)
                        if not pieces:
                            return None, None, []
                        if len(pieces) == 1:
                            return clean_amount_str(pieces[0]), None, pieces
                        # Two adjacent numeric tokens like "1031" "40" -> candidate decimal 1031.40
                        if len(pieces) == 2 and re.match(r"^\d+$", pieces[0].replace(",", "")) and re.match(r"^\d{1,3}$", pieces[1]):
                            merged = clean_amount_str(f"{pieces[0]}.{pieces[1]}")
                            return clean_amount_str(pieces[0]), merged, pieces
                        # Never concatenate two separate numbers (e.g. "25.000 360.000" -> 25000360000)
                        return None, None, pieces

                    price_val, price_merged, price_pieces = _try_single_or_split(price_raw)
                    pub_val = clean_amount_str(pub_raw) if pub_raw else None
                    tot_val, tot_merged, tot_pieces = _try_single_or_split(tot_raw)

                    disc_val: Optional[Decimal] = None
                    disc_type: Optional[str] = None
                    disc_pct: Optional[Decimal] = None
                    if disc_raw:
                        disc_clean = disc_raw.replace("^", "").strip()
                        if "%" in disc_clean:
                            disc_pct = clean_amount_str(disc_clean.replace("%", ""))
                            disc_val = disc_pct
                            disc_type = "percentage"
                        else:
                            disc_val = clean_amount_str(disc_clean)
                            disc_type = "fixed" if disc_val and disc_val > 0 else None

                    # Addendum 4: Accept merged split-decimal ONLY if line arithmetic reconciles
                    raw_numeric_pieces: Dict[str, List[str]] = {}
                    def _arith_err(q: Optional[Decimal], p: Optional[Decimal], d: Optional[Decimal], dt: Optional[str], t: Optional[Decimal]) -> Optional[Decimal]:
                        if q is None or p is None or t is None or q <= 0 or p <= 0 or t <= 0:
                            return None
                        g = q * p
                        if d is None or d == 0:
                            return abs(g - t)
                        if dt == "percentage":
                            return abs(g * (Decimal("1") - d / Decimal("100")) - t)
                        return min(abs(g - d - t), abs(g * (Decimal("1") - d / Decimal("100")) - t))

                    def _arith_ok(q: Optional[Decimal], p: Optional[Decimal], d: Optional[Decimal], dt: Optional[str], t: Optional[Decimal]) -> bool:
                        err = _arith_err(q, p, d, dt, t)
                        return err is not None and err <= Decimal("2.0")

                    if tot_merged is not None:
                        err_single = _arith_err(paid_q, price_val, disc_val, disc_type, tot_val)
                        err_merged = _arith_err(paid_q, price_val, disc_val, disc_type, tot_merged)
                        if err_merged is not None and err_merged <= Decimal("2.0") and (err_single is None or err_merged < err_single):
                            tot_val = tot_merged
                        elif err_single is not None and err_single <= Decimal("2.0"):
                            pass
                        else:
                            raw_numeric_pieces["total"] = tot_pieces
                            r.cell_warnings["total"] = f"Split numeric tokens {tot_pieces} do not reconcile"
                            r.needs_review = True
                    if price_merged is not None:
                        err_single_p = _arith_err(paid_q, price_val, disc_val, disc_type, tot_val)
                        err_merged_p = _arith_err(paid_q, price_merged, disc_val, disc_type, tot_val)
                        if err_merged_p is not None and err_merged_p <= Decimal("2.0") and (err_single_p is None or err_merged_p < err_single_p):
                            price_val = price_merged
                        elif err_single_p is not None and err_single_p <= Decimal("2.0"):
                            pass
                        else:
                            raw_numeric_pieces["unit_price"] = price_pieces
                            r.cell_warnings["unit_price"] = f"Split numeric tokens {price_pieces} do not reconcile"
                            r.needs_review = True
                    # Disambiguate numeric discount without '%' (fixed vs percentage) using line arithmetic
                    if (
                        disc_val is not None
                        and disc_type == "fixed"
                        and disc_pct is None
                        and Decimal("0") < disc_val <= Decimal("100")
                        and paid_q and price_val and tot_val and paid_q > 0 and price_val > 0 and tot_val > 0
                    ):
                        gross_d = paid_q * price_val
                        pct_err = abs(gross_d * (Decimal("1") - disc_val / Decimal("100")) - tot_val)
                        fix_err = abs(gross_d - disc_val - tot_val)
                        if pct_err <= Decimal("2.0") and pct_err < fix_err:
                            disc_type = "percentage"
                            disc_pct = disc_val
                    # Compute monetary discount amount for percentage discounts when line arithmetic is complete
                    disc_amt_val = disc_val
                    if disc_type == "percentage" and disc_pct is not None and paid_q and price_val and tot_val:
                        sub_calc = (paid_q * price_val).quantize(Decimal("0.01"))
                        if sub_calc >= tot_val:
                            disc_amt_val = (sub_calc - tot_val).quantize(Decimal("0.01"))
                    # Public-price rule corrected by arithmetic: if unit_price is absent and public_price reconciles, use it
                    price_source: Optional[str] = None
                    if price_val is None and pub_val is not None:
                        if _arith_ok(paid_q, pub_val, disc_val, disc_type, tot_val):
                            price_val = pub_val
                            price_source = "public_price_reconciled"
                        elif not any(col[0] == "unit_price" for col in tu_res.column_bounds):
                            price_val = pub_val
                            price_source = "public_price"

                    loc_str = r.joined_text("location")
                    batch_no: Optional[str] = None
                    expiry_dt: Optional[date] = None
                    expiry_year_inferred = False
                    raw_expiry_text: Optional[str] = None
                    be_raw = r.joined_text("batch_expiry")
                    if be_raw:
                        date_like_pat = re.compile(r"^\d{1,4}[/\-.]\d{1,2}(?:[/\-.]\d{1,4})?$")
                        for part in be_raw.split():
                            dt = cls._parse_date_safe(part)
                            if dt:
                                expiry_dt = dt
                            elif date_like_pat.match(part):
                                comp_dt, inf_y = cls._complete_partial_date(part, is_expiry=True)
                                if comp_dt is not None:
                                    expiry_dt = comp_dt
                                    expiry_year_inferred = inf_y
                                    raw_expiry_text = part
                                    r.cell_warnings["batch_expiry"] = "expiry year inferred"
                                    r.needs_review = True
                                else:
                                    # Never write a truncated/invalid date to batch_number
                                    raw_expiry_text = part
                                    r.cell_warnings["batch_expiry"] = "expiry unreadable"
                                    r.needs_review = True
                            elif re.match(r"^[A-Za-z0-9\-]{2,30}$", part) and part != loc_str:
                                batch_no = part[:100]
                        if expiry_dt is None and raw_expiry_text is None and any(
                            k in (c.header_text or "").lower()
                            for c in r.cells.get("batch_expiry", [])
                            for k in ("exp", "صلاح")
                        ):
                            r.cell_warnings["batch_expiry"] = "expiry unreadable"
                            r.needs_review = True
                            if "expiry" not in r.missing_cells:
                                r.missing_cells.append("expiry")
                    raw_row_parts = [c.original_text for cl in r.cells.values() for c in cl if c.original_text]
                    raw_num_strs = {
                        k: v for k, v in {
                            "quantity": qty_raw,
                            "unit_price": price_raw or pub_raw,
                            "discount": disc_raw,
                            "line_total": tot_raw,
                        }.items() if v
                    }
                    item_extra: Dict[str, Any] = {
                        "table_parser": "new",
                        "raw_row_text": " ".join(raw_row_parts)[:500],
                    }
                    if raw_num_strs:
                        item_extra["raw_numeric_strings"] = raw_num_strs
                    if raw_expiry_text is not None:
                        item_extra["raw_expiry_text"] = raw_expiry_text
                    if expiry_year_inferred:
                        item_extra["expiry_date_year_inferred"] = True
                    if raw_numeric_pieces:
                        item_extra["raw_numeric_pieces"] = raw_numeric_pieces
                    if bonus_q is not None:
                        item_extra["paid_quantity"] = str(paid_q)
                        item_extra["bonus_quantity"] = str(bonus_q)
                        item_extra["raw_quantity"] = qty_raw
                    if qty_out_of_range:
                        item_extra["quantity_out_of_range"] = True
                        item_extra["raw_quantity"] = raw_qty_oob
                        item_extra["needs_review"] = True
                    if pub_val is not None:
                        item_extra["public_price"] = str(pub_val)
                    if price_source is not None:
                        item_extra["price_source"] = price_source
                        item_extra["price_basis"] = "public_price"
                    elif price_val is not None:
                        item_extra["price_basis"] = "unit_price"
                    if tu_res.warnings:
                        item_extra["table_warnings"] = list(tu_res.warnings)
                    if r.missing_cells:
                        item_extra["missing_cells"] = list(r.missing_cells)
                    if r.cell_warnings:
                        item_extra["cell_warnings"] = dict(r.cell_warnings)
                    if r.needs_review:
                        item_extra["needs_review"] = True
                    item_extra["cell_assignments"] = {
                        role: [
                            {
                                "text": c.original_text,
                                "bbox": c.bbox,
                                "header_text": c.header_text,
                                "band_interval": c.band_interval,
                                "assigned_by": c.assigned_by,
                                "confidence": c.confidence,
                                "validation_status": c.validation_status,
                            }
                            for c in cl
                        ]
                        for role, cl in r.cells.items()
                    }
                    confs = [c.confidence for cl in r.cells.values() for c in cl if c.confidence > 0]
                    line_conf = round(sum(confs) / len(confs), 2) if confs else base_ocr_conf
                    mapped.append(
                        ExtractedLineItem(
                            line_number=r.row_index,
                            description=desc,
                            product_name=desc,
                            quantity=paid_q,
                            unit_price=price_val,
                            discount=disc_amt_val,
                            discount_percent=disc_pct,
                            discount_value=disc_val,
                            discount_type=disc_type,
                            line_subtotal=(paid_q * price_val).quantize(Decimal("0.01")) if (paid_q and price_val) else None,
                            line_total=tot_val,
                            batch_number=batch_no,
                            expiry_date=expiry_dt,
                            location=loc_str[:100] if loc_str else None,
                            confidence=line_conf,
                            extra_fields=item_extra,
                        )
                    )
                if mapped and tu_res.column_bounds:
                    n_tok_pages = len({t.page for t in tokens})
                    n_row_pages = len({c.page for r in tu_res.rows for cl in r.cells.values() for c in cl})
                    if not (
                        n_tok_pages > 1
                        and n_row_pages < n_tok_pages
                        and any("header unreadable" in w for w in (tu_res.warnings or []))
                    ):
                        # Cross-row batch format consistency: if other rows have [A-Z]\d{4,} and a row has pure digits of same length, flag it
                        prefixed_lens = {
                            len(it.batch_number)
                            for it in mapped
                            if it.batch_number and re.match(r"^[A-Za-z]\d{4,}$", it.batch_number)
                        }
                        if prefixed_lens:
                            for it in mapped:
                                if it.batch_number and it.batch_number.isdigit() and len(it.batch_number) in prefixed_lens:
                                    ef = it.extra_fields or {}
                                    cw = dict(ef.get("cell_warnings") or {})
                                    cw["batch_number"] = "batch format differs from other rows (possible dropped/misread letter prefix)"
                                    ef["cell_warnings"] = cw
                                    ef["needs_review"] = True
                                    it.extra_fields = ef
                        return mapped

        items: List[ExtractedLineItem] = []
        line_num = 1
        num_like = re.compile(r"^\d+(?:,\d{3})*(?:\.\d{1,4})?%?(?:\+\d+)?$")
        has_ar = re.compile(r"[\u0600-\u06FF]")
        summary_stop_keywords = (
            "subtotal", "sub total", "grand total", "total amount", "tax amount",
            "amount paid", "balance", "payment terms",
            "اجمالي الطلب", "الطلب اجمالي", "اجمالي اصناف", "اجمالي اصنان", "اجمالي الاصناف",
            "اجمالي الفاتوره", "اجمالي الفاتور", "الفاتوره اجمالي", "الاصناف عدد", "عدد الاصناف",
            "الحساب السابق", "الحساب الحالي", "المجموع الفرعي", "الاجمالي النهائي",
            "المبلغ الاجمالي", "المجموع الكلي", "لا يعتد", "بختم الشركه",
            "ضريبه القيمه", "ض مبيعات", "ض مببعات", "ض نجاريه", "ض تجاريه", "ضريبه المبيعات", "المدفوع", "المتبقي",
            "ضبه الشاحنه", "الشاحنه جافه", "البالتات سليمه", "الكميات مطابقه", "الصلاحيات مطابقه", "التشغيلات مطابقه",
            "مسئول المشتريات", "مسئول الاستلام", "تاريخ الاصدار", "شروط التوريد", "روائح كريهه",
        )

        # Group tokens page by page into horizontal bands
        pages = sorted({t.page for t in tokens})
        for page_num in pages:
            page_toks = [t for t in tokens if t.page == page_num and t.text.strip()]
            if not page_toks:
                continue
            heights = [max(8.0, t.y_max - t.y_min) for t in page_toks]
            median_h = float(np.median(heights)) if heights else 20.0
            band_tol = max(12.0, median_h * 0.72)

            page_toks.sort(key=lambda t: (t.y_mid, t.x_min))
            bands: List[Tuple[float, List[OCRToken]]] = []
            curr: List[OCRToken] = []
            curr_y: Optional[float] = None
            for t in page_toks:
                if curr_y is None or abs(t.y_mid - curr_y) <= band_tol:
                    curr.append(t)
                    curr_y = t.y_mid if curr_y is None else (curr_y * 0.7 + t.y_mid * 0.3)
                else:
                    bands.append((curr_y, sorted(curr, key=lambda x: x.x_min)))
                    curr = [t]
                    curr_y = t.y_mid
            if curr and curr_y is not None:
                bands.append((curr_y, sorted(curr, key=lambda x: x.x_min)))

            active_cols: List[Tuple[str, float, float, float]] = []  # (role, x_min, x_max, x_mid)
            col_bounds: List[Tuple[str, float, float]] = []

            for _, band_toks in bands:
                # Check if this band is a table header row
                detected_cols: List[Tuple[str, float, float, float]] = []
                for t in band_toks:
                    role = cls._classify_col_header(t.text)
                    if role:
                        detected_cols.append((role, t.x_min, t.x_max, (t.x_min + t.x_max) / 2.0))

                core_roles = {r for r, _, _, _ in detected_cols if r in {"item", "qty", "price", "discount", "tax", "total"}}
                if len(core_roles) >= 2:
                    # Deduplicate same role keeping earliest/cleanest, sort left-to-right by x_mid
                    active_cols = sorted(detected_cols, key=lambda c: c[3])
                    col_bounds = []
                    for i, (role, _, _, cx) in enumerate(active_cols):
                        left_b = -1e9 if i == 0 else (active_cols[i - 1][3] + cx) / 2.0
                        right_b = 1e9 if i == len(active_cols) - 1 else (cx + active_cols[i + 1][3]) / 2.0
                        col_bounds.append((role, left_b, right_b))
                    continue

                if not active_cols:
                    continue

                # Check summary stop
                band_norm = _arabic_label_normalize(" ".join(t.text for t in band_toks)).lower()
                if any(k in band_norm for k in summary_stop_keywords):
                    active_cols = []
                    col_bounds = []
                    continue

                # Expand wide merged numeric cells (e.g. "25.000^ 360.000" or "25.000/360.000") across sub-parts
                expanded_toks: List[OCRToken] = []
                for t in band_toks:
                    cleaned_t = _clean_merged_numeric_seps(normalize_text_numerals(t.text)).strip()
                    cleaned_t = re.sub(r"(?<=\d\.\d{2})\/(?=\d)", " ", cleaned_t)
                    parts = [p for p in cleaned_t.split() if p]
                    if (
                        len(parts) >= 2
                        and sum(1 for p in parts if num_like.match(p)) >= 2
                    ):
                        width = max(1.0, t.x_max - t.x_min)
                        step = width / float(len(parts))
                        for pi, part in enumerate(parts):
                            sx0 = t.x_min + pi * step
                            sx1 = t.x_min + (pi + 1) * step
                            expanded_toks.append(
                                OCRToken(
                                    text=part,
                                    x_min=sx0,
                                    x_max=sx1,
                                    y_min=t.y_min,
                                    y_max=t.y_max,
                                    y_mid=t.y_mid,
                                    conf=t.conf,
                                    page=t.page,
                                )
                            )
                    else:
                        expanded_toks.append(t)

                # Assign every token to its matching column header X interval
                col_cells: Dict[str, List[OCRToken]] = {}
                for t in expanded_toks:
                    tx_mid = (t.x_min + t.x_max) / 2.0
                    assigned_role = active_cols[0][0]
                    for role, lb, rb in col_bounds:
                        if lb <= tx_mid < rb:
                            assigned_role = role
                            break
                    col_cells.setdefault(assigned_role, []).append(t)

                # Build description in reading order (RTL for Arabic tokens, LTR for English)
                item_toks = col_cells.get("item", [])
                raw_row_text = " ".join(t.text for t in band_toks).strip()
                if item_toks:
                    ar_count = sum(1 for t in item_toks if has_ar.search(t.text))
                    ordered_item_toks = (
                        sorted(item_toks, key=lambda x: x.x_min, reverse=True)
                        if ar_count >= len(item_toks) / 2.0
                        else sorted(item_toks, key=lambda x: x.x_min)
                    )
                    desc_text = " ".join(t.text for t in ordered_item_toks).strip()
                else:
                    desc_text = ""

                if not desc_text or not re.search(r"[A-Za-z\u0600-\u06FF]", desc_text):
                    # Ignore non-item separator/border noise
                    continue

                def _first_numeric_text(role_name: str) -> Optional[str]:
                    for tok in col_cells.get(role_name, []):
                        c = _clean_merged_numeric_seps(normalize_text_numerals(tok.text)).strip()
                        c = re.sub(r"(?<=\d)\s*([.,])\s*(?=\d)", r"\1", c)
                        if num_like.match(c) or re.match(r"^\d+(?:\+\d+)?$", c):
                            return c
                    return None

                raw_numeric_strings: Dict[str, str] = {}
                item_extra: Dict[str, Any] = {}

                # Extract location ("الموقع") separately — NEVER store location inside batch_number
                loc_toks = col_cells.get("location", [])
                location_str: Optional[str] = None
                if loc_toks:
                    loc_text = " ".join(normalize_text_numerals(t.text).strip() for t in loc_toks if t.text.strip()).strip()
                    if loc_text:
                        location_str = loc_text[:100]

                # Extract Batch Number ("التشغيلة") and Expiry Date ("الصلاحية") separately
                batch_no: Optional[str] = None
                expiry_dt: Optional[date] = None
                for be_tok in col_cells.get("batch_expiry", []):
                    be_txt = normalize_text_numerals(be_tok.text).strip()
                    for part in be_txt.split():
                        parsed_exp = cls._parse_date_safe(part)
                        if parsed_exp:
                            expiry_dt = parsed_exp
                        elif re.match(r"^[A-Za-z0-9\-/]{2,30}$", part) and part != location_str:
                            batch_no = part[:100]

                def _first_discount_cell() -> Optional[str]:
                    for tok in col_cells.get("discount", []):
                        raw_cell = (tok.text or "").strip()
                        if raw_cell:
                            item_extra["raw_discount_cell"] = raw_cell
                        cleaned_disc, _ = clean_discount_cell(raw_cell)
                        if cleaned_disc:
                            return cleaned_disc
                    return None

                qty_raw = _first_numeric_text("qty")
                price_raw = _first_numeric_text("price")
                disc_raw = _first_discount_cell()
                tax_raw = _first_numeric_text("tax")
                tot_raw = _first_numeric_text("total")

                # Recover price token if it drifted slightly into an adjacent column (e.g. discount/batch_expiry)
                if price_raw is None:
                    price_bounds = [(lb, rb) for r, lb, rb in col_bounds if r == "price"]
                    if price_bounds:
                        p_center = (price_bounds[0][0] + price_bounds[0][1]) / 2.0
                        best_cand: Optional[Tuple[float, str]] = None
                        for adj_role in ("discount", "batch_expiry"):
                            adj_toks = col_cells.get(adj_role, [])
                            for idx_t, tok in enumerate(adj_toks):
                                c = _clean_merged_numeric_seps(normalize_text_numerals(tok.text)).strip()
                                if not num_like.match(c):
                                    continue
                                if adj_role == "discount" and idx_t == 0 and c == disc_raw:
                                    continue
                                if adj_role == "batch_expiry" and (cls._parse_date_safe(c) or c == batch_no):
                                    continue
                                dist = abs(((tok.x_min + tok.x_max) / 2.0) - p_center)
                                if best_cand is None or dist < best_cand[0]:
                                    best_cand = (dist, c)
                        if best_cand is not None:
                            price_raw = best_cand[1]

                qty_val: Optional[Decimal] = None
                if qty_raw:
                    if "+" in qty_raw:
                        q_main, q_bonus = qty_raw.split("+", 1)
                        qty_val = clean_qty_str(q_main)
                        item_extra["bonus_quantity"] = q_bonus
                    else:
                        qty_val = clean_qty_str(qty_raw)
                    raw_numeric_strings["quantity"] = qty_raw

                price_val = clean_amount_str(price_raw) if price_raw else None
                if price_raw:
                    raw_numeric_strings["unit_price"] = price_raw

                tot_val = clean_amount_str(tot_raw) if tot_raw else None
                if tot_raw:
                    raw_numeric_strings["line_total"] = tot_raw

                tax_val = clean_amount_str(tax_raw) if tax_raw else None
                if tax_raw:
                    raw_numeric_strings["tax_amount"] = tax_raw

                disc_amt: Optional[Decimal] = None
                disc_pct: Optional[Decimal] = None
                disc_value: Optional[Decimal] = None
                disc_type: Optional[str] = None
                if disc_raw:
                    raw_numeric_strings["discount"] = disc_raw
                    if disc_raw.endswith("%"):
                        disc_pct = clean_amount_str(disc_raw[:-1])
                        if disc_pct is not None:
                            disc_type = "percentage"
                            disc_value = disc_pct
                            if qty_val is not None and price_val is not None:
                                disc_amt = ((qty_val * price_val) * (disc_pct / Decimal("100"))).quantize(Decimal("0.01"))
                    else:
                        d_num = clean_amount_str(disc_raw)
                        if d_num is not None:
                            if d_num == Decimal("0"):
                                disc_type = "none"
                                disc_value = Decimal("0.00")
                                disc_amt = Decimal("0.00")
                            elif qty_val is not None and price_val is not None and tot_val is not None:
                                sub_test = (qty_val * price_val).quantize(Decimal("0.01"))
                                tx_test = tax_val or Decimal("0.00")
                                pct_disc = (sub_test * (d_num / Decimal("100"))).quantize(Decimal("0.01"))
                                if Decimal("0") <= d_num <= Decimal("100") and abs((sub_test - pct_disc + tx_test) - tot_val) <= Decimal("0.50"):
                                    disc_type = "percentage"
                                    disc_pct = d_num.quantize(Decimal("0.01"))
                                    disc_value = disc_pct
                                    disc_amt = (sub_test - tot_val + tx_test).quantize(Decimal("0.01"))
                                elif abs((sub_test - d_num + tx_test) - tot_val) <= Decimal("0.50"):
                                    disc_type = "fixed"
                                    disc_value = d_num
                                    disc_amt = d_num
                                else:
                                    # Ambiguous discount: preserve printed number without guessing type
                                    disc_type = None
                                    disc_value = d_num
                                    disc_amt = d_num
                            else:
                                disc_type = None
                                disc_value = d_num
                                disc_amt = d_num
                else:
                    disc_type = "none"
                    disc_value = Decimal("0.00")
                    disc_amt = Decimal("0.00")

                if raw_numeric_strings:
                    item_extra["raw_numeric_strings"] = raw_numeric_strings

                missing_fields = [
                    fname
                    for fname, fval in (("quantity", qty_val), ("unit_price", price_val), ("line_total", tot_val))
                    if fval is None
                ]

                if missing_fields:
                    item_extra["missing_fields"] = missing_fields
                    item_extra["raw_row_text"] = raw_row_text
                    sub_val = (qty_val * price_val).quantize(Decimal("0.01")) if (qty_val is not None and price_val is not None) else None
                    items.append(
                        ExtractedLineItem(
                            line_number=line_num,
                            description=desc_text[:500],
                            product_name=desc_text[:500],
                            batch_number=batch_no,
                            expiry_date=expiry_dt,
                            location=location_str,
                            quantity=qty_val,
                            unit_price=price_val,
                            discount=disc_amt,
                            discount_percent=disc_pct,
                            discount_value=disc_value,
                            discount_type=disc_type,
                            tax_amount=tax_val,
                            line_subtotal=sub_val,
                            line_total=tot_val,
                            confidence=Decimal("30.00"),
                            extra_fields=item_extra,
                        )
                    )
                    line_num += 1
                    continue

                sub_val = (qty_val * price_val).quantize(Decimal("0.01"))
                effective_disc = disc_amt or Decimal("0.00")
                expected_tot = sub_val - effective_disc + (tax_val or Decimal("0.00"))
                reconciled = abs(tot_val - expected_tot) <= Decimal("0.50")
                row_confs = [t.conf for t in band_toks if t.conf > 0]
                row_ocr_conf = (sum(row_confs) / len(row_confs)) if row_confs else base_ocr_conf
                line_conf = round(
                    min(98.0, max(25.0, (row_ocr_conf * 0.6) + (38.0 if reconciled else 15.0))),
                    2,
                )

                items.append(
                    ExtractedLineItem(
                        line_number=line_num,
                        description=desc_text[:500],
                        product_name=desc_text[:500],
                        batch_number=batch_no,
                        expiry_date=expiry_dt,
                        location=location_str,
                        quantity=qty_val,
                        unit_price=price_val,
                        discount=effective_disc,
                        discount_percent=disc_pct,
                        discount_value=disc_value,
                        discount_type=disc_type,
                        tax_amount=tax_val,
                        line_subtotal=sub_val,
                        line_total=tot_val,
                        confidence=Decimal(str(line_conf)),
                        extra_fields=item_extra,
                    )
                )
                line_num += 1

        return items

    @classmethod
    def _parse_table_lines(
        cls,
        lines: List[str],
        base_ocr_conf: float = 80.0,
    ) -> List[ExtractedLineItem]:
        """
        Parses both LTR and Arabic RTL table line items:
        - Detects table header direction (LTR vs RTL) from column order
        - Supports 1-4 decimal places (e.g. 360.000, 25.000)
        - Cleans merged OCR numeric separators (e.g. 25.000^360.000)
        - Disambiguates dosage numbers vs quantities using arithmetic reconciliation
        - Preserves unparseable rows inside a detected table for human review without guessing
        """
        items: List[ExtractedLineItem] = []
        line_num = 1
        in_table = False
        table_direction: Optional[str] = None  # "rtl" | "ltr" | None
        header_has_discount = False
        header_has_tax = False

        summary_stop_keywords = (
            "subtotal", "sub total", "grand total", "total amount", "tax amount",
            "amount paid", "balance", "payment terms",
            "اجمالي الطلب", "الطلب اجمالي", "اجمالي اصناف", "اجمالي اصنان", "اجمالي الاصناف",
            "اجمالي الفاتوره", "اجمالي الفاتور", "الفاتوره اجمالي", "الاصناف عدد", "عدد الاصناف",
            "الحساب السابق", "السابق الحساب", "الحساب الحالي", "الحساب الدلى", "الدلى الحساب",
            "اجمالي الحساب", "الحساب اجمالي", "للحسابات", "للشكاوى", "التحصيل", "اخر سداد",
            "المجموع الفرعي", "الاجمالي النهائي", "المبلغ الاجمالي", "المجموع الكلي",
            "لا يعتد", "بختم الشركه", "ضريبه القيمه", "المدفوع", "المتبقي",
            "جنيها مصريا", "جلببا مصربا",
        )
        non_item_keywords = (
            "invoice", "due date", "bill to", "seller", "buyer", "tax id",
            "فاتوره", "رقم الطلب", "طلب شراء", "تاريخ التوريد", "تاريخ الفاتوره", "مورد",
        )

        # LTR patterns (supporting 1-4 decimal places)
        pat_6 = re.compile(
            r"^(.+?)\s+(\d+(?:\+\d+)?(?:\.\d+)?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?%?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)$"
        )
        pat_5 = re.compile(
            r"^(.+?)\s+(\d+(?:\+\d+)?(?:\.\d+)?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?%?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)$"
        )
        pat_4 = re.compile(
            r"^(.+?)\s+(\d+(?:\+\d+)?(?:\.\d+)?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)\s+(\d+(?:,\d{3})*(?:\.\d{1,4})?)$"
        )

        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped:
                continue

            lbl = _arabic_label_normalize(stripped)
            low_lbl = lbl.lower()

            # Check if this line is a table header row
            has_item_col = any(k in low_lbl for k in ("الصنف", "الاصناف", "description", "product", "item"))
            has_qty_col = any(k in low_lbl for k in ("الكميه", "qty", "quantity"))
            has_price_col = any(k in low_lbl for k in ("سعر الجمهور", "سعر الوحده", "سعر البيع", "سعر الصنف", "ثمن الوحده", "السعر", "unit price", "price"))
            has_tot_col = any(k in low_lbl for k in ("الاجمالي", "total"))

            if sum([has_item_col, has_qty_col, has_price_col, has_tot_col]) >= 2:
                in_table = True
                header_has_discount = any(k in low_lbl for k in ("خصم", "الخصم", "discount"))
                header_has_tax = any(k in low_lbl for k in ("ضريبه", "الضريبه", "tax", "vat"))

                tot_idx = min([low_lbl.find(k) for k in ("الاجمالي", "total") if k in low_lbl], default=-1)
                item_idx = min([low_lbl.find(k) for k in ("الصنف", "description", "product", "item") if k in low_lbl], default=-1)
                qty_idx = min([low_lbl.find(k) for k in ("الكميه", "qty", "quantity") if k in low_lbl], default=-1)
                ref_idx = item_idx if item_idx >= 0 else qty_idx
                if tot_idx >= 0 and ref_idx >= 0:
                    table_direction = "rtl" if tot_idx < ref_idx else "ltr"
                continue

            # Stop table mode on summary/footer lines
            if any(k in low_lbl for k in summary_stop_keywords):
                in_table = False
                continue
            if any(k in low_lbl for k in non_item_keywords):
                continue

            # Clean merged OCR numeric separators (both "25.000^360.000" and "25.000^ 360.000")
            l = _clean_merged_numeric_seps(stripped)
            # Rejoin OCR-split decimals (e.g. "45. 00" -> "45.00", "450. 0 0" -> "450.00")
            l = re.sub(r"(\d)\s*\.\s*(\d)\s+(\d)", r"\1.\2\3", l)
            l = re.sub(r"(\d)\s*\.\s*(\d{1,4})\b", r"\1.\2", l)

            if len(l.split()) < 2:
                continue

            # Determine whether to try RTL row parsing
            looks_rtl = (
                table_direction == "rtl"
                or bool(re.match(r"^\d+(?:[.,]\d+)?\s+\d+(?:[.,]\d+)?.*[\u0600-\u06FF]", l))
            )

            if looks_rtl:
                rtl_item = cls._parse_rtl_row(
                    l,
                    line_num=line_num,
                    base_ocr_conf=base_ocr_conf,
                    expect_discount=header_has_discount,
                    expect_tax=header_has_tax,
                )
                if rtl_item is not None:
                    items.append(rtl_item)
                    line_num += 1
                    continue

            desc_part = None
            qty_str = None
            price_str = None
            disc_str = None
            tax_str = None
            tot_str = None

            if m := pat_6.match(l):
                desc_part, qty_str, price_str, disc_str, tax_str, tot_str = m.groups()
            elif m := pat_5.match(l):
                d5, q5, p5, disc5, t5 = m.groups()
                m4 = pat_4.match(l)
                prefer_4 = False
                if m4 and not disc5.endswith("%"):
                    q5v = clean_qty_str(q5.split("+")[0])
                    p5v = clean_amount_str(p5)
                    d5v = clean_amount_str(disc5)
                    t5v = clean_amount_str(t5)
                    _, q4, p4, t4 = m4.groups()
                    q4v = clean_qty_str(q4.split("+")[0])
                    p4v = clean_amount_str(p4)
                    t4v = clean_amount_str(t4)
                    if (
                        q4v is not None and p4v is not None and t4v is not None
                        and abs((q4v * p4v).quantize(Decimal("0.01")) - t4v) <= Decimal("0.10")
                        and q5v is not None and p5v is not None and d5v is not None and t5v is not None
                        and abs((q5v * p5v).quantize(Decimal("0.01")) - d5v - t5v) > Decimal("0.10")
                    ):
                        prefer_4 = True
                if prefer_4 and m4:
                    desc_part, qty_str, price_str, tot_str = m4.groups()
                else:
                    desc_part, qty_str, price_str, disc_str, tot_str = d5, q5, p5, disc5, t5
            elif m := pat_4.match(l):
                desc_part, qty_str, price_str, tot_str = m.groups()
            else:
                # If inside a detected table and row looks like an item/text row, preserve it for review
                if in_table and len(stripped) >= 4 and re.search(r"[A-Za-z\u0600-\u06FF]", stripped):
                    items.append(
                        ExtractedLineItem(
                            line_number=line_num,
                            description=stripped[:500],
                            quantity=None,
                            unit_price=None,
                            discount=None,
                            line_total=None,
                            confidence=Decimal("30.00"),
                            extra_fields={
                                "missing_fields": ["quantity", "unit_price", "line_total"],
                                "raw_row_text": stripped,
                            },
                        )
                    )
                    line_num += 1
                continue

            desc_clean = desc_part.strip()
            prod_code = None
            code_match = re.match(r"^(?:\d{1,2}[.)]\s+)?([A-Z]{2,6}[-_]\d{2,8})\s+(.+)$", desc_clean)
            if code_match:
                prod_code = code_match.group(1).strip()
                desc_clean = code_match.group(2).strip()
            else:
                desc_clean = re.sub(r"^\d{1,2}[.)]\s+", "", desc_clean).strip()

            uom = None
            uom_match = re.search(
                r"\s+(Box|Pack|Strip|Bottle|Vial|Ampoule|Tab|Cap|Pcs|Unit|علبة|شريط|عبوة|زجاجة)$",
                desc_clean,
                re.IGNORECASE,
            )
            if uom_match:
                uom = uom_match.group(1)
                desc_clean = desc_clean[:uom_match.start()].strip()

            qty_val = clean_qty_str(qty_str.split("+")[0]) if qty_str else None
            from app.services.invoice_validator import MAX_LINE_QUANTITY
            if qty_val is not None and (qty_val <= 0 or qty_val > MAX_LINE_QUANTITY):
                qty_val = None
            price_val = clean_amount_str(price_str) if price_str else None
            tot_val = clean_amount_str(tot_str) if tot_str else None
            tax_val = clean_amount_str(tax_str) if tax_str else None

            disc_val = Decimal("0.00")
            disc_pct: Optional[Decimal] = None
            disc_value: Optional[Decimal] = Decimal("0.00")
            disc_type: Optional[str] = "none"
            if disc_str:
                if disc_str.endswith("%"):
                    disc_pct = clean_amount_str(disc_str[:-1])
                    if disc_pct is not None:
                        disc_type = "percentage"
                        disc_value = disc_pct
                        if qty_val is not None and price_val is not None:
                            disc_val = ((qty_val * price_val) * (disc_pct / Decimal("100"))).quantize(Decimal("0.01"))
                else:
                    parsed_d = clean_amount_str(disc_str)
                    if parsed_d is not None:
                        disc_val = parsed_d
                        disc_value = parsed_d
                        disc_type = "none" if parsed_d == Decimal("0") else "fixed"

            if not desc_clean or qty_val is None or price_val is None:
                continue

            sub_val = (qty_val * price_val).quantize(Decimal("0.01"))
            expected_tot = sub_val - disc_val + (tax_val or Decimal("0.00"))
            math_matches = tot_val is not None and abs(tot_val - expected_tot) <= Decimal("0.10")
            line_conf = round(
                min(98.0, max(20.0, (base_ocr_conf * 0.6) + (38.0 if math_matches else 20.0))),
                2,
            )

            items.append(
                ExtractedLineItem(
                    line_number=line_num,
                    description=desc_clean[:500],
                    product_name=desc_clean[:500],
                    product_code=prod_code,
                    quantity=qty_val,
                    unit_of_measure=uom,
                    unit_price=price_val,
                    discount=disc_val,
                    discount_percent=disc_pct,
                    discount_value=disc_value,
                    discount_type=disc_type,
                    tax_amount=tax_val,
                    line_subtotal=sub_val,
                    line_total=tot_val if tot_val is not None else expected_tot,
                    confidence=Decimal(str(line_conf)),
                )
            )
            line_num += 1

        return items

    @classmethod
    def _parse_rtl_row(
        cls,
        line: str,
        line_num: int,
        base_ocr_conf: float,
        expect_discount: bool = False,
        expect_tax: bool = False,
    ) -> Optional[ExtractedLineItem]:
        """
        Parses an Arabic RTL table row where numeric columns appear on the left:
        TOTAL  [TAX]  [DISCOUNT]  PRICE  QTY  DESCRIPTION
        Uses Decimal arithmetic reconciliation to distinguish discount amounts vs percentages
        and trailing numeric dosage/pack tokens inside the Arabic product description.
        """
        tokens = line.split()
        num_tok_pat = re.compile(r"^\d+(?:,\d{3})*(?:\.\d{1,4})?%?(?:\+\d+)?$")
        date_tok_pat = re.compile(r"^\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}$|^\d{1,2}[/\-]\d{2,4}$")

        num_tokens: List[str] = []
        idx = 0
        while idx < len(tokens) and len(num_tokens) < 6:
            tok = tokens[idx]
            if num_tok_pat.match(tok):
                num_tokens.append(tok)
                idx += 1
            elif date_tok_pat.match(tok) and len(num_tokens) >= 2:
                # Skip inline batch/expiry date token between price and qty
                idx += 1
            else:
                break

        if len(num_tokens) < 3 or idx >= len(tokens):
            return None

        def _try_interpret(k: int) -> Optional[Tuple[ExtractedLineItem, bool]]:
            if len(num_tokens) < k:
                return None
            # Find original split position in tokens accounting for skipped date tokens
            consumed = 0
            pos = 0
            while pos < len(tokens) and consumed < k:
                if num_tok_pat.match(tokens[pos]):
                    consumed += 1
                pos += 1
            desc = " ".join(tokens[pos:]).strip()
            if not desc or not re.search(r"[A-Za-z\u0600-\u06FF]", desc):
                return None

            sel = num_tokens[:k]
            tot_val = clean_amount_str(sel[0])
            tax_val: Optional[Decimal] = None
            disc_raw: Optional[str] = None
            if k == 5:
                tax_val = clean_amount_str(sel[1])
                disc_raw = sel[2]
                price_val = clean_amount_str(sel[3])
                qty_val = clean_qty_str(sel[4].split("+")[0])
            elif k == 4:
                disc_raw = sel[1]
                price_val = clean_amount_str(sel[2])
                qty_val = clean_qty_str(sel[3].split("+")[0])
            else:
                price_val = clean_amount_str(sel[1])
                qty_val = clean_qty_str(sel[2].split("+")[0])

            if qty_val is None or price_val is None or tot_val is None:
                return None
            from app.services.invoice_validator import MAX_LINE_QUANTITY
            if qty_val <= 0 or qty_val > MAX_LINE_QUANTITY:
                return None

            sub_val = (qty_val * price_val).quantize(Decimal("0.01"))
            tx = tax_val or Decimal("0.00")
            disc_val = Decimal("0.00")
            disc_pct: Optional[Decimal] = None
            disc_value: Optional[Decimal] = Decimal("0.00")
            disc_type: Optional[str] = "none"
            reconciled = False

            if disc_raw is not None:
                if disc_raw.endswith("%"):
                    disc_pct = clean_amount_str(disc_raw[:-1])
                    if disc_pct is not None:
                        disc_type = "percentage"
                        disc_value = disc_pct
                        disc_val = (sub_val * (disc_pct / Decimal("100"))).quantize(Decimal("0.01"))
                        reconciled = abs((sub_val - disc_val + tx) - tot_val) <= Decimal("0.50")
                else:
                    d_num = clean_amount_str(disc_raw)
                    if d_num is not None:
                        pct_disc = (sub_val * (d_num / Decimal("100"))).quantize(Decimal("0.01"))
                        if d_num == Decimal("0"):
                            disc_type = "none"
                            disc_value = Decimal("0.00")
                            disc_val = Decimal("0.00")
                            reconciled = abs((sub_val + tx) - tot_val) <= Decimal("0.50")
                        elif Decimal("0") <= d_num <= Decimal("100") and abs((sub_val - pct_disc + tx) - tot_val) <= Decimal("0.50"):
                            disc_type = "percentage"
                            disc_pct = d_num.quantize(Decimal("0.01"))
                            disc_value = disc_pct
                            disc_val = (sub_val - tot_val + tx).quantize(Decimal("0.01"))
                            reconciled = True
                        elif abs((sub_val - d_num + tx) - tot_val) <= Decimal("0.50"):
                            disc_type = "fixed"
                            disc_value = d_num
                            disc_val = d_num
                            reconciled = True
                        else:
                            disc_type = None
                            disc_value = d_num
                            disc_val = d_num
            else:
                reconciled = abs((sub_val + tx) - tot_val) <= Decimal("0.50")

            conf = round(
                min(98.0, max(25.0, (base_ocr_conf * 0.6) + (38.0 if reconciled else 15.0))),
                2,
            )
            item = ExtractedLineItem(
                line_number=line_num,
                description=desc[:500],
                product_name=desc[:500],
                quantity=qty_val,
                unit_price=price_val,
                discount=disc_val,
                discount_percent=disc_pct,
                discount_value=disc_value,
                discount_type=disc_type,
                tax_amount=tax_val,
                line_subtotal=sub_val,
                line_total=tot_val,
                confidence=Decimal(str(conf)),
            )
            return item, reconciled

        # Prefer interpretations that satisfy arithmetic reconciliation
        order = [5, 4, 3] if expect_tax else [4, 3, 5]
        fallback_candidate: Optional[ExtractedLineItem] = None
        for k in order:
            res = _try_interpret(k)
            if res is None:
                continue
            item, ok = res
            if ok:
                return item
            if fallback_candidate is None:
                fallback_candidate = item

        # Handle rows with an intermediate stray/batch numeric token (e.g. [tot, extra, disc, price, qty])
        if len(num_tokens) >= 5:
            consumed = 0
            pos = 0
            while pos < len(tokens) and consumed < 5:
                if num_tok_pat.match(tokens[pos]):
                    consumed += 1
                pos += 1
            desc5 = " ".join(tokens[pos:]).strip()
            if desc5 and re.search(r"[A-Za-z\u0600-\u06FF]", desc5):
                for skip_idx in (1, 3):
                    sub_sel = [t for j, t in enumerate(num_tokens[:5]) if j != skip_idx]
                    tot_v = clean_amount_str(sub_sel[0])
                    disc_raw = sub_sel[1]
                    price_v = clean_amount_str(sub_sel[2])
                    qty_v = clean_qty_str(sub_sel[3].split("+")[0])
                    if tot_v is None or price_v is None or qty_v is None:
                        continue
                    sub_v = (qty_v * price_v).quantize(Decimal("0.01"))
                    d_num = clean_amount_str(disc_raw[:-1] if disc_raw.endswith("%") else disc_raw)
                    if d_num is None:
                        continue
                    if Decimal("0") <= d_num <= Decimal("100") and abs((sub_v * (1 - d_num / Decimal("100"))) - tot_v) <= Decimal("0.50"):
                        return ExtractedLineItem(
                            line_number=line_num,
                            description=desc5[:500],
                            product_name=desc5[:500],
                            quantity=qty_v,
                            unit_price=price_v,
                            discount=(sub_v - tot_v).quantize(Decimal("0.01")),
                            discount_percent=d_num.quantize(Decimal("0.01")),
                            discount_value=d_num.quantize(Decimal("0.01")),
                            discount_type="percentage",
                            line_subtotal=sub_v,
                            line_total=tot_v,
                            confidence=Decimal(str(round(min(96.0, max(30.0, base_ocr_conf * 0.6 + 34.0)), 2))),
                        )
                    if abs((sub_v - d_num) - tot_v) <= Decimal("0.50"):
                        return ExtractedLineItem(
                            line_number=line_num,
                            description=desc5[:500],
                            product_name=desc5[:500],
                            quantity=qty_v,
                            unit_price=price_v,
                            discount=d_num,
                            discount_value=d_num,
                            discount_type="fixed",
                            line_subtotal=sub_v,
                            line_total=tot_v,
                            confidence=Decimal(str(round(min(96.0, max(30.0, base_ocr_conf * 0.6 + 34.0)), 2))),
                        )

        return fallback_candidate

    @classmethod
    def _complete_partial_date(
        cls,
        d_str: str,
        *,
        is_expiry: bool = False,
        today: Optional[date] = None,
    ) -> Tuple[Optional[date], bool]:
        """
        Parses a full date or completes a partial dd/mm(/yyy) date with a year.
        Returns (parsed_date, year_inferred).
        - Document dates: current year unless >3 days in the future, then previous year.
        - Expiry dates: nearest future year (> today).
        - Never infers a year when day or month is invalid/unclear.
        """
        full = cls._parse_date_safe(d_str)
        if full is not None:
            return full, False
        s = (d_str or "").strip()
        m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{1,3}))?", s)
        if not m:
            return None, False
        day = int(m.group(1))
        month = int(m.group(2))
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None, False

        from datetime import timedelta
        ref = today or date.today()
        yr = ref.year
        if is_expiry:
            for cand_y in (yr, yr + 1, yr + 2):
                try:
                    cand = date(cand_y, month, day)
                except ValueError:
                    continue
                if cand > ref:
                    return cand, True
            return None, False

        try:
            cand = date(yr, month, day)
        except ValueError:
            return None, False
        if cand > ref + timedelta(days=3):
            try:
                cand = date(yr - 1, month, day)
            except ValueError:
                return None, False
        return cand, True

    @staticmethod
    def _parse_date_safe(d_str: str) -> Optional[date]:
        s = d_str.strip()
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                pass
        for fmt in ("%m/%Y", "%m-%Y"):
            try:
                return datetime.strptime(s, fmt).date().replace(day=1)
            except ValueError:
                pass
        return None
