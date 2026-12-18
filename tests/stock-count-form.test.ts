import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  computeStockVariance,
  extractStockCountBatches,
  resolveSystemBookQuantity,
} from '@/ui/design-system/components/stock-count-helpers'
import type { StockBalanceItem } from '@/lib/inventory/inventory-service'

describe('Stock Count Form Helpers & RecordFormDrawer Integration', () => {
  const sampleBalances: StockBalanceItem[] = [
    {
      id: 'ed5594ff-d311-42a7-97b3-797734ce096c',
      warehouse_id: 'be882ee7-7fa9-4ffb-9c9f-6a8c1917a114',
      warehouse_name: 'QA Main Warehouse',
      warehouse_code: 'QA-WH-001',
      product_id: 'b302f8c7-6f90-46d6-80b9-ad873794d628',
      product_name: 'QA - Navigen Product 001',
      product_code: 'QA-PRD-001',
      batch_id: 'bbb38948-a288-4d5c-b41c-aded96f328da',
      batch_number: 'QA-BATCH-001',
      expiry_date: '2027-12-31',
      quantity: 200,
      reserved_quantity: 0,
      available_quantity: 200,
      base_unit: 'unit',
      min_threshold: 0,
      stock_status: 'healthy',
      updated_at: '2026-12-17T09:28:52Z',
    },
    {
      id: '580bfc39-8639-45d6-ade9-6f3f10d6f372',
      warehouse_id: 'be882ee7-7fa9-4ffb-9c9f-6a8c1917a114',
      warehouse_name: 'QA Main Warehouse',
      warehouse_code: 'QA-WH-001',
      product_id: 'b302f8c7-6f90-46d6-80b9-ad873794d628',
      product_name: 'QA - Navigen Product 001',
      product_code: 'QA-PRD-001',
      batch_id: null,
      batch_number: null,
      expiry_date: null,
      quantity: 200,
      reserved_quantity: 0,
      available_quantity: 200,
      base_unit: 'unit',
      min_threshold: 0,
      stock_status: 'healthy',
      updated_at: '2026-12-17T09:28:52Z',
    },
  ]

  it('extracts batch-level rows only for matching product and warehouse and resolves 200 book qty', () => {
    const prodId = 'b302f8c7-6f90-46d6-80b9-ad873794d628'
    const whId = 'be882ee7-7fa9-4ffb-9c9f-6a8c1917a114'
    const batches = extractStockCountBatches(sampleBalances, prodId, whId)
    assert.equal(batches.length, 1)
    assert.equal(batches[0].batchNumber, 'QA-BATCH-001')
    assert.equal(batches[0].expiryDate, '2027-12-31')
    assert.equal(resolveSystemBookQuantity(batches, 'bbb38948-a288-4d5c-b41c-aded96f328da'), 200)
    assert.equal(resolveSystemBookQuantity(batches, ''), 0)
    assert.deepEqual(extractStockCountBatches(sampleBalances, prodId, 'other-wh'), [])
  })

  it('computes variance accurately and rejects negative or empty physical counts', () => {
    assert.deepEqual(computeStockVariance('200', 200), { valid: true, countedQty: 200, variance: 0 })
    assert.deepEqual(computeStockVariance('195', 200), { valid: true, countedQty: 195, variance: -5 })
    assert.deepEqual(computeStockVariance('210', 200), { valid: true, countedQty: 210, variance: 10 })
    assert.equal(computeStockVariance('-1', 200).valid, false)
    assert.equal(computeStockVariance('', 200).valid, false)
  })

  it('RecordFormDrawer wires Stock Count to real APIs and removes Field Rep Custody placeholder', () => {
    const src = fs.readFileSync(path.resolve('src/ui/design-system/components/RecordFormDrawer.tsx'), 'utf8')
    assert.ok(!src.includes('Field Rep Custody'), 'Fake Field Rep Custody warehouse option must be removed')
    assert.ok(src.includes('productService.fetchProducts({ activeOnly: true, pageSize: 100 })'))
    assert.ok(src.includes('warehouseClient.list({ activeOnly: true, pageSize: 100 })'))
    assert.ok(src.includes('.listBalances({ productId: scProduct, warehouseId: scWarehouse, pageSize: 100 })'))
  })
})
