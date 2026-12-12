# Targets & Sales Integrity Remediation Report

## 1. Summary of Corrections

| Finding ID | Location | Before Behavior | Corrected Behavior | Status |
| --- | --- | --- | --- | --- |
| `TGT-01` | `backend/app/services/target_service.py` (`_calc_sales_value`) | Multiplied `unit_price` (per pack) by `delivered_quantity` (base units), joined on `(order_id, product_id)`, ignored discounts. | Joins on `SellInOrderLine.id == SellInDispatchLine.order_line_id`, computes `delivered_quantity * (line_total / ordered_quantity) * net_factor`. | **Fixed** |
| `DASH-03` | `backend/app/services/admin_dashboard_service.py` (`get_product_commercial_matrix`) | Same unit mismatch & join fan-out. | Uses exact `order_line_id` join and `delivered_quantity * (line_total / ordered_quantity) * net_factor`. | **Fixed** |
| `DASH-04` | `backend/app/services/admin_dashboard_service.py` (`get_top_reps_leaderboard`) | Same unit mismatch & join fan-out. | Uses exact `order_line_id` join and `delivered_quantity * (line_total / ordered_quantity) * net_factor`. | **Fixed** |
| `SI-08` | `backend/app/services/report_service.py` (`get_sales_distribution_report`) | Same unit mismatch, join fan-out, and double-counted `ordered_quantity` on split dispatches. | Uses `order_line_id` join, net delivered value formula, and deduplicates `ordered_quantity` by `order_line_id`. | **Fixed** |
| `TGT-03` | `backend/app/services/target_service.py` (`_calc_sellout_quantity`) | Summed gross `'sale'` rows only, ignoring returns. | Computes net sell-out (`sale` minus `return`). | **Fixed** |
| `TGT-05` | `backend/app/services/target_service.py` (`_calc_sample_quantity`) | Missing `reversed_transaction_id.is_(None)` filter. | Excludes reversal rows (`reversed_transaction_id.is_(None)`). | **Fixed** |
| `TGT-06` | `backend/app/services/target_service.py` (`_calc_collection_value`) | Ignored `rep`, `territory`, `flm_team`, `business_unit` scopes. | Joins `SellInOrder` to filter by `rep_id` and `territory_id`. | **Fixed** |
| `TGT-08` | `backend/app/services/target_service.py` (`get_summary`) | Summed incompatible units (`EGP + units + visits`) into `overall_attainment_pct`. | Returns `None` for cross-dimension `overall_attainment_pct` when multiple `target_type`s exist; reports `by_type` separately. | **Fixed** |
| `VIS-08` | `backend/app/services/report_service.py` (`get_visits_medical_report`) | Quota consumption omitted `product_id` and `reversed_transaction_id.is_(None)`. | Filters by `hcp_id`, `product_id`, `is_reversed == False`, and `reversed_transaction_id.is_(None)`. | **Fixed** |
