import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

describe('Invoice Detail Navigation & Official Number Display', () => {
  it('App.tsx passes database invoice.id to openInvoiceDetail and InvoiceReviewPage', () => {
    const appSrc = readFileSync(resolve('src/ui/App.tsx'), 'utf-8')
    assert.ok(appSrc.includes('openInvoiceDetail(invoice.name, invoice.id)'))
    assert.ok(appSrc.includes('invoiceId={selectedInvoiceId}'))
  })

  it('InvoiceReviewPage fetches by database invoiceId and strips Invoice No. prefix on legacy fallback', () => {
    const src = readFileSync(resolve('src/ui/pages/invoice-review/index.tsx'), 'utf-8')
    assert.ok(src.includes('invoiceApi.getInvoice(directId)'))
    assert.ok(src.includes("rawPrefix.replace(/^Invoice\\s+No\\.\\s*/i, '').trim()"))
    assert.ok(src.includes('invoice.invoice_number'))
    assert.ok(src.includes('invoice.tax_amount'))
    assert.ok(src.includes('invoice.remaining_receivable'))
    assert.ok(src.includes('invoice.source_warehouse_name || invoice.warehouse_name'))
  })

  it('InvoicesSellInPage displays official invoice_number from API without frontend simulation', () => {
    const src = readFileSync(resolve('src/ui/pages/invoices-sell-in/index.tsx'), 'utf-8')
    assert.ok(src.includes('invoiceNumber: inv.invoice_number'))
    assert.ok(!src.includes('INV-2026-'))
  })
})
