# Second-Pass Formula Validation Results

All **45** Formula IDs in `MASTER_FORMULA_CATALOG.md` were independently validated against their source implementations:

- **Inventory (`F-INV-01` .. `F-INV-10`)**: All 10 formulas **Mathematically verified**.
- **Sell-In (`F-SI-01` .. `F-SI-08`)**: All 8 formulas **Mathematically verified**.
- **Sell-Out (`F-SO-01` .. `F-SO-03`)**: `F-SO-01`, `F-SO-02` **Mathematically verified**; `F-SO-03` **Conflicting implementations** (fallback differs between `SellOutAnalyticsService` and `AdminDashboardService`).
- **Invoices & Credit Notes (`F-FIN-01` .. `F-FIN-05`)**: `F-FIN-01`, `F-FIN-02`, `F-FIN-03` **Mathematically verified**; `F-FIN-04` **Incorrect implementation** (`cn_subtotal` ignores `line_disc`); `F-FIN-05` **Conflicting implementations** (`draft`/`voided` status handling).
- **Cash-In (`F-CASH-01` .. `F-CASH-05`)**: `F-CASH-01`, `F-CASH-02`, `F-CASH-03`, `F-CASH-05` **Mathematically verified**; `F-CASH-04` **Verified but dependent on an unresolved business rule** (cross-period receipts vs. invoices).
- **Targets (`F-TGT-01` .. `F-TGT-03`)**: All 3 formulas **Mathematically verified**.
- **Visits & Samples (`F-VIS-01` .. `F-VIS-03`, `F-SMP-01`)**: `F-VIS-01`..`F-VIS-03` **Mathematically verified**; `F-SMP-01` **Conflicting implementations** (period filter omitted in `report_service.py`).
- **Admin & OCR (`F-ADM-01`, `F-ADM-02`, `F-OCR-01`, `F-OCR-02`)**: `F-ADM-01`, `F-OCR-01`, `F-OCR-02` **Mathematically verified**; `F-ADM-02` **Verified but dependent on an unresolved business rule** (`1.15` / `500000.0` fallback).
- **Frontend-Only / Mock (`F-FE-01` .. `F-FE-03`)**: `F-FE-01`, `F-FE-02` **Conflicting implementations** (mock-backed); `F-FE-03` **Insufficient evidence / Missing implementation** (hardcoded).
