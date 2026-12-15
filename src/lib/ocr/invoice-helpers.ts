/**
 * Navigen Distribution Suite — Invoice Line & Total Helpers
 */

export interface ExtractedInvoiceItem {
  id: string
  productCode: string
  productName: string
  quantity: number | null
  unit: string
  unitPrice: number | null
  discount: number | null
  discountValue?: number | null
  discountType?: 'percentage' | 'fixed' | 'none' | ''
  discountPercent?: number | null
  tax: number | null
  lineTotal: number | null
  batchNumber?: string
  expiryDate?: string
  location?: string
  confidence: number // 0 to 100
  isUncertain?: boolean
  isIncomplete?: boolean
  missingFields?: string[]
}

export interface ExtractedInvoiceData {
  invoiceNumber: string
  invoiceDate: string
  dueDate: string
  supplierName: string
  customerName: string
  customerId?: string
  currency: string
  paymentTerms: string
  items: ExtractedInvoiceItem[]
  subtotal: number
  totalDiscount: number
  totalTax: number
  grandTotal: number
  confidenceMap: Record<string, number> // 0 to 100 confidence score per field
  uncertainFields: string[] // field keys flagged for visual user review
  rawImageUrl?: string
  imageFileName?: string
  isSimulation?: boolean
}

/**
 * Recalculates all line totals and aggregate invoice totals.
 * Formula per item: (quantity * unitPrice) - discount + tax
 * Subtotal: sum(quantity * unitPrice)
 * Total Discount: sum(discount)
 * Total Tax: sum(tax)
 * Grand Total: Subtotal - Total Discount + Total Tax
 */
export function recalculateInvoiceTotals(items: ExtractedInvoiceItem[]): {
  recalculatedItems: ExtractedInvoiceItem[]
  subtotal: number
  totalDiscount: number
  totalTax: number
  grandTotal: number
  hasIncompleteLines: boolean
} {
  let subtotal = 0
  let totalDiscount = 0
  let totalTax = 0
  let grandTotalAcc = 0
  let hasIncompleteLines = false

  const recalculatedItems = items.map((item) => {
    const hasQty = item.quantity !== null && item.quantity !== undefined
    const hasPrice = item.unitPrice !== null && item.unitPrice !== undefined
    if (!hasQty || !hasPrice || item.lineTotal === null || item.lineTotal === undefined) {
      hasIncompleteLines = true
    }

    if (hasQty && hasPrice) {
      const rawLine = Number((Number(item.quantity) * Number(item.unitPrice)).toFixed(2))
      let disc = item.discount !== null && item.discount !== undefined ? Number((Math.max(0, item.discount)).toFixed(2)) : 0
      if (item.discountType === 'percentage' && item.discountValue != null) {
        disc = Number((rawLine * (Math.max(0, Number(item.discountValue)) / 100)).toFixed(2))
      } else if (item.discountType === 'fixed' && item.discountValue != null) {
        disc = Number(Math.max(0, Number(item.discountValue)).toFixed(2))
      } else if (item.discountType === 'none') {
        disc = 0
      }
      const tx = item.tax !== null && item.tax !== undefined ? Number((Math.max(0, item.tax)).toFixed(2)) : 0
      const computedLine = Number(Math.max(0, rawLine - disc + tx).toFixed(2))
      const effectiveLine = item.lineTotal !== null && item.lineTotal !== undefined ? Number(item.lineTotal) : computedLine

      subtotal += rawLine
      totalDiscount += disc
      totalTax += tx
      grandTotalAcc += effectiveLine

      return {
        ...item,
        discount: disc,
        lineTotal: item.lineTotal ?? computedLine,
      }
    }

    if (item.lineTotal !== null && item.lineTotal !== undefined) {
      grandTotalAcc += Number(item.lineTotal)
    }

    return {
      ...item,
      isIncomplete: true,
    }
  })

  subtotal = Number(subtotal.toFixed(2))
  totalDiscount = Number(totalDiscount.toFixed(2))
  totalTax = Number(totalTax.toFixed(2))
  const grandTotal = Number(grandTotalAcc.toFixed(2))

  return {
    recalculatedItems,
    subtotal,
    totalDiscount,
    totalTax,
    grandTotal,
    hasIncompleteLines,
  }
}

/**
 * Creates an empty invoice item row with safe defaults
 */
export function createEmptyInvoiceItem(): ExtractedInvoiceItem {
  return {
    id: `item-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    productCode: '',
    productName: '',
    quantity: 1,
    unit: 'Box',
    unitPrice: 0,
    discount: 0,
    discountValue: 0,
    discountType: 'none',
    tax: 0,
    lineTotal: 0,
    batchNumber: '',
    expiryDate: '',
    location: '',
    confidence: 100, // User-added rows have full confidence
    isUncertain: false,
  }
}
