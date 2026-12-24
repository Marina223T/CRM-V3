import { useEffect, useState } from 'react'
import { AlertTriangle, Ban, CheckCircle2, ShieldAlert, Trash2 } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import {
  canAdminIssueInvoice,
  canAdminVoidInvoice,
  canDeleteDraftInvoice,
  formatInvoiceStatusLabel,
  performAdminIssueInvoice,
  performAdminVoidInvoice,
  performDeleteDraftInvoice,
} from '@/lib/invoices/invoice-issue-helpers'

export interface InvoiceReviewPageProps {
  invoiceId?: string | null
  invoiceName?: string | null
  role?: string
  onClose: () => void
  onAction: (msg: string) => void
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default function InvoiceReviewPage({
  invoiceId,
  invoiceName,
  role,
  onClose,
  onAction,
}: InvoiceReviewPageProps) {
  const { lang } = useT()
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [confirmVoidOpen, setConfirmVoidOpen] = useState(false)
  const [actionReason, setActionReason] = useState('')
  const [issuing, setIssuing] = useState(false)
  const [issueError, setIssueError] = useState<string | null>(null)
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [selectedSourceWarehouseId, setSelectedSourceWarehouseId] = useState('')

  const { data: invoice, loading, reload } = useLiveResource<InvoiceRecord | null>(
    async () => {
      const directId =
        invoiceId && UUID_RE.test(invoiceId.trim())
          ? invoiceId.trim()
          : invoiceName && UUID_RE.test(invoiceName.trim())
          ? invoiceName.trim()
          : null
      if (directId) {
        return await invoiceApi.getInvoice(directId)
      }
      const rawPrefix = invoiceName ? invoiceName.split('·')[0].trim() : ''
      const invNum = rawPrefix.replace(/^Invoice\s+No\.\s*/i, '').trim()
      const res = await invoiceApi.getInvoices({
        search: invNum || undefined,
        page_size: 50,
      })
      const items = res.items || []
      const found = invNum
        ? items.find((i) => i.invoice_number === invNum || i.order_number === invNum || i.id === invoiceName)
        : items[0]
      if (found) return found
      if (invNum) {
        const allRes = await invoiceApi.getInvoices({ page_size: 100 })
        return (
          (allRes.items || []).find(
            (i) => i.invoice_number === invNum || i.order_number === invNum || i.id === invoiceName
          ) || null
        )
      }
      return null
    },
    ['invoices'],
    [invoiceId, invoiceName],
  )

  const showIssueAction = canAdminIssueInvoice(role, invoice?.status)
  const showDeleteDraftAction = canDeleteDraftInvoice(role, invoice?.status)
  const showVoidAction = canAdminVoidInvoice(role, invoice?.status)
  const requiresSourceWarehouse = Boolean(invoice?.source_ocr_document_id) && invoice?.status === 'draft'

  useEffect(() => {
    void Promise.resolve().then(() => {
      setSelectedSourceWarehouseId(invoice?.source_warehouse_id || '')
    })
  }, [invoice?.id, invoice?.source_warehouse_id])

  useEffect(() => {
    if (!requiresSourceWarehouse) return
    warehouseClient
      .list({ activeOnly: true, pageSize: 200 })
      .then((res) => setWarehouses(res.items || []))
      .catch(() => setWarehouses([]))
  }, [requiresSourceWarehouse])

  const handleConfirmIssue = async () => {
    if (!invoice || issuing) return
    if (requiresSourceWarehouse && !selectedSourceWarehouseId) {
      setIssueError(
        lang === 'ar'
          ? 'يرجى اختيار مخزن الصرف قبل إصدار الفاتورة.'
          : 'Please select an authorized source warehouse before issuing the invoice.',
      )
      return
    }
    setIssuing(true)
    setIssueError(null)
    try {
      const issued = await performAdminIssueInvoice({
        invoiceId: invoice.id,
        role,
        status: invoice.status,
        sourceWarehouseId: requiresSourceWarehouse ? selectedSourceWarehouseId : undefined,
        issueFn: (id, whId) => invoiceApi.issueInvoice(id, whId),
        reloadFn: reload,
        emitFn: emitDataChanged,
      })
      setConfirmOpen(false)
      const msg =
        lang === 'ar'
          ? `تم إصدار الفاتورة رقم ${issued.invoice_number} واعتمادها بنجاح.`
          : `Invoice No. ${issued.invoice_number} issued successfully.`
      showSuccessToast(msg)
      onAction(msg)
    } catch (err: any) {
      const msg = showErrorToast(err, lang === 'ar' ? 'تعذر إصدار الفاتورة.' : 'Failed to issue invoice.')
      setIssueError(msg)
    } finally {
      setIssuing(false)
    }
  }

  const handleConfirmDeleteDraft = async () => {
    if (!invoice || issuing) return
    setIssuing(true)
    setIssueError(null)
    try {
      const res = await performDeleteDraftInvoice({
        invoiceId: invoice.id,
        role,
        status: invoice.status,
        reason: actionReason,
        deleteFn: (id, r) => invoiceApi.deleteInvoice(id, r),
        reloadFn: reload,
        emitFn: emitDataChanged,
      })
      setConfirmDeleteOpen(false)
      setActionReason('')
      const msg = res.message || (lang === 'ar' ? `تم حذف المسودة ${invoice.invoice_number}.` : `Draft invoice ${invoice.invoice_number} deleted.`)
      showSuccessToast(msg)
      onAction(msg)
      onClose()
    } catch (err: any) {
      const msg = showErrorToast(err, lang === 'ar' ? 'تعذر حذف الفاتورة.' : 'Failed to delete draft invoice.')
      setIssueError(msg)
    } finally {
      setIssuing(false)
    }
  }

  const handleConfirmVoidInvoice = async () => {
    if (!invoice || issuing) return
    setIssuing(true)
    setIssueError(null)
    try {
      const voided = await performAdminVoidInvoice({
        invoiceId: invoice.id,
        role,
        status: invoice.status,
        reason: actionReason,
        voidFn: (id, r) => invoiceApi.voidInvoice(id, r),
        reloadFn: reload,
        emitFn: emitDataChanged,
      })
      setConfirmVoidOpen(false)
      setActionReason('')
      const msg = lang === 'ar' ? `تم إلغاء الفاتورة ${voided.invoice_number} وعكس أثرها.` : `Invoice ${voided.invoice_number} voided and reversed.`
      showSuccessToast(msg)
      onAction(msg)
    } catch (err: any) {
      const msg = showErrorToast(err, lang === 'ar' ? 'تعذر إلغاء الفاتورة.' : 'Failed to void invoice.')
      setIssueError(msg)
    } finally {
      setIssuing(false)
    }
  }

  return (
    <StandardModal
      isOpen
      onClose={onClose}
      kicker={lang === 'ar' ? 'تفاصيل الفاتورة' : 'INVOICE DETAIL'}
      title={invoice ? (invoice.status !== 'draft' ? `Invoice No. ${invoice.invoice_number}` : invoice.invoice_number) : (invoiceName || (lang === 'ar' ? 'الفاتورة' : 'Invoice'))}
      size="lg"
      footer={
        invoice ? (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', gap: '10px', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              {showDeleteDraftAction && !confirmDeleteOpen && (
                <button
                  type="button"
                  disabled={issuing}
                  onClick={() => {
                    setIssueError(null)
                    setConfirmOpen(false)
                    setActionReason('')
                    setConfirmDeleteOpen(true)
                  }}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid rgba(239,68,68,0.45)',
                    background: 'rgba(239,68,68,0.08)',
                    color: 'var(--rose-text, #ef4444)',
                    fontSize: '13px',
                    fontWeight: 600,
                    cursor: issuing ? 'not-allowed' : 'pointer',
                  }}
                >
                  <Trash2 size={14} />
                  {lang === 'ar' ? 'حذف المسودة' : 'Delete Draft'}
                </button>
              )}
              {showVoidAction && !confirmVoidOpen && (
                <button
                  type="button"
                  disabled={issuing}
                  onClick={() => {
                    setIssueError(null)
                    setActionReason('')
                    setConfirmVoidOpen(true)
                  }}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid rgba(239,68,68,0.45)',
                    background: 'rgba(239,68,68,0.08)',
                    color: 'var(--rose-text, #ef4444)',
                    fontSize: '13px',
                    fontWeight: 600,
                    cursor: issuing ? 'not-allowed' : 'pointer',
                  }}
                >
                  <Ban size={14} />
                  {lang === 'ar' ? 'إلغاء الفاتورة (Void)' : 'Void / Cancel Invoice'}
                </button>
              )}
              {invoice.status === 'draft' && role !== 'admin' && (
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                  <ShieldAlert size={14} />
                  {lang === 'ar'
                    ? 'إصدار الفاتورة النهائي متاح لمدير النظام (Admin) فقط.'
                    : 'Final invoice issuance is restricted to Administrators.'}
                </span>
              )}
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              {showIssueAction && !confirmOpen && (
                <Button
                  variant="primary"
                  type="button"
                  onClick={() => {
                    setIssueError(null)
                    setConfirmOpen(true)
                  }}
                  disabled={issuing}
                >
                  <CheckCircle2 size={15} data-icon="inline-start" />
                  {lang === 'ar' ? 'إصدار الفاتورة (اعتماد نهائي)' : 'Issue Invoice'}
                </Button>
              )}
              <Button variant="secondary" type="button" onClick={onClose} disabled={issuing}>
                {lang === 'ar' ? 'إغلاق' : 'Close'}
              </Button>
            </div>
          </div>
        ) : undefined
      }
    >
      {loading ? (
        <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted-text)' }}>
          {lang === 'ar' ? 'جاري التحميل...' : 'Loading invoice...'}
        </div>
      ) : !invoice ? (
        <EmptyState
          message={lang === 'ar' ? 'اختر فاتورة من القائمة لعرض تفاصيلها.' : 'Invoice not found. Select an invoice from the list to view its details.'}
        />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {issueError && (
            <div
              role="alert"
              style={{
                padding: '10px 14px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.1)',
                border: '1px solid rgba(239, 68, 68, 0.35)',
                color: 'var(--rose-text, #ef4444)',
                fontSize: '13px',
                fontWeight: 600,
              }}
            >
              {issueError}
            </div>
          )}

          {confirmOpen && showIssueAction && (
            <div
              role="alertdialog"
              aria-label="Confirm Issue Invoice"
              style={{
                padding: '14px 16px',
                borderRadius: '10px',
                background: 'rgba(245, 158, 11, 0.1)',
                border: '1px solid rgba(245, 158, 11, 0.45)',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, fontSize: '14px', color: 'var(--heading-text)' }}>
                <AlertTriangle size={16} style={{ color: '#d97706' }} />
                <span>
                  {lang === 'ar'
                    ? `تأكيد إصدار الفاتورة ${invoice.invoice_number}`
                    : `Confirm Issuing Invoice ${invoice.invoice_number}`}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: '13px', lineHeight: 1.5, color: 'var(--text-secondary)' }}>
                {lang === 'ar'
                  ? 'سيؤدي إصدار هذه الفاتورة إلى تثبيتها قانونياً ومالياً (تتحول من مسودة معلقة إلى مُصدرة)، وتُنشأ مديونية تحصيل على حساب العميل ولا يمكن تعديلها أو حذفها بعد الإصدار.'
                  : 'Issuing this invoice transitions it from Pending (draft) to Issued, makes it legally immutable, and establishes Accounts Receivable for Cash-In collections. It cannot be edited or deleted once issued.'}
              </p>
              {requiresSourceWarehouse && (
                <div style={{ display: 'grid', gap: '6px' }}>
                  <label style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--heading-text)' }}>
                    {lang === 'ar' ? 'مخزن الصرف (Source Warehouse) *' : 'Source Warehouse *'}
                  </label>
                  {warehouses.length === 0 ? (
                    <div style={{ fontSize: '12px', color: '#b91c1c' }}>
                      {lang === 'ar'
                        ? 'لا توجد مخازن نشطة مصرح بها لصرف المخزون.'
                        : 'No active authorized source warehouses are available for stock deduction.'}
                    </div>
                  ) : (
                    <select
                      value={selectedSourceWarehouseId}
                      onChange={(e) => {
                        setSelectedSourceWarehouseId(e.target.value)
                        setIssueError(null)
                      }}
                      disabled={issuing}
                      style={{
                        padding: '8px 10px',
                        borderRadius: '8px',
                        border: '1px solid var(--border-soft, #cbd5e1)',
                        background: 'var(--surface, #fff)',
                        fontSize: '13px',
                      }}
                    >
                      <option value="">
                        {lang === 'ar' ? 'اختر مخزن الصرف...' : 'Select source warehouse...'}
                      </option>
                      {warehouses.map((w) => (
                        <option key={w.id} value={w.id}>
                          {w.name} ({w.code})
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              )}
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                <Button variant="secondary" type="button" onClick={() => setConfirmOpen(false)} disabled={issuing}>
                  {lang === 'ar' ? 'تراجع' : 'Cancel'}
                </Button>
                <Button
                  variant="primary"
                  type="button"
                  onClick={handleConfirmIssue}
                  loading={issuing}
                  disabled={issuing || (requiresSourceWarehouse && !selectedSourceWarehouseId)}
                >
                  {lang === 'ar' ? 'تأكيد الإصدار النهائي' : 'Confirm Issue Invoice'}
                </Button>
              </div>
            </div>
          )}

          {confirmDeleteOpen && showDeleteDraftAction && (
            <div
              role="alertdialog"
              aria-label="Confirm Delete Draft Invoice"
              style={{
                padding: '14px 16px',
                borderRadius: '10px',
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, fontSize: '14px', color: 'var(--rose-text, #ef4444)' }}>
                <Trash2 size={16} />
                <span>
                  {lang === 'ar'
                    ? `تأكيد حذف المسودة ${invoice.invoice_number}`
                    : `Confirm Delete Draft Invoice ${invoice.invoice_number}`}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: '13px', lineHeight: 1.5, color: 'var(--text-secondary)' }}>
                {lang === 'ar'
                  ? 'سيتم حذف الفاتورة المسودة نهائياً من قاعدة البيانات وإزالة بنودها، مع الإبقاء على مستند OCR الأصلي وسجل التدقيق للمراجعة.'
                  : 'This permanently deletes the unissued draft invoice and its lines from the database, while preserving the original OCR intake document and audit trail.'}
              </p>
              <input
                type="text"
                value={actionReason}
                onChange={(e) => setActionReason(e.target.value)}
                placeholder={lang === 'ar' ? 'سبب الحذف (اختياري)...' : 'Deletion reason (optional)...'}
                style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)', color: 'var(--heading-text)', fontSize: '13px' }}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                <Button variant="secondary" type="button" onClick={() => setConfirmDeleteOpen(false)} disabled={issuing}>
                  {lang === 'ar' ? 'تراجع' : 'Cancel'}
                </Button>
                <Button variant="primary" type="button" onClick={handleConfirmDeleteDraft} loading={issuing} disabled={issuing}>
                  {lang === 'ar' ? 'تأكيد الحذف' : 'Confirm Delete Draft'}
                </Button>
              </div>
            </div>
          )}

          {confirmVoidOpen && showVoidAction && (
            <div
              role="alertdialog"
              aria-label="Confirm Void Invoice"
              style={{
                padding: '14px 16px',
                borderRadius: '10px',
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, fontSize: '14px', color: 'var(--rose-text, #ef4444)' }}>
                <Ban size={16} />
                <span>
                  {lang === 'ar'
                    ? `تأكيد إلغاء الفاتورة المُصدرة ${invoice.invoice_number}`
                    : `Confirm Void / Cancel Invoice ${invoice.invoice_number}`}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: '13px', lineHeight: 1.5, color: 'var(--text-secondary)' }}>
                {lang === 'ar'
                  ? 'سيتم إلغاء الفاتورة وتصفير المديونية المتبقية وعكس أي خصم مخزون عبر قيود عكسية ثابتة (Reversal Ledger)، مع استبعادها من التقارير النشطة وحفظ سجل التدقيق. (محظور إذا وجدت مدفوعات أو مرتجعات نشطة).'
                  : 'This voids the issued invoice, zeroes remaining receivable, and reverses any posted stock deduction via immutable reversal ledger entries while preserving audit history. Blocked if active payments, credit notes, or returns exist.'}
              </p>
              <input
                type="text"
                value={actionReason}
                onChange={(e) => setActionReason(e.target.value)}
                placeholder={lang === 'ar' ? 'سبب الإلغاء (إلزامي، 3 أحرف على الأقل)...' : 'Cancellation reason (required, min 3 chars)...'}
                style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)', color: 'var(--heading-text)', fontSize: '13px' }}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                <Button variant="secondary" type="button" onClick={() => setConfirmVoidOpen(false)} disabled={issuing}>
                  {lang === 'ar' ? 'تراجع' : 'Cancel'}
                </Button>
                <Button variant="primary" type="button" onClick={handleConfirmVoidInvoice} loading={issuing} disabled={issuing || actionReason.trim().length < 3}>
                  {lang === 'ar' ? 'تأكيد الإلغاء والعكس' : 'Confirm Void Invoice'}
                </Button>
              </div>
            </div>
          )}

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px', fontSize: '13px' }}>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'رقم الفاتورة' : 'Invoice Number'}
              </span>
              <strong>{invoice.invoice_number}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'العميل' : 'Customer'}
              </span>
              <strong>{invoice.customer_name || invoice.distributor_name || invoice.hco_name || '—'}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الحالة' : 'Status'}
              </span>
              <StatusPill status={formatInvoiceStatusLabel(invoice.status, lang)} />
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'تاريخ التوريد / الإصدار' : 'Supply / Issue Date'}
              </span>
              <strong>{formatDate(invoice.supply_date || invoice.issue_date)}</strong>
            </div>
            {(invoice.source_warehouse_name || invoice.warehouse_name) && (
              <div>
                <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                  {lang === 'ar' ? 'المخزن' : 'Warehouse'}
                </span>
                <strong>{invoice.source_warehouse_name || invoice.warehouse_name}</strong>
              </div>
            )}
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'المجموع الفرعي' : 'Subtotal'}
              </span>
              <strong>{formatCurrency(Number(invoice.subtotal || 0))}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الخصم' : 'Discount'}
              </span>
              <strong>{formatCurrency(Number(invoice.discount_amount || 0))}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الضريبة' : 'Tax'}
              </span>
              <strong>{formatCurrency(Number(invoice.tax_amount || 0))}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'الإجمالي' : 'Total'}
              </span>
              <strong>{formatCurrency(Number(invoice.total_amount || 0))}</strong>
            </div>
            <div>
              <span style={{ color: 'var(--muted-text)', display: 'block', fontSize: '11px' }}>
                {lang === 'ar' ? 'المتبقي للتحصيل' : 'Remaining'}
              </span>
              <strong>{formatCurrency(Number(invoice.remaining_receivable ?? invoice.total_amount ?? 0))}</strong>
            </div>
          </div>

          {(invoice.lines || []).length > 0 && (
            <div style={{ overflowX: 'auto', border: '1px solid var(--border-soft)', borderRadius: '8px' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
                <thead>
                  <tr style={{ background: 'var(--input-bg)', borderBottom: '1px solid var(--border-soft)' }}>
                    <th style={{ padding: '8px 10px', textAlign: 'start' }}>{lang === 'ar' ? 'الصنف' : 'Item'}</th>
                    <th style={{ padding: '8px 10px', textAlign: 'center' }}>{lang === 'ar' ? 'الكمية' : 'Qty'}</th>
                    <th style={{ padding: '8px 10px', textAlign: 'right' }}>{lang === 'ar' ? 'السعر' : 'Price'}</th>
                    <th style={{ padding: '8px 10px', textAlign: 'right' }}>{lang === 'ar' ? 'الخصم' : 'Disc.'}</th>
                    <th style={{ padding: '8px 10px', textAlign: 'right' }}>{lang === 'ar' ? 'الإجمالي' : 'Total'}</th>
                  </tr>
                </thead>
                <tbody>
                  {invoice.lines.map((ln) => (
                    <tr key={ln.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                      <td style={{ padding: '8px 10px', fontWeight: 600 }}>{ln.product_name || '—'}</td>
                      <td style={{ padding: '8px 10px', textAlign: 'center' }}>{ln.invoiced_package_quantity}</td>
                      <td style={{ padding: '8px 10px', textAlign: 'right' }}>{formatCurrency(Number(ln.unit_price || 0))}</td>
                      <td style={{ padding: '8px 10px', textAlign: 'right' }}>{formatCurrency(Number(ln.line_discount || 0))}</td>
                      <td style={{ padding: '8px 10px', textAlign: 'right', fontWeight: 700 }}>{formatCurrency(Number(ln.line_total || 0))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </StandardModal>
  )
}
