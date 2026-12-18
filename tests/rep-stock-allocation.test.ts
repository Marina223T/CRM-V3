import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {
  canAllocateToRepRole,
  filterEligibleRepRecipients,
  filterHealthyWarehouseBatches,
  validateRepAllocationDraft,
} from '@/ui/pages/stock/components/rep-allocation-helpers'

describe('Rep Stock Allocation Frontend Helpers & Integration', () => {
  it('enforces role visibility and filters eligible rep recipients', () => {
    assert.equal(canAllocateToRepRole('admin'), true)
    assert.equal(canAllocateToRepRole('business_unit_manager'), true)
    assert.equal(canAllocateToRepRole('first_line_manager'), true)
    assert.equal(canAllocateToRepRole('rep'), false)
    assert.equal(canAllocateToRepRole('marketing_manager'), false)

    const reps = filterEligibleRepRecipients([
      { id: '1', name: 'Admin User', role: 'admin', roleLabel: 'Admin' },
      { id: '2', name: 'Rep One', role: 'rep', roleLabel: 'Medical Rep' },
      { id: '3', name: 'FLM User', role: 'first_line_manager', roleLabel: 'First Line Manager' },
    ])
    assert.deepEqual(reps.map((r) => r.id), ['2'])
  })

  it('filters healthy non-expired batches in FEFO order and validates integer quantities', () => {
    const batches = filterHealthyWarehouseBatches(
      [
        {
          id: '1', warehouse_id: 'w1', warehouse_name: 'WH', warehouse_code: 'W1',
          product_id: 'p1', product_name: 'P', product_code: 'P1',
          batch_id: 'b-late', batch_number: 'B-LATE', expiry_date: '2028-05-01',
          quantity: 50, reserved_quantity: 0, available_quantity: 50, base_unit: 'unit', min_threshold: 0, stock_status: 'healthy', updated_at: '',
        },
        {
          id: '2', warehouse_id: 'w1', warehouse_name: 'WH', warehouse_code: 'W1',
          product_id: 'p1', product_name: 'P', product_code: 'P1',
          batch_id: 'b-early', batch_number: 'B-EARLY', expiry_date: '2027-06-01',
          quantity: 20, reserved_quantity: 0, available_quantity: 20, base_unit: 'unit', min_threshold: 0, stock_status: 'healthy', updated_at: '',
        },
        {
          id: '3', warehouse_id: 'w1', warehouse_name: 'WH', warehouse_code: 'W1',
          product_id: 'p1', product_name: 'P', product_code: 'P1',
          batch_id: 'b-exp', batch_number: 'B-EXP', expiry_date: '2020-01-01',
          quantity: 10, reserved_quantity: 0, available_quantity: 10, base_unit: 'unit', min_threshold: 0, stock_status: 'expired', updated_at: '',
        },
      ],
      'p1',
      'w1',
    )
    assert.deepEqual(batches.map((b) => b.batch_id), ['b-early', 'b-late'])

    assert.equal(validateRepAllocationDraft({ repId: 'r1', warehouseId: 'w1', productId: 'p1', quantityInput: '0', reason: 'Test', availableLimit: 20 }).valid, false)
    assert.equal(validateRepAllocationDraft({ repId: 'r1', warehouseId: 'w1', productId: 'p1', quantityInput: '-2', reason: 'Test', availableLimit: 20 }).valid, false)
    assert.equal(validateRepAllocationDraft({ repId: 'r1', warehouseId: 'w1', productId: 'p1', quantityInput: '2.5', reason: 'Test', availableLimit: 20 }).valid, false)
    assert.equal(validateRepAllocationDraft({ repId: 'r1', warehouseId: 'w1', productId: 'p1', quantityInput: '25', reason: 'Test', availableLimit: 20 }).valid, false)
    assert.equal(validateRepAllocationDraft({ repId: 'r1', warehouseId: 'w1', productId: 'p1', quantityInput: '10', reason: 'Field supply', availableLimit: 20 }).valid, true)
  })

  it('wires Transfer to rep button to RepAllocationModal separately from Warehouse transfer', () => {
    const src = fs.readFileSync(path.resolve('src/ui/pages/stock/index.tsx'), 'utf8')
    assert.ok(src.includes('setRepAllocOpen(true)'))
    assert.ok(src.includes('<RepAllocationModal'))
    assert.ok(src.includes("setActiveAction('transfer')"))
  })
})
