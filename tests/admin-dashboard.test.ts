import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('Admin Dashboard navigation, timeline invoice access, and Top Rep', () => {
  it('routes Quota Attainment to Targets, Doctor Call Frequency to Visits, and Invoice timeline items to Invoices & Sell-in with entity_id', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/home/components/AdminDashboard.tsx'),
      'utf8',
    )
    assert.match(src, /onClick=\{\(\) => setActive\('Invoices & Sell-in'\)\}/)
    assert.match(src, /onClick=\{\(\) => setActive\('Sell-out'\)\}/)
    assert.doesNotMatch(src, /filter:\s*'sales-distribution'/)
    assert.match(src, /onClick=\{\(\) => setActive\('Targets'\)\}/)
    assert.match(src, /onClick=\{\(\) => setActive\('Visits'\)\}/)
    assert.match(src, /onNavigate=\{\(\) => setActive\('Visits'\)\}/)
    assert.doesNotMatch(src, /filter:\s*'targets-performance'/)
    assert.doesNotMatch(src, /filter:\s*'visits-medical'/)
    assert.match(src, /onNavigateWithFilter\('Invoices & Sell-in', \{ filter: invoiceId \}\)/)
    assert.doesNotMatch(src, /setActive\(a\.activity_type === 'invoice' \? 'Invoices' : 'Visits'\)/)
    assert.match(src, /By Net Sales/)
    assert.match(src, /rep\.achievement_pct != null/)
    assert.match(src, /No HCP calls/)
    assert.match(src, /No completed HCP visits in this period/)
  })

  it('InvoicesPage opens a specific invoice when filter is a UUID without breaking statusFilter', () => {
    const src = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/invoices/index.tsx'),
      'utf8',
    )
    assert.match(src, /isUuidFilter/)
    assert.match(src, /invoiceApi\.getInvoice\(filter\)/)
    assert.match(src, /setSelectedInvoice\(inv\)/)
  })
})
