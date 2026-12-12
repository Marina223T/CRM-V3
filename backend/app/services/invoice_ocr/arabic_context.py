"""
Local Arabic Contextual Understanding & Conservative Entity Resolution.
100% local, deterministic, no external AI/cloud calls.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


ENTITY_PREFIXES: Tuple[Tuple[str, str], ...] = (
    ("مخزن", "warehouse"),
    ("صيدلية", "pharmacy"),
    ("صيدليات", "pharmacy"),
    ("شركة", "company"),
    ("مستشفى", "hospital"),
    ("عيادة", "clinic"),
    ("مركز", "center"),
)

# Representative Egyptian governorates & major cities for local context extraction
EGYPT_CITIES: Tuple[str, ...] = (
    "القاهرة",
    "الجيزة",
    "الإسكندرية",
    "المنصورة",
    "طنطا",
    "الزقازيق",
    "سمنود",
    "المحلة",
    "دمياط",
    "بورسعيد",
    "الإسماعيلية",
    "السويس",
    "بنها",
    "شبين الكوم",
    "دمنهور",
    "كفر الشيخ",
    "الفيوم",
    "بني سويف",
    "المنيا",
    "أسيوط",
    "سوهاج",
    "قنا",
    "الأقصر",
    "أسوان",
)


def normalize_arabic_ocr(text: str) -> str:
    """Conservative Arabic normalization: alef/taa marbuta/alef maksura, diacritics, and whitespace."""
    if not text:
        return ""
    s = re.sub(r"[\u064B-\u065F\u0670]", "", text)
    s = re.sub(r"[أإآ]", "ا", s)
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = re.sub(r"\s+", " ", s).strip()
    return s


@dataclass
class ArabicEntityContext:
    original_text: str
    reconstructed_text: str
    normalized_text: str
    entity_type: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None


def extract_arabic_entity_context(raw_text: str) -> ArabicEntityContext:
    """
    Extracts business entity type, city, street/address fragments, and reconstructs
    split Arabic entity lines without modifying numbers, batch codes, or dates.
    """
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    reconstructed_lines: List[str] = []
    i = 0
    while i < len(lines):
        cur = lines[i]
        cur_norm = normalize_arabic_ocr(cur)
        starts_with_entity = any(cur_norm.startswith(normalize_arabic_ocr(p)) for p, _ in ENTITY_PREFIXES)
        if starts_with_entity and i + 1 < len(lines):
            nxt = lines[i + 1]
            # Join continuation line if it is Arabic text without a new label or total
            if re.search(r"[\u0600-\u06FF]", nxt) and not re.search(
                r"^(?:Total|Phone|DATE|BILL|مطلوب|الاجمال|رقم|تاريخ|العنوان|الموظف)", nxt, re.IGNORECASE
            ):
                # Merge single-letter split across line break (e.g. "اشو\nب" -> "اشوب")
                if len(nxt.split()[0]) == 1 and re.search(r"[\u0600-\u06FF]", cur[-1]):
                    cur = cur + nxt
                else:
                    cur = cur + " " + nxt
                i += 2
                reconstructed_lines.append(cur)
                continue
        reconstructed_lines.append(cur)
        i += 1

    # Pick the best entity-bearing line if present
    entity_line = ""
    entity_type: Optional[str] = None
    for ln in reconstructed_lines:
        ln_norm = normalize_arabic_ocr(ln)
        for prefix, etype in ENTITY_PREFIXES:
            if normalize_arabic_ocr(prefix) in ln_norm:
                entity_line = ln
                entity_type = etype
                break
        if entity_line:
            break

    address: Optional[str] = None
    for ln in reconstructed_lines:
        m_addr = re.search(r"(?:العنوان|شارع)\s*[:\-]?\s*([^\n]+)", ln)
        if m_addr:
            address = m_addr.group(0).strip()
            break

    city: Optional[str] = None
    full_norm = normalize_arabic_ocr(" ".join(reconstructed_lines))
    for c in EGYPT_CITIES:
        c_norm = normalize_arabic_ocr(c)
        if c_norm in full_norm:
            city = c
            break

    base_text = entity_line or (reconstructed_lines[0] if reconstructed_lines else "")
    return ArabicEntityContext(
        original_text=entity_line or raw_text.strip(),
        reconstructed_text=base_text,
        normalized_text=normalize_arabic_ocr(base_text),
        entity_type=entity_type,
        city=city,
        address=address,
    )


@dataclass
class EntityCandidate:
    record_id: str
    record_type: str  # distributor | warehouse | hco
    display_name: str
    score: float
    evidence: List[str] = field(default_factory=list)


@dataclass
class EntityResolutionResult:
    original_ocr_text: str
    normalized_text: str
    suggested_name: str
    entity_type: Optional[str]
    city: Optional[str]
    address: Optional[str]
    ambiguity_status: str  # matched | ambiguous | unmatched
    selected_candidate: Optional[EntityCandidate] = None
    candidates: List[EntityCandidate] = field(default_factory=list)


def score_customer_candidates(
    context: ArabicEntityContext,
    records: List[Dict[str, Any]],
) -> EntityResolutionResult:
    """
    Conservative multi-signal entity resolution against active customer/warehouse/HCO records.
    Each record dict: {id, type, name, name_ar, city, address}.
    """
    q_norm = context.normalized_text
    scored: List[EntityCandidate] = []

    for rec in records:
        ev: List[str] = []
        best_name_score = 0.0
        for nm in filter(None, [rec.get("name"), rec.get("name_ar")]):
            nm_norm = normalize_arabic_ocr(str(nm)).lower()
            if not nm_norm or not q_norm:
                continue
            s = difflib.SequenceMatcher(None, q_norm.lower(), nm_norm).ratio()
            if len(nm_norm) >= 5 and (nm_norm in q_norm.lower() or q_norm.lower() in nm_norm):
                s = max(s, 0.88)
            if s > best_name_score:
                best_name_score = s

        if best_name_score < 0.45:
            continue
        ev.append(f"name_similarity={best_name_score:.2f}")

        bonus = 0.0
        if context.entity_type == "warehouse" and rec.get("type") == "warehouse":
            bonus += 0.05
            ev.append("entity_type=warehouse")
        elif context.entity_type in ("pharmacy", "hospital", "clinic") and rec.get("type") == "hco":
            bonus += 0.05
            ev.append(f"entity_type={context.entity_type}")

        rec_city = normalize_arabic_ocr(str(rec.get("city") or ""))
        if context.city and rec_city and normalize_arabic_ocr(context.city) == rec_city:
            bonus += 0.07
            ev.append(f"city_match={context.city}")

        final_score = min(1.0, round(best_name_score + bonus, 4))
        scored.append(
            EntityCandidate(
                record_id=str(rec["id"]),
                record_type=str(rec["type"]),
                display_name=str(rec.get("name_ar") or rec.get("name") or ""),
                score=final_score,
                evidence=ev,
            )
        )

    scored.sort(key=lambda c: c.score, reverse=True)
    top = scored[:5]

    if not top or top[0].score < 0.65:
        return EntityResolutionResult(
            original_ocr_text=context.original_text,
            normalized_text=context.normalized_text,
            suggested_name=context.reconstructed_text,
            entity_type=context.entity_type,
            city=context.city,
            address=context.address,
            ambiguity_status="unmatched",
            candidates=top,
        )

    # Ambiguous if medium confidence OR two candidates are within 0.05 of each other
    is_close_tie = len(top) >= 2 and (top[0].score - top[1].score) < 0.05
    if top[0].score < 0.85 or is_close_tie:
        return EntityResolutionResult(
            original_ocr_text=context.original_text,
            normalized_text=context.normalized_text,
            suggested_name=context.reconstructed_text,
            entity_type=context.entity_type,
            city=context.city,
            address=context.address,
            ambiguity_status="ambiguous",
            candidates=top,
        )

    return EntityResolutionResult(
        original_ocr_text=context.original_text,
        normalized_text=context.normalized_text,
        suggested_name=context.reconstructed_text,
        entity_type=context.entity_type,
        city=context.city,
        address=context.address,
        ambiguity_status="matched",
        selected_candidate=top[0],
        candidates=top,
    )
