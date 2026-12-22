import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { canAccessPage } from '@/lib/auth/permissions'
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
})
