import type { InvoiceDocumentLineRecord } from './ocr-service'

export interface RecalculatedOcrTotals {
  subtotal: number
  discountTotal: number
  taxAmount: number
  totalAmount: number | null
}

function toCents(v: number | string | null | undefined): number {
  if (v === null || v === undefined || v === '') return 0
  const s = String(v).trim()
  if (!s) return 0
  const neg = s.startsWith('-')
  const clean = neg ? s.slice(1) : s
  const parts = clean.split('.')
  const whole = parseInt(parts[0] || '0', 10)
  const fracRaw = (parts[1] || '').padEnd(2, '0').slice(0, 2)
  const frac = parseInt(fracRaw || '0', 10)
  if (!Number.isFinite(whole) || !Number.isFinite(frac)) return 0
  const cents = whole * 100 + frac
  return neg ? -cents : cents
}

function fromCents(cents: number): number {
  return Number((cents / 100).toFixed(2))
}

/**
 * Exact integer-cents recalculation of invoice financial totals from remaining OCR line items.
 * Never uses floating-point addition/subtraction for monetary sums.
 */
export function recalculateOcrTotalsFromLines(
  lines: Array<
    Pick<
      InvoiceDocumentLineRecord,
      'quantity' | 'unit_price' | 'discount' | 'discount_value' | 'discount_type' | 'tax_amount' | 'line_subtotal' | 'line_total'
    >
  >,
  headerTaxAmount?: number | null,
  vatInclusiveLines: boolean = false
): RecalculatedOcrTotals {
  if (!lines || lines.length === 0) {
    return {
      subtotal: 0,
      discountTotal: 0,
      taxAmount: 0,
      totalAmount: null,
    }
  }

  let subCents = 0
  let discCents = 0
  let lineTaxCents = 0
  let lineTotCents = 0

  for (const ln of lines) {
    const qty = ln.quantity != null ? Number(ln.quantity) : null
    const price = ln.unit_price != null ? Number(ln.unit_price) : null
    const lineSub =
      ln.line_subtotal != null
        ? toCents(ln.line_subtotal)
        : qty != null && price != null && Number.isFinite(qty) && Number.isFinite(price)
        ? Math.round(qty * toCents(price))
        : 0
    subCents += lineSub

    let lineDisc = 0
    if (ln.discount != null) {
      lineDisc = toCents(ln.discount)
    } else if (ln.discount_type === 'percentage' && ln.discount_value != null) {
      lineDisc = Math.round((lineSub * Number(ln.discount_value)) / 100)
    } else if (ln.discount_type === 'fixed' && ln.discount_value != null) {
      lineDisc = toCents(ln.discount_value)
    }
    discCents += lineDisc

    const lTax = ln.tax_amount != null ? toCents(ln.tax_amount) : 0
    lineTaxCents += lTax

    const lTot =
      ln.line_total != null
        ? toCents(ln.line_total)
        : Math.max(0, lineSub - lineDisc + lTax)
    lineTotCents += lTot
  }

  const resolvedTaxCents =
    lineTaxCents > 0
      ? lineTaxCents
      : headerTaxAmount != null
      ? toCents(headerTaxAmount)
      : 0

  const extraHeaderTaxCents =
    lineTaxCents === 0 && !vatInclusiveLines && headerTaxAmount != null
      ? toCents(headerTaxAmount)
      : 0

  return {
    subtotal: fromCents(subCents),
    discountTotal: fromCents(discCents),
    taxAmount: fromCents(resolvedTaxCents),
    totalAmount: fromCents(lineTotCents + extraHeaderTaxCents),
  }
}

export type OcrLineValidationInput = Pick<
  InvoiceDocumentLineRecord,
  'quantity' | 'unit_price' | 'line_total'
> & {
  product_name?: string | null
  description?: string | null
}

export function isOcrLineValid(line: OcrLineValidationInput): boolean {
  const name = String(line.product_name || line.description || '').trim()
  if (!name) return false
  if (line.quantity == null || !Number.isFinite(Number(line.quantity)) || Number(line.quantity) <= 0) {
    return false
  }
  if (line.unit_price == null || !Number.isFinite(Number(line.unit_price)) || Number(line.unit_price) <= 0) {
    return false
  }
  if (line.line_total == null || !Number.isFinite(Number(line.line_total)) || Number(line.line_total) < 0) {
    return false
  }
  return true
}

export function validateOcrReviewSubmission(params: {
  distributorId?: string | null
  distributorWarehouseId?: string | null
  hcoId?: string | null
  lines: OcrLineValidationInput[]
}): { valid: boolean; reason: string | null } {
  const hasCustomer = Boolean(params.distributorId || params.distributorWarehouseId || params.hcoId)
  if (!hasCustomer) {
    return {
      valid: false,
      reason: 'Customer / Distributor account must be selected before approval or invoice creation.',
    }
  }
  if (!params.lines || params.lines.length === 0) {
    return {
      valid: false,
      reason: 'At least one valid line item is required.',
    }
  }
  const invalidIdx = params.lines.findIndex((l) => !isOcrLineValid(l))
  if (invalidIdx >= 0) {
    return {
      valid: false,
      reason: `Line #${invalidIdx + 1} has missing or invalid required fields (product name, quantity > 0, unit price > 0, line total >= 0).`,
    }
  }
  return { valid: true, reason: null }
}

export interface CustomerSelectionState {
  selectedCustomerId: string
  selectedWarehouseId: string
  selectedHcoId: string
}

export interface SelectableCustomerAccount {
  id?: string
  name?: string
  kind?: 'distributor' | 'warehouse' | 'hco'
  distributorId?: string
}

export function applyCustomerAccountSelection(
  val: string,
  customers: SelectableCustomerAccount[]
): CustomerSelectionState {
  if (!val) {
    return { selectedCustomerId: '', selectedWarehouseId: '', selectedHcoId: '' }
  }
  const found = customers.find((c) => c.id === val)
  if (found?.kind === 'warehouse') {
    return {
      selectedWarehouseId: val,
      selectedCustomerId: found.distributorId || '',
      selectedHcoId: '',
    }
  }
  if (found?.kind === 'hco') {
    return {
      selectedHcoId: val,
      selectedWarehouseId: '',
      selectedCustomerId: '',
    }
  }
  return {
    selectedCustomerId: val,
    selectedWarehouseId: '',
    selectedHcoId: '',
  }
}

export function hasSelectedCustomerAccount(state: CustomerSelectionState): boolean {
  return Boolean(state.selectedCustomerId || state.selectedWarehouseId || state.selectedHcoId)
}

export function resolveCustomerAccountForPayload(
  state: CustomerSelectionState,
  customers: SelectableCustomerAccount[]
): {
  activeCustomer: SelectableCustomerAccount | undefined
  effectiveDistributorId: string | null
  effectiveWarehouseId: string | null
  effectiveHcoId: string | null
  hasAccount: boolean
} {
  const selectedId = state.selectedWarehouseId || state.selectedHcoId || state.selectedCustomerId
  const activeCustomer = customers.find((c) => c.id === selectedId)
  const effectiveDistributorId =
    activeCustomer?.kind === 'warehouse'
      ? activeCustomer.distributorId || state.selectedCustomerId || null
      : state.selectedCustomerId || null
  const effectiveWarehouseId = state.selectedWarehouseId || null
  const effectiveHcoId = state.selectedHcoId || null
  const hasAccount = Boolean(effectiveDistributorId || effectiveWarehouseId || effectiveHcoId)
  return {
    activeCustomer,
    effectiveDistributorId,
    effectiveWarehouseId,
    effectiveHcoId,
    hasAccount,
  }
}

export function isEligibleInvoicingClient(client: {
  client_category?: string | null
  active?: boolean | null
  entity_type?: string | null
}): boolean {
  if (client.client_category !== 'hco') return false
  if (client.active === false) return false
  if (client.entity_type && client.entity_type.toLowerCase() !== 'pharmacy') return false
  return true
}

export interface LineMathIssue {
  lineId: string
  lineIndex: number
  message: string
  expectedLineTotal: number
  actualLineTotal: number | null
}

export function getLineItemValidationErrors(
  items: Array<{
    id: string
    productName?: string | null
    quantity: number | null
    unitPrice: number | null
    discount?: number | null
    discountValue?: number | null
    discountType?: string | null
    tax?: number | null
    lineTotal: number | null
  }>
): LineMathIssue[] {
  const issues: LineMathIssue[] = []
  items.forEach((it, idx) => {
    const q = it.quantity
    const p = it.unitPrice
    if (q === null || q === undefined || !Number.isFinite(Number(q)) || Number(q) <= 0) {
      issues.push({
        lineId: it.id,
        lineIndex: idx,
        message: `Line #${idx + 1}: quantity must be greater than 0.`,
        expectedLineTotal: 0,
        actualLineTotal: it.lineTotal,
      })
      return
    }
    if (p === null || p === undefined || !Number.isFinite(Number(p)) || Number(p) <= 0) {
      issues.push({
        lineId: it.id,
        lineIndex: idx,
        message: `Line #${idx + 1}: unit price must be greater than 0.`,
        expectedLineTotal: 0,
        actualLineTotal: it.lineTotal,
      })
      return
    }
    const grossCents = Math.round(Number(q) * toCents(p))
    let discCents = it.discount != null ? toCents(it.discount) : 0
    if (it.discountType === 'percentage' && it.discountValue != null) {
      discCents = Math.round((grossCents * Math.max(0, Number(it.discountValue))) / 100)
    } else if (it.discountType === 'fixed' && it.discountValue != null) {
      discCents = toCents(it.discountValue)
    } else if (it.discountType === 'none') {
      discCents = 0
    }
    const taxCents = it.tax != null ? toCents(it.tax) : 0
    const expectedCents = Math.max(0, grossCents - discCents + taxCents)
    const expectedVal = fromCents(expectedCents)
    if (it.lineTotal === null || it.lineTotal === undefined || !Number.isFinite(Number(it.lineTotal))) {
      issues.push({
        lineId: it.id,
        lineIndex: idx,
        message: `Line #${idx + 1}: line total is missing (expected ${expectedVal.toFixed(2)}).`,
        expectedLineTotal: expectedVal,
        actualLineTotal: null,
      })
      return
    }
    const actualCents = toCents(it.lineTotal)
    if (Math.abs(expectedCents - actualCents) >= 5) {
      issues.push({
        lineId: it.id,
        lineIndex: idx,
        message: `Line #${idx + 1}: extracted line total (${fromCents(actualCents).toFixed(2)}) differs from calculated (${expectedVal.toFixed(2)}).`,
        expectedLineTotal: expectedVal,
        actualLineTotal: fromCents(actualCents),
      })
    }
  })
  return issues
}

export function isReconciliationOrOptionalOrderMessage(msg: string): boolean {
  const low = (msg || '').toLowerCase()
  return (
    low.includes('closest recipe') ||
    low.includes('does not match lines') ||
    low.includes('does not match invoice total') ||
    low.includes('reconciliation discrepancy') ||
    low.includes('subtotal discrepancy') ||
    low.includes('net lines discrepancy') ||
    low.includes('header tax_amount') ||
    low.includes('not used to reconcile grand total') ||
    (low.includes('order number') && (low.includes('not detected') || low.includes('required')))
  )
}

export function validateConfirmInvoiceModal(params: {
  isAuthorized: boolean
  ocrDocumentId: string | null
  orderNumber: string
  hasAccount: boolean
  itemsCount: number
  hasIncompleteLines: boolean
  lineIssues: LineMathIssue[]
  liveValidationErrors: string[]
  grandTotal: number
}): { valid: boolean; error: string | null; blockers: string[] } {
  const blockers: string[] = []
  if (!params.isAuthorized) {
    blockers.push('Unauthorized: Your role does not have permission to upload or create invoices.')
  }
  if (!params.ocrDocumentId) {
    blockers.push('Missing OCR document identifier.')
  }
  if (!params.hasAccount) {
    blockers.push('Please select a valid Customer / Distributor account (required for invoicing and Cash-In).')
  }
  if (params.itemsCount === 0) {
    blockers.push('At least one valid line item is required.')
  }
  if (params.hasIncompleteLines) {
    blockers.push('Cannot confirm while line items have missing quantity, unit price, or total.')
  }
  for (const err of params.liveValidationErrors) {
    if (isReconciliationOrOptionalOrderMessage(err)) continue
    if (!blockers.includes(err)) {
      blockers.push(err)
    }
  }
  if (params.itemsCount > 0 && (!Number.isFinite(params.grandTotal) || params.grandTotal <= 0)) {
    blockers.push('Invoice grand total must be greater than zero.')
  }
  return {
    valid: blockers.length === 0,
    error: blockers[0] ?? null,
    blockers,
  }
}

export interface OcrInboxDocSummaryInput {
  status: string
  overall_confidence?: number | null
  validation_warnings?: string[]
  validation_errors?: string[]
  created_draft_invoice_id?: string | null
  created_draft_invoice_status?: string | null
}

const ISSUED_INVOICE_STATUSES = new Set([
  'issued',
  'partially_credited',
  'fully_credited',
  'partially_paid',
  'fully_paid',
  'paid',
])

export function isOcrDocumentApprovedWithInvoice(doc: OcrInboxDocSummaryInput): boolean {
  if (doc.status === 'approved') return true
  if (
    doc.status === 'confirmed' &&
    doc.created_draft_invoice_status &&
    ISSUED_INVOICE_STATUSES.has(doc.created_draft_invoice_status.toLowerCase())
  ) {
    return true
  }
  return false
}

export function isOcrDocumentLocked(doc: Pick<OcrInboxDocSummaryInput, 'status' | 'created_draft_invoice_id'>): boolean {
  return doc.status === 'approved' || doc.status === 'confirmed' || Boolean(doc.created_draft_invoice_id)
}

export function getOcrInboxCounts(documents: OcrInboxDocSummaryInput[]): {
  total: number
  needsReview: number
  confirmed: number
  approved: number
  rejected: number
} {
  let needsReview = 0
  let confirmed = 0
  let approved = 0
  let rejected = 0

  for (const d of documents) {
    if (d.status === 'rejected') {
      rejected += 1
    } else if (isOcrDocumentApprovedWithInvoice(d)) {
      approved += 1
    } else if (d.status === 'confirmed') {
      confirmed += 1
    } else if (d.status === 'needs_review' || d.status === 'extracted') {
      needsReview += 1
    }
  }

  return {
    total: documents.length,
    needsReview,
    confirmed,
    approved,
    rejected,
  }
}

export function getOcrReviewColumnDisplay(
  doc: OcrInboxDocSummaryInput,
  lang: 'en' | 'ar' = 'en'
): { label: string; color: string } {
  if (isOcrDocumentApprovedWithInvoice(doc)) {
    return {
      label: lang === 'ar' ? 'موثق ومُصدر' : 'Approved / Issued',
      color: 'var(--emerald, #10b981)',
    }
  }
  if (doc.status === 'confirmed') {
    return {
      label: lang === 'ar' ? 'تم إنشاء فاتورة (معلقة)' : 'Invoice Created (Pending)',
      color: 'var(--sky, #0284c7)',
    }
  }
  if (doc.status === 'failed' || doc.status === 'rejected') {
    return {
      label: lang === 'ar' ? 'يتطلب إجراء' : 'Needs review',
      color: 'var(--rose-text, #ef4444)',
    }
  }
  const needsCheck =
    doc.status === 'needs_review' ||
    doc.status === 'extracted' ||
    (doc.overall_confidence !== null && doc.overall_confidence !== undefined && Number(doc.overall_confidence) < 70) ||
    (doc.validation_warnings?.length || 0) > 0 ||
    (doc.validation_errors?.length || 0) > 0

  if (needsCheck) {
    return {
      label: lang === 'ar' ? 'يحتاج مراجعة' : 'Needs review',
      color: '#d97706',
    }
  }
  return {
    label: lang === 'ar' ? 'جاهز للمراجعة' : 'Ready',
    color: 'var(--emerald, #10b981)',
  }
}

export function getOcrActionsDisplay(
  doc: Pick<OcrInboxDocSummaryInput, 'status' | 'created_draft_invoice_id'>,
  lang: 'en' | 'ar' = 'en'
): { canDelete: boolean; label: string } {
  if (doc.status === 'confirmed' || doc.created_draft_invoice_id) {
    return {
      canDelete: false,
      label: lang === 'ar' ? 'مرتبط بفاتورة (للقراءة فقط)' : 'Invoice Linked (Read-only)',
    }
  }
  if (doc.status === 'approved' || doc.status === 'processing') {
    return {
      canDelete: false,
      label: lang === 'ar' ? 'مقفل' : 'Locked',
    }
  }
  return {
    canDelete: true,
    label: lang === 'ar' ? 'حذف' : 'Delete',
  }
}
