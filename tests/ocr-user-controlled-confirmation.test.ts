import test from 'node:test'
import assert from 'node:assert/strict'

import {
  validateConfirmInvoiceModal,
} from '../src/lib/ocr/ocr-review-helpers'
import { filterLiveOcrMessages } from '../src/lib/ocr/ocr-service'

test('OCR Invoice Confirmation is user-controlled and Order Number is optional', async (t) => {
  await t.test('allows confirmation with missing orderNumber and line math discrepancies', () => {
    const res = validateConfirmInvoiceModal({
      isAuthorized: true,
      ocrDocumentId: 'doc-123',
      orderNumber: '',
      hasAccount: true,
      itemsCount: 1,
      hasIncompleteLines: false,
      lineIssues: [
        {
          lineId: 'line-1',
          lineIndex: 0,
          message: 'Line #1: extracted line total (100.00) differs from calculated (120.00).',
          expectedLineTotal: 120,
          actualLineTotal: 100,
        },
      ],
      liveValidationErrors: [
        'grand total 250.00 does not match lines (closest recipe: sum_lines = off by 150.00)',
      ],
      grandTotal: 250,
    })

    assert.equal(res.valid, true)
    assert.deepEqual(res.blockers, [])
  })

  await t.test('filterLiveOcrMessages suppresses reconciliation and missing-order-number blockers', () => {
    const filtered = filterLiveOcrMessages(
      [
        'grand total 250.00 does not match lines (closest recipe: sum_lines = off by 150.00)',
        'Order number (رقم الطلب) was not detected.',
        'Grand total amount is missing.',
      ],
      {
        hasTotal: false,
        hasOrderNumber: false,
        hasCustomer: true,
        hasIncompleteLines: false,
      },
    )
    assert.deepEqual(filtered, ['Grand total amount is missing.'])
  })

  await t.test('still blocks when customer, items, permission, or positive grand total are missing', () => {
    const res = validateConfirmInvoiceModal({
      isAuthorized: false,
      ocrDocumentId: 'doc-123',
      orderNumber: '',
      hasAccount: false,
      itemsCount: 0,
      hasIncompleteLines: false,
      lineIssues: [],
      liveValidationErrors: [],
      grandTotal: 0,
    })
    assert.equal(res.valid, false)
    assert.equal(res.blockers.length, 3)
  })
})
