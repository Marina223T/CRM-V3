import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import {
  filterOutstandingInvoices,
  getCustomerStatementInvoices,
  getDrawerInvoices,
  getInvoiceCustomerId,
  getInvoiceCustomerName,
  getInvoicePaidAmount,
  getInvoicePaymentProgress,
  getInvoicePaymentStatus,
  isOutstandingInvoice,
  isPaidInvoice,
  shouldShowAutoAllocate,
  summarizeCustomerStatementInvoices,
  summarizeOutstandingInvoices,
} from '../src/ui/pages/cash-in/cash-in-helpers'
import type { InvoiceRecord } from '../src/lib/invoices/invoice-service'

function makeInvoice(overrides: Partial<InvoiceRecord> = {}): InvoiceRecord {
  return {
    id: 'inv-1',
    invoice_number: '3015',
    distributor_id: '',
    hco_id: 'hco-1',
    hco_name: 'TEST OCR Pharmacy 001',
    customer_name: 'TEST OCR Pharmacy 001',
    issue_date: '2026-12-18',
    currency: 'EGP',
    status: 'issued',
    subtotal: '12600.00',
    discount_amount: '0.00',
    taxable_amount: '12600.00',
    tax_amount: '0.00',
    total_amount: '12600.00',
    credited_amount: '0.00',
    remaining_receivable: '12600.00',
    created_by_id: 'user-1',
    created_at: '2026-12-18T00:00:00Z',
    updated_at: '2026-12-18T00:00:00Z',
    lines: [],
    ...overrides,
  }
}

test('multiple outstanding invoices for same customer and different customers appear independently', () => {
  const inv1 = makeInvoice({ id: 'inv-3015', invoice_number: '3015', remaining_receivable: '12600.00', total_amount: '12600.00' })
  const inv2 = makeInvoice({ id: 'inv-28731', invoice_number: '28731', remaining_receivable: '10800.00', total_amount: '10800.00' })
  const inv3 = makeInvoice({
    id: 'inv-other',
    invoice_number: '14294',
    hco_id: null,
    hco_name: null,
    distributor_id: 'dist-2',
    distributor_name: 'Delta Pharma',
    customer_name: 'Delta Pharma',
    total_amount: '5000.00',
    remaining_receivable: '5000.00',
  })

  const filteredAll = filterOutstandingInvoices([inv1, inv2, inv3], '', 'all')
  assert.equal(filteredAll.length, 3)
  assert.deepEqual(filteredAll.map((i) => i.invoice_number), ['3015', '28731', '14294'])

  const sameCust = filterOutstandingInvoices([inv1, inv2, inv3], 'TEST OCR Pharmacy', 'all')
  assert.equal(sameCust.length, 2)
  assert.equal(getInvoiceCustomerId(inv1), 'hco-1')
  assert.equal(getInvoiceCustomerName(inv3), 'Delta Pharma')

  const byInvNum = filterOutstandingInvoices([inv1, inv2, inv3], '28731', 'all')
  assert.equal(byInvNum.length, 1)
  assert.equal(byInvNum[0].id, 'inv-28731')
})

test('partial payment, full settlement, and Paid vs Outstanding filtering work accurately', () => {
  const unpaid = makeInvoice({
    id: 'inv-1',
    invoice_number: '3015',
    status: 'issued',
    total_amount: '12600.00',
    remaining_receivable: '12600.00',
  })
  const partial = makeInvoice({
    id: 'inv-2',
    invoice_number: '28731',
    status: 'partially_paid',
    total_amount: '10800.00',
    remaining_receivable: '6800.00',
  })
  const paid = makeInvoice({
    id: 'inv-3',
    invoice_number: '14294',
    status: 'fully_paid',
    total_amount: '4000.00',
    remaining_receivable: '0.00',
  })
  const voided = makeInvoice({
    id: 'inv-4',
    invoice_number: '9999',
    status: 'voided',
    total_amount: '1000.00',
    remaining_receivable: '1000.00',
  })

  assert.equal(getInvoicePaidAmount(unpaid), 0)
  assert.equal(getInvoicePaymentStatus(unpaid), 'Unpaid')
  assert.equal(getInvoicePaymentProgress(unpaid), 0)

  assert.equal(getInvoicePaidAmount(partial), 4000)
  assert.equal(getInvoicePaymentStatus(partial), 'Partially Paid')
  assert.equal(getInvoicePaymentProgress(partial), 37)

  assert.equal(isOutstandingInvoice(unpaid), true)
  assert.equal(isOutstandingInvoice(partial), true)
  assert.equal(isOutstandingInvoice(paid), false)
  assert.equal(isOutstandingInvoice(voided), false)
  assert.equal(isPaidInvoice(paid), true)
  assert.equal(isPaidInvoice(partial), false)

  assert.equal(filterOutstandingInvoices([unpaid, partial, paid, voided], '', 'all').length, 2)
  assert.equal(filterOutstandingInvoices([unpaid, partial, paid, voided], '', 'unpaid').length, 1)
  assert.equal(filterOutstandingInvoices([unpaid, partial, paid, voided], '', 'partially_paid').length, 1)
})

test('summary totals and customer statement reconcile with invoice-level data', () => {
  const invoices = [
    makeInvoice({ id: 'inv-1', invoice_number: '3015', status: 'issued', total_amount: '12600.00', remaining_receivable: '12600.00' }),
    makeInvoice({ id: 'inv-2', invoice_number: '28731', status: 'partially_paid', total_amount: '10800.00', credited_amount: '800.00', remaining_receivable: '6000.00' }),
    makeInvoice({ id: 'inv-3', invoice_number: '14294', status: 'fully_paid', total_amount: '5000.00', remaining_receivable: '0.00' }),
    makeInvoice({ id: 'inv-4', invoice_number: '9999', status: 'draft', total_amount: '9000.00', remaining_receivable: '9000.00' }),
  ]

  const outSummary = summarizeOutstandingInvoices(invoices)
  assert.equal(outSummary.count, 2)
  assert.equal(outSummary.totalOutstanding, 18600)
  assert.equal(outSummary.totalInvoiced, 23400)
  assert.equal(outSummary.totalCollected, 4000)

  const stmtInvoices = getCustomerStatementInvoices(invoices, 'hco-1')
  assert.equal(stmtInvoices.length, 3) // excludes draft
  const stmtTotals = summarizeCustomerStatementInvoices(stmtInvoices)
  assert.equal(stmtTotals.totalInvoiced, 28400)
  assert.equal(stmtTotals.totalCredited, 800)
  assert.equal(stmtTotals.totalCollected, 9000) // 0 + 4000 + 5000
  assert.equal(stmtTotals.totalRemaining, 18600)
})

test('CashInPage, OutstandingInvoicesView, CustomerStatementView, and RecordCollectionDrawer wire invoice-level preselection', () => {
  const pageSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/cash-in/index.tsx'), 'utf8')
  assert.equal(pageSrc.includes('preselectedInvoiceId'), true)
  assert.equal(pageSrc.includes('handleOpenCollectForInvoice'), true)
  assert.equal(pageSrc.includes('invoices.filter(isOutstandingInvoice).length'), true)

  const outSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/cash-in/components/OutstandingInvoicesView.tsx'), 'utf8')
  assert.equal(outSrc.includes('outstanding-invoice-card-'), true)
  assert.equal(outSrc.includes('onCollectInvoice(inv)'), true)
  assert.equal(outSrc.includes('Payment progress'), true)

  const stmtSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/cash-in/components/CustomerStatementView.tsx'), 'utf8')
  assert.equal(stmtSrc.includes('Invoice-Level Statement'), true)
  assert.equal(stmtSrc.includes('r.hco_id === selectedDistributorId'), true)

  const drawerSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/cash-in/components/RecordCollectionDrawer.tsx'), 'utf8')
  assert.equal(drawerSrc.includes('preselectedInvoiceId'), true)
  assert.equal(drawerSrc.includes('Exceeds remaining balance'), true)
  assert.equal(drawerSrc.includes('getDrawerInvoices'), true)
  assert.equal(drawerSrc.includes('shouldShowAutoAllocate'), true)
  assert.equal(drawerSrc.includes('Collecting for Invoice #'), true)
})

test('invoice-specific collection mode shows only the selected invoice, disables Auto-allocate, and preserves global multi-invoice mode', () => {
  const inv3015 = makeInvoice({ id: 'inv-3015', invoice_number: '3015', total_amount: '12600.00', remaining_receivable: '12600.00' })
  const inv28731 = makeInvoice({ id: 'inv-28731', invoice_number: '28731', total_amount: '10800.00', remaining_receivable: '10800.00' })
  const customerInvoices = [inv3015, inv28731]

  // 1 & 2: Invoice-specific mode for 3015 shows ONLY 3015 and excludes 28731
  const specificList = getDrawerInvoices(customerInvoices, 'inv-3015')
  assert.equal(specificList.length, 1)
  assert.equal(specificList[0].invoice_number, '3015')
  assert.equal(specificList.some((i) => i.invoice_number === '28731'), false)

  // 3: Auto-allocate is hidden/disabled in invoice-specific mode
  assert.equal(shouldShowAutoAllocate('inv-3015', 12600, specificList.length), false)

  // 6 & 7: Global Record Collection mode shows all outstanding invoices and enables Auto-allocate
  const globalList = getDrawerInvoices(customerInvoices, null)
  assert.equal(globalList.length, 2)
  assert.deepEqual(globalList.map((i) => i.invoice_number), ['3015', '28731'])
  assert.equal(shouldShowAutoAllocate(null, 15000, globalList.length), true)
})
