# Legacy Financial Findings Final Report

Three issued invoices in `navigen_db` have stored `credited_amount` values with **0** corresponding `credit_notes` rows:
- `INV-DASH-98512b` (`ebcd1fcc-f421-46c1-82b7-0eaea0f5fc4b`): `total=10000.00`, `credited=1500.00`, `remaining=8500.00`
- `INV-REP-9a8e9c` (`328986ba-eaf8-49bf-bc22-16d1494dbdb6`): `total=8000.00`, `credited=1000.00`, `remaining=3000.00`, `paid=4000.00`
- `INV-REP-fccf5b` (`2c671f62-0a42-4afc-b152-7cabc7eb94d4`): `total=8000.00`, `credited=1000.00`, `remaining=3000.00`, `paid=4000.00`

**Origin**: Test/seed data artifacts (`INV-DASH-*`, `INV-REP-*` prefixes). No production API/service path writes `credited_amount` without a `CreditNote` record. Records were preserved unmodified; `audit_financial_invariants.py` and `test_31_financial_invariant_audit_endpoint` continue to flag them transparently.
