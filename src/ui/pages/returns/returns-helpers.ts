import type {
  CreditNoteCreatePayload,
  CreditNoteRecord,
  InvoiceLineItem,
  InvoiceRecord,
} from '@/lib/invoices/invoice-service'
import type { ReturnRequestRecord } from '@/lib/returns/return-service'

export const ELIGIBLE_INVOICE_STATUSES = [
  'issued',
  'partially_credited',
  'partially_paid',
] as const

export function canCreateCreditNoteRole(role?: string): boolean {
  if (!role) return false
  const normalized = role.trim().toLowerCase()
  return normalized !== 'rep' && normalized !== 'marketing_manager'
}

export function isAdminRole(role?: string): boolean {
  return role?.trim().toLowerCase() === 'admin'
}

export function getReturnInvoiceDisplay(
  ret: Pick<ReturnRequestRecord, 'invoice_id' | 'invoice_number' | 'lines'>
): string {
  if (ret.invoice_number) return ret.invoice_number
  if (ret.invoice_id) return ret.invoice_id
  if ((ret.lines?.length ?? 0) > 0) return 'Multiple'
  return '—'
}

export function getReturnCustomerDisplay(
  ret: Pick<ReturnRequestRecord, 'customer_name' | 'hco_name' | 'distributor_name'>
): string {
  return ret.customer_name || ret.hco_name || ret.distributor_name || '—'
}

export function filterPhysicalReturns(
  items: ReturnRequestRecord[],
  search: string,
  statusFilter: string
): ReturnRequestRecord[] {
  const q = search.trim().toLowerCase()
  return items.filter((ret) => {
    if (statusFilter && statusFilter !== 'all' && ret.status !== statusFilter) {
      return false
    }
    if (!q) return true
    const customerName = getReturnCustomerDisplay(ret).toLowerCase()
    const invoiceDisplay = getReturnInvoiceDisplay(ret).toLowerCase()
    return (
      ret.return_number.toLowerCase().includes(q) ||
      customerName.includes(q) ||
      invoiceDisplay.includes(q) ||
      ret.reason.toLowerCase().includes(q) ||
      (ret.credit_note_number || '').toLowerCase().includes(q)
    )
  })
}

export function getLinePackageFactor(line: Pick<InvoiceLineItem, 'invoiced_quantity' | 'invoiced_package_quantity'>): number {
  const pkgQty = Number(line.invoiced_package_quantity || 0)
  const baseQty = Number(line.invoiced_quantity || 0)
  if (pkgQty > 0 && baseQty > 0) {
    return baseQty / pkgQty
  }
  return 1
}

export function getLineRemainingPackageQuantity(
  line: Pick<InvoiceLineItem, 'invoiced_quantity' | 'invoiced_package_quantity' | 'remaining_creditable_quantity'>
): number {
  const remBase = Number(line.remaining_creditable_quantity || 0)
  if (remBase <= 0) return 0
  const factor = getLinePackageFactor(line)
  return Number((remBase / factor).toFixed(4))
}

export function isInvoiceLineCreditable(line: InvoiceLineItem): boolean {
  return Boolean(line.product_id) && getLineRemainingPackageQuantity(line) > 0
}

export function isInvoiceEligibleForCreditNote(invoice: InvoiceRecord): boolean {
  if (!ELIGIBLE_INVOICE_STATUSES.includes(invoice.status as any)) {
    return false
  }
  if (Number(invoice.remaining_receivable || 0) <= 0) {
    return false
  }
  return (invoice.lines || []).some(isInvoiceLineCreditable)
}

export function estimateLineCreditTotal(line: InvoiceLineItem, packageQty: number): number {
  if (!Number.isFinite(packageQty) || packageQty <= 0) return 0
  const invoicedPkg = Number(line.invoiced_package_quantity || 0)
  const lineTotal = Number(line.line_total || 0)
  if (invoicedPkg > 0 && lineTotal > 0) {
    return Number(((packageQty / invoicedPkg) * lineTotal).toFixed(2))
  }
  const factor = getLinePackageFactor(line)
  const unitPrice = Number(line.unit_price || 0)
  return Number((packageQty * factor * unitPrice).toFixed(2))
}

export interface CreditNoteLineDraftInput {
  invoice_line_id: string
  credited_package_quantity: number
  reason?: string
}

export function validateCreditNoteDraft(params: {
  invoice: InvoiceRecord | null
  reason: string
  selectedLines: Record<string, { quantity: string; reason?: string }>
}): { valid: boolean; error?: string; lines: CreditNoteLineDraftInput[] } {
  const { invoice, reason, selectedLines } = params

  if (!invoice) {
    return { valid: false, error: 'Please select an eligible invoice.', lines: [] }
  }

  if (!ELIGIBLE_INVOICE_STATUSES.includes(invoice.status as any)) {
    return {
      valid: false,
      error: `Credit notes can only be created against issued invoices (current status: ${invoice.status}).`,
      lines: [],
    }
  }

  const trimmedReason = reason.trim()
  if (trimmedReason.length < 2) {
    return { valid: false, error: 'Please enter a return reason (at least 2 characters).', lines: [] }
  }

  const lines: CreditNoteLineDraftInput[] = []
  for (const line of invoice.lines || []) {
    const entry = selectedLines[line.id]
    if (!entry) continue
    const rawQty = entry.quantity.trim()
    if (!rawQty) continue
    const qty = Number(rawQty)
    if (!Number.isFinite(qty) || qty <= 0) {
      return {
        valid: false,
        error: `Return quantity for "${line.product_name || 'line item'}" must be greater than zero.`,
        lines: [],
      }
    }
    if (!line.product_id) {
      return {
        valid: false,
        error: `Line item "${line.product_name || line.id}" is missing a linked catalog product.`,
        lines: [],
      }
    }
    const maxPkg = getLineRemainingPackageQuantity(line)
    if (qty > maxPkg + 1e-4) {
      return {
        valid: false,
        error: `Return quantity (${qty}) for "${line.product_name || 'line item'}" exceeds remaining creditable quantity (${maxPkg}).`,
        lines: [],
      }
    }
    lines.push({
      invoice_line_id: line.id,
      credited_package_quantity: qty,
      reason: entry.reason?.trim() || undefined,
    })
  }

  if (lines.length === 0) {
    return { valid: false, error: 'Select at least one product line with a return quantity > 0.', lines: [] }
  }

  const estimatedTotal = lines.reduce((sum, item) => {
    const line = invoice.lines.find((l) => l.id === item.invoice_line_id)
    return sum + (line ? estimateLineCreditTotal(line, item.credited_package_quantity) : 0)
  }, 0)
  const remainingReceivable = Number(invoice.remaining_receivable || 0)
  if (estimatedTotal > remainingReceivable + 0.01) {
    return {
      valid: false,
      error: `Estimated credit total (${estimatedTotal.toFixed(2)} EGP) exceeds remaining invoice receivable (${remainingReceivable.toFixed(2)} EGP).`,
      lines: [],
    }
  }

  return { valid: true, lines }
}

export function buildCreditNotePayload(params: {
  invoiceId: string
  issueDate?: string
  reason: string
  notes?: string
  idempotencyKey?: string
  lines: CreditNoteLineDraftInput[]
}): CreditNoteCreatePayload {
  return {
    invoice_id: params.invoiceId,
    issue_date: params.issueDate || undefined,
    reason: params.reason.trim(),
    notes: params.notes?.trim() || undefined,
    idempotency_key: params.idempotencyKey || undefined,
    lines: params.lines,
  }
}

export function filterCreditNotes(
  items: CreditNoteRecord[],
  search: string,
  statusFilter: string
): CreditNoteRecord[] {
  const q = search.trim().toLowerCase()
  return items.filter((cn) => {
    if (statusFilter && statusFilter !== 'all' && cn.status !== statusFilter) {
      return false
    }
    if (!q) return true
    return (
      cn.credit_note_number.toLowerCase().includes(q) ||
      (cn.invoice_number || '').toLowerCase().includes(q) ||
      (cn.distributor_name || '').toLowerCase().includes(q) ||
      cn.reason.toLowerCase().includes(q)
    )
  })
}

export function getExpiredReturnsCardState(params: {
  loading: boolean
  error: string | null
  count: number | null | undefined
}): { valueText: string; caption: string; isError: boolean } {
  if (params.loading && (params.count === null || params.count === undefined)) {
    return {
      valueText: '…',
      caption: 'Loading expired returns count...',
      isError: false,
    }
  }
  if (params.error) {
    return {
      valueText: '—',
      caption: params.error,
      isError: true,
    }
  }
  const n = params.count ?? 0
  return {
    valueText: String(n),
    caption: n === 0 ? 'No expired return requests' : 'Return requests with an item expired at receipt',
    isError: false,
  }
}

export interface InspectionDispositionDraft {
  saleable: string
  quarantine: string
  damaged: string
  notes: string
}

export function formatDispositionQty(value: string | number | null | undefined): string {
  const n = Number(value ?? 0)
  if (!Number.isFinite(n) || n <= 0) return '0'
  return String(Number(n.toFixed(4)))
}

export function getInitialDispositionDraft(line: {
  saleable_quantity?: string | number | null
  quarantine_quantity?: string | number | null
  damaged_quantity?: string | number | null
  inspection_notes?: string | null
}): InspectionDispositionDraft {
  return {
    saleable: formatDispositionQty(line.saleable_quantity),
    quarantine: formatDispositionQty(line.quarantine_quantity),
    damaged: formatDispositionQty(line.damaged_quantity),
    notes: line.inspection_notes || '',
  }
}

export function applyDispositionPreset(
  receivedQty: string | number,
  target: 'saleable' | 'quarantine' | 'damaged',
  notes = ''
): InspectionDispositionDraft {
  const qtyStr = formatDispositionQty(receivedQty)
  return {
    saleable: target === 'saleable' ? qtyStr : '0',
    quarantine: target === 'quarantine' ? qtyStr : '0',
    damaged: target === 'damaged' ? qtyStr : '0',
    notes,
  }
}

export function validateDispositionDraft(
  draft: InspectionDispositionDraft,
  receivedQty: string | number
): { valid: boolean; total: number; expected: number; error: string | null } {
  const expected = Number(Number(receivedQty || 0).toFixed(4))
  const s = draft.saleable.trim() === '' ? 0 : Number(draft.saleable)
  const q = draft.quarantine.trim() === '' ? 0 : Number(draft.quarantine)
  const d = draft.damaged.trim() === '' ? 0 : Number(draft.damaged)

  if (!Number.isFinite(s) || !Number.isFinite(q) || !Number.isFinite(d) || s < 0 || q < 0 || d < 0) {
    return {
      valid: false,
      total: 0,
      expected,
      error: 'Quantities must be zero or positive numbers.',
    }
  }

  const total = Number((s + q + d).toFixed(4))
  if (Math.abs(total - expected) > 1e-4) {
    return {
      valid: false,
      total,
      expected,
      error: `Disposition total (${total}) must equal received quantity (${expected}).`,
    }
  }

  return { valid: true, total, expected, error: null }
}
