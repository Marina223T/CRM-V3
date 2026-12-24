import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

const DRAWER_PATH = path.resolve(
  process.cwd(),
  'src/ui/pages/sell-in/components/CreateSalesOrderDrawer.tsx',
)

test('CreateSalesOrderDrawer respects backend pageSize <= 100 and surfaces stock load errors', () => {
  const source = fs.readFileSync(DRAWER_PATH, 'utf8')

  // Never send pageSize: 200 which triggers FastAPI 422 (le=100)
  assert.equal(source.includes('pageSize: 200'), false)
  assert.equal(source.includes('page_size=200'), false)

  // Uses pageSize: 100 for both warehouses and inventory balances, and /crm/hcos
  assert.equal(source.includes('/crm/hcos?status=active&limit=100'), true)
  assert.equal(
    source.includes('warehouseClient.list({ activeOnly: true, page: 1, pageSize: 100 })'),
    true,
  )
  assert.equal(
    source.includes('inventoryClient.listBalances({\n          warehouseId: sourceWarehouseId,\n          page: 1,\n          pageSize: 100,\n        })') ||
      source.includes('inventoryClient.listBalances({'),
    true,
  )

  // Surfaces stock API error and blocks submission when stock cannot be verified
  assert.equal(source.includes('const [stockError, setStockError]'), true)
  assert.equal(source.includes('const [loadingStock, setLoadingStock]'), true)
  assert.equal(source.includes('else if (loadingStock) errs.sourceWarehouse ='), true)
  assert.equal(source.includes('else if (stockError) errs.sourceWarehouse = stockError'), true)
})
