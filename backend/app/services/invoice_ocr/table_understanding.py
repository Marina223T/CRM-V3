"""
Generic Multi-Column Pharmaceutical Invoice Table Understanding Engine.
Uses OCR token bounding-box geometry, header column intervals, and row clustering.
Preserves original text, normalized text, bbox, confidence, and validation status per cell.
100% local, zero hardcoded invoice coordinates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from app.core.ocr_dictionaries import (
    DOC_TYPE_STOP_KEYWORDS,
    GLOBAL_STOP_KEYWORDS,
    HEADER_ALIASES,
    TOTALS_STOP_KEYWORDS,
)

_AR_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_COMPOUND_QTY_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*\+\s*(\d+(?:\.\d+)?)\s*$")
_INT_OR_DEC_RE = re.compile(r"^\d+(?:[.,]\d+)?%?$")
_DATE_LIKE_RE = re.compile(r"^(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}[/-]\d{2,4})$")
_LOC_LIKE_RE = re.compile(r"^[A-Za-z0]-\d{1,3}-\d{1,3}$")


def _norm_ar(text: str) -> str:
    s = re.sub(r"[\u064B-\u065F\u0670]", "", text or "")
    s = re.sub(r"[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", s).strip()


def _norm_digits(text: str) -> str:
    trans = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
    s = (text or "").translate(trans)
    # Collapse OCR-inserted spaces around decimal/thousands separators (e.g. "25. 00" -> "25.00")
    return re.sub(r"(?<=\d)\s*([.,])\s*(?=\d)", r"\1", s)


def parse_compound_quantity(raw: Optional[str]) -> Tuple[Optional[Decimal], Optional[Decimal]]:
    """
    Parses '1+15' (bonus+billed) into (billed_quantity, bonus_quantity) -> (Decimal('15'), Decimal('1')).
    For simple quantities '40', returns (Decimal('40'), None).
    """
    if not raw:
        return None, None
    s = _norm_digits(raw).strip()
    m = _COMPOUND_QTY_RE.match(s)
    if m:
        try:
            return Decimal(m.group(2)), Decimal(m.group(1))
        except InvalidOperation:
            return None, None
    try:
        cleaned = s.replace(",", "")
        if re.match(r"^\d+(?:\.\d+)?$", cleaned):
            return Decimal(cleaned), None
    except InvalidOperation:
        pass
    return None, None


def classify_header(text: str) -> Optional[str]:
    low = _norm_ar(text).lower()
    if not low:
        return None
    for role, aliases in HEADER_ALIASES:
        if any(_norm_ar(a).lower() in low for a in aliases):
            return role
    # Fuzzy match for noisy OCR headers (short header-like tokens only)
    if len(low) <= 28 and not re.match(r"^\d+(?:[.,]\d+)?%?$", _norm_digits(low)):
        best_role: Optional[str] = None
        best_ratio = 0.0
        for role, aliases in HEADER_ALIASES:
            for a in aliases:
                an = _norm_ar(a).lower()
                if abs(len(low) - len(an)) > 5:
                    continue
                ratio = SequenceMatcher(None, low, an).ratio()
                if ratio >= 0.72 and ratio > best_ratio:
                    best_ratio = ratio
                    best_role = role
        if best_role:
            return best_role
    return None


@dataclass
class TableCell:
    original_text: str
    normalized_text: str
    bbox: List[float]  # [x_min, y_min, x_max, y_max]
    page: int
    confidence: float
    row_index: int
    column_role: str
    header_text: str = ""
    band_interval: List[float] = field(default_factory=list)
    assigned_by: str = "geometry"
    extraction_method: str = "geometric_column_interval"
    validation_status: str = "extracted"


@dataclass
class ExtractedTableRow:
    row_index: int
    y_min: float
    y_max: float
    cells: Dict[str, List[TableCell]] = field(default_factory=dict)
    missing_cells: List[str] = field(default_factory=list)
    cell_warnings: Dict[str, str] = field(default_factory=dict)
    needs_review: bool = False

    def joined_text(self, role: str) -> Optional[str]:
        toks = self.cells.get(role, [])
        if not toks:
            return None
        ar_cnt = sum(1 for t in toks if _AR_CHAR_RE.search(t.original_text))
        is_rtl = ar_cnt >= len(toks) / 2.0
        ordered_y = sorted(toks, key=lambda t: (t.bbox[1] + t.bbox[3]) / 2.0)
        sub_lines: List[List[TableCell]] = [[ordered_y[0]]]
        for t in ordered_y[1:]:
            prev_y = (sub_lines[-1][0].bbox[1] + sub_lines[-1][0].bbox[3]) / 2.0
            cur_y = (t.bbox[1] + t.bbox[3]) / 2.0
            h = max(8.0, sub_lines[-1][0].bbox[3] - sub_lines[-1][0].bbox[1])
            if abs(cur_y - prev_y) <= h * 0.6:
                sub_lines[-1].append(t)
            else:
                sub_lines.append([t])
        parts: List[str] = []
        for sl in sub_lines:
            sl_ord = sorted(sl, key=lambda t: t.bbox[0], reverse=is_rtl)
            parts.extend(t.normalized_text for t in sl_ord if t.normalized_text)
        joined = " ".join(parts).strip()
        if not joined:
            return None
        if role in ("qty", "unit_price", "public_price", "total", "discount", "tax"):
            # Merge split decimal tokens inside the same cell (e.g. "1031 .40" -> "1031.40", "1031. 40" -> "1031.40")
            joined = re.sub(r"(\d+)\s+(\.\d+)", r"\1\2", joined)
            joined = re.sub(r"(\d+\.)\s+(\d+)", r"\1\2", joined)
        return joined


@dataclass
class TableExtractionResult:
    rows: List[ExtractedTableRow]
    column_bounds: List[Tuple[str, float, float]]
    low_confidence_columns: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    unfamiliar_layout: bool = False


def _cell_matches_role(role: str, val: str) -> bool:
    v = _norm_digits(val).strip()
    if not v:
        return True
    if role == "qty":
        return bool(_COMPOUND_QTY_RE.match(v) or re.match(r"^\d+(?:\.\d+)?$", v))
    if role in ("unit_price", "public_price", "total", "discount", "tax"):
        return bool(_INT_OR_DEC_RE.match(v.replace(",", "")))
    if role == "location":
        return bool(_LOC_LIKE_RE.match(v))
    if role == "batch_expiry":
        parts = [p for p in v.split() if p]
        return bool(parts) and all(
            _DATE_LIKE_RE.match(p) or re.match(r"^[A-Za-z0-9\-/]{2,30}$", p)
            for p in parts
        )
    return True


def _overlap_width(x0: float, x1: float, lb: float, rb: float) -> float:
    return max(0.0, min(x1, rb) - max(x0, lb))


def _assign_token_to_intervals(
    x0: float,
    x1: float,
    active_bounds: List[Tuple[str, float, float, str]],
) -> Tuple[str, float, float, str]:
    """Assign token by largest horizontal overlap; tiebreak by token center."""
    tx_mid = (x0 + x1) / 2.0
    best = active_bounds[0]
    best_ov = -1.0
    best_dist = float("inf")
    for col in active_bounds:
        role, lb, rb, hdr_text = col
        ov = _overlap_width(x0, x1, lb, rb)
        c_mid = (lb + rb) / 2.0
        dist = abs(tx_mid - c_mid)
        if ov > best_ov or (ov == best_ov and dist < best_dist):
            best_ov = ov
            best_dist = dist
            best = col
    return best


def _split_spanning_token(
    tok: Any,
    active_bounds: List[Tuple[str, float, float, str]],
) -> List[Tuple[str, str, float, float, str, str]]:
    """
    If a token spans >=2 column intervals and splits into sub-parts matching
    distinct overlapped column roles by content pattern, return split pieces:
    [(text, role, lb, rb, hdr_text, assigned_by), ...].
    """
    overlapped = [
        col for col in active_bounds
        if _overlap_width(tok.x_min, tok.x_max, col[1], col[2]) > 0.0
    ]
    if len(overlapped) < 2:
        role, lb, rb, hdr = _assign_token_to_intervals(tok.x_min, tok.x_max, active_bounds)
        return [(tok.text, role, lb, rb, hdr, "geometry")]

    parts = [p.strip("^") for p in re.split(r"[\s^]+", (tok.text or "").strip()) if p.strip("^")]
    if len(parts) < 2:
        # Also try separating embedded date from batch/numbers (e.g., "2611/01/05/2028" or "261101/05/2028")
        m_date = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}[/-]\d{2,4})", tok.text or "")
        if m_date:
            d_str = m_date.group(1)
            rest = ((tok.text or "")[:m_date.start()] + " " + (tok.text or "")[m_date.end():]).strip()
            if rest:
                parts = [rest, d_str]

    if len(parts) >= 2:
        def _role_score(role: str, part: str) -> int:
            if role == "item" or role.startswith("unknown_") or not _cell_matches_role(role, part):
                return 0
            v = _norm_digits(part).strip()
            has_dec = "." in v or "," in v
            is_int = bool(re.match(r"^\d+$", v)) or bool(_COMPOUND_QTY_RE.match(v))
            if role == "qty":
                return 3 if is_int else 1
            if role in ("unit_price", "public_price", "total"):
                return 3 if has_dec else 2
            if role == "discount":
                return 3 if "%" in v else 2
            if role == "batch_expiry":
                return 3 if _DATE_LIKE_RE.match(v) or re.match(r"^[A-Za-z0-9\-/]{2,30}$", v) else 0
            return 1

        assignments: List[Tuple[str, str, float, float, str, str]] = []
        used_roles: set[str] = set()
        # Sort parts by highest specificity first so decimal prices don't get stolen by qty
        indexed_parts = list(enumerate(parts))
        for _, part in sorted(
            indexed_parts,
            key=lambda ip: max((_role_score(c[0], ip[1]) for c in overlapped), default=0),
            reverse=True,
        ):
            best_col = None
            best_sc = 0
            for col in overlapped:
                role = col[0]
                if role in used_roles:
                    continue
                sc = _role_score(role, part)
                if sc > best_sc:
                    best_sc = sc
                    best_col = col
            if best_col is not None:
                used_roles.add(best_col[0])
                assignments.append((part, best_col[0], best_col[1], best_col[2], best_col[3], "pattern_split"))
        if len(assignments) >= 2:
            return assignments

    role, lb, rb, hdr = _assign_token_to_intervals(tok.x_min, tok.x_max, active_bounds)
    return [(tok.text, role, lb, rb, hdr, "geometry")]


def _check_and_reconcile_row(
    row: ExtractedTableRow,
    active_bounds: List[Tuple[str, float, float, str]],
) -> None:
    """
    Task 2: Check cell content patterns. If a cell fails type check, check adjacent
    band ONLY if type-valid AND line arithmetic reconciles; otherwise keep geometry
    placement and flag needs_review naming the cell.
    """
    role_to_idx = {col[0]: idx for idx, col in enumerate(active_bounds)}

    def _to_dec(s: Optional[str]) -> Optional[Decimal]:
        if not s:
            return None
        c = _norm_digits(s).replace(",", "").replace("%", "").strip()
        try:
            return Decimal(c)
        except InvalidOperation:
            return None

    def _row_reconciles(cells_map: Dict[str, List[TableCell]]) -> bool:
        qty_s = " ".join(c.normalized_text for c in cells_map.get("qty", [])) or None
        paid_q, _ = parse_compound_quantity(qty_s)
        price_s = " ".join(
            c.normalized_text for c in (cells_map.get("unit_price") or cells_map.get("public_price") or [])
        ) or None
        tot_s = " ".join(c.normalized_text for c in cells_map.get("total", [])) or None
        disc_s = " ".join(c.normalized_text for c in cells_map.get("discount", [])) or None
        p_dec = _to_dec(price_s)
        t_dec = _to_dec(tot_s)
        if paid_q is None or p_dec is None or t_dec is None or t_dec <= 0:
            return False
        gross = paid_q * p_dec
        d_dec = _to_dec(disc_s) or Decimal("0")
        pct_tot = gross * (Decimal("1") - d_dec / Decimal("100"))
        amt_tot = gross - d_dec
        return abs(pct_tot - t_dec) <= Decimal("2.0") or abs(amt_tot - t_dec) <= Decimal("2.0")

    for role in list(row.cells.keys()):
        if role.startswith("unknown_") or role == "item":
            continue
        # If a numeric cell absorbed date/batch tokens (e.g. missing batch_expiry column header), separate them out
        if role in ("unit_price", "public_price", "qty", "discount", "total") and len(row.cells.get(role, [])) >= 2:
            cell_toks = row.cells[role]
            has_date_tok = any(_DATE_LIKE_RE.match(_norm_digits(c.original_text).strip()) for c in cell_toks)
            if has_date_tok:
                keep_toks: List[TableCell] = []
                be_toks: List[TableCell] = []
                for c in cell_toks:
                    cv = _norm_digits(c.original_text).strip()
                    if _DATE_LIKE_RE.match(cv):
                        be_toks.append(c)
                    elif _cell_matches_role(role, cv) and not keep_toks:
                        keep_toks.append(c)
                    elif re.match(r"^[A-Za-z0-9\-/]{2,30}$", cv):
                        be_toks.append(c)
                    else:
                        keep_toks.append(c)
                if keep_toks and be_toks:
                    trial_cells = {k: list(v) for k, v in row.cells.items()}
                    trial_cells[role] = keep_toks
                    if _row_reconciles(trial_cells) or len(keep_toks) == 1:
                        row.cells[role] = keep_toks
                        for bc in be_toks:
                            bc.column_role = "batch_expiry"
                            bc.assigned_by = "separated_date_batch"
                        row.cells.setdefault("batch_expiry", []).extend(be_toks)
        # If a numeric cell holds 2+ space-separated numbers (e.g. "25.000 360.000") and an adjacent role is empty, split if arithmetic reconciles
        if role in ("unit_price", "public_price", "discount", "total", "qty") and len(row.cells.get(role, [])) >= 1:
            joined = row.joined_text(role) or ""
            parts = [p.strip("^") for p in re.split(r"[\s^]+", joined.strip()) if p.strip("^")]
            if len(parts) == 2 and all(_INT_OR_DEC_RE.match(_norm_digits(p).replace(",", "")) for p in parts):
                # If another column (e.g. discount) already captured one of these two numbers and the other reconciles, drop the stray duplicate
                if role in ("total", "unit_price", "public_price") and "discount" in row.cells:
                    disc_norm = _to_dec(row.joined_text("discount"))
                    for keep_i, stray_i in ((0, 1), (1, 0)):
                        stray_dec = _to_dec(parts[stray_i])
                        if disc_norm is not None and stray_dec is not None and stray_dec == disc_norm:
                            orig_tok = row.cells[role][0]
                            c_keep = TableCell(
                                original_text=parts[keep_i], normalized_text=_norm_digits(parts[keep_i]).strip(),
                                bbox=list(orig_tok.bbox), page=orig_tok.page, confidence=orig_tok.confidence,
                                row_index=orig_tok.row_index, column_role=role, header_text=orig_tok.header_text,
                                band_interval=list(orig_tok.band_interval), assigned_by="dedup_reconciled",
                            )
                            trial_cells = {k: list(v) for k, v in row.cells.items()}
                            trial_cells[role] = [c_keep]
                            if _row_reconciles(trial_cells):
                                row.cells[role] = [c_keep]
                                break
                idx_r = role_to_idx.get(role)
                if idx_r is not None:
                    for adj_idx, keep_idx, move_idx in ((idx_r - 1, 1, 0), (idx_r + 1, 0, 1)):
                        if 0 <= adj_idx < len(active_bounds):
                            adj_role, adj_lb, adj_rb, adj_hdr = active_bounds[adj_idx]
                            if adj_role.startswith("unknown_") or adj_role in row.cells or not _cell_matches_role(adj_role, parts[move_idx]):
                                continue
                            orig_tok = row.cells[role][0]
                            c_keep = TableCell(
                                original_text=parts[keep_idx],
                                normalized_text=_norm_digits(parts[keep_idx]).strip(),
                                bbox=list(orig_tok.bbox),
                                page=orig_tok.page,
                                confidence=orig_tok.confidence,
                                row_index=orig_tok.row_index,
                                column_role=role,
                                header_text=orig_tok.header_text,
                                band_interval=list(orig_tok.band_interval),
                                assigned_by="split_reconciled",
                            )
                            c_move = TableCell(
                                original_text=parts[move_idx],
                                normalized_text=_norm_digits(parts[move_idx]).strip(),
                                bbox=list(orig_tok.bbox),
                                page=orig_tok.page,
                                confidence=orig_tok.confidence,
                                row_index=orig_tok.row_index,
                                column_role=adj_role,
                                header_text=adj_hdr,
                                band_interval=[adj_lb, adj_rb],
                                assigned_by="split_reconciled",
                            )
                            trial_cells = {k: list(v) for k, v in row.cells.items()}
                            trial_cells[role] = [c_keep]
                            trial_cells[adj_role] = [c_move]
                            if _row_reconciles(trial_cells):
                                row.cells[role] = [c_keep]
                                row.cells[adj_role] = [c_move]
                                break
                # Fallback: if discount column wasn't identified by header, still split 2-part price+discount if arithmetic reconciles
                if len(row.cells.get(role, [])) == 1 and "discount" not in row.cells and role in ("unit_price", "public_price"):
                    for keep_i, disc_i in ((1, 0), (0, 1)):
                        if _cell_matches_role(role, parts[keep_i]) and _cell_matches_role("discount", parts[disc_i]):
                            orig_tok = row.cells[role][0]
                            c_keep = TableCell(
                                original_text=parts[keep_i], normalized_text=_norm_digits(parts[keep_i]).strip(),
                                bbox=list(orig_tok.bbox), page=orig_tok.page, confidence=orig_tok.confidence,
                                row_index=orig_tok.row_index, column_role=role, header_text=orig_tok.header_text,
                                band_interval=list(orig_tok.band_interval), assigned_by="split_reconciled",
                            )
                            c_disc = TableCell(
                                original_text=parts[disc_i], normalized_text=_norm_digits(parts[disc_i]).strip(),
                                bbox=list(orig_tok.bbox), page=orig_tok.page, confidence=orig_tok.confidence,
                                row_index=orig_tok.row_index, column_role="discount", header_text="",
                                band_interval=list(orig_tok.band_interval), assigned_by="split_reconciled",
                            )
                            trial_cells = {k: list(v) for k, v in row.cells.items()}
                            trial_cells[role] = [c_keep]
                            trial_cells["discount"] = [c_disc]
                            if _row_reconciles(trial_cells):
                                row.cells[role] = [c_keep]
                                row.cells["discount"] = [c_disc]
                                break
        # If a numeric cell still fails type check because it holds 2+ tokens (e.g. a stray/overflow number
        # alongside the real value, such as "50 1955"), keep a single token ONLY if it uniquely reconciles
        # the row arithmetic while all other individual tokens fail reconciliation.
        cur_val_chk = row.joined_text(role)
        if (
            role in ("qty", "unit_price", "public_price", "discount", "total")
            and cur_val_chk is not None
            and not _cell_matches_role(role, cur_val_chk)
            and len(row.cells.get(role, [])) >= 2
        ):
            reconciling_toks: List[TableCell] = []
            dropped_texts: List[str] = []
            for cand_tok in row.cells[role]:
                if not _cell_matches_role(role, cand_tok.normalized_text):
                    dropped_texts.append(cand_tok.normalized_text)
                    continue
                trial_cells = {k: list(v) for k, v in row.cells.items()}
                trial_cells[role] = [cand_tok]
                if _row_reconciles(trial_cells):
                    reconciling_toks.append(cand_tok)
                else:
                    dropped_texts.append(cand_tok.normalized_text)
            if len(reconciling_toks) == 1:
                kept = reconciling_toks[0]
                kept.assigned_by = f"{kept.assigned_by}|stray_filtered_reconciled"
                row.cells[role] = [kept]
                if dropped_texts:
                    row.cell_warnings[f"{role}_stray_dropped"] = f"Dropped non-reconciling stray token(s) {dropped_texts} in {role}"
        val = row.joined_text(role)
        if val is None or _cell_matches_role(role, val):
            continue

        # Type mismatch detected — test adjacent bands only if empty, type-valid, AND arithmetic reconciles
        idx = role_to_idx.get(role)
        moved = False
        if idx is not None:
            for adj_idx in (idx - 1, idx + 1):
                if 0 <= adj_idx < len(active_bounds):
                    adj_role, adj_lb, adj_rb, adj_hdr = active_bounds[adj_idx]
                    if adj_role.startswith("unknown_") or adj_role in row.cells:
                        continue
                    if _cell_matches_role(adj_role, val):
                        trial_cells = {k: list(v) for k, v in row.cells.items()}
                        moved_list = trial_cells.pop(role)
                        if _row_reconciles(trial_cells | {adj_role: moved_list}):
                            for c in moved_list:
                                c.column_role = adj_role
                                c.header_text = adj_hdr
                                c.band_interval = [adj_lb, adj_rb]
                                c.assigned_by = "adjacent_reconciled"
                            row.cells.pop(role)
                            row.cells[adj_role] = moved_list
                            moved = True
                            break
        if not moved:
            row.needs_review = True
            row.cell_warnings[role] = f"Type mismatch in {role}: '{val}'"
            for c in row.cells.get(role, []):
                c.validation_status = "type_mismatch"


def _band_tokens_by_y_overlap(page_toks: List[Any]) -> List[List[Any]]:
    """
    Group tokens into horizontal row bands using vertical box overlap rather than
    fixed center-distance tolerance, preventing nearby rows (e.g. 5px apart) from merging.
    """
    if not page_toks:
        return []
    sorted_t = sorted(page_toks, key=lambda t: t.y_mid)
    bands: List[List[Any]] = [[sorted_t[0]]]
    band_y0 = sorted_t[0].y_min
    band_y1 = sorted_t[0].y_max

    for tok in sorted_t[1:]:
        # Check vertical overlap against the band and against any horizontally overlapping token
        y_ov = max(0.0, min(tok.y_max, band_y1) - max(tok.y_min, band_y0))
        min_h = max(1.0, min(tok.y_max - tok.y_min, band_y1 - band_y0))
        ratio = y_ov / min_h

        same_col_conflict = False
        for prev in bands[-1]:
            if _overlap_width(tok.x_min, tok.x_max, prev.x_min, prev.x_max) > 0.0:
                p_ov = max(0.0, min(tok.y_max, prev.y_max) - max(tok.y_min, prev.y_min))
                p_min_h = max(1.0, min(tok.y_max - tok.y_min, prev.y_max - prev.y_min))
                if (p_ov / p_min_h) <= 0.48:
                    same_col_conflict = True
                    break

        if not same_col_conflict and (ratio >= 0.40 or abs(tok.y_mid - ((band_y0 + band_y1) / 2.0)) <= max(12.0, (band_y1 - band_y0) * 0.85)):
            bands[-1].append(tok)
            # Keep running median-ish band extent without letting tall outliers swallow next row
            ys0 = sorted(t.y_min for t in bands[-1])
            ys1 = sorted(t.y_max for t in bands[-1])
            band_y0 = ys0[len(ys0) // 2]
            band_y1 = ys1[len(ys1) // 2]
        else:
            bands.append([tok])
            band_y0 = tok.y_min
            band_y1 = tok.y_max
    return bands


def _is_totals_or_stop_band(
    band: List[Any],
    stop_kws_norm: Tuple[str, ...],
    totals_kws_norm: Tuple[str, ...],
) -> Tuple[bool, bool]:
    """
    Returns (is_stop, is_totals) checking both LTR and RTL token order so
    Arabic multi-token phrases like 'اجمالى الفاتورة' are always recognized.
    """
    ltr_text = _norm_ar(" ".join(t.text for t in sorted(band, key=lambda x: x.x_min))).lower()
    rtl_text = _norm_ar(" ".join(t.text for t in sorted(band, key=lambda x: x.x_min, reverse=True))).lower()
    is_totals = any(k in ltr_text or k in rtl_text for k in totals_kws_norm)
    if not is_totals:
        for line_txt in (ltr_text, rtl_text):
            if any(SequenceMatcher(None, line_txt, k).ratio() >= 0.82 for k in totals_kws_norm if len(k) >= 6):
                is_totals = True
                break
    is_stop = is_totals or any(k in ltr_text or k in rtl_text for k in stop_kws_norm)
    return is_stop, is_totals


def _infer_unknown_columns(
    rows: List[ExtractedTableRow],
    active_bounds: List[Tuple[str, float, float, str]],
) -> List[str]:
    """
    Classify unknown_* columns from the content types of their body cells.
    Returns list of inferred/uncertain warnings if any roles were inferred.
    """
    if not rows:
        return []
    existing_roles = {r for r, _, _, _ in active_bounds if not r.startswith("unknown_")}
    unk_roles = [r for r, _, _, _ in active_bounds if r.startswith("unknown_")]
    if not unk_roles:
        return []

    inferred_warnings: List[str] = []
    # Arithmetic pass first: if qty & total exist and unit_price (or discount) is missing, test unknown_* numeric columns
    def _num_val(s: Optional[str]) -> Optional[Decimal]:
        if not s:
            return None
        c = _norm_digits(s).replace(",", "").replace("%", "").strip()
        try:
            return Decimal(c)
        except InvalidOperation:
            return None

    num_unknowns = [
        unk for unk in list(unk_roles)
        if [r.joined_text(unk) for r in rows if r.joined_text(unk)]
        and all(_INT_OR_DEC_RE.match(_norm_digits(r.joined_text(unk)).strip().replace(",", "")) for r in rows if r.joined_text(unk))
    ]
    if "qty" in existing_roles and "total" in existing_roles and "unit_price" not in existing_roles and num_unknowns:
        for cand_p in list(num_unknowns):
            rest_unk = [u for u in num_unknowns if u != cand_p]
            disc_cands: List[Optional[str]] = rest_unk + ([None] if "discount" in existing_roles else [None])
            matched_disc: Optional[str] = None
            reconciled_cnt = 0
            for r in rows:
                q_val, _ = parse_compound_quantity(r.joined_text("qty"))
                p_val = _num_val(r.joined_text(cand_p))
                t_val = _num_val(r.joined_text("total"))
                if q_val is None or p_val is None or t_val is None or q_val <= 0 or p_val <= 0 or t_val <= 0:
                    continue
                gross = q_val * p_val
                if "discount" in existing_roles:
                    d_val = _num_val(r.joined_text("discount")) or Decimal("0")
                    if abs(gross * (Decimal("1") - d_val / Decimal("100")) - t_val) <= Decimal("2.0") or abs(gross - d_val - t_val) <= Decimal("2.0"):
                        reconciled_cnt += 1
                else:
                    for dc in disc_cands:
                        d_val = (_num_val(r.joined_text(dc)) if dc else None) or Decimal("0")
                        if abs(gross * (Decimal("1") - d_val / Decimal("100")) - t_val) <= Decimal("2.0") or abs(gross - d_val - t_val) <= Decimal("2.0"):
                            reconciled_cnt += 1
                            if dc and matched_disc is None:
                                matched_disc = dc
                            break
            if reconciled_cnt >= 1 and reconciled_cnt == sum(1 for r in rows if r.joined_text("total")):
                for target_r, unk_col in [("unit_price", cand_p)] + ([("discount", matched_disc)] if matched_disc and "discount" not in existing_roles else []):
                    existing_roles.add(target_r)
                    if unk_col in unk_roles:
                        unk_roles.remove(unk_col)
                    for r in rows:
                        if unk_col in r.cells:
                            moved = r.cells.pop(unk_col)
                            for c in moved:
                                c.column_role = target_r
                                c.assigned_by = "inferred_from_arithmetic"
                            r.cells.setdefault(target_r, []).extend(moved)
                            if target_r in r.missing_cells:
                                r.missing_cells.remove(target_r)
                    inferred_warnings.append(f"unfamiliar/uncertain column role inferred: {target_r}")
                break

    for unk in unk_roles:
        vals = [r.joined_text(unk) for r in rows if r.joined_text(unk)]
        if not vals:
            continue
        norm_vals = [_norm_digits(v).strip() for v in vals]

        target_role: Optional[str] = None
        if all(_DATE_LIKE_RE.match(p) for v in norm_vals for p in v.split()):
            target_role = "batch_expiry"
        elif any(_DATE_LIKE_RE.match(p) for v in norm_vals for p in v.split()) and "batch_expiry" not in existing_roles:
            target_role = "batch_expiry"
        elif all(_LOC_LIKE_RE.match(v) or re.match(r"^[0-9A-Za-z]-\d{1,3}-\d{1,3}$", v) for v in norm_vals) and "location" not in existing_roles:
            target_role = "location"
        elif any("%" in v for v in norm_vals) and "discount" not in existing_roles:
            target_role = "discount"
        elif all(re.match(r"^\d+$", v) or _COMPOUND_QTY_RE.match(v) for v in norm_vals) and "qty" not in existing_roles:
            target_role = "qty"
        elif all(_INT_OR_DEC_RE.match(v.replace(",", "")) for v in norm_vals):
            if "unit_price" not in existing_roles:
                target_role = "unit_price"
            elif "total" not in existing_roles:
                target_role = "total"
            elif "discount" not in existing_roles:
                target_role = "discount"

        if target_role:
            existing_roles.add(target_role)
            for r in rows:
                if unk in r.cells:
                    moved = r.cells.pop(unk)
                    for c in moved:
                        c.column_role = target_role
                        c.assigned_by = "inferred_from_content"
                    r.cells.setdefault(target_role, []).extend(moved)
                    if target_role in r.missing_cells:
                        r.missing_cells.remove(target_role)
                    if target_role not in ("batch_expiry", "unit_price", "public_price", "total", "qty", "discount"):
                        r.needs_review = True
                        r.cell_warnings[target_role] = f"Column role '{target_role}' inferred from cell content (header unreadable)"
            inferred_warnings.append(f"unfamiliar/uncertain column role inferred: {target_role}")

    return inferred_warnings


def extract_table_rows(
    tokens: List[Any],
    doc_type: Optional[str] = None,
) -> TableExtractionResult:
    """
    Generic geometry-based table extractor.
    Supports RTL/LTR reordered columns, wrapped product names, scoped stop keywords,
    and per-column content-pattern cross-validation.
    """
    if not tokens:
        return TableExtractionResult(rows=[], column_bounds=[])

    stop_kws = list(GLOBAL_STOP_KEYWORDS)
    if doc_type and doc_type in DOC_TYPE_STOP_KEYWORDS:
        stop_kws.extend(DOC_TYPE_STOP_KEYWORDS[doc_type])
    stop_kws_norm = tuple(_norm_ar(k).lower() for k in stop_kws)
    totals_kws_norm = tuple(_norm_ar(k).lower() for k in TOTALS_STOP_KEYWORDS)

    pages = sorted({t.page for t in tokens})
    all_rows: List[ExtractedTableRow] = []
    detected_bounds: List[Tuple[str, float, float]] = []
    inferred_warnings: List[str] = []

    for page_num in pages:
        page_toks = [t for t in tokens if t.page == page_num and (t.text or "").strip()]
        if not page_toks:
            continue

        heights = sorted(max(8.0, t.y_max - t.y_min) for t in page_toks)
        median_h = heights[len(heights) // 2] if heights else 20.0
        bands = _band_tokens_by_y_overlap(page_toks)

        active_bounds: List[Tuple[str, float, float, str]] = []
        last_table_bounds: List[Tuple[str, float, float, str]] = []
        row_idx = 0

        for b_idx, band in enumerate(bands):
            # Merge horizontally adjacent tokens on the band when their combined text is a known header (e.g. "اسم" + "الصنف", "الشر" + "كة")
            band_ltr = sorted(band, key=lambda t: t.x_min)
            merged_band: List[Any] = []
            bi = 0
            while bi < len(band_ltr):
                cur_t = band_ltr[bi]
                if bi + 1 < len(band_ltr):
                    nxt_t = band_ltr[bi + 1]
                    gap = nxt_t.x_min - cur_t.x_max
                    if gap <= median_h * 1.4:
                        comb_ltr = f"{cur_t.text} {nxt_t.text}"
                        comb_rtl = f"{nxt_t.text} {cur_t.text}"
                        comb_tight = f"{nxt_t.text}{cur_t.text}"
                        exact_aliases = {
                            _norm_ar(a).lower()
                            for _, aliases in HEADER_ALIASES
                            for a in aliases
                        }
                        chosen_comb = None
                        for cand_c in (comb_rtl, comb_ltr, comb_tight):
                            if classify_header(cand_c) is not None and (
                                (classify_header(cur_t.text) is None and classify_header(nxt_t.text) is None)
                                or _norm_ar(cand_c).lower() in exact_aliases
                            ):
                                chosen_comb = cand_c
                                break
                        if chosen_comb is not None:
                            merged_band.append(type(cur_t)(
                                text=chosen_comb,
                                x_min=min(cur_t.x_min, nxt_t.x_min),
                                x_max=max(cur_t.x_max, nxt_t.x_max),
                                y_min=min(cur_t.y_min, nxt_t.y_min),
                                y_max=max(cur_t.y_max, nxt_t.y_max),
                                y_mid=(cur_t.y_mid + nxt_t.y_mid) / 2.0,
                                conf=min(float(getattr(cur_t, "conf", 0.0)), float(getattr(nxt_t, "conf", 0.0))),
                                page=cur_t.page,
                            ))
                            bi += 2
                            continue
                merged_band.append(cur_t)
                bi += 1

            # Split single tokens that contain two distinct header aliases (e.g. "السعر الخصم")
            split_band: List[Any] = []
            for tok in merged_band:
                words = (tok.text or "").split()
                if len(words) == 2 and classify_header(tok.text) is not None:
                    r0 = classify_header(words[0])
                    r1 = classify_header(words[1])
                    if r0 and r1 and r0 != r1:
                        mid_x = (tok.x_min + tok.x_max) / 2.0
                        # In RTL Arabic headers, first logical word (words[0]) sits on the right half
                        is_ar_tok = bool(_AR_CHAR_RE.search(tok.text or ""))
                        w0_bounds = (mid_x, tok.x_max) if is_ar_tok else (tok.x_min, mid_x)
                        w1_bounds = (tok.x_min, mid_x) if is_ar_tok else (mid_x, tok.x_max)
                        for w_txt, (bx0, bx1) in ((words[0], w0_bounds), (words[1], w1_bounds)):
                            split_band.append(type(tok)(
                                text=w_txt,
                                x_min=bx0,
                                x_max=bx1,
                                y_min=tok.y_min,
                                y_max=tok.y_max,
                                y_mid=tok.y_mid,
                                conf=float(getattr(tok, "conf", 0.0)),
                                page=tok.page,
                            ))
                        continue
                split_band.append(tok)

            is_hdr_stop, is_hdr_totals = _is_totals_or_stop_band(band, stop_kws_norm, totals_kws_norm)

            hdr_cols: List[Tuple[str, float, float, str]] = []
            unknown_candidates: List[Tuple[str, float, float, str]] = []
            unk_i = 0
            for tok in split_band:
                role = classify_header(tok.text)
                if role:
                    hdr_cols.append((role, tok.x_min, tok.x_max, tok.text))
                elif re.search(r"[A-Za-z\u0600-\u06FF]", tok.text or ""):
                    unk_i += 1
                    unknown_candidates.append((f"unknown_{unk_i}", tok.x_min, tok.x_max, tok.text))

            distinct_roles = {r for r, _, _, _ in hdr_cols}
            # A genuine table header has "item" + >=2 other column roles (even though it contains "الاجمالي");
            # a totals/footer band has stop/totals keywords without a full table header.
            if (is_hdr_stop or is_hdr_totals) and not ("item" in distinct_roles and len(distinct_roles) >= 3):
                if active_bounds:
                    has_row_nums = any(
                        classify_header(t.text) is None and re.match(r"^\d+(?:[.,]\d+)?%?$", _norm_digits(t.text).strip())
                        for t in band
                    )
                    if is_hdr_totals or not has_row_nums:
                        active_bounds = []
                continue
            # Merge skewed adjacent header bands ONLY while searching for the header (before active_bounds is set)
            if not active_bounds and hdr_cols and (
                "item" not in distinct_roles
                or len(distinct_roles) < 3
                or ("unit_price" not in distinct_roles and "public_price" not in distinct_roles)
            ):
                cur_y_mid = sum(t.y_mid for t in band) / len(band)
                for back in (1, 2):
                    if b_idx - back < 0:
                        continue
                    prev_band = bands[b_idx - back]
                    p_stop, p_tot = _is_totals_or_stop_band(prev_band, stop_kws_norm, totals_kws_norm)
                    if p_stop or p_tot:
                        continue
                    prev_y_mid = sum(t.y_mid for t in prev_band) / len(prev_band)
                    if abs(cur_y_mid - prev_y_mid) <= median_h * 2.0:
                        for tok in prev_band:
                            words = (tok.text or "").split()
                            sub_toks = [tok]
                            if len(words) == 2 and classify_header(tok.text) is not None:
                                r0, r1 = classify_header(words[0]), classify_header(words[1])
                                if r0 and r1 and r0 != r1:
                                    mid_x = (tok.x_min + tok.x_max) / 2.0
                                    is_ar_tok = bool(_AR_CHAR_RE.search(tok.text or ""))
                                    w0_b = (mid_x, tok.x_max) if is_ar_tok else (tok.x_min, mid_x)
                                    w1_b = (tok.x_min, mid_x) if is_ar_tok else (mid_x, tok.x_max)
                                    sub_toks = [
                                        type(tok)(text=words[0], x_min=w0_b[0], x_max=w0_b[1], y_min=tok.y_min, y_max=tok.y_max, y_mid=tok.y_mid, conf=float(getattr(tok, "conf", 0.0)), page=tok.page),
                                        type(tok)(text=words[1], x_min=w1_b[0], x_max=w1_b[1], y_min=tok.y_min, y_max=tok.y_max, y_mid=tok.y_mid, conf=float(getattr(tok, "conf", 0.0)), page=tok.page),
                                    ]
                            for st in sub_toks:
                                role = classify_header(st.text)
                                if role and role not in distinct_roles:
                                    hdr_cols.append((role, st.x_min, st.x_max, st.text))
                        distinct_roles = {r for r, _, _, _ in hdr_cols}
            if "item" not in distinct_roles and len(distinct_roles) >= 3 and unknown_candidates:
                # Infer widest text unknown_* column as 'item' when item header had heavy OCR noise
                widest = max(unknown_candidates, key=lambda c: c[2] - c[1])
                unknown_candidates.remove(widest)
                hdr_cols.append(("item", widest[1], widest[2], widest[3]))
                distinct_roles = {r for r, _, _, _ in hdr_cols}
            if "item" in distinct_roles and len(distinct_roles) >= 3:
                combined_hdr = hdr_cols + unknown_candidates
                combined_hdr.sort(key=lambda c: c[1])
                active_bounds = []
                for idx, (role, x0, x1, hdr_text) in enumerate(combined_hdr):
                    lb = 0.0 if idx == 0 else (combined_hdr[idx - 1][2] + x0) / 2.0
                    rb = 1e9 if idx == len(combined_hdr) - 1 else (x1 + combined_hdr[idx + 1][1]) / 2.0
                    active_bounds.append((role, lb, rb, hdr_text))
                detected_bounds = [(r, lb, rb) for r, lb, rb, _ in active_bounds if not r.startswith("unknown_")]
                last_table_bounds = list(active_bounds)
                continue

            if not active_bounds:
                continue

            band_y0 = min(t.y_min for t in band)
            band_y1 = max(t.y_max for t in band)
            if all_rows and (band_y0 - all_rows[-1].y_max) > median_h * 8.0:
                active_bounds = []
                continue

            is_stop, is_totals = _is_totals_or_stop_band(band, stop_kws_norm, totals_kws_norm)
            has_row_nums = any(
                classify_header(t.text) is None and re.match(r"^\d+(?:[.,]\d+)?%?$", _norm_digits(t.text).strip())
                for t in band
            )
            if is_totals or (is_stop and not has_row_nums):
                active_bounds = []
                continue

            row_cells: Dict[str, List[TableCell]] = {}
            boundary_tol = max(4.0, median_h * 0.25)
            near_boundary_roles: set[str] = set()
            for tok in band:
                for seg_text, assigned, lb, rb, hdr_text, assigned_by in _split_spanning_token(tok, active_bounds):
                    is_num_seg = bool(re.search(r"\d", _norm_digits(seg_text)))
                    if is_num_seg and assigned in ("qty", "unit_price", "public_price", "total", "discount"):
                        if (lb > 0.0 and abs(tok.x_min - lb) <= boundary_tol) or (rb < 1e8 and abs(tok.x_max - rb) <= boundary_tol):
                            near_boundary_roles.add(assigned)
                    row_cells.setdefault(assigned, []).append(
                        TableCell(
                            original_text=seg_text,
                            normalized_text=_norm_digits(seg_text).strip(),
                            bbox=[tok.x_min, tok.y_min, tok.x_max, tok.y_max],
                            page=page_num,
                            confidence=float(getattr(tok, "conf", 0.0)),
                            row_index=row_idx + 1,
                            column_role=assigned,
                            header_text=hdr_text,
                            band_interval=[lb, rb],
                            assigned_by=assigned_by,
                        )
                    )

            # Merge adjacent non-numeric text token into 'item' when item holds only a fragment
            # and the token sits at/near item's right edge inside a numeric column.
            if "item" in row_cells and row_cells["item"]:
                item_toks = row_cells["item"]
                item_txt = " ".join(c.original_text.strip() for c in item_toks if c.original_text.strip())
                if len(item_toks) <= 2 and len(item_txt) <= 14:
                    item_x_max = max(c.bbox[2] for c in item_toks)
                    item_h = max(8.0, max(c.bbox[3] - c.bbox[1] for c in item_toks))
                    adj_tol = max(12.0, item_h * 0.8)
                    for num_role in ("qty", "unit_price", "public_price", "total", "discount"):
                        if num_role not in row_cells:
                            continue
                        kept: List[TableCell] = []
                        for c in row_cells[num_role]:
                            txt_c = (c.original_text or "").strip()
                            is_alpha_only = bool(re.search(r"[A-Za-z\u0600-\u06FF]", txt_c)) and not re.search(r"\d", _norm_digits(txt_c))
                            gap = c.bbox[0] - item_x_max
                            if is_alpha_only and -4.0 <= gap <= adj_tol:
                                c.column_role = "item"
                                c.assigned_by = "adjacent_item_merge"
                                row_cells["item"].append(c)
                                item_x_max = max(item_x_max, c.bbox[2])
                            else:
                                kept.append(c)
                        if kept:
                            row_cells[num_role] = kept
                        else:
                            del row_cells[num_role]

            has_numeric_col = any(
                r in row_cells
                for r in ("qty", "unit_price", "public_price", "total", "discount")
            ) or any(
                r.startswith("unknown_")
                and any(re.match(r"^\d+(?:[.,]\d+)?%?$", c.normalized_text.replace(",", "")) for c in cl)
                for r, cl in row_cells.items()
            )
            has_item = "item" in row_cells and any(
                re.search(r"[A-Za-z\u0600-\u06FF]", c.original_text) for c in row_cells["item"]
            )

            band_y0 = min(t.y_min for t in band)
            band_y1 = max(t.y_max for t in band)

            if has_item and not has_numeric_col and all_rows and not is_stop:
                prev_row = all_rows[-1]
                prev_h = max(12.0, prev_row.y_max - prev_row.y_min)
                if (band_y0 - prev_row.y_max) <= prev_h * 1.2:
                    for c in row_cells["item"]:
                        c.row_index = prev_row.row_index
                        prev_row.cells.setdefault("item", []).append(c)
                    prev_row.y_max = max(prev_row.y_max, band_y1)
                continue

            # Require at least 2 non-empty typed cells and at least one known numeric role
            # (or an unknown numeric cell alongside a non-zero number, excluding lone 0.00 tax/footer rows)
            known_num = any(r in row_cells for r in ("qty", "unit_price", "public_price", "total", "discount"))
            typed_count = sum(1 for r, cl in row_cells.items() if cl)
            if (
                not has_item
                or not has_numeric_col
                or typed_count < 2
                or (not known_num and not any(
                    c.normalized_text not in ("0", "0.0", "0.00", "0.000")
                    for cl in row_cells.values() for c in cl
                ))
            ):
                continue

            row_idx += 1
            for cells_list in row_cells.values():
                for c in cells_list:
                    c.row_index = row_idx
            expected_roles = [r for r, _, _, _ in active_bounds if not r.startswith("unknown_")]
            missing = [r for r in expected_roles if r not in row_cells]
            new_row = ExtractedTableRow(
                row_index=row_idx,
                y_min=band_y0,
                y_max=band_y1,
                cells=row_cells,
                missing_cells=missing,
            )
            for nb_role in near_boundary_roles:
                if nb_role in new_row.cells:
                    new_row.cell_warnings[nb_role] = "numeric token sits near column boundary"
                    new_row.needs_review = True
            _check_and_reconcile_row(new_row, active_bounds)
            new_row.missing_cells = [r for r in expected_roles if r not in new_row.cells]
            all_rows.append(new_row)

        unfamiliar_layout = False
        if last_table_bounds or all_rows:
            # Merge any adjacent unknown_* column on the outer edge of 'item' when its body cells hold product words (not row numbers)
            b_list = last_table_bounds or active_bounds
            item_indices = [i for i, b in enumerate(b_list) if b[0] == "item"]
            if item_indices and all_rows:
                item_idx = item_indices[0]
                for adj_idx in (item_idx - 1, item_idx + 1):
                    if 0 <= adj_idx < len(b_list) and b_list[adj_idx][0].startswith("unknown_"):
                        unk_role = b_list[adj_idx][0]
                        unk_vals = [r.joined_text(unk_role) for r in all_rows if r.joined_text(unk_role)]
                        if unk_vals and any(re.search(r"[A-Za-z\u0600-\u06FF]", v) for v in unk_vals):
                            for r in all_rows:
                                if unk_role in r.cells:
                                    moved_toks = r.cells.pop(unk_role)
                                    for c in moved_toks:
                                        c.column_role = "item"
                                        c.assigned_by = "item_edge_merge"
                                    r.cells.setdefault("item", []).extend(moved_toks)
            inferred_warnings.extend(_infer_unknown_columns(all_rows, last_table_bounds or active_bounds))
            # Filter out any trailing footer/tax row that has zero valid numeric cells after inference
            # and require at least 2 core cells (row_index, qty, unit_price, public_price, total)
            all_rows = [
                r for r in all_rows
                if sum(1 for k in ("row_index", "qty", "unit_price", "public_price", "total") if k in r.cells) >= 2
                and any(
                    k in r.cells
                    and _cell_matches_role(k, r.joined_text(k) or "")
                    for k in ("qty", "unit_price", "public_price", "total")
                )
            ]
        else:
            # Header band yielded fewer than three recognised column roles:
            # treat as unfamiliar layout, route to review, and do not guess column mapping.
            unfamiliar_layout = True
            inferred_warnings.append("unfamiliar layout: header band yielded fewer than three recognised column roles")

    # Per-column content-pattern cross-check
    low_conf_cols: List[str] = []
    warnings: List[str] = []
    col_roles = {r for r, _, _ in detected_bounds}
    for role in ("qty", "unit_price", "public_price", "total", "discount", "location"):
        if role not in col_roles or not all_rows:
            continue
        vals = [r.joined_text(role) for r in all_rows if r.joined_text(role) is not None]
        if vals and any(not _cell_matches_role(role, v) for v in vals):
            low_conf_cols.append(role)

    if "public_price" in col_roles and "unit_price" not in col_roles:
        warnings.append("public_price present without unit_price; requires human confirmation")
    if low_conf_cols:
        warnings.append(f"unfamiliar layout: low-confidence columns {', '.join(sorted(low_conf_cols))}")
    warnings.extend(inferred_warnings)
    for r in all_rows:
        for role, msg in r.cell_warnings.items():
            warnings.append(f"row {r.row_index}: {msg}")

    return TableExtractionResult(
        rows=all_rows,
        column_bounds=detected_bounds,
        low_confidence_columns=low_conf_cols,
        warnings=warnings,
        unfamiliar_layout=unfamiliar_layout,
    )
