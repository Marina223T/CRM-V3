"""
DEV-set runner: `python -m ocr_evaluation.run_dev [--engines paddle,local] [--label NAME] [--only SUBSTR]`

Runs the REAL pipeline (OCREngine.extract_document) on the DEV set with the cache BYPASSED and
prints one standard table. DEV set = 7 images in tests/fixtures/synthetic + 3 real invoices
(28731, 14294, 25529). The SEALED set (tests/fixtures/synthetic_sequences) is never read here.

Latency
  cold = first extraction of the process for that engine (includes model/worker load)
  warm = every image's own recompute with bypass_cache=True (models already loaded; NEVER a cache hit)

Metric definitions (per image, against the ground-truth JSON next to the image)
  lines          parsed rows / expected rows
  qty/price/disc/batch/expiry/loc/total   exact matches by row index / expected rows
  header         matching header fields / header fields present in ground truth
  inv            final order_number == GT invoice_number, and barcode decoded == GT
  shifted        cells whose value equals ANOTHER column's ground-truth value (column shift)
  needs_review   pipeline flag (extra needs_review OR validation errors OR confidence < threshold)
  WBU            wrong-but-unflagged: critical fields wrong (line count, any qty/price/discount/total,
                 invoice number, grand total) AND needs_review False
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.services.ocr_engine import OCREngine, normalize_text_numerals  # noqa: E402

FIX = BACKEND / "tests" / "fixtures"
OUT_DIR = BACKEND / "ocr_evaluation" / "benchmark_results"


def dev_set() -> List[Dict[str, Any]]:
    items = []
    for p in sorted((FIX / "synthetic").glob("*.jpg")):
        items.append({"name": p.stem, "image": p, "gt": p.with_suffix(".json")})
    for n in ("28731", "14294", "25529", "3015"):
        items.append({"name": f"real_{n}", "image": FIX / f"real_invoice_{n}.jpeg", "gt": FIX / f"real_invoice_{n}.json"})
    return items


# ─── comparison helpers ──────────────────────────────────────────────────────

def norm_ar(value: Any) -> str:
    s = unicodedata.normalize("NFKC", str(value or ""))
    s = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", s)
    s = s.translate({ord(c): "ا" for c in "أإآٱ"}).replace("ى", "ي").replace("ة", "ه")
    return " ".join(normalize_text_numerals(s).split()).lower()


def eq_num(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a).strip() == str(b).strip()


def eq_date(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    sa = a.isoformat() if hasattr(a, "isoformat") else str(a).strip()
    sb = str(b).strip()
    if len(sb) == 7 and len(sa) >= 7:
        return sa[:7] == sb
    return eq_str(sa, sb)


def eq_str(a: Any, b: Any) -> bool:
    return str(a or "").strip() == str(b or "").strip()


def count_shifted(item: Any, gt: Dict[str, Any]) -> int:
    gt_vals = {
        "qty": gt.get("quantity"),
        "price": gt.get("unit_price"),
        "disc": gt.get("discount_percent") if gt.get("discount_percent") is not None else gt.get("discount_amount"),
        "total": gt.get("line_total"),
    }
    ext = {
        "qty": item.quantity,
        "price": item.unit_price,
        "disc": item.discount_value if item.discount_value is not None else item.discount,
        "total": item.line_total,
    }
    shifted = 0
    for role, val in ext.items():
        if val is None or eq_num(val, gt_vals.get(role)):
            continue
        if any(r != role and g is not None and eq_num(val, g) for r, g in gt_vals.items()):
            shifted += 1
    return shifted


def header_checks(parsed: Any, gh: Dict[str, Any]) -> Dict[str, bool]:
    ef = parsed.extra_fields or {}
    got = {
        "invoice_number": (parsed.order_number or parsed.invoice_number),
        "invoice_date": parsed.supply_date.isoformat() if parsed.supply_date else None,
        "supplier_code": ef.get("supplier_code"),
        "supplier_name": parsed.seller_name,
        "employee_name": parsed.employee_name,
        "buyer_name": parsed.customer_name or parsed.buyer_name,
        "total_amount": parsed.total_amount,
        "tax_amount": parsed.tax_amount,
        "subtotal": parsed.subtotal,
        "previous_account_balance": parsed.previous_account_balance,
        "current_account_balance": parsed.current_account_balance,
        "print_date": ef.get("print_date"),
        "print_time": ef.get("print_time"),
    }
    res: Dict[str, bool] = {}
    for k, g in gh.items():
        if k not in got:
            continue
        v = got[k]
        if k in ("total_amount", "tax_amount", "subtotal", "previous_account_balance", "current_account_balance"):
            res[k] = eq_num(v, g)
        elif k in ("supplier_name", "employee_name", "buyer_name"):
            res[k] = norm_ar(v) == norm_ar(g)
        else:
            res[k] = eq_str(v, g)
    return res


def evaluate(parsed: Any, gt: Dict[str, Any]) -> Dict[str, Any]:
    gl = gt.get("lines", [])
    items = parsed.lines
    n = len(gl)

    def cnt(fn) -> int:
        return sum(1 for i, g in enumerate(gl) if i < len(items) and fn(items[i], g))

    row = {
        "lines": f"{len(items)}/{n}",
        "qty": f"{cnt(lambda it, g: eq_num(it.quantity, g.get('quantity')))}/{n}",
        "price": f"{cnt(lambda it, g: eq_num(it.unit_price, g.get('unit_price')))}/{n}",
        "disc": f"{cnt(lambda it, g: eq_num(it.discount_value if it.discount_value is not None else it.discount, g.get('discount_percent') if g.get('discount_percent') is not None else g.get('discount_amount')))}/{n}",
        "batch": "n/a",
        "expiry": "n/a",
        "loc": "n/a",
        "total": f"{cnt(lambda it, g: eq_num(it.line_total, g.get('line_total')))}/{n}",
    }
    nb = sum(1 for g in gl if g.get("batch_number") is not None)
    ne = sum(1 for g in gl if g.get("expiry_date") is not None)
    nl = sum(1 for g in gl if g.get("location") is not None)
    if nb:
        row["batch"] = f"{cnt(lambda it, g: g.get('batch_number') is not None and eq_str(it.batch_number, g.get('batch_number')))}/{nb}"
    if ne:
        row["expiry"] = f"{cnt(lambda it, g: g.get('expiry_date') is not None and eq_date(it.expiry_date, g.get('expiry_date')))}/{ne}"
    if nl:
        row["loc"] = f"{cnt(lambda it, g: g.get('location') is not None and eq_str(it.location, g.get('location')))}/{nl}"

    shifted = sum(count_shifted(items[i], gl[i]) for i in range(min(len(items), n)))
    hc = header_checks(parsed, gt.get("header", {}))
    row["header"] = f"{sum(hc.values())}/{len(hc)}"
    row["header_wrong"] = [k for k, ok in hc.items() if not ok]
    ef = parsed.extra_fields or {}
    bc = ef.get("barcode_value")
    gt_inv = gt.get("header", {}).get("invoice_number")
    has_bc = gt.get("has_barcode")
    if has_bc is None:
        has_bc = "barcode" in " ".join(gt.get("layout_notes") or []).lower()
    row["inv_ok"] = None if not gt_inv else eq_str(parsed.order_number or parsed.invoice_number, gt_inv)
    row["barcode"] = bc
    row["barcode_ok"] = None if not has_bc else (bc is not None and eq_str(bc, gt_inv))
    row["shifted"] = shifted

    needs_review = bool(
        ef.get("needs_review")
        or parsed.validation_errors
        or parsed.overall_confidence is None
        or float(parsed.overall_confidence) < settings.OCR_REVIEW_CONFIDENCE_THRESHOLD
    )
    row["needs_review"] = needs_review
    crit_ok = (
        len(items) == n
        and all(row[k].split("/")[0] == row[k].split("/")[1] for k in ("qty", "price", "disc", "total"))
        and (row["inv_ok"] is not False)
        and hc.get("total_amount", True)
    )
    row["crit_ok"] = crit_ok
    row["wbu"] = 1 if (not crit_ok and not needs_review) else 0

    # Cell-level flagging metrics (independent of document-level needs_review)
    val_errs = list(parsed.validation_errors or [])
    val_warns = list(parsed.validation_warnings or [])
    fmt_issues = [str(x) for x in (ef.get("format_issues") or [])]
    low_crit = [str(x) for x in (ef.get("low_confidence_critical_fields") or [])]
    role_aliases = {
        "qty": {"qty", "quantity"},
        "unit_price": {"unit_price", "price", "public_price"},
        "discount": {"discount", "discount_percent", "discount_value"},
        "line_total": {"line_total", "total"},
        "batch_number": {"batch_number", "batch", "batch_expiry"},
        "expiry_date": {"expiry_date", "expiry", "batch_expiry"},
        "location": {"location"},
    }
    wf = wnf = cff = 0
    for i, g in enumerate(gl):
        ln_num = i + 1
        line_low = any(x.startswith(f"line_{ln_num}(") or x == f"line_{ln_num}" for x in low_crit)
        line_arith_err = any(e.startswith(f"line {ln_num}:") for e in val_errs)
        it = items[i] if i < len(items) else None
        it_ef = (it.extra_fields or {}) if it is not None else {}
        cw_keys = set((it_ef.get("cell_warnings") or {}).keys())
        mc_keys = set(it_ef.get("missing_cells") or [])
        mf_keys = set(it_ef.get("missing_fields") or [])
        line_nr = bool(it_ef.get("needs_review"))

        checks = [
            ("qty", it is not None and eq_num(it.quantity, g.get("quantity"))),
            ("unit_price", it is not None and eq_num(it.unit_price, g.get("unit_price"))),
            (
                "discount",
                it is not None
                and eq_num(
                    it.discount_value if it.discount_value is not None else it.discount,
                    g.get("discount_percent") if g.get("discount_percent") is not None else g.get("discount_amount"),
                ),
            ),
            ("line_total", it is not None and eq_num(it.line_total, g.get("line_total"))),
        ]
        if g.get("batch_number") is not None:
            checks.append(("batch_number", it is not None and eq_str(it.batch_number, g.get("batch_number"))))
        if g.get("expiry_date") is not None:
            checks.append(
                (
                    "expiry_date",
                    it is not None
                    and eq_date(it.expiry_date, g.get("expiry_date")),
                )
            )
        if g.get("location") is not None:
            checks.append(("location", it is not None and eq_str(it.location, g.get("location"))))

        for role, is_ok in checks:
            aliases = role_aliases[role]
            cell_specific = bool(aliases & (cw_keys | mc_keys | mf_keys)) or any(
                f"line {ln_num}" in fi and any(a in fi for a in aliases) for fi in (fmt_issues + val_warns)
            )
            is_flagged = cell_specific or line_nr or line_low or (
                line_arith_err and role in ("qty", "unit_price", "discount", "line_total")
            )
            if not is_ok:
                if is_flagged:
                    wf += 1
                else:
                    wnf += 1
            elif is_flagged:
                cff += 1

    row["cell_wrong_flagged"] = wf
    row["cell_wrong_not_flagged"] = wnf
    row["cell_correct_falsely_flagged"] = cff
    return row


def parser_path(parsed: Any) -> str:
    for it in parsed.lines:
        tp = (it.extra_fields or {}).get("table_parser")
        if tp:
            return tp
    return settings.OCR_TABLE_PARSER if parsed.lines else "none"


def price_basis_of(parsed: Any) -> str:
    bases = []
    for it in parsed.lines:
        ef = it.extra_fields or {}
        b = ef.get("price_basis") or ef.get("price_source")
        if b:
            bases.append(str(b))
        elif it.unit_price is not None:
            bases.append("unit_price")
    if not bases:
        return "none"
    return ",".join(dict.fromkeys(bases))


def _fmt_flag(val: Optional[bool]) -> str:
    if val is None:
        return "n/a"
    return "OK" if val else "X"


def run_engine(engine: str, only: Optional[str]) -> List[Dict[str, Any]]:
    if engine == "invoice_ocr" or settings.OCR_EXTERNAL_ENABLED or settings.GEMINI_ENABLED:
        raise RuntimeError("Evaluation / DEV runs must never use external AI services.")
    settings.OCR_ENGINE = engine
    rows: List[Dict[str, Any]] = []
    first = True
    for item in dev_set():
        if only and only not in item["name"]:
            continue
        gt = json.loads(item["gt"].read_text(encoding="utf-8"))
        data = item["image"].read_bytes()
        t0 = time.perf_counter()
        parsed = OCREngine.extract_document(data, "image/jpeg", item["image"].name, bypass_cache=True)
        dt = time.perf_counter() - t0
        row = evaluate(parsed, gt)
        ef = parsed.extra_fields or {}
        timings = ef.get("timings_ms") or {}
        ocr_s = round(float(timings.get("ocr", 0)) / 1000.0, 2)
        wi = ef.get("engine_worker_info") or {}
        row.update(
            image=item["name"],
            engine=engine,
            engine_used=parsed.engine_used,
            engine_version=ef.get("engine_version"),
            fallback_reason=ef.get("fallback_reason"),
            external_used=ef.get("external_used"),
            worker_pid=wi.get("pid") or "-",
            parser=parser_path(parsed),
            price_basis=price_basis_of(parsed),
            ocr_pass=ef.get("ocr_pass"),
            ocr_time_s=ocr_s,
            total_time_s=round(dt, 2),
            latency_s=round(dt, 2),
            latency_kind="cold" if first else "warm",
            timings_ms=timings,
            conf=float(parsed.overall_confidence) if parsed.overall_confidence is not None else None,
            warnings=list(parsed.validation_warnings or []),
            errors=list(parsed.validation_errors or []),
        )
        first = False
        rows.append(row)
        print(
            f"{row['image']:34s} {engine:6s} {row['latency_kind']:4s} ocr={row['ocr_time_s']:5.2f}s tot={row['total_time_s']:5.2f}s "
            f"pid={str(row['worker_pid']):6s} lines={row['lines']} q={row['qty']} p={row['price']} d={row['disc']} b={row['batch']} "
            f"e={row['expiry']} l={row['loc']} t={row['total']} basis={row['price_basis']} hdr={row['header']} "
            f"inv={_fmt_flag(row['inv_ok'])}/bc={_fmt_flag(row['barcode_ok'])} "
            f"shift={row['shifted']} nr={row['needs_review']} wbu={row['wbu']} "
            f"eng={row['engine_used']} parser={row['parser']}",
            flush=True,
        )
    return rows


def markdown(rows: List[Dict[str, Any]], label: str) -> str:
    h = (
        "| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    out = [f"# DEV table — {label}\n", "cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute\n", h]
    for r in rows:
        c_str = f"{r.get('cell_wrong_flagged', 0)}/{r.get('cell_wrong_not_flagged', 0)}/{r.get('cell_correct_falsely_flagged', 0)}"
        out.append(
            f"| {r['image']} | {r['engine']} | {r['engine_used']} | {r['worker_pid']} | {r['parser']} | {r['price_basis']} | {r['lines']} | {r['qty']} | {r['price']} | {r['disc']} | "
            f"{r['batch']} | {r['expiry']} | {r['loc']} | {r['total']} | {r['header']} | {_fmt_flag(r['inv_ok'])} | "
            f"{_fmt_flag(r['barcode_ok'])} | {r['shifted']} | {r['needs_review']} | {r['wbu']} | {c_str} | {r['ocr_time_s']} | {r['total_time_s']} | {r['latency_kind']} |\n"
        )
    tot_wbu = sum(r["wbu"] for r in rows)
    tot_shift = sum(r["shifted"] for r in rows)
    tot_wf = sum(r.get("cell_wrong_flagged", 0) for r in rows)
    tot_wnf = sum(r.get("cell_wrong_not_flagged", 0) for r in rows)
    tot_cff = sum(r.get("cell_correct_falsely_flagged", 0) for r in rows)
    out.append(
        f"\nGATES: wrong-but-unflagged total = {tot_wbu}; shifted cells total = {tot_shift}; "
        f"cell_wrong_flagged = {tot_wf}, cell_wrong_not_flagged = {tot_wnf}, cell_correct_falsely_flagged = {tot_cff}\n"
    )
    return "".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", default="paddle,local")
    ap.add_argument("--label", default="dev")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_rows: List[Dict[str, Any]] = []
    for eng in [e.strip() for e in args.engines.split(",") if e.strip()]:
        all_rows.extend(run_engine(eng, args.only))
        (OUT_DIR / f"dev_{args.label}.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = markdown(all_rows, args.label)
    (OUT_DIR / f"dev_{args.label}.md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
