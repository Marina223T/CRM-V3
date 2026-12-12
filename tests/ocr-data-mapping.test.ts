import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import type { InvoiceDocumentRecord } from '@/lib/ocr/ocr-service'
import { mapOcrDocumentToFormState, type CustomerCandidate } from '@/lib/ocr/ocr-review-view'

function makeDoc(overrides: Partial<InvoiceDocumentRecord> = {}): InvoiceDocumentRecord {
  return {
    id: 'doc-uuid-1',
    document_number: 'DOC-20261209-0001',
    original_filename: 'invoice.jpg',
    file_size_bytes: 2048,
    mime_type: 'image/jpeg',
    page_count: 1,
    source: 'website',
    status: 'needs_review',
    order_number: null,
    supplier_id: 'NAVIGEN_PHARM',
    supplier_name: 'Navigen Pharm',
    supply_date: null,
    employee_id: null,
    employee_name: null,
    whatsapp: null,
    hco_id: null,
    hco_name: null,
    distributor_warehouse_id: null,
    warehouse_name: null,
    customer_name: null,
    previous_account_balance: null,
    current_account_balance: null,
    extracted_invoice_number: null,
    extracted_invoice_date: null,
    extracted_due_date: null,
    seller_name: null,
    seller_tax_id: null,
    buyer_name: null,
    buyer_tax_id: null,
    currency: 'EGP',
    payment_terms: null,
    purchase_order_ref: null,
    subtotal: null,
    discount_total: null,
    taxable_amount: null,
    tax_amount: null,
    additional_charges: null,
    total_amount: null,
    amount_paid: null,
    remaining_balance: null,
    distributor_id: null,
    distributor_name: null,
    created_draft_invoice_id: null,
    overall_confidence: 65,
    validation_errors: [],
    validation_warnings: [],
    field_confidences: {},
    extra_fields: {},
    raw_text: '',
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

const SAMPLE_CUSTOMERS: CustomerCandidate[] = [
  { id: 'c-1', name: 'Dr. Sarah Kim', name_ar: 'د. سارة كيم' },
  { id: 'c-2', name: 'Al-Andalus Warehouse', name_ar: 'مخزن الأندلس' },
]

describe('Frontend OCR Data Mapping (No Mock Fallbacks)', () => {
  it('leaves missing fields empty rather than inventing INV-1051, Sara, or today date and fixes Navigen Pharm supplier', () => {
    const mapped = mapOcrDocumentToFormState(makeDoc(), SAMPLE_CUSTOMERS)

    assert.strictEqual(mapped.documentId, 'doc-uuid-1')
    assert.strictEqual(mapped.orderNumber, '')
    assert.notStrictEqual(mapped.orderNumber, 'INV-1051')
    assert.strictEqual(mapped.supplierName, 'Navigen Pharm')
    assert.notStrictEqual(mapped.supplierName, 'Navigen Pharmaceuticals')
    assert.strictEqual(mapped.customerName, '')
    assert.strictEqual(mapped.selectedCustomerId, '')
    assert.strictEqual(mapped.customerMatched, false)
    assert.strictEqual(mapped.supplyDate, '')
    assert.strictEqual((mapped as any).dueDate, undefined)
    assert.strictEqual(mapped.employeeName, '')
    assert.strictEqual(mapped.whatsapp, '')
    assert.strictEqual(mapped.previousAccountBalance, null)
    assert.strictEqual(mapped.currentAccountBalance, null)
    assert.deepStrictEqual(mapped.items, [])
    assert.ok(mapped.uncertainFields.includes('orderNumber'))
    assert.ok(mapped.uncertainFields.includes('supplyDate'))
    assert.ok(mapped.uncertainFields.includes('customerName'))
  })

  it('produces completely distinct canonical form values for two different uploaded documents', () => {
    const docA = makeDoc({
      id: 'doc-aaa',
      document_number: 'DOC-A',
      order_number: '14294',
      extracted_invoice_number: null,
      purchase_order_ref: '14294',
      supply_date: '2026-11-08',
      extracted_invoice_date: '2026-11-08',
      employee_name: 'محمود الزفتاري',
      whatsapp: '01221895965',
      customer_name: 'مخزن الأندلس',
      buyer_name: 'مخزن الأندلس',
      total_amount: 8100,
      lines: [
        {
          id: 'line-a1',
          line_number: 1,
          product_name: 'بيفاتو ٣٠ قرص',
          description: 'بيفاتو ٣٠ قرص',
          product_code: null,
          matched_product_id: null,
          matched_product_name: null,
          match_confidence: null,
          batch_number: null,
          expiry_date: null,
          location: null,
          quantity: 30,
          unit_of_measure: null,
          unit_price: 360,
          discount: 2700,
          discount_value: 25,
          discount_type: 'percentage',
          discount_percent: 25,
          tax_rate: null,
          tax_amount: null,
          line_subtotal: 10800,
          line_total: 8100,
          line_confidence: 82,
          is_manually_corrected: false,
        },
      ],
    })

    const docB = makeDoc({
      id: 'doc-bbb',
      document_number: 'DOC-B',
      order_number: '28731',
      extracted_invoice_number: '28731',
      supply_date: '2026-11-09',
      extracted_invoice_date: '2026-11-09',
      customer_name: 'Unlisted Pharmacy XYZ',
      buyer_name: 'Unlisted Pharmacy XYZ',
      previous_account_balance: 35973.75,
      current_account_balance: 46773.75,
      currency: 'EGP',
      total_amount: 10800,
      lines: [
        {
          id: 'line-b1',
          line_number: 1,
          product_name: 'بيفاتو مكمل غذائي 30 قرص',
          description: 'بيفاتو مكمل غذائي 30 قرص',
          product_code: null,
          matched_product_id: null,
          matched_product_name: null,
          match_confidence: null,
          batch_number: '2602',
          expiry_date: '2028-09-01',
          location: 'D-34-3',
          quantity: 40,
          unit_of_measure: 'Box',
          unit_price: 360,
          discount: 3600,
          discount_value: 25,
          discount_type: 'percentage',
          discount_percent: 25,
          tax_rate: null,
          tax_amount: 0,
          line_subtotal: 14400,
          line_total: 10800,
          line_confidence: 91,
          is_manually_corrected: false,
        },
      ],
    })

    const stateA = mapOcrDocumentToFormState(docA, SAMPLE_CUSTOMERS)
    const stateB = mapOcrDocumentToFormState(docB, SAMPLE_CUSTOMERS)

    assert.strictEqual(stateA.documentId, 'doc-aaa')
    assert.strictEqual(stateA.orderNumber, '14294')
    assert.strictEqual(stateA.supplierName, 'Navigen Pharm')
    assert.strictEqual(stateA.selectedCustomerId, 'c-2')
    assert.strictEqual(stateA.customerMatched, true)
    assert.strictEqual(stateA.supplyDate, '2026-11-08')
    assert.strictEqual(stateA.employeeName, 'محمود الزفتاري')
    assert.strictEqual(stateA.whatsapp, '01221895965')
    assert.strictEqual(stateA.items.length, 1)
    assert.strictEqual(stateA.items[0].productName, 'بيفاتو ٣٠ قرص')
    assert.strictEqual(stateA.items[0].discountType, 'percentage')
    assert.strictEqual(stateA.items[0].discountValue, 25)
    assert.strictEqual(stateA.items[0].lineTotal, 8100)

    assert.strictEqual(stateB.documentId, 'doc-bbb')
    assert.strictEqual(stateB.orderNumber, '28731')
    assert.strictEqual(stateB.supplierName, 'Navigen Pharm')
    assert.strictEqual(stateB.customerName, 'Unlisted Pharmacy XYZ')
    assert.strictEqual(stateB.selectedCustomerId, '')
    assert.strictEqual(stateB.customerMatched, false)
    assert.strictEqual(stateB.supplyDate, '2026-11-09')
    assert.strictEqual(stateB.previousAccountBalance, 35973.75)
    assert.strictEqual(stateB.currentAccountBalance, 46773.75)
    assert.strictEqual(stateB.items.length, 1)
    assert.strictEqual(stateB.items[0].productName, 'بيفاتو مكمل غذائي 30 قرص')
    assert.strictEqual(stateB.items[0].batchNumber, '2602')
    assert.strictEqual(stateB.items[0].expiryDate, '2028-09-01')
    assert.strictEqual(stateB.items[0].location, 'D-34-3')
  })

  it('UploadInvoiceModal.tsx uses canonical schema without mock store addInvoice or Due Date', () => {
    const modalPath = path.resolve(process.cwd(), 'src/ui/pages/invoices/components/UploadInvoiceModal.tsx')
    const src = fs.readFileSync(modalPath, 'utf-8')
    assert.ok(!src.includes('generateInvoiceNumber'))
    assert.ok(!src.includes('extractInvoiceDataFromImage'))
    assert.ok(!src.includes('Navigen Pharmaceuticals'))
    assert.ok(!src.includes('activeCustomers[0]'))
    assert.ok(!src.includes('addInvoice('))
    assert.ok(!src.includes('تاريخ الاستحقاق'))
    assert.ok(!src.includes('setDueDate'))
    assert.ok(src.includes('رقم الطلب'))
    assert.ok(src.includes('شركة التوريد'))
    assert.ok(src.includes('تاريخ التوريد'))
    assert.ok(src.includes('الحساب السابق (دائن)'))
    assert.ok(src.includes('الحساب الحالي'))
    assert.ok(src.includes('ocrApi.reviewDocument'))
  })

  it('preserves missing line numeric fields as null instead of forcing zero and parses duplicate document number', () => {
    const partialDoc = makeDoc({
      id: 'doc-partial',
      document_number: 'DOC-20261209-NEW',
      order_number: '14294',
      purchase_order_ref: '14294',
      total_amount: 8100,
      validation_warnings: [
        'Duplicate document detected: Identical file already uploaded as DOC-20261209-94074106.',
      ],
      lines: [
        {
          id: 'l-inc',
          line_number: 1,
          description: 'Arabic Row Missing Price',
          product_code: null,
          matched_product_id: null,
          matched_product_name: null,
          match_confidence: null,
          batch_number: null,
          expiry_date: null,
          quantity: null,
          unit_of_measure: null,
          unit_price: null,
          discount: null,
          discount_percent: null,
          tax_rate: null,
          tax_amount: null,
          line_subtotal: null,
          line_total: null,
          line_confidence: 30,
          is_manually_corrected: false,
        },
      ],
    })

    const mapped = mapOcrDocumentToFormState(partialDoc, SAMPLE_CUSTOMERS)
    assert.strictEqual(mapped.orderNumber, '14294')
    assert.strictEqual(mapped.duplicateDocumentNumber, 'DOC-20261209-94074106')
    assert.strictEqual(mapped.items.length, 1)
    assert.strictEqual(mapped.items[0].quantity, null)
    assert.strictEqual(mapped.items[0].unitPrice, null)
    assert.strictEqual(mapped.items[0].discount, null)
    assert.strictEqual(mapped.items[0].lineTotal, null)
    assert.strictEqual(mapped.items[0].isIncomplete, true)
    assert.deepStrictEqual(mapped.items[0].missingFields, ['quantity', 'unit_price', 'line_total'])
  })
})
