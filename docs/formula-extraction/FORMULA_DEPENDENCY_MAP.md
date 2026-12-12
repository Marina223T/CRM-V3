# Formula Dependency Map — Navigen Distribution Suite

## 1. End-to-End Dependency Graph

```mermaid
flowchart TD
    %% Inventory
    F_INV_01["F-INV-01: Base Unit Conversion"] --> F_INV_08["F-INV-08: Stock Movements"]
    F_INV_08 --> F_INV_03["F-INV-03: Available Stock"]
    F_INV_08 --> F_INV_09["F-INV-09: Ledger Reconciliation"]
    F_INV_03 --> F_INV_07["F-INV-07: Expiry & Stock Status"]

    %% Sell-In
    F_INV_01 --> F_SI_01["F-SI-01: Order Line Total"]
    F_SI_01 --> F_SI_02["F-SI-02: Order Subtotal & Discount"]
    F_SI_02 --> F_SI_03["F-SI-03: Order Total"]
    F_SI_03 --> F_SI_06["F-SI-06: Net Order Factor"]
    F_SI_05["F-SI-05: Delivery Confirmation"] --> F_SI_07["F-SI-07: Delivered Value (EGP)"]
    F_SI_06 --> F_SI_07
    F_SI_07 --> F_TGT_02["F-TGT-02: Target Calculators"]

    %% Invoices & Cash-In
    F_FIN_01["F-FIN-01: Invoice Line Totals"] --> F_FIN_02["F-FIN-02: Invoice Header Totals"]
    F_FIN_03["F-FIN-03: Credit Note Proration"] --> F_FIN_04["F-FIN-04: Credit Note Total"]
    F_FIN_02 --> F_FIN_05["F-FIN-05: Remaining Receivable"]
    F_FIN_04 --> F_FIN_05
    F_CASH_01["F-CASH-01: Receipt Allocations"] --> F_FIN_05
    F_CASH_01 --> F_CASH_02["F-CASH-02: Total Collected"]
    F_FIN_05 --> F_CASH_03["F-CASH-03: Outstanding & Overdue AR"]
    F_CASH_02 --> F_CASH_04["F-CASH-04: Collection Rate %"]
    F_FIN_02 --> F_CASH_04
    F_FIN_05 --> F_CASH_05["F-CASH-05: AR Aging Buckets"]

    %% Targets & Admin
    F_TGT_02 --> F_TGT_01["F-TGT-01: Target Achievement %"]
    F_TGT_01 --> F_TGT_03["F-TGT-03: Leaderboard & Summary"]
    F_FIN_02 --> F_ADM_01["F-ADM-01: Admin Net Revenue"]
    F_ADM_01 --> F_ADM_02["F-ADM-02: Enterprise Quota %"]
```

## 2. Direct vs. Indirect Dependencies
- **Direct**: `F-FIN-05` directly subtracts `F-FIN-04` (approved credit notes) and `F-CASH-01` (confirmed allocations) from `F-FIN-02` (invoice total).
- **Indirect**: `F-ADM-02` (Enterprise Quota %) depends on `F-ADM-01` (Net Revenue), which depends on `F-FIN-02` and `F-FIN-04`.
- **Frontend Consumers**:
  - `AdminDashboard.tsx` consumes `F-ADM-01`, `F-ADM-02`, `F-CASH-02`, `F-CASH-03`, `F-VIS-03`, `F-SO-03`.
  - `reports/index.tsx` consumes `F-SI-07`, `F-SI-08`, `F-SO-02`, `F-VIS-01`, `F-VIS-02`, `F-SMP-01`, `F-INV-10`, `F-FIN-05`, `F-CASH-04`, `F-CASH-05`, `F-TGT-03`.
