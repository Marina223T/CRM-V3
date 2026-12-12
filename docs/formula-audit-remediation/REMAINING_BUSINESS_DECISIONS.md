# Remaining Business Decisions

The following missing calculations (`INV-13`, `INV-14`, `SO-06`) were investigated in Phase 6 and require explicit business/product decisions before implementation:

1. **`INV-13` — Available Warehouse Capacity:**
   - `Warehouse.capacity_units` is an integer column, while `StockBalance.quantity` is stored in normalized **base units**.
   - **Decision Needed:** Confirm whether `capacity_units` is defined in base units or packaging units, and whether `available_capacity = max(0, capacity_units - total_units_stored)` should be exposed on `WarehouseItem` / `WarehouseDetail`.

2. **`INV-14` — Quarantined / Damaged Stock Balance:**
   - `Batch.status` supports `'healthy'`, `'quarantined'`, `'damaged'`, and `'expired'`.
   - **Decision Needed:** Confirm whether `Quarantined Stock` and `Damaged Stock` should be reported as separate KPIs or combined, and whether they should be excluded from `total_available_units`.

3. **`SO-06` — Backend Sell-Through %, In-Market Stock & Distributor Stock Balance:**
   - Currently, PostgreSQL stores Sell-In dispatches (`sell_in_dispatches`) and Sell-Out sales/returns (`sell_out_transactions`), but **no distributor opening stock or distributor inventory ledger** exists.
   - **Decision Needed:** Define how initial/opening distributor stock is established and whether `In-Market Stock = Opening Stock + Sell-In Delivered - Net Sell-Out` or if a dedicated `distributor_stock_balances` ledger is required.

4. **`DASH-05` — Dedicated Role Dashboard Backend Endpoints:**
   - **Decision Needed:** Approve creation of `/api/v1/bum/dashboard`, `/api/v1/flm/dashboard`, `/api/v1/rep/dashboard`, and `/api/v1/marketing/dashboard` to replace `roleAnalytics.ts` mock stores.
