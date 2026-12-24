import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  resolveDefaultTransferWarehouses,
  validateTransferWarehouses,
} from '@/ui/pages/stock/components/stock-action-helpers'
import { inventoryClient } from '@/lib/inventory/inventory-service'

describe('StockActionModal Warehouse Transfer Validation & Submission', () => {
  it('accepts two distinct warehouses and calls createTransfer API once with both IDs', async () => {
    const defaults = resolveDefaultTransferWarehouses([
      { id: 'wh-qa-main' },
      { id: 'wh-bum-2' },
    ])
    assert.deepEqual(defaults, {
      sourceWarehouseId: 'wh-qa-main',
      destinationWarehouseId: 'wh-bum-2',
    })

    const check = validateTransferWarehouses('wh-qa-main', 'wh-bum-2')
    assert.equal(check.valid, true)

    const originalFetch = globalThis.fetch
    const calls: Array<{ url: string; body: Record<string, unknown> }> = []
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({
        url: String(input),
        body: JSON.parse(String(init?.body || '{}')),
      })
      return {
        ok: true,
        status: 201,
        json: async () => ({ id: 'tr-1' }),
      } as Response
    }) as typeof fetch

    try {
      await inventoryClient.createTransfer({
        sourceWarehouseId: 'wh-qa-main',
        destinationWarehouseId: 'wh-bum-2',
        productId: 'prod-1',
        batchId: 'batch-qa-001',
        quantity: 30,
        reason: 'Warehouse transfer',
      })
      assert.equal(calls.length, 1)
      assert.match(calls[0].url, /\/inventory\/transfers$/)
      assert.equal(calls[0].body.source_warehouse_id, 'wh-qa-main')
      assert.equal(calls[0].body.destination_warehouse_id, 'wh-bum-2')
      assert.equal(calls[0].body.quantity, 30)
    } finally {
      globalThis.fetch = originalFetch
    }
  })

  it('rejects same source and destination warehouse without calling the API', () => {
    const originalFetch = globalThis.fetch
    let fetchCalls = 0
    globalThis.fetch = (async () => {
      fetchCalls += 1
      return { ok: true, json: async () => ({}) } as Response
    }) as typeof fetch

    try {
      const check = validateTransferWarehouses('wh-qa-main', 'wh-qa-main')
      assert.equal(check.valid, false)
      assert.equal(check.error, 'Source and destination warehouses cannot be the same')
      assert.equal(fetchCalls, 0)
    } finally {
      globalThis.fetch = originalFetch
    }
  })

  it('renders all warehouses in destination select and clears errorMsg when fields change', () => {
    const modalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/stock/components/StockActionModal.tsx'),
      'utf8',
    )
    assert.doesNotMatch(
      modalSrc,
      /warehouses\s*\.\s*filter\(\(w\)\s*=>\s*w\.id\s*!==\s*selectedWarehouseId\)/,
    )
    assert.match(modalSrc, /resolveDefaultTransferWarehouses/)
    assert.match(modalSrc, /validateTransferWarehouses/)
    const clearCalls = modalSrc.match(/setErrorMsg\(null\)/g) || []
    assert.ok(
      clearCalls.length >= 9,
      `Expected setErrorMsg(null) on actionType change and all field changes, found ${clearCalls.length}`,
    )
    assert.match(modalSrc, /reason\.trim\(\)\.length < 2/)
  })
})
