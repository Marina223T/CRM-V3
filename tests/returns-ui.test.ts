import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  applyDispositionPreset,
  buildCreditNotePayload,
  canCreateCreditNoteRole,
  estimateLineCreditTotal,
  filterCreditNotes,
  filterPhysicalReturns,
  getExpiredReturnsCardState,
  getInitialDispositionDraft,
  getLinePackageFactor,
  getLineRemainingPackageQuantity,
  getReturnCustomerDisplay,
  getReturnInvoiceDisplay,
  isAdminRole,
  isInvoiceEligibleForCreditNote,
  validateCreditNoteDraft,
  validateDispositionDraft,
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

test('canCreateCreditNoteRole blocks rep and marketing_manager and allows manager/admin roles', () => {
  assert.equal(canCreateCreditNoteRole('admin'), true)
  assert.equal(canCreateCreditNoteRole('bum'), true)
  assert.equal(canCreateCreditNoteRole('flm'), true)
  assert.equal(canCreateCreditNoteRole('marketing_manager'), false)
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

test('getExpiredReturnsCardState distinguishes loading, error, zero, and positive counts', () => {
  const loadingState = getExpiredReturnsCardState({ loading: true, error: null, count: undefined })
  assert.equal(loadingState.valueText, '…')
  assert.equal(loadingState.isError, false)

  const errorState = getExpiredReturnsCardState({ loading: false, error: 'Failed to load expired returns count.', count: undefined })
  assert.equal(errorState.valueText, '—')
  assert.equal(errorState.caption, 'Failed to load expired returns count.')
  assert.equal(errorState.isError, true)

  const zeroState = getExpiredReturnsCardState({ loading: false, error: null, count: 0 })
  assert.equal(zeroState.valueText, '0')
  assert.equal(zeroState.caption, 'No expired return requests')
  assert.equal(zeroState.isError, false)

  const positiveState = getExpiredReturnsCardState({ loading: false, error: null, count: 3 })
  assert.equal(positiveState.valueText, '3')
  assert.equal(positiveState.caption, 'Return requests with an item expired at receipt')
  assert.equal(positiveState.isError, false)
})

test('CreatePhysicalReturnModal uses standalone customer+product eligibility without invoice or warehouse selection', () => {
  const modalPath = path.resolve(process.cwd(), 'src/ui/pages/returns/components/CreatePhysicalReturnModal.tsx')
  const src = fs.readFileSync(modalPath, 'utf8')
  assert.equal(src.includes('getEligibleCustomers'), true)
  assert.equal(src.includes('getEligibleProducts'), true)
  assert.equal(src.includes('Original Invoice'), false)
  assert.equal(src.includes('invoice_id'), false)
  assert.equal(src.includes('warehouseClient'), false)
  assert.equal(src.includes('No customers currently have eligible issued sales with remaining returnable quantities.'), true)
  assert.equal(src.includes('Pending Approval'), true)
  assert.equal(src.includes('Returned Products'), true)
  assert.equal(src.includes('Submit Return Request'), true)
  assert.equal(src.includes('isDirty={hasUnsavedChanges}'), true)
  assert.equal(src.includes('Select return reason category...'), true)
  assert.equal(src.includes("useState<string>('')"), true)
})

test('canCreateCreditNoteRole blocks marketing_manager and isAdminRole is case-insensitive', () => {
  assert.equal(canCreateCreditNoteRole('marketing_manager'), false)
  assert.equal(isAdminRole('admin'), true)
  assert.equal(isAdminRole('Admin'), true)
  assert.equal(isAdminRole('rep'), false)
})

test('getReturnInvoiceDisplay, getReturnCustomerDisplay, and filterPhysicalReturns handle multi-invoice and HCO returns', () => {
  const multiRet: any = {
    id: 'ret-1',
    return_number: 'RET-2026-0001',
    invoice_id: null,
    invoice_number: null,
    hco_name: 'Cairo Medical Center',
    distributor_name: null,
    customer_name: 'Cairo Medical Center',
    status: 'pending',
    reason: 'Expired',
    credit_note_number: null,
    lines: [{ id: 'l1' }],
  }
  const singleRet: any = {
    id: 'ret-2',
    return_number: 'RET-2026-0002',
    invoice_id: 'inv-2',
    invoice_number: 'INV-2026-0002',
    distributor_name: 'Delta Med',
    status: 'approved',
    reason: 'Damaged',
    credit_note_number: 'CN-2026-0009',
    lines: [{ id: 'l2' }],
  }
  assert.equal(getReturnInvoiceDisplay(multiRet), 'Multiple')
  assert.equal(getReturnCustomerDisplay(multiRet), 'Cairo Medical Center')
  assert.equal(getReturnInvoiceDisplay(singleRet), 'INV-2026-0002')
  assert.equal(getReturnInvoiceDisplay({ invoice_id: null, invoice_number: null, lines: [] }), '—')
  assert.equal(filterPhysicalReturns([multiRet, singleRet], 'cairo', 'all').length, 1)
  assert.equal(filterPhysicalReturns([multiRet, singleRet], 'multiple', 'pending').length, 1)
  assert.equal(filterPhysicalReturns([multiRet, singleRet], '', 'approved').length, 1)
})

test('Returns page and modals implement remediated labels, filters, RBAC guards, and sticky footers', () => {
  const pageSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/returns/index.tsx'), 'utf8')
  assert.equal(pageSrc.includes('New Physical Return Request'), true)
  assert.equal(pageSrc.includes('New Credit Note'), true)
  assert.equal(pageSrc.includes('returnApi.getSummary()'), true)
  assert.equal(pageSrc.includes('invoiceApi.getCreditNotesSummary()'), true)
  assert.equal(pageSrc.includes('Search physical returns'), true)

  const listSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/returns/components/ReturnsList.tsx'), 'utf8')
  assert.equal(listSrc.includes('value="pending"'), true)
  assert.equal(listSrc.includes('value="rejected"'), true)

  const prDetailSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/returns/components/PhysicalReturnDetailModal.tsx'), 'utf8')
  assert.equal(prDetailSrc.includes('if (isAdmin)'), true)
  assert.equal(prDetailSrc.includes('Saleable'), true)
  assert.equal(prDetailSrc.includes('Quarantine'), true)
  assert.equal(prDetailSrc.includes('Damaged'), true)
  assert.equal(prDetailSrc.includes('All Saleable'), true)
  assert.equal(prDetailSrc.includes('All Quarantine'), true)
  assert.equal(prDetailSrc.includes('All Damaged'), true)
  assert.equal(prDetailSrc.includes('Disposition Total:'), true)
  assert.equal(prDetailSrc.includes('Financial Credit Note Approval (Separate Workflow)'), true)
  assert.equal(prDetailSrc.includes('prd-return-reason'), true)
  assert.equal(prDetailSrc.includes('data-col="product"'), true)
  assert.equal(prDetailSrc.includes('data-col="original-batch"'), true)
  assert.equal(prDetailSrc.includes('data-col="requested"'), true)
  assert.equal(prDetailSrc.includes('data-col="received"'), true)
  assert.equal(prDetailSrc.includes('data-col="saleable"'), true)
  assert.equal(prDetailSrc.includes('data-col="quarantine"'), true)
  assert.equal(prDetailSrc.includes('data-col="damaged"'), true)
  assert.equal(prDetailSrc.includes('footer={'), true)

  const cnDetailSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/returns/components/CreditNoteDetailModal.tsx'), 'utf8')
  assert.equal(cnDetailSrc.includes('<h2'), false)
  assert.equal(cnDetailSrc.includes('footer={modalFooter}'), true)

  const cnCreateSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/pages/returns/components/CreateCreditNoteModal.tsx'), 'utf8')
  assert.equal(cnCreateSrc.includes('cn-invoice-search'), true)
  assert.equal(cnCreateSrc.includes('Requires Admin approval'), true)
  assert.equal(cnCreateSrc.includes('footer={modalFooter}'), true)
})

test('inspection disposition helpers prevent stale quarantine + damaged double counting (5 + 5 = 10)', () => {
  const initial = getInitialDispositionDraft({
    saleable_quantity: '0.0000',
    quarantine_quantity: '5.0000',
    damaged_quantity: '0.0000',
    inspection_notes: '',
  })
  assert.deepEqual(initial, { saleable: '0', quarantine: '5', damaged: '0', notes: '' })

  // Simulates typing 5 in damaged without zeroing quarantine -> rejected clearly
  const doubleCounted = validateDispositionDraft({ ...initial, damaged: '5' }, '5.0000')
  assert.equal(doubleCounted.valid, false)
  assert.equal(doubleCounted.total, 10)
  assert.equal(doubleCounted.expected, 5)

  // Presets cleanly zero the other two buckets
  const allDamaged = applyDispositionPreset('5.0000', 'damaged', 'Broken seal')
  assert.deepEqual(allDamaged, { saleable: '0', quarantine: '0', damaged: '5', notes: 'Broken seal' })
  assert.equal(validateDispositionDraft(allDamaged, '5.0000').valid, true)

  const allSaleable = applyDispositionPreset('5.0000', 'saleable')
  assert.deepEqual(allSaleable, { saleable: '5', quarantine: '0', damaged: '0', notes: '' })
  assert.equal(validateDispositionDraft(allSaleable, '5.0000').valid, true)

  const allQuarantine = applyDispositionPreset('5.0000', 'quarantine')
  assert.deepEqual(allQuarantine, { saleable: '0', quarantine: '5', damaged: '0', notes: '' })
  assert.equal(validateDispositionDraft(allQuarantine, '5.0000').valid, true)

  // Below received or negative rejected
  assert.equal(validateDispositionDraft({ saleable: '2', quarantine: '2', damaged: '0', notes: '' }, '5').valid, false)
  assert.equal(validateDispositionDraft({ saleable: '-1', quarantine: '6', damaged: '0', notes: '' }, '5').valid, false)
})
