import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { groupWarehouseBalancesByProduct } from '@/ui/pages/warehouses/components/warehouse-stock-helpers'
import type { StockBalanceItem } from '@/lib/inventory/inventory-service'

describe('Warehouse Profile Stock Grouping & Drawer Integration', () => {
  const qaBalances: StockBalanceItem[] = [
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

  it('groups balances by product without double-counting aggregate rows', () => {
    const whId = 'be882ee7-7fa9-4ffb-9c9f-6a8c1917a114'
    const grouped = groupWarehouseBalancesByProduct(qaBalances, whId)
    assert.equal(grouped.length, 1)
    assert.equal(grouped[0].productCode, 'QA-PRD-001')
    assert.equal(grouped[0].productName, 'QA - Navigen Product 001')
    assert.equal(grouped[0].totalQuantity, 200)
    assert.equal(grouped[0].totalAvailableQuantity, 200)
    assert.equal(grouped[0].batches.length, 1)
    assert.equal(grouped[0].batches[0].batchNumber, 'QA-BATCH-001')
    assert.equal(grouped[0].batches[0].expiryDate, '2027-12-31')
    assert.equal(grouped[0].batches[0].quantity, 200)
    assert.equal(grouped[0].batches[0].availableQuantity, 200)
  })

  it('returns empty array for a warehouse with no stock (e.g. elshrouk)', () => {
    const grouped = groupWarehouseBalancesByProduct(qaBalances, '9f58d49b-7cc4-49d0-b231-678915b663a7')
    assert.deepEqual(grouped, [])
  })

  it('WarehouseDetailDrawer fetches listBalances and renders explicit loading and error states', () => {
    const src = fs.readFileSync(
      path.resolve('src/ui/pages/warehouses/components/WarehouseDetailDrawer.tsx'),
      'utf8',
    )
    assert.ok(src.includes('inventoryClient.listBalances({ warehouseId, pageSize: 100 })'))
    assert.ok(src.includes('stockLoading'))
    assert.ok(src.includes('stockError'))
    assert.ok(!src.includes('warehouse.products.length'))
  })
})
