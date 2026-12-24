import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  computeLinePreviewCalculation,
  recalculateOcrTotalsFromLines,
  groupApprovalBlockersByCategory,
  deduplicateReviewNotes,
} from '../src/lib/ocr/ocr-review-helpers'

describe('OCR Discount Calculation, Reconciliation & Validation Grouping', () => {
  it('computes fixed EGP and percentage discounts matching backend canonical math', () => {
    const l1 = computeLinePreviewCalculation({
      quantity: 10,
      unit_price: 75,
      discount_value: 50,
      discount_type: 'fixed',
      line_total: 798,
    })
    assert.equal(l1.gross, 750)
    assert.equal(l1.discountAmount, 50)
    assert.equal(l1.expectedTotal, 700)
    assert.equal(l1.difference, 98)

    const l2 = computeLinePreviewCalculation({
      quantity: 40,
      unit_price: 12.5,
      discount_value: 5,
      discount_type: 'percentage',
      discount: 5, // stale monetary field must not override percentage calculation
      line_total: 570,
    })
    assert.equal(l2.gross, 500)
    assert.equal(l2.discountAmount, 25)
    assert.equal(l2.expectedTotal, 475)
    assert.equal(l2.difference, 95)

    const l3 = computeLinePreviewCalculation({
      quantity: 24,
      unit_price: 18,
      discount_value: 12,
      discount_type: 'fixed',
      line_total: 478.8,
    })
    assert.equal(l3.gross, 432)
    assert.equal(l3.discountAmount, 12)
    assert.equal(l3.expectedTotal, 420)
    assert.equal(l3.difference, 58.8)

    const totals = recalculateOcrTotalsFromLines([
      { quantity: 10, unit_price: 75, discount: 50, discount_value: 50, discount_type: 'fixed', tax_amount: null, line_subtotal: null, line_total: 798 },
      { quantity: 40, unit_price: 12.5, discount: 5, discount_value: 5, discount_type: 'percentage', tax_amount: null, line_subtotal: null, line_total: 570 },
      { quantity: 24, unit_price: 18, discount: 12, discount_value: 12, discount_type: 'fixed', tax_amount: null, line_subtotal: null, line_total: 478.8 },
    ])
    assert.equal(totals.subtotal, 1682)
    assert.equal(totals.discountTotal, 87)
  })

  it('never guesses ambiguous discount types when discount_type is unset', () => {
    const ambig = computeLinePreviewCalculation({
      quantity: 40,
      unit_price: 12.5,
      discount_value: 5,
      discount_type: null,
      line_total: 475,
    })
    assert.equal(ambig.gross, 500)
    assert.equal(ambig.discountAmount, null)
    assert.equal(ambig.expectedTotal, null)
  })

  it('groups blockers by category and deduplicates repeated review notes', () => {
    const blockers = [
      { code: 'unresolved_customer', category: 'customer_account', requirement: 'Customer', field: 'customer', reason: 'Missing customer', resolution: 'Select' },
      { code: 'no_available_stock', category: 'inventory_availability', requirement: 'Stock 1', field: 'line_1.batch_number', reason: 'No stock 1', resolution: 'Receive' },
      { code: 'no_available_stock', category: 'inventory_availability', requirement: 'Stock 2', field: 'line_2.batch_number', reason: 'No stock 2', resolution: 'Receive' },
      { code: 'line_total_mismatch', category: 'financial_reconciliation', requirement: 'Line 1', field: 'line_1.amounts', reason: 'Mismatch', resolution: 'Check' },
    ]
    const grouped = groupApprovalBlockersByCategory(blockers, 'en')
    assert.equal(grouped.length, 3)
    assert.equal(grouped[0].category, 'customer_account')
    assert.equal(grouped[1].category, 'inventory_availability')
    assert.equal(grouped[1].items.length, 2)
    assert.equal(grouped[2].category, 'financial_reconciliation')

    const deduped = deduplicateReviewNotes({
      validationErrors: ['line 1: qty*price = 750.00, discount = 50.00, tax = 0.00; none gives line_total = 798.00'],
      validationWarnings: [
        "Line #1 'Item': Extracted total (798.00) differs from expected calculated total (700.00).",
        "Optional employee/contact 'محمود لسمير' is not a Navigen CRM user.",
        'Low OCR confidence (69.00%): Human verification required.',
      ],
      structuredBlockers: blockers,
      structuredWarnings: [
        { code: 'optional_employee_unmatched', reason: 'Optional employee' },
        { code: 'low_ocr_confidence', reason: 'Low confidence' },
      ],
    })
    assert.equal(deduped.errors.length, 0)
    assert.equal(deduped.warnings.length, 0)
  })
})
