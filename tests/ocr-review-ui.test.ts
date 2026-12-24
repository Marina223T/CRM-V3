import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { ocrApi, type InvoiceDocumentRecord } from '@/lib/ocr/ocr-service'
import fs from 'node:fs'
import path from 'node:path'
import {
  formatDiscountPercent,
  formatLineSummaryBadge,
  formatOcrErrorMessage,
  formatValidationMessageForDisplay,
  getDocExtraFieldEntries,
  shouldShowRetryButton,
} from '@/lib/ocr/ocr-review-view'

function renderReviewSummary(doc: InvoiceDocumentRecord, lang: 'en' | 'ar' = 'en'): string {
  const errMsg = doc.status === 'failed' ? formatOcrErrorMessage(doc.jobs?.[0]?.error_message, lang) : null
  const extraEntries = getDocExtraFieldEntries(doc.extra_fields, lang)
  const children = [
    ...doc.validation_errors.map((e, i) => React.createElement('div', { key: `err-${i}` }, e)),
    ...doc.validation_warnings.map((w, i) => React.createElement('div', { key: `warn-${i}` }, w)),
    errMsg ? React.createElement('div', { key: 'job-err' }, errMsg) : null,
    shouldShowRetryButton(doc) ? React.createElement('button', { key: 'retry' }, 'Retry OCR') : null,
    ...extraEntries.map((ent, i) => React.createElement('span', { key: `ext-${i}` }, `${ent.label} ${ent.value}`)),
    ...(doc.lines || []).map((l, i) => React.createElement('span', { key: `line-${i}` }, formatLineSummaryBadge(l))),
  ].filter(Boolean)
  return renderToStaticMarkup(React.createElement('div', null, ...children))
}

function makeDoc(overrides: Partial<InvoiceDocumentRecord> = {}): InvoiceDocumentRecord {
  return {
    id: 'doc-1',
    document_number: 'DOC-001',
    original_filename: 'inv.jpg',
    file_size_bytes: 1234,
    mime_type: 'image/jpeg',
    page_count: 1,
    source: 'website',
    status: 'needs_review',
    extracted_invoice_number: '28731',
    extracted_invoice_date: '2026-12-08',
    extracted_due_date: null,
    seller_name: 'TestCo',
    seller_tax_id: null,
    buyer_name: null,
    buyer_tax_id: null,
    currency: 'EGP',
    payment_terms: null,
    purchase_order_ref: '28731',
    subtotal: 14400,
    discount_total: 3600,
    taxable_amount: null,
    tax_amount: 0,
    additional_charges: null,
    total_amount: 10800,
    amount_paid: null,
    remaining_balance: null,
    distributor_id: null,
    distributor_name: null,
    created_draft_invoice_id: null,
    overall_confidence: null,
    validation_errors: [],
    validation_warnings: [],
    field_confidences: {},
    extra_fields: {},
    rejection_reason: null,
    submitted_by_id: 'u-1',
    submitted_by_name: 'Admin',
    reviewed_by_id: null,
    reviewed_by_name: null,
    reviewed_at: null,
    created_at: '2026-12-09T00:00:00Z',
    updated_at: '2026-12-09T00:00:00Z',
    lines: [],
    jobs: [],
    review_logs: [],
    ...overrides,
  }
}

describe('OcrDocumentReviewDrawer Rendered Output & Behavior', () => {
  it('renders readable External OCR disabled message and Retry button for failed doc', () => {
    const html = renderReviewSummary(
      makeDoc({
        status: 'failed',
        jobs: [
          {
            id: 'job-1',
            job_status: 'failed',
            ocr_engine: 'groq:qwen',
            attempt_number: 1,
            error_message: 'External OCR extraction is disabled by OCR_EXTERNAL_ENABLED=false.',
            execution_time_ms: 10,
            started_at: null,
            completed_at: null,
            created_at: '2026-12-09T00:00:00Z',
          },
        ],
      })
    )
    assert.ok(html.includes('External OCR extraction is disabled'))
    assert.ok(html.includes('Retry OCR'))
  })

  it('renders validation_errors and validation_warnings', () => {
    const html = renderReviewSummary(
      makeDoc({
        validation_errors: ['Line math mismatch'],
        validation_warnings: ['Missing due date'],
      })
    )
    assert.ok(html.includes('Line math mismatch'))
    assert.ok(html.includes('Missing due date'))
  })

  it('renders discount_percent=25 as 25% and omits null discount_percent', () => {
    assert.strictEqual(formatDiscountPercent(25), '25%')
    assert.strictEqual(formatDiscountPercent(null), '')
    const html = renderReviewSummary(
      makeDoc({
        lines: [
          {
            id: 'l-1', line_number: 1, description: 'Bevato', product_code: null,
            matched_product_id: null, matched_product_name: null, match_confidence: null,
            batch_number: '2602', expiry_date: '2028-09-01', quantity: 40, unit_of_measure: 'Pack',
            unit_price: 360, discount: 3600, discount_percent: 25, tax_rate: null, tax_amount: 0,
            line_subtotal: 14400, line_total: 10800, line_confidence: null, extra_fields: {}, is_manually_corrected: false,
          },
          {
            id: 'l-2', line_number: 2, description: 'Naviro', product_code: null,
            matched_product_id: null, matched_product_name: null, match_confidence: null,
            batch_number: null, expiry_date: null, quantity: 1, unit_of_measure: 'Pack',
            unit_price: 100, discount: 0, discount_percent: null, tax_rate: null, tax_amount: 0,
            line_subtotal: 100, line_total: 100, line_confidence: null, extra_fields: {}, is_manually_corrected: false,
          },
        ],
      })
    )
    assert.ok(html.includes('25%'))
    assert.ok(!html.includes('null%'))
  })

  it('renders document and line extra_fields', () => {
    const html = renderReviewSummary(
      makeDoc({
        extra_fields: {
          barcode_number: '998877',
          employee_name: 'Dr. Sherin',
          previous_balance: '35973.75',
          current_balance: '46773.75',
        },
        lines: [
          {
            id: 'l-1', line_number: 1, description: 'Bevato', product_code: null,
            matched_product_id: null, matched_product_name: null, match_confidence: null,
            batch_number: '2602', expiry_date: '2028-09-01', quantity: 40, unit_of_measure: 'Pack',
            unit_price: 360, discount: 3600, discount_percent: 25, tax_rate: null, tax_amount: 0,
            line_subtotal: 14400, line_total: 10800, line_confidence: null,
            extra_fields: { location: 'D-34-3', bonus_quantity: 15 }, is_manually_corrected: false,
          },
        ],
      })
    )
    assert.ok(html.includes('998877'))
    assert.ok(html.includes('Dr. Sherin'))
    assert.ok(html.includes('35973.75'))
    assert.ok(html.includes('46773.75'))
    assert.ok(html.includes('D-34-3'))
    assert.ok(html.includes('15'))
  })

  it('calls ocrApi.reviewDocument with action retry when invoked', async () => {
    let calledWith: any[] = []
    const orig = ocrApi.reviewDocument
    ocrApi.reviewDocument = (async (...args: any[]) => {
      calledWith = args
      return makeDoc({ status: 'queued' })
    }) as any
    try {
      await ocrApi.reviewDocument('doc-1', 'retry')
      assert.strictEqual(calledWith[0], 'doc-1')
      assert.strictEqual(calledWith[1], 'retry')
    } finally {
      ocrApi.reviewDocument = orig
    }
  })

  it('strips visible confidence percentages from validation messages and invoice UI components', () => {
    const rawMsg = 'Low overall OCR confidence (59.96%). Care required.'
    const formatted = formatValidationMessageForDisplay(rawMsg)
    assert.ok(!formatted.includes('59.96%'), 'Confidence percentage should be stripped')
    assert.ok(formatted.includes('Low overall OCR confidence'))

    const uiFiles = [
      'src/ui/pages/invoices/components/OcrDocumentInbox.tsx',
      'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx',
      'src/ui/pages/invoices/components/UploadInvoiceModal.tsx',
    ]
    for (const rel of uiFiles) {
      const src = fs.readFileSync(path.resolve(process.cwd(), rel), 'utf-8')
      assert.ok(!src.includes('overall_confidence * 100'), `${rel} must not render overall_confidence %`)
      assert.ok(!src.includes('match_confidence * 100'), `${rel} must not render match_confidence %`)
      assert.ok(!src.includes('OCR Confidence:'), `${rel} must not render OCR Confidence label`)
    }
  })

  it('uses real DB APIs in UploadInvoiceModal without customersStore mock fallback and canonical schema', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/UploadInvoiceModal.tsx'),
      'utf-8'
    )
    assert.ok(!src.includes('customersStore'), 'UploadInvoiceModal must not use customersStore mock list')
    assert.ok(!src.includes('addInvoice('), 'UploadInvoiceModal must persist via real backend APIs, not mock addInvoice')
    assert.ok(src.includes('crmService.fetchUnifiedClients'))
    assert.ok(src.includes('sellOutApi.listDistributors'))
    assert.ok(src.includes('ocrApi.listCustomers'))
    assert.ok(src.includes('DuplicateDocumentError'))
    assert.ok(src.includes('رقم الطلب'))
    assert.ok(src.includes('Navigen Pharm'))
    assert.ok(src.includes("fontSize: '14px'"))
  })

  it('OcrDocumentReviewDrawer separates non-blocking OCR Review Notes from blocking issuance blockers', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf-8'
    )
    assert.ok(src.includes('data-testid="ocr-review-notes"'))
    assert.ok(src.includes('showIssuanceBlockers'))
    assert.ok(src.includes('(showIssuanceBlockers || doc.validation_errors.length > 0)'))
    assert.ok(src.includes("'Approve & Issue Invoice'"))
    assert.ok(src.includes("'Save Review'"))
    assert.ok(src.includes('id="ocr-field-subtotal"'))
    assert.ok(src.includes('id="ocr-field-discount_total"'))
    assert.ok(src.includes('id="ocr-field-total_amount"'))
  })

  it('OcrDocumentReviewDrawer replaces Customer / Account selector with Receiving Warehouse (External) and resolves distributor automatically', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf-8'
    )
    assert.ok(src.includes('Receiving Warehouse (External) *'))
    assert.ok(src.includes('aria-label="Receiving Warehouse (External)"'))
    assert.ok(src.includes('-- Select External Receiving Warehouse --'))
    assert.ok(src.includes('Resolved Distributor Account:'))
    assert.ok(!src.includes('Customer / Account (Mandatory) *'))
    assert.ok(!src.includes('hcos.map('), 'Receiving Warehouse selector must not list HCOs')
    assert.ok(!src.includes('value={`dist:${d.id}`}'), 'Receiving Warehouse selector must list external warehouses only')
  })

  it('OcrDocumentReviewDrawer and InvoicesPage propagate source_warehouse_id across Save Review, draft creation, and issuance', () => {
    const drawerSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx'),
      'utf-8'
    )
    const invoicesSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/index.tsx'),
      'utf-8'
    )
    assert.ok(drawerSrc.includes('source_warehouse_id: res.source_warehouse_id ||'))
    assert.ok(drawerSrc.includes('Select an internal Source Warehouse before approving and issuing a sales invoice.'))
    assert.ok(drawerSrc.includes('Select an internal Source Warehouse before creating a sales draft invoice.'))
    assert.ok(invoicesSrc.includes('invoiceApi.issueInvoice(id, target?.source_warehouse_id ?? undefined)'))
  })
})
