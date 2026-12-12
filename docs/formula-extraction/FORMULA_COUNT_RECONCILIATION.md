# Formula Count Reconciliation (36 vs. 45)

## 1. Discrepancy Cause
`EXTRACTION_SUMMARY.md` previously reported **36** unique formulas due to a manual summation error. Counting the actual Formula IDs in `MASTER_FORMULA_CATALOG.md` yields **45** distinct Formula IDs:

| Module | Formula IDs | Count |
|---|---|---|
| 1. Inventory, Warehouse & Stock Movements | `F-INV-01` .. `F-INV-10` | 10 |
| 2. Sell-In & Dispatch | `F-SI-01` .. `F-SI-08` | 8 |
| 3. Sell-Out & Returns | `F-SO-01` .. `F-SO-03` | 3 |
| 4. Invoices & Credit Notes | `F-FIN-01` .. `F-FIN-05` | 5 |
| 5. Cash-In, Collections & AR Aging | `F-CASH-01` .. `F-CASH-05` | 5 |
| 6. Targets & Achievement | `F-TGT-01` .. `F-TGT-03` | 3 |
| 7. Visits, Doctors & Samples | `F-VIS-01` .. `F-VIS-03`, `F-SMP-01` | 4 |
| 8. Admin Dashboard & OCR | `F-ADM-01` .. `F-ADM-02`, `F-OCR-01` .. `F-OCR-02` | 4 |
| 9. Frontend-Only / Mock Calculations | `F-FE-01` .. `F-FE-03` | 3 |
| **Total Distinct Formula IDs** | | **45** |

## 2. Counting Methodology
- **45** distinct Formula IDs in `MASTER_FORMULA_CATALOG.md`.
- **45** unique business calculations / metric definitions (no duplicate Formula IDs exist; `F-FE-01`, `F-FE-02`, `F-FE-03` represent distinct frontend-only/mock calculation groups).
- **Sub-calculations**: `F-SI-06` (`net_factor`) is an intermediate factor used by `F-SI-07` (`Delivered Value`), and `F-INV-02` is a creation-time constant for `F-INV-01`; both are kept as separate IDs for traceability.
