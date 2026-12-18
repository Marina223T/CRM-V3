import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import {
  canReverseMovement,
  formatMovementDateParts,
  formatMovementRoute,
  formatMovementTypeMeta,
  validateReversalReason,
} from '../src/ui/pages/stock/components/stock-movement-helpers'

test('formatMovementTypeMeta formats all standard movement types', () => {
  assert.deepEqual(formatMovementTypeMeta('receipt'), { label: 'Receipt', tone: 'emerald' })
  assert.deepEqual(formatMovementTypeMeta('transfer'), { label: 'Transfer', tone: 'blue' })
  assert.deepEqual(formatMovementTypeMeta('sell_out'), { label: 'Sell-out', tone: 'amber' })
  assert.deepEqual(formatMovementTypeMeta('adjustment'), { label: 'Adjustment', tone: 'purple' })
  assert.deepEqual(formatMovementTypeMeta('reversal'), { label: 'Reversal', tone: 'rose' })
  assert.deepEqual(formatMovementTypeMeta('rep_allocation'), { label: 'Rep Allocation', tone: 'indigo' })
  assert.deepEqual(formatMovementTypeMeta(''), { label: 'Movement', tone: 'slate' })
})

test('validateReversalReason requires a meaningful non-empty reason', () => {
  assert.equal(validateReversalReason(''), 'Reversal reason is required.')
  assert.equal(validateReversalReason('   \n\t '), 'Reversal reason is required.')
  assert.equal(
    validateReversalReason('ab'),
    'Please enter at least 3 characters describing the reversal reason.'
  )
  assert.equal(validateReversalReason('Wrong warehouse selected'), null)
})

test('canReverseMovement allows only admin on non-reversed non-reversal movements', () => {
  assert.equal(canReverseMovement({ is_reversed: false, movement_type: 'receipt' }, 'admin'), true)
  assert.equal(canReverseMovement({ is_reversed: true, movement_type: 'receipt' }, 'admin'), false)
  assert.equal(canReverseMovement({ is_reversed: false, movement_type: 'reversal' }, 'admin'), false)
  assert.equal(canReverseMovement({ is_reversed: false, movement_type: 'receipt' }, 'bum'), false)
  assert.equal(canReverseMovement({ is_reversed: false, movement_type: 'receipt' }, 'flm'), false)
  assert.equal(canReverseMovement({ is_reversed: false, movement_type: 'receipt' }, 'rep'), false)
})

test('formatMovementRoute and formatMovementDateParts handle missing values safely', () => {
  assert.deepEqual(formatMovementRoute(null, 'Main Warehouse'), {
    source: '—',
    destination: 'Main Warehouse',
  })
  assert.deepEqual(formatMovementRoute('Main Warehouse', ''), {
    source: 'Main Warehouse',
    destination: '—',
  })
  assert.deepEqual(formatMovementDateParts(null), { date: '—', time: '' })
  const valid = formatMovementDateParts('2026-12-17T14:30:00Z')
  assert.ok(valid.date.length > 0 && valid.date !== '—')
})

test('stock movement UI uses no browser-native prompt or confirm dialogs', () => {
  const files = [
    path.resolve('src/ui/pages/stock/index.tsx'),
    path.resolve('src/ui/pages/stock/components/ReverseMovementModal.tsx'),
    path.resolve('src/ui/pages/stock/components/StockMovementsTable.tsx'),
  ]
  for (const file of files) {
    const content = fs.readFileSync(file, 'utf8')
    assert.equal(/\bwindow\.(prompt|confirm)\s*\(/.test(content), false, `Found native dialog in ${file}`)
  }
})

test('StockPage renders structured header and grouped responsive action toolbar', () => {
  const stockPage = fs.readFileSync(path.resolve('src/ui/pages/stock/index.tsx'), 'utf8')
  const globalsCss = fs.readFileSync(path.resolve('app/globals.css'), 'utf8')

  assert.equal(stockPage.includes('className="stock-page-header"'), true)
  assert.equal(stockPage.includes('className="stock-action-toolbar"'), true)
  assert.equal(stockPage.includes('aria-label="Primary stock actions"'), true)
  assert.equal(stockPage.includes('aria-label="Secondary stock actions"'), true)
  assert.equal(stockPage.includes('aria-label="Ledger and catalog actions"'), true)

  for (const label of [
    'Receive stock',
    'Transfer to rep',
    'Warehouse transfer',
    'Rep Stock',
    'Record sell-out',
    'Adjustment',
    'Movements &amp; Ledger'.replace('&amp;', '&'),
    'Reconcile Ledger',
    'Add product',
  ]) {
    assert.equal(stockPage.includes(label), true, `Missing action label: ${label}`)
  }

  assert.equal(globalsCss.includes('.stock-page-header'), true)
  assert.equal(globalsCss.includes('.stock-action-toolbar'), true)
  assert.equal(globalsCss.includes('grid-template-columns: repeat(2, minmax(0, 1fr))'), true)
})
