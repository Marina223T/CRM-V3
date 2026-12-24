import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { canAccessPage } from '@/lib/auth/permissions'
import {
  createSubmissionKey,
  extractErrorMessage,
  formatValidationDetail,
} from '@/lib/feedback/mutation-feedback'
import {
  formatPackagingConversion,
  validateStockReleaseDraft,
} from '@/ui/pages/stock/components/stock-release-helpers'

describe('Three-Level Stock Release UI & Permissions', () => {
  it('grants Stock page access to business_unit_manager', () => {
    assert.equal(canAccessPage('Stock', 'business_unit_manager'), true)
  })

  it('formats live packaging conversion and unit-aware validation errors', () => {
    assert.equal(
      formatPackagingConversion(5, 'pack', 10, 'unit'),
      '5 packs = 50 units',
    )

    const over = validateStockReleaseDraft({
      mode: 'bum_to_rep',
      targetUserId: 'rep-1',
      productId: 'prod-1',
      batchId: 'batch-1',
      quantityInput: '5',
      enteredUnit: 'pack',
      conversionFactor: 10,
      baseUnit: 'unit',
      availableBaseQuantity: 30,
      month: '2026-12',
      reason: 'Monthly release',
    })
    assert.equal(over.valid, false)
    assert.equal(
      over.error,
      'Insufficient available stock: 3 packs available, requested 5 packs',
    )

    const ok = validateStockReleaseDraft({
      mode: 'warehouse_to_bum',
      targetUserId: 'bum-1',
      sourceWarehouseId: 'wh-1',
      productId: 'prod-1',
      batchId: 'batch-1',
      quantityInput: '5',
      enteredUnit: 'pack',
      conversionFactor: 10,
      baseUnit: 'unit',
      availableBaseQuantity: 80,
      month: '2026-12',
      reason: 'Monthly release',
    })
    assert.equal(ok.valid, true)
    assert.equal(ok.enteredQuantity, 5)
    assert.equal(ok.baseQuantity, 50)
  })

  it('wires Admin Release to BUM and BUM Release to Rep + own balance on StockPage', () => {
    const stockSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/stock/index.tsx'),
      'utf8',
    )
    assert.match(stockSrc, /data-testid="release-to-bum-btn"/)
    assert.match(stockSrc, /data-testid="release-bum-to-rep-btn"/)
    assert.match(stockSrc, /data-testid="bum-own-balance-panel"/)
    assert.match(stockSrc, /listBumBalances/)
  })

  it('supports unbatched stock selection in StockReleaseModal and validation', () => {
    const unbatchedOk = validateStockReleaseDraft({
      mode: 'warehouse_to_bum',
      targetUserId: 'bum-1',
      sourceWarehouseId: 'wh-1',
      productId: 'prod-1',
      batchId: '__UNBATCHED__',
      quantityInput: '10',
      enteredUnit: 'unit',
      conversionFactor: 1,
      baseUnit: 'unit',
      availableBaseQuantity: 5000,
      month: '2026-12',
      reason: 'Unbatched release',
    })
    assert.equal(unbatchedOk.valid, true)
    assert.equal(unbatchedOk.baseQuantity, 10)

    const modalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/stock/components/StockReleaseModal.tsx'),
      'utf8',
    )
    assert.match(modalSrc, /UNBATCHED_BATCH_VALUE/)
    assert.match(modalSrc, /Unbatched Stock/)
    assert.match(modalSrc, /effectiveBatchId === UNBATCHED_BATCH_VALUE \? null : effectiveBatchId/)
  })

  it('generates short <=100-char idempotency keys and formats 422 validation errors without raw JSON', () => {
    const key = createSubmissionKey()
    assert.ok(key.length > 0 && key.length <= 100)

    const modalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/stock/components/StockReleaseModal.tsx'),
      'utf8',
    )
    assert.match(modalSrc, /useState<string>\(\(\) => createSubmissionKey\(\)\)/)
    assert.doesNotMatch(modalSrc, /bum-rel-\$\{/)
    assert.doesNotMatch(modalSrc, /bum-rep-rel-\$\{/)

    const raw422 = [
      {
        type: 'string_too_long',
        loc: ['body', 'idempotency_key'],
        msg: 'String should have at most 100 characters',
        input: 'bum-rel-very-long',
      },
    ]
    const formatted = formatValidationDetail(raw422)
    assert.equal(
      formatted,
      'Unable to submit the request right now. Please reopen the form and try again.',
    )
    assert.equal(formatted.includes('{'), false)
    assert.equal(formatted.includes('idempotency_key'), false)

    const fromError = extractErrorMessage(new Error(JSON.stringify(raw422)))
    assert.equal(
      fromError,
      'Unable to submit the request right now. Please reopen the form and try again.',
    )

    const fieldMsg = formatValidationDetail([
      { loc: ['body', 'quantity'], msg: 'Input should be greater than 0' },
    ])
    assert.equal(fieldMsg, 'Input should be greater than 0')
  })
})
