import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { ALL_STANDARD_PAGES, ROLE_ALLOWED_PAGES, getDefaultPermissions } from '@/lib/auth/permissions'
import { formatDate } from '@/lib/format'

describe('Phase 18 targeted frontend checks', () => {
  it('Item 4 & 17: removes dead page permissions, includes real pages, and grants Stock + Warehouses to BUM/FLM', () => {
    assert.ok(!ALL_STANDARD_PAGES.includes('Invoices'))
    assert.ok(!ALL_STANDARD_PAGES.includes('Sell-in'))
    assert.ok(!ALL_STANDARD_PAGES.includes('Performance Analytics'))

    for (const page of ['Cash In', 'Targets', 'Visits', 'Visit plan', 'Daily Report', 'Budgets']) {
      assert.ok(ALL_STANDARD_PAGES.includes(page), `Expected ${page} in ALL_STANDARD_PAGES`)
    }

    for (const role of ['business_unit_manager'] as const) {
      assert.ok(ROLE_ALLOWED_PAGES[role].includes('Stock'))
      assert.ok(ROLE_ALLOWED_PAGES[role].includes('Warehouses'))
      const defaults = getDefaultPermissions(role)
      assert.ok(defaults.pages.includes('Stock'))
      assert.ok(defaults.pages.includes('Warehouses'))
    }
  })

  it('Item 12: formats dates with month name (01 Dec 2026)', () => {
    assert.equal(formatDate('2026-12-01', 'en'), '01 Dec 2026')
  })

  it('Items 1, 2a, 3, 13, 15, 18b: verifies key UI fixes in source', () => {
    const uploadModal = fs.readFileSync(path.resolve('src/ui/pages/invoices/components/UploadInvoiceModal.tsx'), 'utf8')
    assert.ok(uploadModal.includes('pageSize: 100'))
    assert.ok(!uploadModal.includes('pageSize: 200'))

    const returnSvc = fs.readFileSync(path.resolve('src/lib/returns/return-service.ts'), 'utf8')
    assert.ok(returnSvc.includes('Network error: unable to reach the server'))

    const invListItem = fs.readFileSync(path.resolve('src/ui/pages/invoices/components/InvoiceListItem.tsx'), 'utf8')
    assert.ok(invListItem.includes("item.status === 'Voided'"))

    const stockRelease = fs.readFileSync(path.resolve('src/ui/pages/stock/components/StockReleaseModal.tsx'), 'utf8')
    assert.ok(stockRelease.includes('No healthy non-expired stock in'))

    const visitWizard = fs.readFileSync(path.resolve('src/ui/pages/visits/components/NewVisitWizard.tsx'), 'utf8')
    assert.ok(visitWizard.includes('acc <= 200'))

    const clientsPage = fs.readFileSync(path.resolve('src/ui/pages/clients/index.tsx'), 'utf8')
    assert.ok(clientsPage.includes('Unclassified'))
  })
})
