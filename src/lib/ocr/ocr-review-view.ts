import type { InvoiceDocumentLineRecord, InvoiceDocumentRecord } from './ocr-service'

export function formatOcrErrorMessage(errorMessage: string | null | undefined, lang: 'en' | 'ar' = 'en'): string | null {
  if (!errorMessage) return null
  if (errorMessage.includes('OCR_EXTERNAL_ENABLED')) {
    return lang === 'ar'
      ? 'تم تعطيل الاستخراج الخارجي (OCR_EXTERNAL_ENABLED=false).'
      : 'External OCR extraction is disabled (OCR_EXTERNAL_ENABLED=false).'
  }
  return errorMessage
}

export function formatValidationMessageForDisplay(message: string, lang: 'en' | 'ar' = 'en'): string {
  if (!message) return ''
  // Hide numeric confidence percentages (e.g. "59.96%") while keeping human-readable low-confidence warnings
  if (/low ocr confidence/i.test(message)) {
    return lang === 'ar'
      ? 'مستوى ثقة الاستخراج منخفض: يلزم التحقق البشري اليدوي.'
      : 'Low extraction certainty: Human verification required.'
  }
  return message.replace(/\(\s*\d+(?:\.\d+)?%\s*\)/g, '').replace(/\s{2,}/g, ' ').trim()
}

export function formatDiscountPercent(discountPercent: number | null | undefined): string {
  return discountPercent != null ? `${discountPercent}%` : ''
}

export function getDocExtraFieldEntries(
  extraFields: Record<string, any> | undefined,
  lang: 'en' | 'ar' = 'en',
  doc?: Pick<
    InvoiceDocumentRecord,
    'supplier_name' | 'employee_name' | 'whatsapp' | 'previous_account_balance' | 'current_account_balance' | 'order_number'
  >
): Array<{ label: string; value: string }> {
  const entries: Array<{ label: string; value: string }> = []
  const emp = doc?.employee_name ?? extraFields?.employee_name
  const prevBal = doc?.previous_account_balance ?? extraFields?.previous_balance
  const currBal = doc?.current_account_balance ?? extraFields?.current_balance

  if (doc?.whatsapp) {
    entries.push({ label: lang === 'ar' ? 'واتس:' : 'WhatsApp:', value: String(doc.whatsapp) })
  }
  if (extraFields?.supplier_code) {
    entries.push({ label: lang === 'ar' ? 'رقم المورد:' : 'Supplier Code:', value: String(extraFields.supplier_code) })
  }
  if (emp) {
    entries.push({ label: lang === 'ar' ? 'الموظف:' : 'Employee:', value: String(emp) })
  }
  if (prevBal !== null && prevBal !== undefined) {
    entries.push({ label: lang === 'ar' ? 'الحساب السابق (دائن):' : 'Previous Balance:', value: String(prevBal) })
  }
  if (currBal !== null && currBal !== undefined) {
    entries.push({ label: lang === 'ar' ? 'الحساب الحالي:' : 'Current Balance:', value: String(currBal) })
  }
  if (extraFields?.barcode_number) {
    entries.push({ label: lang === 'ar' ? 'الباركود:' : 'Barcode:', value: String(extraFields.barcode_number) })
  }
  return entries
}

export function formatLineSummaryBadge(line: InvoiceDocumentLineRecord): string {
  const pct =
    line.discount_type === 'percentage' && (line.discount_value ?? line.discount_percent) != null
      ? `${line.discount_value ?? line.discount_percent}%`
      : line.discount_type === 'fixed' && line.discount_value != null
      ? `${line.discount_value} EGP`
      : formatDiscountPercent(line.discount_percent)
  const locVal = line.location || line.extra_fields?.location
  const loc = locVal ? ` · Loc: ${locVal}` : ''
  const bonus = line.extra_fields?.bonus_quantity ? ` · Bonus: ${line.extra_fields.bonus_quantity}` : ''
  return `#${line.line_number}: ${pct}${loc}${bonus}`
}

export function shouldShowRetryButton(doc: Pick<InvoiceDocumentRecord, 'status'>): boolean {
  return doc.status === 'failed' || doc.status === 'needs_review' || doc.status === 'extracted'
}

export interface MappedReviewLineItem {
  id: string
  productCode: string
  productName: string
  matchedProductId: string | null
  matchedProductName: string | null
  quantity: number | null
  unit: string
  unitPrice: number | null
  discount: number | null
  discountValue: number | null
  discountType: 'percentage' | 'fixed' | 'none' | ''
  discountPercent: number | null
  tax: number | null
  lineTotal: number | null
  batchNumber: string
  expiryDate: string
  location: string
  confidence: number
  isUncertain: boolean
  isIncomplete: boolean
  missingFields: string[]
}

export interface MappedOcrFormState {
  documentId: string
  documentNumber: string
  orderNumber: string
  supplierId: string
  supplierName: string
  supplyDate: string
  employeeId: string
  employeeName: string
  whatsapp: string
  customerName: string
  selectedCustomerId: string
  selectedWarehouseId: string
  selectedHcoId: string
  customerMatched: boolean
  previousAccountBalance: number | null
  currentAccountBalance: number | null
  currency: string
  paymentTerms: string
  items: MappedReviewLineItem[]
  subtotal: number | null
  discountTotal: number | null
  taxAmount: number | null
  totalAmount: number | null
  overallConfidence: number | null
  confidenceMap: Record<string, number>
  uncertainFields: string[]
  validationErrors: string[]
  validationWarnings: string[]
  duplicateDocumentNumber: string | null
  rawText: string
}

export interface CustomerCandidate {
  id?: string
  name: string
  name_ar?: string
  distributorId?: string
  kind?: 'distributor' | 'warehouse' | 'hco'
}

export interface EmployeeCandidate {
  id: string
  full_name: string
  role?: string
  phone?: string | null
}

function normalizeArabicMatch(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function tokenSimilarity(a: string, b: string): number {
  if (!a || !b) return 0
  if (a === b) return 1
  if (a.length >= 5 && b.length >= 5 && (a === b || a.includes(b) || b.includes(a))) {
    const shorter = Math.min(a.length, b.length)
    const longer = Math.max(a.length, b.length)
    return shorter / longer
  }
  const ta = new Set(a.split(' ').filter((w) => w.length >= 2))
  const tb = new Set(b.split(' ').filter((w) => w.length >= 2))
  if (ta.size === 0 || tb.size === 0) return 0
  let overlap = 0
  for (const w of ta) {
    if (tb.has(w)) overlap++
  }
  return (2 * overlap) / (ta.size + tb.size)
}

export function mapOcrDocumentToFormState(
  doc: InvoiceDocumentRecord,
  customers: CustomerCandidate[] = [],
  employees: EmployeeCandidate[] = []
): MappedOcrFormState {
  const mappedItems: MappedReviewLineItem[] = (doc.lines || []).map((l, idx) => {
    const hasQty = l.quantity !== null && l.quantity !== undefined
    const hasPrice = l.unit_price !== null && l.unit_price !== undefined
    const hasTotal = l.line_total !== null && l.line_total !== undefined
    const hasDisc = l.discount !== null && l.discount !== undefined
    const hasTax = l.tax_amount !== null && l.tax_amount !== undefined

    const q = hasQty ? Number(l.quantity) : null
    const p = hasPrice ? Number(l.unit_price) : null
    let d = hasDisc ? Number(l.discount) : null
    const discPct = l.discount_percent !== null && l.discount_percent !== undefined ? Number(l.discount_percent) : null
    const rawDiscVal =
      l.discount_value !== null && l.discount_value !== undefined
        ? Number(l.discount_value)
        : discPct ?? d
    let discType: 'percentage' | 'fixed' | 'none' | '' =
      l.discount_type === 'percentage' || l.discount_type === 'fixed' || l.discount_type === 'none'
        ? l.discount_type
        : discPct !== null
        ? 'percentage'
        : ''

    const tx = hasTax ? Number(l.tax_amount) : null
    const lt = hasTotal ? Number(l.line_total) : null

    if (
      !discType &&
      lt !== null &&
      lt > 0 &&
      q !== null &&
      p !== null &&
      q * p > lt &&
      rawDiscVal !== null &&
      rawDiscVal > 0 &&
      rawDiscVal <= 100 &&
      Math.abs(q * p * (1 - rawDiscVal / 100) - lt) < 1
    ) {
      discType = 'percentage'
      d = Number((q * p - lt).toFixed(2))
    }

    const computedTotal = hasTotal
      ? lt
      : (q !== null && p !== null ? Number(Math.max(0, q * p - (d ?? 0) + (tx ?? 0)).toFixed(2)) : null)
    const conf = l.line_confidence !== null && l.line_confidence !== undefined ? Number(l.line_confidence) : 0
    const missingFields: string[] = []
    if (!hasQty) missingFields.push('quantity')
    if (!hasPrice) missingFields.push('unit_price')
    if (!hasTotal) missingFields.push('line_total')
    const isIncomplete = missingFields.length > 0
    const isUncertain = isIncomplete || (conf > 0 && conf < 75)

    return {
      id: l.id || `ocr-line-${idx + 1}`,
      productCode: l.product_code || '',
      productName: l.product_name || l.description || l.matched_product_name || '',
      matchedProductId: l.matched_product_id || null,
      matchedProductName: l.matched_product_name || null,
      quantity: q,
      unit: l.unit_of_measure || '',
      unitPrice: p,
      discount: d,
      discountValue: rawDiscVal,
      discountType: discType,
      discountPercent: discPct,
      tax: tx,
      lineTotal: computedTotal,
      batchNumber: l.batch_number || '',
      expiryDate: l.expiry_date || '',
      location: l.location || l.extra_fields?.location || '',
      confidence: conf,
      isUncertain,
      isIncomplete,
      missingFields,
    }
  })

  // Canonical header mapping (No Due Date, Fixed Navigen Pharm supplier, Order Number from رقم الفاتورة / رقم الطلب)
  const orderNumber = doc.order_number || doc.extracted_invoice_number || doc.purchase_order_ref || ''
  const supplyDate = doc.supply_date || doc.extracted_invoice_date || ''
  const supplierId = doc.supplier_id || 'NAVIGEN_PHARM'
  const supplierName = 'Navigen Pharm'
  const employeeNameRaw = (doc.employee_name || doc.extra_fields?.employee_name || '').trim()
  const whatsapp = (doc.whatsapp || '').trim()
  const rawCustomer = (doc.customer_name || doc.buyer_name || '').trim()

  // Resolve customer/account strictly against real DB candidates (Distributors / Warehouses / HCOs)
  let matchedCustomer: CustomerCandidate | undefined
  if (doc.distributor_warehouse_id) {
    matchedCustomer = customers.find((c) => c.id === doc.distributor_warehouse_id)
  }
  if (!matchedCustomer && doc.distributor_id) {
    matchedCustomer = customers.find((c) => c.id === doc.distributor_id)
  }
  if (!matchedCustomer && doc.hco_id) {
    matchedCustomer = customers.find((c) => c.id === doc.hco_id)
  }
  if (!matchedCustomer && rawCustomer) {
    const normCust = normalizeArabicMatch(rawCustomer)
    let bestScore = 0
    for (const c of customers) {
      const en = normalizeArabicMatch(c.name || '')
      const ar = normalizeArabicMatch(c.name_ar || '')
      const score = Math.max(tokenSimilarity(normCust, en), tokenSimilarity(normCust, ar))
      if (score >= 0.85 && score > bestScore) {
        bestScore = score
        matchedCustomer = c
      }
    }
  }

  let matchedEmp: EmployeeCandidate | undefined
  if (doc.employee_id) {
    matchedEmp = employees.find((e) => e.id === doc.employee_id)
  }
  if (!matchedEmp && employeeNameRaw) {
    const normEmp = normalizeArabicMatch(employeeNameRaw)
    let bestEmpScore = 0
    for (const e of employees) {
      const score = tokenSimilarity(normEmp, normalizeArabicMatch(e.full_name || ''))
      if (score >= 0.85 && score > bestEmpScore) {
        bestEmpScore = score
        matchedEmp = e
      }
    }
  }

  const confidenceMap: Record<string, number> = {}
  if (doc.field_confidences) {
    for (const [k, v] of Object.entries(doc.field_confidences)) {
      confidenceMap[k] = Number(v)
    }
  }

  const resolvedDistId =
    doc.distributor_id ||
    (matchedCustomer?.kind === 'warehouse'
      ? matchedCustomer.distributorId || ''
      : matchedCustomer?.kind === 'distributor'
      ? matchedCustomer.id || ''
      : '')
  const resolvedWarehouseId =
    doc.distributor_warehouse_id || (matchedCustomer?.kind === 'warehouse' ? matchedCustomer.id || '' : '')
  const resolvedHcoId =
    doc.hco_id || (matchedCustomer?.kind === 'hco' ? matchedCustomer.id || '' : '')
  const hasResolvedCustomer = Boolean(resolvedDistId || resolvedWarehouseId || resolvedHcoId)

  const uncertainFields: string[] = []
  if (!orderNumber) uncertainFields.push('orderNumber')
  if (!supplyDate) uncertainFields.push('supplyDate')
  if (!hasResolvedCustomer) uncertainFields.push('customerName')
  if (doc.total_amount === null || doc.total_amount === undefined) uncertainFields.push('totalAmount')

  let duplicateDocumentNumber: string | null = doc.extra_fields?.duplicate_document_number
    ? String(doc.extra_fields.duplicate_document_number)
    : null
  if (!duplicateDocumentNumber && doc.validation_warnings) {
    for (const w of doc.validation_warnings) {
      const m = w.match(/already uploaded as\s+(DOC-[A-Za-z0-9\-]+)/i)
      if (m) {
        duplicateDocumentNumber = m[1]
        break
      }
    }
  }

  const prevBalRaw = doc.previous_account_balance ?? doc.extra_fields?.previous_balance
  const currBalRaw = doc.current_account_balance ?? doc.extra_fields?.current_balance

  return {
    documentId: doc.id,
    documentNumber: doc.document_number,
    orderNumber,
    supplierId,
    supplierName,
    supplyDate,
    employeeId: matchedEmp?.id || doc.employee_id || '',
    employeeName: matchedEmp?.full_name || employeeNameRaw,
    whatsapp,
    customerName: String(doc.extra_fields?.raw_ocr_customer_name || rawCustomer || doc.distributor_name || doc.hco_name || ''),
    selectedCustomerId: resolvedDistId,
    selectedWarehouseId: resolvedWarehouseId,
    selectedHcoId: resolvedHcoId,
    customerMatched: hasResolvedCustomer,
    previousAccountBalance: prevBalRaw !== null && prevBalRaw !== undefined ? Number(prevBalRaw) : null,
    currentAccountBalance: currBalRaw !== null && currBalRaw !== undefined ? Number(currBalRaw) : null,
    currency: doc.currency || 'EGP',
    paymentTerms: doc.payment_terms || '',
    items: mappedItems,
    subtotal: doc.subtotal !== null && doc.subtotal !== undefined ? Number(doc.subtotal) : null,
    discountTotal: doc.discount_total !== null && doc.discount_total !== undefined ? Number(doc.discount_total) : null,
    taxAmount: doc.tax_amount !== null && doc.tax_amount !== undefined ? Number(doc.tax_amount) : null,
    totalAmount: doc.total_amount !== null && doc.total_amount !== undefined ? Number(doc.total_amount) : null,
    overallConfidence:
      doc.overall_confidence !== null && doc.overall_confidence !== undefined
        ? Number(doc.overall_confidence)
        : null,
    confidenceMap,
    uncertainFields,
    validationErrors: doc.validation_errors || [],
    validationWarnings: doc.validation_warnings || [],
    duplicateDocumentNumber,
    rawText: doc.raw_text || '',
  }
}
