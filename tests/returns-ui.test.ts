import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildCreditNotePayload,
  canCreateCreditNoteRole,
  estimateLineCreditTotal,
  filterCreditNotes,
  getLinePackageFactor,
  getLineRemainingPackageQuantity,
  isInvoiceEligibleForCreditNote,
  validateCreditNoteDraft,
} from '../src/ui/pages/returns/returns-helpers'
import type { CreditNoteRecord, InvoiceLineItem, InvoiceRecord } from '../src/lib/invoices/invoice-service'

function makeLine(overrides: Partial<InvoiceLineItem> = {}): InvoiceLineItem {
  return {
    id: 'line-1',
    product_id: 'prod-1',
    product_name: 'Bevato 30 Tabs',
    product_code: 'BV-30',
    invoiced_package_quantity: '2.0000',
    invoiced_quantity: '20.0000',
    base_unit: 'box',
    unit_price: '100.00',
    line_subtotal: '2000.00',
    line_discount: '0.00',
    tax_amount: '0.00',
    line_total: '2000.00',
    credited_quantity: '0.0000',
    credited_amount: '0.00',
    remaining_creditable_quantity: '20.0000',
    remaining_creditable_amount: '2000.00',
    created_at: '2026-12-16T00:00:00Z',
    ...overrides,
  }
}

function makeInvoice(overrides: Partial<InvoiceRecord> = {}): InvoiceRecord {
  return {
    id: 'inv-1',
    invoice_number: 'INV-2026-0001',
    distributor_id: 'dist-1',
    distributor_name: 'Grand Pharma',
    issue_date: '2026-12-10',
    currency: 'EGP',
    status: 'issued',
    subtotal: '2000.00',
    discount_amount: '0.00',
    taxable_amount: '2000.00',
    tax_amount: '0.00',
    total_amount: '2000.00',
    credited_amount: '0.00',
    remaining_receivable: '2000.00',
    created_by_id: 'user-1',
    created_at: '2026-12-10T00:00:00Z',
    updated_at: '2026-12-10T00:00:00Z',
    lines: [makeLine()],
    ...overrides,
  }
}

test('canCreateCreditNoteRole blocks rep and allows non-rep roles', () => {
  assert.equal(canCreateCreditNoteRole('admin'), true)
  assert.equal(canCreateCreditNoteRole('bum'), true)
  assert.equal(canCreateCreditNoteRole('flm'), true)
  assert.equal(canCreateCreditNoteRole('marketing_manager'), true)
  assert.equal(canCreateCreditNoteRole('rep'), false)
  assert.equal(canCreateCreditNoteRole(''), false)
  assert.equal(canCreateCreditNoteRole(undefined), false)
})

test('isInvoiceEligibleForCreditNote checks status, receivable, and creditable lines', () => {
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ status: 'issued' })), true)
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ status: 'partially_credited' })), true)
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ status: 'partially_paid' })), true)
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ status: 'draft' })), false)
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ status: 'voided' })), false)
  assert.equal(isInvoiceEligibleForCreditNote(makeInvoice({ remaining_receivable: '0.00' })), false)
  assert.equal(
    isInvoiceEligibleForCreditNote(makeInvoice({ lines: [makeLine({ product_id: null })] })),
    false
  )
})

test('package factor and remaining package quantity convert base units accurately', () => {
  const line = makeLine({
    invoiced_package_quantity: '2.0000',
    invoiced_quantity: '20.0000',
    remaining_creditable_quantity: '15.0000',
  })
  assert.equal(getLinePackageFactor(line), 10)
  assert.equal(getLineRemainingPackageQuantity(line), 1.5)
  assert.equal(estimateLineCreditTotal(line, 1), 1000)
})

test('validateCreditNoteDraft rejects invalid quantities, missing product, or short reason', () => {
  const inv = makeInvoice()

  const noInv = validateCreditNoteDraft({ invoice: null, reason: 'Damaged', selectedLines: {} })
  assert.equal(noInv.valid, false)

  const shortReason = validateCreditNoteDraft({
    invoice: inv,
    reason: 'x',
    selectedLines: { 'line-1': { quantity: '1' } },
  })
  assert.equal(shortReason.valid, false)

  const overQty = validateCreditNoteDraft({
    invoice: inv,
    reason: 'Damaged',
    selectedLines: { 'line-1': { quantity: '3' } },
  })
  assert.equal(overQty.valid, false)

  const valid = validateCreditNoteDraft({
    invoice: inv,
    reason: 'Near expiry return',
    selectedLines: { 'line-1': { quantity: '1', reason: 'Box crushed' } },
  })
  assert.equal(valid.valid, true)
  assert.deepEqual(valid.lines, [
    { invoice_line_id: 'line-1', credited_package_quantity: 1, reason: 'Box crushed' },
  ])
})

test('buildCreditNotePayload and filterCreditNotes preserve fields and filter accurately', () => {
  const payload = buildCreditNotePayload({
    invoiceId: 'inv-1',
    issueDate: '2026-12-16',
    reason: '  Damaged goods  ',
    notes: '  Checked by QA  ',
    idempotencyKey: 'cn-key-1',
    lines: [{ invoice_line_id: 'line-1', credited_package_quantity: 1 }],
  })
  assert.equal(payload.reason, 'Damaged goods')
  assert.equal(payload.notes, 'Checked by QA')
  assert.equal(payload.idempotency_key, 'cn-key-1')

  const records: CreditNoteRecord[] = [
    {
      id: 'cn-1',
      credit_note_number: 'CN-2026-0001',
      invoice_id: 'inv-1',
      invoice_number: 'INV-2026-0001',
      distributor_name: 'Grand Pharma',
      issue_date: '2026-12-16',
      currency: 'EGP',
      status: 'approved',
      subtotal: '500.00',
      tax_amount: '0.00',
      total_amount: '500.00',
      reason: 'Near expiry',
      created_by_id: 'u-1',
      created_at: '2026-12-16T00:00:00Z',
      updated_at: '2026-12-16T00:00:00Z',
      lines: [],
    },
    {
      id: 'cn-2',
      credit_note_number: 'CN-2026-0002',
      invoice_id: 'inv-2',
      invoice_number: 'INV-2026-0002',
      distributor_name: 'Delta Med',
      issue_date: '2026-12-16',
      currency: 'EGP',
      status: 'voided',
      subtotal: '200.00',
      tax_amount: '0.00',
      total_amount: '200.00',
      reason: 'Duplicate entry',
      created_by_id: 'u-1',
      created_at: '2026-12-16T00:00:00Z',
      updated_at: '2026-12-16T00:00:00Z',
      lines: [],
    },
  ]

  assert.equal(filterCreditNotes(records, '', 'all').length, 2)
  assert.equal(filterCreditNotes(records, '', 'approved').length, 1)
  assert.equal(filterCreditNotes(records, 'delta', 'all').length, 1)
  assert.equal(filterCreditNotes(records, 'CN-2026-0001', 'all').length, 1)
})
