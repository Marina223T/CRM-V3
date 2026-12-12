# Business Formula Verification
- **45** unique formulas extracted and validated in `docs/formula-extraction/`.
- **Fixed**: `F-FIN-04` (credit note header subtracts `line_disc`), `F-FIN-05` (`draft`/`voided` excluded from receivables), `F-ADM-02` (no fabricated target fallbacks), `F-CASH-04` (cohort-matched period collection rate), `F-SMP-01` (`ReportService` delegates to `QuotaService.consumed_quantity`), `F-SO-03` (`total_value_egp` authoritative).
- All financial calculations use `Decimal` arithmetic.
