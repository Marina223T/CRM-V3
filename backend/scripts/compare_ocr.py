"""Measure reading accuracy per field, per backend, on invoices whose correct values you wrote.

1) python compare.py --template invoices/         -> writes truth.json to fill in
2) fill truth.json by hand from the paper invoices
3) python compare.py invoices/ truth.json --backends groq,gemini
The key number is "silent errors": wrong values that the system did NOT flag for review.
"""
import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import extractor
from arabic import normalize_arabic
from invoice_schema import validate
from normalize import clean, normalize

TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf"}
HEADER = ["order_number", "supplier_name", "supply_date", "order_total"]
ITEM = ["product_name", "quantity", "batch_no", "expiry_date", "unit_price", "line_total"]
NUMERIC = {"order_total", "quantity", "unit_price", "line_total"}
NAMES = {"supplier_name", "product_name"}


def same(field, truth, got) -> bool:
    t = "" if truth is None else str(truth).strip()
    g = "" if got is None else str(got).strip()
    if field in NUMERIC:
        if not t or not g:
            return t == g
        try:
            return Decimal(clean(t).replace(",", "")) == Decimal(g)
        except InvalidOperation:
            return False
    if field in NAMES:
        return normalize_arabic(t) == normalize_arabic(g)
    return clean(t).casefold() == clean(g).casefold()


def files_in(folder: Path):
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in TYPES)


def write_template(folder: Path):
    blank_item = {k: "" for k in ITEM}
    truth = {p.name: {**{k: "" for k in HEADER}, "items": [dict(blank_item)]} for p in files_in(folder)}
    Path("truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), "utf-8")
    print(f"wrote truth.json for {len(truth)} files. Fill it in, then run the comparison.")


def evaluate(folder: Path, truth: dict, backend: str):
    stats = {}                     # field -> [correct, total]
    silent, flagged_wrong, failed, details = [], [], [], []

    def count(field, ok):
        c = stats.setdefault(field, [0, 0])
        c[0] += ok
        c[1] += 1

    for name, expected in truth.items():
        path = folder / name
        try:
            raw = extractor.extract(path.read_bytes(), TYPES[path.suffix.lower()], backend=backend)
            invoice, issues = normalize(raw)
            issues = issues + validate(invoice)
        except Exception as exc:
            failed.append(f"{name}: {exc}")
            continue
        got = invoice.model_dump(mode="json")
        wrong = []
        for field in HEADER:
            ok = same(field, expected.get(field), got.get(field))
            count(field, ok)
            if not ok:
                wrong.append(f"{field}: expected '{expected.get(field)}' got '{got.get(field)}'")
        want_items, got_items = expected.get("items", []), got["items"]
        if len(want_items) != len(got_items):
            wrong.append(f"item count: expected {len(want_items)} got {len(got_items)}")
        for i, want in enumerate(want_items):
            have = got_items[i] if i < len(got_items) else {}
            for field in ITEM:
                ok = same(field, want.get(field), have.get(field))
                count(field, ok)
                if not ok:
                    wrong.append(f"item {i + 1} {field}: expected '{want.get(field)}' got '{have.get(field)}'")
        if wrong:
            (flagged_wrong if issues else silent).append(name)
        details.append((name, wrong, issues))
    return stats, silent, flagged_wrong, failed, details


def report(backend, model, result, verbose):
    stats, silent, flagged_wrong, failed, details = result
    print(f"\n=== {backend} ({model}) ===")
    for field, (ok, total) in stats.items():
        print(f"  {field:14s} {ok}/{total}  {100 * ok / total:5.1f}%")
    print(f"  files with errors the system flagged for review : {len(flagged_wrong)}")
    print(f"  files with SILENT errors (wrong, not flagged)   : {len(silent)} {silent}")
    for f in failed:
        print(f"  FAILED {f}")
    if verbose:
        for name, wrong, issues in details:
            for w in wrong:
                print(f"  - {name}: {w}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("truth", nargs="?")
    ap.add_argument("--template", action="store_true")
    ap.add_argument("--backends", default="groq,gemini")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    folder = Path(args.folder)
    if args.template:
        return write_template(folder)
    truth = json.loads(Path(args.truth).read_text("utf-8"))
    for backend in args.backends.split(","):
        backend = backend.strip()
        model = extractor.DEFAULT_MODELS.get(backend, "?") if backend != extractor.BACKEND else extractor.MODEL
        report(backend, model, evaluate(folder, truth, backend), args.verbose)


if __name__ == "__main__":
    sys.exit(main())
