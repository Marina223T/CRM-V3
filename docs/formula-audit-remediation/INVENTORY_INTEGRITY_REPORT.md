# Inventory Integrity Remediation Report

## 1. Summary of Corrections

| Finding ID | Location | Before Behavior | Corrected Behavior | Status |
| --- | --- | --- | --- | --- |
| `INV-09` | `backend/app/services/inventory_service.py` (`WarehouseService.list_warehouses`, `get_warehouse_detail`) | Summed all `StockBalance` rows including both batch-specific rows and `batch_id=None` aggregate rows (2x double-count). | Excludes `batch_id=None` aggregate rows whenever batch-specific rows exist for `(warehouse_id, product_id)`; counts `DISTINCT product_id`. | **Fixed** |
| `INV-10` | `backend/app/api/v1/inventory.py` (`list_balances`, `get_product_stock_summary`) | Same 2x double-counting of batch + `batch_id=None` rows. | Applies authoritative `or_(StockBalance.batch_id.is_not(None), ~has_batch_row)` filter. | **Fixed** |
| `INV-08` | `backend/app/services/sell_in_service.py` (`dispatch_stock`), `inventory_service.py` (`reconcile_ledger`) | `dispatch_stock` wrote `+disp_base_qty` on `issue` movements and checked `batch.status != 'active'`; `reconcile_ledger` checked `batch_id=None` aggregate rows. | `dispatch_stock` writes `-disp_base_qty` on `issue` movements and checks `batch.status != 'healthy'`; `reconcile_ledger` checks authoritative balance rows only. | **Fixed** |
| `INV-07` | `backend/app/services/inventory_service.py` (`reverse_movement`) | Did not sync `batch_id=None` aggregate row when reversing a batched movement. | Atomically updates `batch_id=None` aggregate row on reversal. | **Fixed** |
| `INV-11` | `backend/app/services/report_service.py` (`get_inventory_report`) | Used `exp < today` for expired, whereas `list_balances` used `days_to_expiry <= 0`. | Aligned `get_inventory_report` to `exp <= today` (`expired`). | **Fixed** |
| `INV-15` | `src/ui/pages/stock/index.tsx` (`groupedProducts`) | Used hardcoded `0.72` / `0.52` / `72%` mock ratios and `|| 12000` fallback. | Removed synthetic ratios and `12000` fallback; displays real warehouse stock only. | **Fixed** |

## 2. Historical Reconciliation Procedure

Existing `StockMovement` rows created by `SellInService.dispatch_stock` prior to this fix have `movement_type = 'issue'` with a **positive** `quantity`. No historical rows were silently overwritten. To reconcile historical ledgers:
1. Run `GET /api/v1/inventory/reconciliation` to inspect any legacy `SellInDispatch` movements.
2. If historical `StockMovement` rows have `movement_type = 'issue'` and `quantity > 0` with `reference_number LIKE 'DSP-%'`, they represent past dispatches whose `StockBalance` was already deducted.
