import unittest
from decimal import Decimal
from unittest.mock import MagicMock

from app.services.financial_reconciliation_service import FinancialReconciliationService


class TestPhase1FinancialRemediation(unittest.TestCase):
    def test_draft_and_voided_invoices_return_zero_remaining_receivable(self):
        for status in ("draft", "voided"):
            db = MagicMock()
            db.query.return_value.filter.return_value.scalar.return_value = Decimal("0.00")
            db.query.return_value.join.return_value.filter.return_value.scalar.return_value = Decimal("0.00")

            inv = MagicMock()
            inv.id = "inv-1"
            inv.status = status
            inv.total_amount = Decimal("5000.00")
            inv.remaining_receivable = Decimal("0.00")

            state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)
            self.assertEqual(state.remaining_receivable, Decimal("0.00"))

    def test_issued_invoice_calculates_remaining_receivable(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.scalar.return_value = Decimal("1000.00")
        db.query.return_value.join.return_value.filter.return_value.scalar.return_value = Decimal("2500.00")

        inv = MagicMock()
        inv.id = "inv-2"
        inv.status = "issued"
        inv.total_amount = Decimal("8000.00")

        state = FinancialReconciliationService.compute_invoice_financial_state(db, inv)
        self.assertEqual(state.remaining_receivable, Decimal("4500.00"))


if __name__ == "__main__":
    unittest.main()
