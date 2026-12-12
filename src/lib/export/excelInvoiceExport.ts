/**
 * Navigen Distribution Suite — Excel (.xlsx) Export Service
 *
 * Generates genuine Office Open XML (.xlsx) workbooks using ExcelJS.
 */

import ExcelJS from 'exceljs'
import type { StoredInvoice } from '@/data/mock/invoices'
import type { ExtractedInvoiceData } from '@/lib/ocr/mockOcrService'

const XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

function getTimestampString(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`
}

async function downloadWorkbook(workbook: ExcelJS.Workbook, filename: string) {
  if (typeof window === 'undefined') return
  const buffer = await workbook.xlsx.writeBuffer()
  const blob = new Blob([buffer], { type: XLSX_MIME })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', filename)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

function styleHeaderRow(sheet: ExcelJS.Worksheet) {
  const header = sheet.getRow(1)
  header.font = { bold: true, color: { argb: 'FFFFFFFF' } }
  header.fill = {
    type: 'pattern',
    pattern: 'solid',
    fgColor: { argb: 'FF1B3554' },
  }
  sheet.views = [{ state: 'frozen', ySplit: 1 }]
}

export function exportSingleInvoiceToExcel(
  invoice: StoredInvoice,
  ocrData?: ExtractedInvoiceData | null,
) {
  const wb = new ExcelJS.Workbook()
  wb.creator = 'Navigen Distribution Suite'
  wb.created = new Date()

  const summary = wb.addWorksheet('Invoice Summary')
  summary.columns = [
    { header: 'Field', key: 'field', width: 24 },
    { header: 'Value', key: 'value', width: 32 },
  ]
  styleHeaderRow(summary)

  summary.addRows([
    { field: 'Order Number', value: (invoice as any).orderNumber || (invoice as any).order_number || invoice.id },
    { field: 'Supplier', value: 'Navigen Pharm' },
    { field: 'Customer', value: (invoice as any).customer_name || invoice.customerName },
    { field: 'Supply Date', value: (invoice as any).supply_date || invoice.issueDate },
    { field: 'Status', value: invoice.status },
    { field: 'Total Amount (EGP)', value: Number((invoice as any).totalAmount ?? (invoice as any).amount ?? 0) },
    { field: 'Paid Amount (EGP)', value: Number(invoice.paidAmount || 0) },
    { field: 'Remaining (EGP)', value: Math.max(0, Number((invoice as any).totalAmount ?? (invoice as any).amount ?? 0) - Number(invoice.paidAmount || 0)) },
  ])
  summary.getColumn('value').numFmt = '#,##0.00'

  if (ocrData?.items?.length) {
    const linesSheet = wb.addWorksheet('Line Items')
    linesSheet.columns = [
      { header: 'الصنف / Item', key: 'description', width: 36 },
      { header: 'الكمية / Quantity', key: 'quantity', width: 16 },
      { header: 'السعر / Unit Price', key: 'unitPrice', width: 18 },
      { header: 'الخصم / Discount', key: 'discount', width: 16 },
      { header: 'الإجمالي / Line Total', key: 'total', width: 18 },
      { header: 'التشغيلية / Batch', key: 'batch', width: 16 },
      { header: 'الصلاحية / Expiry', key: 'expiry', width: 16 },
    ]
    styleHeaderRow(linesSheet)
    linesSheet.autoFilter = 'A1:G1'

    ocrData.items.forEach((item: any) => {
      linesSheet.addRow({
        description: item.description || item.productName || '',
        quantity: Number(item.quantity || 0),
        unitPrice: Number(item.unitPrice || 0),
        discount: item.discountValue != null
          ? `${item.discountValue}${item.discountType === 'percentage' ? '%' : ' EGP'}`
          : Number(item.discount || 0),
        total: Number(item.total || item.lineTotal || 0),
        batch: item.batchNumber || '',
        expiry: item.expiryDate || '',
      })
    })
    linesSheet.getColumn('quantity').numFmt = '#,##0'
    linesSheet.getColumn('unitPrice').numFmt = '#,##0.00'
    linesSheet.getColumn('total').numFmt = '#,##0.00'
  }

  const safeNum = String(invoice.id || 'invoice').replace(/[^a-zA-Z0-9_-]/g, '_')
  void downloadWorkbook(wb, `Navigen_Invoice_${safeNum}_${getTimestampString()}.xlsx`)
}

export function exportAllConfirmedInvoicesToExcel(invoices: StoredInvoice[]): { exported: boolean; count: number } {
  const confirmed = invoices.filter(
    (inv) => inv.status !== 'Draft' && inv.status !== 'Voided' && inv.status !== 'Pending' && inv.status !== 'Rejected'
  )
  if (confirmed.length === 0) {
    return { exported: false, count: 0 }
  }

  const wb = new ExcelJS.Workbook()
  wb.creator = 'Navigen Distribution Suite'
  wb.created = new Date()

  const sheet = wb.addWorksheet('Confirmed Invoices')
  sheet.columns = [
    { header: 'Order #', key: 'number', width: 18 },
    { header: 'Supplier', key: 'supplier', width: 18 },
    { header: 'Customer', key: 'customer', width: 28 },
    { header: 'Supply Date', key: 'date', width: 14 },
    { header: 'Status', key: 'status', width: 16 },
    { header: 'Total (EGP)', key: 'total', width: 16 },
    { header: 'Paid (EGP)', key: 'paid', width: 16 },
    { header: 'Remaining (EGP)', key: 'remaining', width: 16 },
  ]
  styleHeaderRow(sheet)
  sheet.autoFilter = 'A1:H1'

  confirmed.forEach((inv) => {
    const total = Number((inv as any).totalAmount ?? (inv as any).amount ?? 0)
    const paid = Number(inv.paidAmount || 0)
    sheet.addRow({
      number: (inv as any).orderNumber || (inv as any).order_number || inv.id,
      supplier: 'Navigen Pharm',
      customer: inv.customerName,
      date: inv.issueDate,
      status: inv.status,
      total,
      paid,
      remaining: Math.max(0, total - paid),
    })
  })

  sheet.getColumn('total').numFmt = '#,##0.00'
  sheet.getColumn('paid').numFmt = '#,##0.00'
  sheet.getColumn('remaining').numFmt = '#,##0.00'

  void downloadWorkbook(wb, `Navigen_Confirmed_Invoices_${getTimestampString()}.xlsx`)
  return { exported: true, count: confirmed.length }
}
