"""
Speed + accuracy helpers for ocr_engine.py. See PATCH_GUIDE.md for where each one plugs in.
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# ─── 1. One resize instead of three ──────────────────────────────────────────
# Old flow: upscale to 2400 wide -> cap 2600 -> EasyOCR (canvas_size=2000, mag_ratio=1.2)
# squeezes it back to 2000. Three lossy resizes, big pixel count for nothing.
# New flow: ONE resize so the long side == OCR_MAX_SIDE, and EasyOCR gets
# canvas_size=that value and mag_ratio=1.0 so it does not resize again.

OCR_MAX_SIDE = 2000


def resize_to_long_side(arr: np.ndarray, cv2: Any, target: int = OCR_MAX_SIDE) -> np.ndarray:
    h, w = arr.shape[:2]
    long_side = max(h, w)
    if long_side == target:
        return arr
    interp = cv2.INTER_CUBIC if long_side < target else cv2.INTER_AREA
    scale = target / float(long_side)
    return cv2.resize(arr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=interp)


# ─── 2. Faster skew estimate (Hough on a small copy) ─────────────────────────

def estimate_skew_fast(gray: np.ndarray, cv2: Any, work_width: int = 900) -> float:
    import math

    h, w = gray.shape[:2]
    if w > work_width:
        s = work_width / float(w)
        gray = cv2.resize(gray, (work_width, max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        h, w = gray.shape[:2]
    roi = gray[int(h * 0.05): int(h * 0.95), int(w * 0.05): int(w * 0.95)]
    edges = cv2.Canny(roi, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 360.0,
        threshold=max(40, int(w * 0.12)),
        minLineLength=max(60, int(w * 0.20)),
        maxLineGap=15,
    )
    if lines is None:
        return 0.0
    angs: List[Tuple[float, float]] = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if dx == 0 or length < 60:
            continue
        a = math.degrees(math.atan2(dy, dx))
        if -12.0 <= a <= 12.0:
            angs.append((a, length))
    if not angs:
        return 0.0
    angs.sort()
    total = sum(wt for _, wt in angs)
    acc = 0.0
    for a, wt in angs:
        acc += wt
        if acc >= total * 0.5:
            return float(a)
    return 0.0


# ─── 3. Numeric re-read: recognizer only, digits only ────────────────────────
# After the normal readtext, every numeric-looking box is re-recognized with an
# allowlist of digits/separators. No second detection pass -> costs a fraction of
# the first pass, and removes letter guesses (O/0, l/1, S/5, B/8) inside numbers.

_NUMERIC_LIKE = re.compile(r"^[\d٠-٩۰-۹OoIl|SsBb.,٫٬%+\-/^~\s]+$")
_HAS_DIGIT = re.compile(r"[\d٠-٩۰-۹]")
_ALLOW = "0123456789٠١٢٣٤٥٦٧٨٩.,%+-/"


def refine_numeric_results(reader: Any, rgb_arr: np.ndarray, results: List[Any]) -> List[Any]:
    h, w = rgb_arr.shape[:2]
    idx: List[int] = []
    boxes: List[List[int]] = []
    for i, (bbox, text, _conf) in enumerate(results):
        t = (text or "").strip()
        if not t or not _NUMERIC_LIKE.match(t) or not _HAS_DIGIT.search(t):
            continue
        xs = [float(p[0]) for p in bbox]
        ys = [float(p[1]) for p in bbox]
        x0, x1 = max(0, int(min(xs)) - 2), min(w, int(max(xs)) + 2)
        y0, y1 = max(0, int(min(ys)) - 2), min(h, int(max(ys)) + 2)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        idx.append(i)
        boxes.append([x0, x1, y0, y1])
    if not boxes:
        return results

    try:
        new = reader.recognize(
            rgb_arr, horizontal_list=boxes, free_list=[],
            allowlist=_ALLOW, batch_size=64, detail=1,
        )
    except Exception:
        return results  # never break OCR because of the refinement step

    # recognize() echoes each input box; match by nearest centre to be order-safe
    def centre(b):
        xs = [float(p[0]) for p in b]
        ys = [float(p[1]) for p in b]
        return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0

    new_c = [(centre(b), t, c) for b, t, c in new]
    out = list(results)
    for i, (x0, x1, y0, y1) in zip(idx, boxes):
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        best = min(new_c, key=lambda n: (n[0][0] - cx) ** 2 + (n[0][1] - cy) ** 2, default=None)
        if best is None or not (best[1] or "").strip():
            continue
        bbox, old_text, old_conf = results[i]
        new_text, new_conf = best[1].strip(), float(best[2])
        old_has_letters = bool(re.search(r"[A-Za-z|^~]", old_text))
        # accept if the old read contained letter-confusions, or the digit-only read is at least as sure
        if old_has_letters or new_conf >= float(old_conf) - 0.03:
            out[i] = (bbox, new_text, max(new_conf, float(old_conf)) if not old_has_letters else new_conf)
    return out


# ─── 4. Result cache (retry / re-review / re-upload never re-runs OCR) ───────

class _LRU:
    def __init__(self, size: int = 32) -> None:
        self._d: "OrderedDict[str, Any]" = OrderedDict()
        self._size = size
        self._lock = threading.Lock()

    def get(self, k: str) -> Optional[Any]:
        with self._lock:
            if k in self._d:
                self._d.move_to_end(k)
                return self._d[k]
        return None

    def put(self, k: str, v: Any) -> None:
        with self._lock:
            self._d[k] = v
            self._d.move_to_end(k)
            while len(self._d) > self._size:
                self._d.popitem(last=False)

    def clear(self) -> int:
        with self._lock:
            n = len(self._d)
            self._d.clear()
            return n

    def __len__(self) -> int:
        with self._lock:
            return len(self._d)


OCR_CACHE = _LRU()
OCR_PIPELINE_CODE_VERSION = "ocr-p2.1"


def pad_detection_box(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    img_w: int,
    img_h: int,
    *,
    is_numeric_or_code: bool = False,
    pad_ratio: float = 0.12,
) -> Tuple[int, int, int, int]:
    """Pads a detection bbox by a fraction of box height (larger for numeric/date/code tokens)."""
    bh = max(8.0, y1 - y0)
    ry = max(pad_ratio, 0.15) if is_numeric_or_code else pad_ratio
    rx = max(pad_ratio * 2.0, 0.25) if is_numeric_or_code else pad_ratio
    px = bh * rx
    py = bh * ry
    return (
        max(0, int(round(x0 - px))),
        min(img_w, int(round(x1 + px))),
        max(0, int(round(y0 - py))),
        min(img_h, int(round(y1 + py))),
    )


def _engine_model_version(engine: str) -> str:
    try:
        if engine == "paddle":
            from app.services.invoice_ocr.paddle_worker_adapter import worker_info
            wi = worker_info()
            return f"paddleocr-{wi['paddleocr']}" if wi.get("paddleocr") else "paddleocr-2.9.1"
        if engine in ("local", "easyocr", "hybrid"):
            import easyocr
            return f"easyocr-{easyocr.__version__}"
        if engine == "tesseract":
            import pytesseract
            return f"pytesseract-{pytesseract.__version__}"
    except Exception:
        pass
    return engine


def _settings_hash(settings_obj: Any) -> str:
    import json
    payload = {
        "OCR_ENGINE": getattr(settings_obj, "OCR_ENGINE", None),
        "OCR_LANGUAGES": getattr(settings_obj, "OCR_LANGUAGES", None),
        "OCR_MAX_SIDE": getattr(settings_obj, "OCR_MAX_SIDE", None),
        "OCR_TABLE_PARSER": getattr(settings_obj, "OCR_TABLE_PARSER", None),
        "OCR_PDF_DPI": getattr(settings_obj, "OCR_PDF_DPI", None),
        "OCR_PDF_MAX_PAGES": getattr(settings_obj, "OCR_PDF_MAX_PAGES", None),
        "OCR_REVIEW_CONFIDENCE_THRESHOLD": getattr(settings_obj, "OCR_REVIEW_CONFIDENCE_THRESHOLD", None),
        "OCR_CRITICAL_FIELD_CONF_THRESHOLD": getattr(settings_obj, "OCR_CRITICAL_FIELD_CONF_THRESHOLD", None),
        "OCR_REREAD_FLAGGED": getattr(settings_obj, "OCR_REREAD_FLAGGED", None),
        "OCR_BOX_PAD_RATIO": getattr(settings_obj, "OCR_BOX_PAD_RATIO", None),
        "OCR_PADDLE_UNCLIP_RATIO": getattr(settings_obj, "OCR_PADDLE_UNCLIP_RATIO", None),
        "OCR_PADDLE_BOX_THRESH": getattr(settings_obj, "OCR_PADDLE_BOX_THRESH", None),
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def cache_key(
    file_bytes: bytes,
    engine: str,
    settings_obj: Any = None,
    code_version: str = OCR_PIPELINE_CODE_VERSION,
) -> str:
    if settings_obj is None:
        from app.core.config import settings as settings_obj
    file_hash = hashlib.sha256(file_bytes).hexdigest()
    model_ver = _engine_model_version(engine)
    max_side = getattr(settings_obj, "OCR_MAX_SIDE", 2400)
    table_parser = getattr(settings_obj, "OCR_TABLE_PARSER", "legacy")
    s_hash = _settings_hash(settings_obj)
    return f"{file_hash}:{engine}:{model_ver}:{max_side}:{table_parser}:{code_version}:{s_hash}"


# ─── 5. Safer Arabic label normalization (whole-word, longest first) ─────────

_AR = "\u0600-\u06FF"


def build_label_replacer(replacements: Dict[str, str]):
    """Compile once. Whole-word match so 'السر' never rewrites the inside of another word."""
    items = {k: v for k, v in replacements.items() if k != v}
    keys = sorted(items, key=len, reverse=True)
    pat = re.compile(r"(?<![" + _AR + r"])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![" + _AR + r"])")
    return lambda text: pat.sub(lambda m: items[m.group(0)], text)


# ─── 6. Currency evidence (old r'ج\.?م' matched 'جمعية', 'مجموع'...) ─────────

EGP_EVIDENCE = re.compile(
    r"جنيه(?:ا)?\s*مصر[يى]|(?<![\u0600-\u06FF])ج\.\s?م\.?(?![\u0600-\u06FF])|\bEGP\b|\bL\.?E\.?\b",
    re.IGNORECASE,
)


# ─── 7. Targeted 3x label-adjacent digit re-read ─────────────────────────────

def targeted_label_value_reread(
    reader: Any,
    rgb_arr: np.ndarray,
    cv2_mod: Any,
    tokens: List[Any],
    label_keywords: Tuple[str, ...],
    normalizer: Any,
    allowlist: str = "0123456789.,",
    min_digits: int = 3,
) -> Optional[str]:
    """
    Finds a label token matching `label_keywords`, crops the adjacent value region
    (left for RTL, right for LTR), upscales 3x, and runs recognition-only with a
    digit allowlist. Returns the best candidate string or None.
    """
    if reader is None or rgb_arr is None or not tokens:
        return None
    h, w = rgb_arr.shape[:2]
    matched_tok = None
    for tok in tokens:
        norm_t = normalizer(getattr(tok, "text", "") or "").lower()
        if any(kw in norm_t for kw in label_keywords):
            matched_tok = tok
            break
    if matched_tok is None:
        # Also try adjacent token pairs on the same horizontal row (e.g. "رقم" + "الفاتوره")
        sorted_t = sorted(tokens, key=lambda t: (t.y_mid, t.x_min))
        for i in range(len(sorted_t) - 1):
            t1, t2 = sorted_t[i], sorted_t[i + 1]
            if abs(t1.y_mid - t2.y_mid) <= max(14.0, (t1.y_max - t1.y_min) * 0.8):
                pair_rtl = normalizer(f"{t2.text} {t1.text}").lower()
                pair_ltr = normalizer(f"{t1.text} {t2.text}").lower()
                if any(kw in pair_rtl or kw in pair_ltr for kw in label_keywords):
                    # Use the leftmost token for RTL cropping, rightmost for LTR
                    matched_tok = type(t1)(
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
    y1 = min(h, int(matched_tok.y_max + th * 0.5))
    span_w = max(160, int(w * 0.18))

    # Try RTL (left of label) first, then LTR (right of label)
    crops = [
        (max(0, int(matched_tok.x_min - span_w)), min(w, int(matched_tok.x_min + 8))),
        (max(0, int(matched_tok.x_max - 8)), min(w, int(matched_tok.x_max + span_w))),
    ]
    best_digits: Optional[str] = None
    best_conf = -1.0
    for x0, x1 in crops:
        if x1 - x0 < 16 or y1 - y0 < 8:
            continue
        crop = rgb_arr[y0:y1, x0:x1]
        up = cv2_mod.resize(crop, (crop.shape[1] * 3, crop.shape[0] * 3), interpolation=cv2_mod.INTER_CUBIC)
        uh, uw = up.shape[:2]
        try:
            res = reader.recognize(
                up,
                horizontal_list=[[0, uw, 0, uh]],
                free_list=[],
                allowlist=allowlist,
                batch_size=1,
                detail=1,
            )
        except Exception:
            continue
        for _, txt, conf in res or []:
            cleaned = re.sub(r"[^\d.]", "", (txt or "").strip())
            digits_only = re.sub(r"\D", "", cleaned)
            if len(digits_only) >= min_digits and float(conf) > best_conf:
                best_conf = float(conf)
                best_digits = cleaned
    return best_digits


# ─── 8. Blank margin cropping & detect-low / recognize-high ──────────────────

def crop_blank_margins(rgb_arr: np.ndarray, cv2_mod: Any, pad: int = 16) -> np.ndarray:
    """Crops near-white outer margins when they account for >= 5% of image area."""
    h, w = rgb_arr.shape[:2]
    gray = cv2_mod.cvtColor(rgb_arr, cv2_mod.COLOR_RGB2GRAY)
    mask = gray < 242
    ys, xs = np.where(mask)
    if len(xs) == 0 or len(ys) == 0:
        return rgb_arr
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(w, int(xs.max()) + pad + 1)
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(h, int(ys.max()) + pad + 1)
    if (x1 - x0) * (y1 - y0) >= 0.95 * (w * h):
        return rgb_arr
    if (x1 - x0) < 32 or (y1 - y0) < 32:
        return rgb_arr
    return rgb_arr[y0:y1, x0:x1]


def detect_low_recognize_high(
    reader: Any,
    rgb_arr: np.ndarray,
    cv2_mod: Any,
    detect_max_side: int = 1400,
    batch_size: int = 64,
) -> List[Any]:
    """
    Runs CRAFT text detection on a downscaled copy (detect_max_side) and scales
    bounding boxes back to full resolution for recognizer-only inference.
    """
    h, w = rgb_arr.shape[:2]
    long_side = max(h, w)
    if long_side > detect_max_side:
        scale = detect_max_side / float(long_side)
        small = cv2_mod.resize(
            rgb_arr,
            (max(1, int(w * scale)), max(1, int(h * scale))),
            interpolation=cv2_mod.INTER_AREA,
        )
        inv_scale = long_side / float(max(small.shape[:2]))
    else:
        small = rgb_arr
        inv_scale = 1.0

    h_list, f_list = reader.detect(
        small,
        width_ths=0.55,
        ycenter_ths=0.25,
        height_ths=0.35,
    )
    h_boxes = h_list[0] if h_list else []
    f_boxes = f_list[0] if f_list else []

    if inv_scale != 1.0:
        h_scaled = [
            [
                max(0, int(round(b[0] * inv_scale))),
                min(w, int(round(b[1] * inv_scale))),
                max(0, int(round(b[2] * inv_scale))),
                min(h, int(round(b[3] * inv_scale))),
            ]
            for b in h_boxes
        ]
        f_scaled = [
            [[pt[0] * inv_scale, pt[1] * inv_scale] for pt in poly]
            for poly in f_boxes
        ]
    else:
        h_scaled = h_boxes
        f_scaled = f_boxes

    if not h_scaled and not f_scaled:
        return []

    return reader.recognize(
        rgb_arr,
        horizontal_list=h_scaled,
        free_list=f_scaled,
        detail=1,
        batch_size=batch_size,
    )


# ─── 9. Local barcode decoder (zxing-cpp primary, pyzbar/cv2 fallback) ───────

def decode_invoice_barcode(rgb_arr: np.ndarray, cv2_mod: Any) -> Optional[str]:
    """
    Decodes 1D/2D barcode from the invoice image 100% locally.
    Tries full grayscale, then bottom-half / bottom-left crops upscaled 2x and 3x.
    """
    if rgb_arr is None:
        return None
    gray = cv2_mod.cvtColor(rgb_arr, cv2_mod.COLOR_RGB2GRAY) if len(rgb_arr.shape) == 3 else rgb_arr
    h, w = gray.shape[:2]

    candidates = [
        gray,
        gray[int(h * 0.50):, : int(w * 0.55)],
        gray[int(h * 0.55):, :],
    ]

    try:
        import zxingcpp  # type: ignore

        for idx, roi in enumerate(candidates):
            scales = (1, 2, 3) if idx > 0 else (1, 2)
            for sc in scales:
                im = roi if sc == 1 else cv2_mod.resize(roi, None, fx=sc, fy=sc, interpolation=cv2_mod.INTER_CUBIC)
                res = zxingcpp.read_barcodes(im)
                for b in res:
                    txt = (b.text or "").strip()
                    if txt:
                        return txt
    except ImportError:
        pass
    except Exception:
        pass

    try:
        from pyzbar import pyzbar  # type: ignore

        for roi in candidates:
            for sc in (1, 2, 3):
                im = roi if sc == 1 else cv2_mod.resize(roi, None, fx=sc, fy=sc, interpolation=cv2_mod.INTER_CUBIC)
                res = pyzbar.decode(im)
                for b in res:
                    txt = b.data.decode("utf-8", errors="ignore").strip()
                    if txt:
                        return txt
    except Exception:
        pass

    return None


# ─── 10. Batched 3x recognition-only on flagged crops ─────────────────────────

def batched_recognize_crops(
    reader: Any,
    crops: List[Tuple[str, np.ndarray]],
    cv2_mod: Any,
    allowlist: Optional[str] = None,
    scale: int = 3,
) -> Dict[str, Tuple[str, float]]:
    """
    Upscales all flagged crops, packs them vertically onto ONE canvas with white
    padding, and runs ONE reader.recognize() call (no CRAFT detection).
    Returns {key: (text, confidence)}.
    """
    if reader is None or not crops:
        return {}
    upscaled: List[Tuple[str, np.ndarray]] = []
    max_w = 0
    total_h = 0
    pad = 16
    for key, crop in crops:
        if crop is None or crop.size == 0:
            continue
        up = cv2_mod.resize(
            crop,
            (max(8, crop.shape[1] * scale), max(8, crop.shape[0] * scale)),
            interpolation=cv2_mod.INTER_CUBIC,
        )
        uh, uw = up.shape[:2]
        upscaled.append((key, up))
        max_w = max(max_w, uw + 2 * pad)
        total_h += uh + 2 * pad
    if not upscaled:
        return {}

    canvas = np.full((total_h, max_w, 3), 255, dtype=np.uint8)
    boxes: List[List[int]] = []
    keys_order: List[str] = []
    y_cursor = 0
    for key, up in upscaled:
        uh, uw = up.shape[:2]
        y0 = y_cursor + pad
        x0 = pad
        canvas[y0 : y0 + uh, x0 : x0 + uw] = up
        boxes.append([x0, x0 + uw, y0, y0 + uh])
        keys_order.append(key)
        y_cursor += uh + 2 * pad

    kwargs: Dict[str, Any] = {
        "horizontal_list": boxes,
        "free_list": [],
        "batch_size": max(1, len(boxes)),
        "detail": 1,
    }
    if allowlist:
        kwargs["allowlist"] = allowlist

    try:
        res = reader.recognize(canvas, **kwargs)
    except Exception:
        return {}

    def _centre(b: Any) -> Tuple[float, float]:
        xs = [float(p[0]) for p in b]
        ys = [float(p[1]) for p in b]
        return (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0

    res_c = [(_centre(b), (t or "").strip(), float(c)) for b, t, c in (res or [])]
    out: Dict[str, Tuple[str, float]] = {}
    for key, (x0, x1, y0, y1) in zip(keys_order, boxes):
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        best = min(res_c, key=lambda n: (n[0][0] - cx) ** 2 + (n[0][1] - cy) ** 2, default=None)
        if best is not None and best[1]:
            out[key] = (best[1], best[2])
    return out
