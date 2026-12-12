# Inventory Integrity Audit
- `StockMovement` signs: Receipt (`+`), Issue (`-`), Transfer (`-` / `+`), Adjustment (`diff`), Reversal (`-orig`).
- `InventoryService.reconcile_ledger` (`GET /api/v1/inventory/reconciliation`) reconciles `StockBalance` against `StockMovement` within `0.0001`.
- `test_phase2c_inventory.py` and `test_phase2f_sell_in.py` passed.
