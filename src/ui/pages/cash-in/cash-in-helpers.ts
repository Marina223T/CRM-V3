import type { InvoiceRecord } from '@/lib/invoices/invoice-service'

export type OutstandingStatusFilter = 'all' | 'unpaid' | 'partially_paid'

export function getInvoiceCustomerId(inv: Pick<InvoiceRecord, 'hco_id' | 'distributor_id'>): string {
  return inv.hco_id || inv.distributor_id || ''
}

export function getInvoiceCustomerName(
  inv: Pick<InvoiceRecord, 'customer_name' | 'hco_name' | 'distributor_name'>
): string {
  return inv.customer_name || inv.hco_name || inv.distributor_name || 'Customer'
}

export function getInvoicePaidAmount(
  inv: Pick<InvoiceRecord, 'total_amount' | 'credited_amount' | 'remaining_receivable'>
): number {
  const total = Number(inv.total_amount || 0)
  const credited = Number(inv.credited_amount || 0)
  const remaining = Number(inv.remaining_receivable || 0)
  return Math.max(0, Number((total - credited - remaining).toFixed(2)))
}

export function getInvoicePaymentProgress(
  inv: Pick<InvoiceRecord, 'total_amount' | 'credited_amount' | 'remaining_receivable'>
): number {
  const total = Number(inv.total_amount || 0)
  const credited = Number(inv.credited_amount || 0)
  const collectible = Math.max(0, total - credited)
  if (collectible <= 0) return 100
  const paid = getInvoicePaidAmount(inv)
  return Math.min(100, Math.max(0, Math.round((paid / collectible) * 100)))
}

export function isOutstandingInvoice(inv: Pick<InvoiceRecord, 'status' | 'remaining_receivable'>): boolean {
  return (
    ['issued', 'partially_credited', 'partially_paid'].includes(inv.status) &&
    Number(inv.remaining_receivable || 0) > 0
  )
}

export function isPaidInvoice(inv: Pick<InvoiceRecord, 'status'>): boolean {
  return inv.status === 'fully_paid'
}

export function getInvoicePaymentStatus(
  inv: Pick<InvoiceRecord, 'status' | 'total_amount' | 'credited_amount' | 'remaining_receivable'>
): 'Unpaid' | 'Partially Paid' | 'Paid' | 'Credited' | 'Voided' | 'Draft' {
  if (inv.status === 'draft') return 'Draft'
  if (inv.status === 'voided') return 'Voided'
  if (inv.status === 'fully_credited') return 'Credited'
  if (inv.status === 'fully_paid' || Number(inv.remaining_receivable || 0) <= 0) return 'Paid'
  const paid = getInvoicePaidAmount(inv)
  if (inv.status === 'partially_paid' || paid > 0) return 'Partially Paid'
  return 'Unpaid'
}

export function filterOutstandingInvoices(
  invoices: InvoiceRecord[],
  searchQuery: string,
  statusFilter: OutstandingStatusFilter = 'all'
): InvoiceRecord[] {
  const q = searchQuery.trim().toLowerCase()
  return invoices
    .filter(isOutstandingInvoice)
    .filter((inv) => {
      if (statusFilter === 'unpaid') {
        return getInvoicePaymentStatus(inv) === 'Unpaid'
      }
      if (statusFilter === 'partially_paid') {
        return getInvoicePaymentStatus(inv) === 'Partially Paid'
      }
      return true
    })
    .filter((inv) => {
      if (!q) return true
      const custName = getInvoiceCustomerName(inv).toLowerCase()
      return (
        inv.invoice_number.toLowerCase().includes(q) ||
        custName.includes(q)
      )
    })
    .sort((a, b) => {
      const remDiff = Number(b.remaining_receivable || 0) - Number(a.remaining_receivable || 0)
      if (Math.abs(remDiff) > 0.001) return remDiff
      return a.invoice_number.localeCompare(b.invoice_number)
    })
}

export interface OutstandingInvoicesSummary {
  count: number
  totalOutstanding: number
  totalInvoiced: number
  totalCollected: number
}

export function summarizeOutstandingInvoices(invoices: InvoiceRecord[]): OutstandingInvoicesSummary {
  const outstanding = invoices.filter(isOutstandingInvoice)
  let totalOutstanding = 0
  let totalInvoiced = 0
  let totalCollected = 0
  for (const inv of outstanding) {
    totalOutstanding += Number(inv.remaining_receivable || 0)
    totalInvoiced += Number(inv.total_amount || 0)
    totalCollected += getInvoicePaidAmount(inv)
  }
  return {
    count: outstanding.length,
    totalOutstanding: Number(totalOutstanding.toFixed(2)),
    totalInvoiced: Number(totalInvoiced.toFixed(2)),
    totalCollected: Number(totalCollected.toFixed(2)),
  }
}

export interface CustomerStatementTotals {
  totalInvoiced: number
  totalCredited: number
  totalCollected: number
  totalRemaining: number
}

export function getCustomerStatementInvoices(
  invoices: InvoiceRecord[],
  customerId: string
): InvoiceRecord[] {
  if (!customerId) return []
  return invoices
    .filter((inv) => !['draft', 'voided'].includes(inv.status))
    .filter((inv) => getInvoiceCustomerId(inv) === customerId)
    .sort((a, b) => b.issue_date.localeCompare(a.issue_date) || b.invoice_number.localeCompare(a.invoice_number))
}

export function summarizeCustomerStatementInvoices(invoices: InvoiceRecord[]): CustomerStatementTotals {
  let totalInvoiced = 0
  let totalCredited = 0
  let totalCollected = 0
  let totalRemaining = 0
  for (const inv of invoices) {
    totalInvoiced += Number(inv.total_amount || 0)
    totalCredited += Number(inv.credited_amount || 0)
    totalCollected += getInvoicePaidAmount(inv)
    totalRemaining += Number(inv.remaining_receivable || 0)
  }
  return {
    totalInvoiced: Number(totalInvoiced.toFixed(2)),
    totalCredited: Number(totalCredited.toFixed(2)),
    totalCollected: Number(totalCollected.toFixed(2)),
    totalRemaining: Number(totalRemaining.toFixed(2)),
  }
}

export function getDrawerInvoices(
  invoices: InvoiceRecord[],
  preselectedInvoiceId?: string | null
): InvoiceRecord[] {
  if (!preselectedInvoiceId) return invoices
  return invoices.filter((inv) => inv.id === preselectedInvoiceId)
}

export function shouldShowAutoAllocate(
  preselectedInvoiceId: string | null | undefined,
  targetAmount: number,
  displayedInvoicesCount: number
): boolean {
  return !preselectedInvoiceId && targetAmount > 0 && displayedInvoicesCount > 0
}

