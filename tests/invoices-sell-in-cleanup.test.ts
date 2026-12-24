import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

const read = (rel: string) => fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8')

test('Invoices & Sell-in workspace removes Create Sales Order and Create Invoice while preserving core features', () => {
  const invoicesSellIn = read('src/ui/pages/invoices-sell-in/index.tsx')
  const sellInPage = read('src/ui/pages/sell-in/index.tsx')
  const sellInTable = read('src/ui/pages/sell-in/components/SellInTable.tsx')
  const sellInMetrics = read('src/ui/pages/sell-in/components/SellInMetrics.tsx')
  const standaloneInvoices = read('src/ui/pages/invoices/index.tsx')

  // Create Sales Order removed from active Sell-in UI
  assert.equal(invoicesSellIn.includes('CreateSalesOrderDrawer'), false)
  assert.equal(invoicesSellIn.includes('salesOrders.createTitle'), false)
  assert.equal(sellInPage.includes('CreateSalesOrderDrawer'), false)
  assert.equal(sellInPage.includes('salesOrders.createTitle'), false)
  assert.equal(sellInTable.includes('salesOrders.createFirst'), false)

  // Create Invoice removed from Invoices & Sell-in page only
  assert.equal(invoicesSellIn.includes('CreateManualInvoiceModal'), false)
  assert.equal(invoicesSellIn.includes('createManualOpen'), false)

  // Standalone invoices page still preserves CreateManualInvoiceModal
  assert.equal(standaloneInvoices.includes('CreateManualInvoiceModal'), true)

  // Export Confirmed, Invoice list/filters, OCR Intake, Paid view, and Sell-in financial KPIs remain intact
  assert.equal(invoicesSellIn.includes('downloadConfirmedExport'), true)
  assert.equal(invoicesSellIn.includes('InvoiceListItem'), true)
  assert.equal(invoicesSellIn.includes('InvoiceToolbar'), true)
  assert.equal(invoicesSellIn.includes('OcrDocumentInbox'), true)
  assert.equal(invoicesSellIn.includes('PaidInvoicesView'), true)
  assert.equal(sellInMetrics.includes('Outstanding Receivables'), true)
  assert.equal(sellInMetrics.includes('Cash Collected'), true)
  assert.equal(sellInMetrics.includes('Issued Invoices'), true)
})
