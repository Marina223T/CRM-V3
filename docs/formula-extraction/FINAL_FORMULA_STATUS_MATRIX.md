# Final Formula Status Matrix

| Formula ID | Module | Implementation Status | Correctness Status | Outstanding Issue |
|---|---|---|---|---|
| `F-INV-01` .. `F-INV-10` | Inventory | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-SI-01` .. `F-SI-08` | Sell-In | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-SO-01`, `F-SO-02` | Sell-Out | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-SO-03` | Sell-Out | Implemented (Backend/SQL) | Conflicting implementations | Fallback differs in `AdminDashboardService` |
| `F-FIN-01` .. `F-FIN-03` | Invoices | Implemented (Backend) | Mathematically verified | None |
| `F-FIN-04` | Credit Notes | Implemented (Backend) | Incorrect implementation | `cn_subtotal` ignores `line_disc` |
| `F-FIN-05` | Reconciliation | Implemented (Backend) | Conflicting implementations | `draft`/`voided` handling differs |
| `F-CASH-01`..`03`, `05` | Cash-In | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-CASH-04` | Cash-In | Implemented (Backend) | Verified (unresolved rule) | Cross-period receipt/invoice scope |
| `F-TGT-01` .. `F-TGT-03` | Targets | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-VIS-01` .. `F-VIS-03` | Visits | Implemented (Backend/SQL) | Mathematically verified | None |
| `F-SMP-01` | Samples | Implemented (Backend) | Conflicting implementations | `report_service.py` omits period filter |
| `F-ADM-01` | Admin | Implemented (Backend) | Mathematically verified | None |
| `F-ADM-02` | Admin | Implemented (Backend) | Verified (unresolved rule) | `1.15` / `500000.0` fallback |
| `F-OCR-01`, `F-OCR-02` | OCR | Implemented (Backend) | Mathematically verified | None |
| `F-FE-01`, `F-FE-02` | Frontend | Implemented (Mock) | Conflicting implementations | Wired to `@/data/mock/*`, not API |
| `F-FE-03` | Frontend | Hardcoded | Missing implementation | Hardcoded `mock-data` |
