import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  canAdminIssueInvoice,
  canAdminVoidInvoice,
  canDeleteDraftInvoice,
  formatInvoiceStatusLabel,
  ISSUE_INVOICE_REFRESH_DOMAINS,
  performAdminIssueInvoice,
  performAdminVoidInvoice,
  performDeleteDraftInvoice,
} from '@/lib/invoices/invoice-issue-helpers'
import {
  applyCustomerAccountSelection,
  getLineItemValidationErrors,
  getOcrActionsDisplay,
  getOcrInboxCounts,
  getOcrReviewColumnDisplay,
  hasSelectedCustomerAccount,
  isEligibleInvoicingClient,
  isOcrLineValid,
  recalculateOcrTotalsFromLines,
  resolveCustomerAccountForPayload,
  validateConfirmInvoiceModal,
  validateOcrReviewSubmission,
} from '@/lib/ocr/ocr-review-helpers'
import { filterLiveOcrMessages } from '@/lib/ocr/ocr-service'
import { mapOcrDocumentToFormState } from '@/lib/ocr/ocr-review-view'

describe('OCR Review Customer Override & Line Deletion', () => {
  it('allows valid CRM customer account even when OCR customer name differs', () => {
    const res = validateOcrReviewSubmission({
      distributorId: 'dist-uuid-1',
      distributorWarehouseId: null,
      hcoId: null,
      lines: [
        {
          product_name: 'Amoxicillin 500mg',
          quantity: 10,
          unit_price: 25.5,
          line_total: 255,
        },
      ],
    })
    assert.equal(res.valid, true)
    assert.equal(res.reason, null)
  })

  it('blocks submission when no CRM customer/distributor/HCO account is selected', () => {
    const res = validateOcrReviewSubmission({
      distributorId: null,
      distributorWarehouseId: null,
      hcoId: null,
      lines: [
        {
          product_name: 'Amoxicillin 500mg',
          quantity: 10,
          unit_price: 25.5,
          line_total: 255,
        },
      ],
    })
    assert.equal(res.valid, false)
    assert.match(res.reason || '', /Customer \/ Distributor account/i)
  })

  it('recalculates subtotal, discount, tax, and total with exact Decimal/cents precision after deleting 1 or multiple rows', () => {
    const initialLines = [
      {
        quantity: 10,
        unit_price: 100.0,
        discount: 100.0,
        discount_value: 10,
        discount_type: 'percentage',
        tax_amount: 0,
        line_subtotal: 1000.0,
        line_total: 900.0,
      },
      {
        quantity: 5,
        unit_price: 50.55,
        discount: 0,
        discount_value: 0,
        discount_type: null,
        tax_amount: 0,
        line_subtotal: 252.75,
        line_total: 252.75,
      },
      {
        quantity: 2,
        unit_price: 12.34,
        discount: 0,
        discount_value: 0,
        discount_type: null,
        tax_amount: 0,
        line_subtotal: 24.68,
        line_total: 24.68,
      },
    ]

    // Delete row 1 -> 252.75 + 24.68 = 277.43 (no float drift)
    const afterOneDelete = recalculateOcrTotalsFromLines(initialLines.slice(1), 0, false)
    assert.equal(afterOneDelete.subtotal, 277.43)
    assert.equal(afterOneDelete.discountTotal, 0)
    assert.equal(afterOneDelete.taxAmount, 0)
    assert.equal(afterOneDelete.totalAmount, 277.43)

    // Delete row 2 as well -> 24.68
    const afterTwoDeletes = recalculateOcrTotalsFromLines(initialLines.slice(2), 0, false)
    assert.equal(afterTwoDeletes.subtotal, 24.68)
    assert.equal(afterTwoDeletes.totalAmount, 24.68)

    // Classic float trap check: 0.10 + 0.20 === 0.30
    const floatTrap = recalculateOcrTotalsFromLines([
      { quantity: 1, unit_price: 0.1, discount: 0, discount_value: 0, discount_type: null, tax_amount: 0, line_subtotal: 0.1, line_total: 0.1 },
      { quantity: 1, unit_price: 0.2, discount: 0, discount_value: 0, discount_type: null, tax_amount: 0, line_subtotal: 0.2, line_total: 0.2 },
    ])
    assert.equal(floatTrap.totalAmount, 0.3)
  })

  it('returns totalAmount null and blocks submission when all rows are deleted', () => {
    const emptyTotals = recalculateOcrTotalsFromLines([])
    assert.equal(emptyTotals.subtotal, 0)
    assert.equal(emptyTotals.totalAmount, null)

    const validation = validateOcrReviewSubmission({
      distributorId: 'dist-uuid-1',
      lines: [],
    })
    assert.equal(validation.valid, false)
    assert.match(validation.reason || '', /At least one valid line item/i)
  })

  it('blocks submission when a remaining line item has invalid required fields', () => {
    assert.equal(
      isOcrLineValid({ product_name: 'Valid', quantity: 0, unit_price: 10, line_total: 0 }),
      false
    )
    assert.equal(
      isOcrLineValid({ product_name: '', quantity: 1, unit_price: 10, line_total: 10 }),
      false
    )
    const validation = validateOcrReviewSubmission({
      distributorId: 'dist-uuid-1',
      lines: [
        { product_name: 'Valid', quantity: 2, unit_price: 10, line_total: 20 },
        { product_name: 'Bad Qty', quantity: -5, unit_price: 10, line_total: 0 },
      ],
    })
    assert.equal(validation.valid, false)
    assert.match(validation.reason || '', /Line #2/)
  })

  it('OcrDocumentReviewDrawer exposes editable CRM customer selector, Clear action, reference OCR name, and per-row Delete buttons', () => {
    const drawerPath = path.resolve(
      process.cwd(),
      'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'
    )
    const src = fs.readFileSync(drawerPath, 'utf8')
    assert.match(src, /aria-label="Receiving Warehouse \(External\)"/)
    assert.match(src, /OCR Extracted \(Reference\)/)
    assert.match(src, /handleSelectCustomerAccount/)
    assert.match(src, /handleDeleteLine/)
    assert.match(src, /aria-label=\{`Delete line \$\{line\.line_number\}`\}/)
    assert.match(src, /validateOcrReviewSubmission/)
  })

  it('selecting an HCO pharmacy sets selectedHcoId, clears Unmatched, preserves OCR extracted text, and resolves payload', () => {
    const customers = [
      { id: 'hco-pharm-1', name: 'TEST OCR Pharmacy 001', kind: 'hco' as const },
      { id: 'dist-1', name: 'Main Distributor', kind: 'distributor' as const },
    ]
    const next = applyCustomerAccountSelection('hco-pharm-1', customers)
    assert.equal(next.selectedHcoId, 'hco-pharm-1')
    assert.equal(next.selectedCustomerId, '')
    assert.equal(next.selectedWarehouseId, '')
    assert.equal(hasSelectedCustomerAccount(next), true)

    const payload = resolveCustomerAccountForPayload(next, customers)
    assert.equal(payload.hasAccount, true)
    assert.equal(payload.effectiveHcoId, 'hco-pharm-1')
    assert.equal(payload.effectiveDistributorId, null)
    assert.equal(payload.effectiveWarehouseId, null)

    const emptyPayload = resolveCustomerAccountForPayload(
      { selectedCustomerId: '', selectedWarehouseId: '', selectedHcoId: '' },
      customers
    )
    assert.equal(emptyPayload.hasAccount, false)
  })

  it('excludes HCP doctor records and non-pharmacy/inactive accounts from invoicing customer selection', () => {
    assert.equal(isEligibleInvoicingClient({ client_category: 'hcp', active: true, entity_type: 'doctor' }), false)
    assert.equal(isEligibleInvoicingClient({ client_category: 'hco', active: false, entity_type: 'pharmacy' }), false)
    assert.equal(isEligibleInvoicingClient({ client_category: 'hco', active: true, entity_type: 'hospital' }), false)
    assert.equal(isEligibleInvoicingClient({ client_category: 'hco', active: true, entity_type: 'pharmacy' }), true)
  })

  it('mapOcrDocumentToFormState preserves raw OCR reference and selectedHcoId across refresh/reopen', () => {
    const mapped = mapOcrDocumentToFormState(
      {
        id: 'doc-hco-1',
        document_number: 'DOC-HCO-1',
        original_filename: 'inv.jpg',
        file_size_bytes: 100,
        mime_type: 'image/jpeg',
        page_count: 1,
        source: 'website',
        status: 'needs_review',
        extracted_invoice_number: '1001',
        extracted_invoice_date: '2026-12-18',
        extracted_due_date: null,
        seller_name: 'Navigen Pharm',
        seller_tax_id: null,
        buyer_name: 'dr\\ahmed',
        customer_name: 'dr\\ahmed',
        buyer_tax_id: null,
        currency: 'EGP',
        payment_terms: null,
        purchase_order_ref: '1001',
        subtotal: 100,
        discount_total: 0,
        taxable_amount: null,
        tax_amount: 0,
        additional_charges: null,
        total_amount: 100,
        amount_paid: null,
        remaining_balance: null,
        distributor_id: null,
        distributor_name: null,
        hco_id: 'hco-pharm-1',
        hco_name: 'TEST OCR Pharmacy 001',
        created_draft_invoice_id: null,
        overall_confidence: null,
        validation_errors: [],
        validation_warnings: [],
        field_confidences: {},
        extra_fields: { raw_ocr_customer_name: 'dr\\ahmed' },
        rejection_reason: null,
        submitted_by_id: 'u-1',
        submitted_by_name: 'Admin',
        reviewed_by_id: null,
        reviewed_by_name: null,
        reviewed_at: null,
        created_at: '2026-12-18T00:00:00Z',
        updated_at: '2026-12-18T00:00:00Z',
        lines: [],
        jobs: [],
        review_logs: [],
      },
      [{ id: 'hco-pharm-1', name: 'TEST OCR Pharmacy 001', kind: 'hco' }],
      []
    )
    assert.equal(mapped.selectedHcoId, 'hco-pharm-1')
    assert.equal(mapped.selectedCustomerId, '')
    assert.equal(mapped.customerMatched, true)
    assert.equal(mapped.customerName, 'dr\\ahmed')
    assert.equal(mapped.uncertainFields.includes('customerName'), false)
  })

  it('UploadInvoiceModal uses HCO-aware helpers and never overwrites customerName on CRM account selection', () => {
    const modalPath = path.resolve(
      process.cwd(),
      'src/ui/pages/invoices/components/UploadInvoiceModal.tsx'
    )
    const src = fs.readFileSync(modalPath, 'utf8')
    assert.match(src, /applyCustomerAccountSelection/)
    assert.match(src, /hasSelectedCustomerAccount/)
    assert.match(src, /resolveCustomerAccountForPayload/)
    assert.match(src, /isEligibleInvoicingClient/)
    assert.match(src, /category:\s*'hco'/)
    assert.doesNotMatch(src, /setCustomerName\(found\s*\?\s*found\.name\s*:\s*''\)/)
  })

  it('detects line math mismatch (qty*price=30, line_total=0) and clears stale OCR errors once fixed or deleted', () => {
    const issues = getLineItemValidationErrors([
      { id: 'l1', productName: 'Bevato', quantity: 1, unitPrice: 30, discount: 0, tax: 0, lineTotal: 0 },
    ])
    assert.equal(issues.length, 1)
    assert.match(issues[0].message, /0\.00.*30\.00/)

    const blocked = validateConfirmInvoiceModal({
      isAuthorized: true,
      ocrDocumentId: 'doc-9dda',
      orderNumber: '12345',
      hasAccount: true,
      itemsCount: 1,
      hasIncompleteLines: false,
      lineIssues: issues,
      liveValidationErrors: ['line 1: qty*price = 30.00, discount = 0.00 (tried amount and percent), tax = 0.00; none gives line_total = 0.00'],
      grandTotal: 0,
    })
    assert.equal(blocked.valid, false)
    assert.ok(blocked.blockers.length >= 1)
    assert.ok(blocked.error)

    // Once user corrects lineTotal to 30.00, both lineIssues and filterLiveOcrMessages clear
    const fixedIssues = getLineItemValidationErrors([
      { id: 'l1', productName: 'Bevato', quantity: 1, unitPrice: 30, discount: 0, tax: 0, lineTotal: 30 },
    ])
    assert.equal(fixedIssues.length, 0)

    const filteredErrors = filterLiveOcrMessages(
      ['line 1: qty*price = 30.00, discount = 0.00 (tried amount and percent), tax = 0.00; none gives line_total = 0.00'],
      { hasTotal: true, hasOrderNumber: true, hasCustomer: true, hasIncompleteLines: false, hasLineMathMismatch: false, lineCount: 1 }
    )
    assert.equal(filteredErrors.length, 0)

    // Deleting all lines blocks submission cleanly
    const emptyBlocked = validateConfirmInvoiceModal({
      isAuthorized: true,
      ocrDocumentId: 'doc-9dda',
      orderNumber: '12345',
      hasAccount: true,
      itemsCount: 0,
      hasIncompleteLines: false,
      lineIssues: [],
      liveValidationErrors: [],
      grandTotal: 0,
    })
    assert.equal(emptyBlocked.valid, false)
    assert.match(emptyBlocked.error || '', /At least one valid line item/i)
  })

  it('Confirm & Save Invoice is never silently disabled for validation errors and surfaces blockers + API errors', () => {
    const modalPath = path.resolve(
      process.cwd(),
      'src/ui/pages/invoices/components/UploadInvoiceModal.tsx'
    )
    const src = fs.readFileSync(modalPath, 'utf8')
    assert.match(src, /disabled=\{isSubmitting \|\| !isAuthorized\}/)
    assert.doesNotMatch(src, /disabled=\{isSubmitting \|\| !isAuthorized \|\| hasIncompleteLines \|\| liveValidationErrors\.length > 0\}/)
    assert.match(src, /Approval blocked:/)
    assert.match(src, /rowIssue\.message/)
    assert.match(src, /setIsSubmitting\(false\)\s*[\r\n]+\s*setErrorMessage\(err\?\.message/)
    assert.match(src, /ocrApi\.confirmInvoice/)
    assert.match(src, /emitDataChanged\('invoices',\s*'sell-in'\)/)
    assert.doesNotMatch(src, /reviewDocument\(ocrDocumentId,\s*'approve'\)/)
  })

  it('InvoicesSellInPage maps draft invoices to Pending status and App.tsx navigates to Invoices on save', () => {
    const sellInInvoicesPath = path.resolve(
      process.cwd(),
      'src/ui/pages/invoices-sell-in/index.tsx'
    )
    const appPath = path.resolve(process.cwd(), 'src/ui/App.tsx')
    const sellInSrc = fs.readFileSync(sellInInvoicesPath, 'utf8')
    const appSrc = fs.readFileSync(appPath, 'utf8')
    assert.match(sellInSrc, /inv\.status === 'draft'\s*\?\s*'Pending'/)
    assert.match(appSrc, /navigateTo\('Invoices'\)/)
  })

  it('confirmed OCR document with draft invoice shows Invoice Created (Pending), counts under Confirmed (not Needs Review or Approved), and is Read-only', () => {
    const confirmedDraftDoc = {
      status: 'confirmed',
      overall_confidence: 55,
      validation_warnings: ['low-confidence critical fields (<80%)'],
      validation_errors: [],
      created_draft_invoice_id: 'inv-14294',
      created_draft_invoice_status: 'draft',
    }
    const counts = getOcrInboxCounts([confirmedDraftDoc])
    assert.equal(counts.total, 1)
    assert.equal(counts.needsReview, 0)
    assert.equal(counts.confirmed, 1)
    assert.equal(counts.approved, 0)
    assert.equal(counts.rejected, 0)

    const reviewCol = getOcrReviewColumnDisplay(confirmedDraftDoc, 'en')
    assert.equal(reviewCol.label, 'Invoice Created (Pending)')

    const actionsCol = getOcrActionsDisplay(confirmedDraftDoc, 'en')
    assert.equal(actionsCol.canDelete, false)
    assert.equal(actionsCol.label, 'Invoice Linked (Read-only)')

    // Once the linked commercial invoice is issued, it counts under Approved
    const confirmedIssuedDoc = {
      ...confirmedDraftDoc,
      created_draft_invoice_status: 'issued',
    }
    const issuedCounts = getOcrInboxCounts([confirmedIssuedDoc])
    assert.equal(issuedCounts.confirmed, 0)
    assert.equal(issuedCounts.approved, 1)
    assert.equal(getOcrReviewColumnDisplay(confirmedIssuedDoc, 'en').label, 'Approved / Issued')

    const inboxSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentInbox.tsx'),
      'utf8'
    )
    assert.match(inboxSrc, /value="confirmed"/)
    assert.match(inboxSrc, /getOcrInboxCounts/)
    assert.match(inboxSrc, /getOcrReviewColumnDisplay/)
    assert.match(inboxSrc, /getOcrActionsDisplay/)
  })

  it('Issue Invoice is visible only for Admin on draft invoices, requires confirmation, handles backend errors, and refreshes modules on success', async () => {
    assert.equal(canAdminIssueInvoice('admin', 'draft'), true)
    assert.equal(canAdminIssueInvoice('admin', 'issued'), false)
    assert.equal(canAdminIssueInvoice('business_unit_manager', 'draft'), false)
    assert.equal(canAdminIssueInvoice('rep', 'draft'), false)
    assert.equal(formatInvoiceStatusLabel('draft', 'en'), 'Pending')
    assert.equal(formatInvoiceStatusLabel('issued', 'en'), 'Issued')

    for (const rel of [
      'src/ui/pages/invoices/index.tsx',
      'src/ui/pages/invoices-sell-in/index.tsx',
      'src/ui/pages/invoice-review/index.tsx',
      'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx',
    ]) {
      const src = fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8')
      assert.equal(src.includes('Invoice No.'), true, `Expected 'Invoice No.' display in ${rel}`)
    }

    let issueCalled = 0
    let reloadCalled = 0
    const emitted: string[] = []

    await assert.rejects(
      () =>
        performAdminIssueInvoice({
          invoiceId: 'inv-1',
          role: 'rep',
          status: 'draft',
          issueFn: async () => {
            issueCalled += 1
            return {} as any
          },
          reloadFn: async () => {
            reloadCalled += 1
          },
          emitFn: (...d) => emitted.push(...d),
        }),
      /Only Administrators/
    )
    assert.equal(issueCalled, 0)

    await assert.rejects(
      () =>
        performAdminIssueInvoice({
          invoiceId: 'inv-1',
          role: 'admin',
          status: 'draft',
          issueFn: async () => {
            throw new Error('Cannot issue an invoice with no line items.')
          },
          reloadFn: async () => {
            reloadCalled += 1
          },
          emitFn: (...d) => emitted.push(...d),
        }),
      /no line items/
    )
    assert.equal(reloadCalled, 0)
    assert.equal(emitted.length, 0)

    const issued = await performAdminIssueInvoice({
      invoiceId: 'inv-1',
      role: 'admin',
      status: 'draft',
      issueFn: async (id) => ({ id, invoice_number: '14294', status: 'issued' } as any),
      reloadFn: async () => {
        reloadCalled += 1
      },
      emitFn: (...d) => emitted.push(...d),
    })
    assert.equal(issued.status, 'issued')
    assert.equal(reloadCalled, 1)
    assert.deepEqual(emitted, ISSUE_INVOICE_REFRESH_DOMAINS)

    const reviewSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoice-review/index.tsx'),
      'utf8'
    )
    const appSrc = fs.readFileSync(path.resolve(process.cwd(), 'src/ui/App.tsx'), 'utf8')
    assert.match(reviewSrc, /canAdminIssueInvoice/)
    assert.match(reviewSrc, /Confirm Issue Invoice/)
    assert.match(reviewSrc, /performAdminIssueInvoice/)
    assert.match(appSrc, /<InvoiceReviewPage[\s\S]*role=\{role\}/)

    const drawerSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf8'
    )
    assert.match(drawerSrc, /Approve & Issue Invoice/)
    assert.match(drawerSrc, /Confirm Approve & Issue Invoice/)
    assert.match(drawerSrc, /handleApproveAndIssueLinkedInvoice/)
    assert.match(drawerSrc, /handleSelectSourceWarehouse/)
    assert.match(drawerSrc, /handleSelectDirection/)
    assert.match(drawerSrc, /invoiceApi\.issueInvoice\(doc\.created_draft_invoice_id,\s*desiredWh\)/)
    assert.match(drawerSrc, /emitDataChanged\(\.\.\.ISSUE_INVOICE_REFRESH_DOMAINS\)/)
  })

  it('Delete Draft and Admin Void Invoice enforce authorization, reason validation, error surfacing, and cross-module refresh', async () => {
    assert.equal(canDeleteDraftInvoice('admin', 'draft'), true)
    assert.equal(canDeleteDraftInvoice('business_unit_manager', 'draft'), true)
    assert.equal(canDeleteDraftInvoice('rep', 'draft'), false)
    assert.equal(canDeleteDraftInvoice('admin', 'issued'), false)

    assert.equal(canAdminVoidInvoice('admin', 'issued'), true)
    assert.equal(canAdminVoidInvoice('admin', 'draft'), false)
    assert.equal(canAdminVoidInvoice('business_unit_manager', 'issued'), false)
    assert.equal(canAdminVoidInvoice('rep', 'issued'), false)

    const emitted: string[] = []
    let reloaded = 0

    await assert.rejects(
      () =>
        performDeleteDraftInvoice({
          invoiceId: 'inv-d1',
          role: 'rep',
          status: 'draft',
          deleteFn: async () => ({ status: 'deleted', id: 'inv-d1', invoice_number: '100', message: 'ok' }),
          reloadFn: async () => { reloaded += 1 },
          emitFn: (...d) => emitted.push(...d),
        }),
      /Only authorized managers/
    )

    await assert.rejects(
      () =>
        performAdminVoidInvoice({
          invoiceId: 'inv-i1',
          role: 'admin',
          status: 'issued',
          reason: 'no',
          voidFn: async (id) => ({ id, status: 'voided' } as any),
          reloadFn: async () => { reloaded += 1 },
          emitFn: (...d) => emitted.push(...d),
        }),
      /at least 3 characters/
    )
    assert.equal(reloaded, 0)
    assert.equal(emitted.length, 0)

    const delRes = await performDeleteDraftInvoice({
      invoiceId: 'inv-d1',
      role: 'admin',
      status: 'draft',
      reason: 'Duplicate draft',
      deleteFn: async () => ({ status: 'deleted', id: 'inv-d1', invoice_number: '100', message: 'Draft deleted' }),
      reloadFn: async () => { reloaded += 1 },
      emitFn: (...d) => emitted.push(...d),
    })
    assert.equal(delRes.status, 'deleted')
    assert.equal(reloaded, 1)
    assert.deepEqual(emitted, ISSUE_INVOICE_REFRESH_DOMAINS)

    emitted.length = 0
    const voidRes = await performAdminVoidInvoice({
      invoiceId: 'inv-i1',
      role: 'admin',
      status: 'issued',
      reason: 'Customer cancelled',
      voidFn: async (id) => ({ id, status: 'voided' } as any),
      reloadFn: async () => { reloaded += 1 },
      emitFn: (...d) => emitted.push(...d),
    })
    assert.equal(voidRes.status, 'voided')
    assert.equal(reloaded, 2)
    assert.deepEqual(emitted, ISSUE_INVOICE_REFRESH_DOMAINS)

    const reviewSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoice-review/index.tsx'),
      'utf8'
    )
    assert.match(reviewSrc, /Delete Draft/)
    assert.match(reviewSrc, /Void \/ Cancel Invoice/)
    assert.match(reviewSrc, /Confirm Delete Draft Invoice/)
    assert.match(reviewSrc, /Confirm Void Invoice/)
  })
})
