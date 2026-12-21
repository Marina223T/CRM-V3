import type { DataDomain } from '@/lib/feedback/mutation-feedback'
import type { InvoiceRecord } from './invoice-service'

export function canAdminIssueInvoice(
  role: string | null | undefined,
  status: string | null | undefined
): boolean {
  return role === 'admin' && String(status || '').toLowerCase() === 'draft'
}

export function canDeleteDraftInvoice(
  role: string | null | undefined,
  status: string | null | undefined
): boolean {
  return (
    ['admin', 'business_unit_manager', 'first_line_manager'].includes(String(role || '')) &&
    String(status || '').toLowerCase() === 'draft'
  )
}

export function canAdminVoidInvoice(
  role: string | null | undefined,
  status: string | null | undefined
): boolean {
  const s = String(status || '').toLowerCase()
  return role === 'admin' && (s === 'issued' || s === 'partially_credited' || s === 'partially_paid')
}

export function formatInvoiceStatusLabel(
  status: string | null | undefined,
  lang: 'en' | 'ar' = 'en'
): string {
  const s = String(status || '').toLowerCase()
  if (s === 'draft') return lang === 'ar' ? 'معلقة (مسودة)' : 'Pending'
  if (s === 'issued') return lang === 'ar' ? 'مُصدرة' : 'Issued'
  if (s === 'partially_credited') return lang === 'ar' ? 'مرتجع جزئي' : 'Partially Credited'
  if (s === 'fully_credited') return lang === 'ar' ? 'مرتجع كلي' : 'Fully Credited'
  if (s === 'voided') return lang === 'ar' ? 'ملغاة' : 'Voided'
  return status || '—'
}

export const ISSUE_INVOICE_REFRESH_DOMAINS: DataDomain[] = [
  'invoices',
  'cash-in',
  'sell-in',
  'stock',
  'dashboard',
]

export async function performAdminIssueInvoice(params: {
  invoiceId: string
  role: string | null | undefined
  status: string | null | undefined
  sourceWarehouseId?: string | null
  issueFn: (id: string, sourceWarehouseId?: string | null) => Promise<InvoiceRecord>
  reloadFn: () => Promise<unknown>
  emitFn: (...domains: DataDomain[]) => void
}): Promise<InvoiceRecord> {
  if (!canAdminIssueInvoice(params.role, params.status)) {
    throw new Error('Only Administrators can issue draft invoices.')
  }
  const issued = await params.issueFn(params.invoiceId, params.sourceWarehouseId)
  await params.reloadFn()
  params.emitFn(...ISSUE_INVOICE_REFRESH_DOMAINS)
  return issued
}

export async function performDeleteDraftInvoice(params: {
  invoiceId: string
  role: string | null | undefined
  status: string | null | undefined
  reason?: string
  deleteFn: (id: string, reason?: string) => Promise<{ status: string; id: string; invoice_number: string; message: string }>
  reloadFn: () => Promise<unknown>
  emitFn: (...domains: DataDomain[]) => void
}): Promise<{ status: string; id: string; invoice_number: string; message: string }> {
  if (!canDeleteDraftInvoice(params.role, params.status)) {
    throw new Error('Only authorized managers or Administrators can delete draft invoices.')
  }
  const res = await params.deleteFn(params.invoiceId, params.reason?.trim() || undefined)
  await params.reloadFn()
  params.emitFn(...ISSUE_INVOICE_REFRESH_DOMAINS)
  return res
}

export async function performAdminVoidInvoice(params: {
  invoiceId: string
  role: string | null | undefined
  status: string | null | undefined
  reason: string
  voidFn: (id: string, reason: string) => Promise<InvoiceRecord>
  reloadFn: () => Promise<unknown>
  emitFn: (...domains: DataDomain[]) => void
}): Promise<InvoiceRecord> {
  if (!canAdminVoidInvoice(params.role, params.status)) {
    throw new Error('Only Administrators can void/cancel issued invoices.')
  }
  if (!params.reason || params.reason.trim().length < 3) {
    throw new Error('Cancellation reason must be at least 3 characters.')
  }
  const voided = await params.voidFn(params.invoiceId, params.reason.trim())
  await params.reloadFn()
  params.emitFn(...ISSUE_INVOICE_REFRESH_DOMAINS)
  return voided
}
