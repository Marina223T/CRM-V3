import { useEffect, useState } from 'react'
import {
  FileText,
  Upload,
  Send,
  RefreshCw,
  CheckCircle,
  XCircle,
  Clock,
  Sparkles,
  AlertTriangle,
  Trash2,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import { ocrApi, type InvoiceDocumentRecord } from '@/lib/ocr/ocr-service'
import { TelegramLinkModal } from './TelegramLinkModal'
import { OcrDocumentReviewDrawer } from './OcrDocumentReviewDrawer'

const OCR_POLL_MAX_DURATION_MS = 100_000 // > 2 * backend OCR_TIMEOUT_SECONDS (45s)

interface OcrDocumentInboxProps {
  onOpenUpload: () => void
  role?: string
  focusDocumentId?: string | null
  onFocusHandled?: () => void
}

function StatusIcon({ status }: { status: string }) {
  if (status === 'approved') return <CheckCircle size={14} style={{ color: 'var(--emerald, #10b981)' }} />
  if (status === 'rejected') return <XCircle size={14} style={{ color: 'var(--rose-text, #ef4444)' }} />
  if (status === 'needs_review' || status === 'extracted') return <Sparkles size={14} style={{ color: 'var(--amber, #f59e0b)' }} />
  if (status === 'failed') return <AlertTriangle size={14} style={{ color: 'var(--rose-text, #ef4444)' }} />
  return <Clock size={14} style={{ color: 'var(--muted-text)' }} />
}

export function OcrDocumentInbox({ onOpenUpload, role = 'admin', focusDocumentId, onFocusHandled }: OcrDocumentInboxProps) {
  const { lang } = useT()

  const [documents, setDocuments] = useState<InvoiceDocumentRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [pollTimedOut, setPollTimedOut] = useState(false)

  const [statusFilter, setStatusFilter] = useState('all')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [searchQuery, setSearchQuery] = useState('')

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null)
  const [reviewDrawerOpen, setReviewDrawerOpen] = useState(false)
  const [telegramModalOpen, setTelegramModalOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<InvoiceDocumentRecord | null>(null)
  const [deleteReason, setDeleteReason] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [actionNotice, setActionNotice] = useState<string | null>(null)

  const canReview = role === 'admin' || role === 'business_unit_manager' || role === 'first_line_manager'

  const loadDocuments = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await ocrApi.getDocuments({
        status: statusFilter,
        source: sourceFilter,
        search: searchQuery,
      })
      setDocuments(res)
    } catch (err: any) {
      setError(err.message || 'Failed to load documents.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadDocuments()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, sourceFilter])

  useEffect(() => {
    if (!focusDocumentId) return
    setSelectedDocId(focusDocumentId)
    setReviewDrawerOpen(true)
    loadDocuments()
    onFocusHandled?.()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusDocumentId])

  useEffect(() => {
    const hasPending = documents.some((d) => d.status === 'queued' || d.status === 'processing')
    if (!hasPending) {
      setPollTimedOut(false)
      return
    }
    const startedAt = Date.now()
    const maxDurationMs = OCR_POLL_MAX_DURATION_MS
    let attempt = 0
    let timeoutId: ReturnType<typeof setTimeout> | null = null
    let cancelled = false

    const scheduleNext = () => {
      if (cancelled) return
      const delay = Math.min(5000, 3000 + attempt * 1000)
      timeoutId = setTimeout(async () => {
        if (cancelled) return
        if (typeof document !== 'undefined' && document.hidden) {
          scheduleNext()
          return
        }
        if (Date.now() - startedAt >= maxDurationMs) {
          setPollTimedOut(true)
          return
        }
        attempt += 1
        await loadDocuments()
        scheduleNext()
      }, delay)
    }

    scheduleNext()
    return () => {
      cancelled = true
      if (timeoutId) clearTimeout(timeoutId)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documents])

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    loadDocuments()
  }

  const handleRowClick = (docId: string) => {
    setSelectedDocId(docId)
    setReviewDrawerOpen(true)
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    setError(null)
    setActionNotice(null)
    try {
      const res = await ocrApi.deleteDocument(deleteTarget.id, deleteReason.trim() || undefined)
      setActionNotice(res.message || `Deleted ${deleteTarget.document_number}.`)
      setDeleteTarget(null)
      setDeleteReason('')
      if (selectedDocId === deleteTarget.id) {
        setReviewDrawerOpen(false)
        setSelectedDocId(null)
      }
      await loadDocuments()
    } catch (err: any) {
      setError(err?.message || 'Failed to delete document.')
    } finally {
      setDeleting(false)
    }
  }

  // Summary counts
  const pendingCount = documents.filter((d) => d.status === 'needs_review' || d.status === 'extracted').length
  const approvedCount = documents.filter((d) => d.status === 'approved').length
  const rejectedCount = documents.filter((d) => d.status === 'rejected').length

  const inputStyle: React.CSSProperties = {
    padding: '10px 14px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft)',
    background: 'var(--surface-raised)',
    color: 'var(--heading-text)',
    fontSize: '14px',
    minHeight: '40px',
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Top Action Bar */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
        <div>
          <h2 style={{ fontSize: '17px', fontWeight: 700, color: 'var(--heading-text)', margin: 0 }}>
            {lang === 'ar' ? 'وارد الفواتير المستخرجة (OCR)' : 'OCR Invoice Intake & Review'}
          </h2>
          <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: '4px 0 0' }}>
            {lang === 'ar'
              ? 'مستندات الفواتير المرفوعة عبر الموقع أو تيليجرام للمراجعة والاعتماد البشري.'
              : 'Invoice documents submitted via website or Telegram bot awaiting human verification.'}
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Button variant="secondary" onClick={() => setTelegramModalOpen(true)}>
            <Send size={14} data-icon="inline-start" />
            {lang === 'ar' ? 'ربط تيليجرام' : 'Link Telegram'}
          </Button>
          <Button variant="primary" onClick={onOpenUpload}>
            <Upload size={14} data-icon="inline-start" />
            {lang === 'ar' ? 'رفع مستند' : 'Upload Document'}
          </Button>
        </div>
      </div>

      {/* Metric Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '12px' }}>
        <div className="panel" style={{ padding: '16px' }}>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', textTransform: 'uppercase', display: 'block', marginBottom: '6px' }}>
            {lang === 'ar' ? 'إجمالي المستندات' : 'Total Intake'}
          </span>
          <span style={{ fontSize: '24px', fontWeight: 700, color: 'var(--heading-text)' }}>{documents.length}</span>
        </div>

        <div className="panel" style={{ padding: '16px', borderColor: 'var(--amber, #f59e0b)' }}>
          <span style={{ fontSize: '11px', color: 'var(--amber-text, #f59e0b)', textTransform: 'uppercase', display: 'block', marginBottom: '6px' }}>
            {lang === 'ar' ? 'بانتظار المراجعة' : 'Needs Review'}
          </span>
          <span style={{ fontSize: '24px', fontWeight: 700, color: 'var(--amber-text, #f59e0b)' }}>{pendingCount}</span>
        </div>

        <div className="panel" style={{ padding: '16px', borderColor: 'var(--green-text, #10b981)' }}>
          <span style={{ fontSize: '11px', color: 'var(--green-text, #10b981)', textTransform: 'uppercase', display: 'block', marginBottom: '6px' }}>
            {lang === 'ar' ? 'معتمدة' : 'Approved'}
          </span>
          <span style={{ fontSize: '24px', fontWeight: 700, color: 'var(--green-text, #10b981)' }}>{approvedCount}</span>
        </div>

        <div className="panel" style={{ padding: '16px', borderColor: 'var(--rose-text, #ef4444)' }}>
          <span style={{ fontSize: '11px', color: 'var(--rose-text, #ef4444)', textTransform: 'uppercase', display: 'block', marginBottom: '6px' }}>
            {lang === 'ar' ? 'مرفوضة' : 'Rejected'}
          </span>
          <span style={{ fontSize: '24px', fontWeight: 700, color: 'var(--rose-text, #ef4444)' }}>{rejectedCount}</span>
        </div>
      </div>

      {/* Filter and Search Bar */}
      <div
        className="panel"
        style={{ padding: '12px 16px', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '10px' }}
      >
        <form
          onSubmit={handleSearchSubmit}
          style={{ flex: 1, minWidth: '180px', display: 'flex', gap: '6px' }}
        >
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={lang === 'ar' ? 'بحث برقم المستند أو الفاتورة أو البائع...' : 'Search document #, invoice #, seller...'}
            style={{ ...inputStyle, flex: 1 }}
          />
          <Button variant="secondary" type="submit">
            {lang === 'ar' ? 'بحث' : 'Search'}
          </Button>
        </form>

        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={inputStyle}>
          <option value="all">{lang === 'ar' ? 'جميع الحالات' : 'All Statuses'}</option>
          <option value="needs_review">{lang === 'ar' ? 'بانتظار المراجعة' : 'Needs Review'}</option>
          <option value="approved">{lang === 'ar' ? 'معتمدة' : 'Approved'}</option>
          <option value="rejected">{lang === 'ar' ? 'مرفوضة' : 'Rejected'}</option>
          <option value="failed">{lang === 'ar' ? 'فشلت' : 'Failed'}</option>
        </select>

        <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} style={inputStyle}>
          <option value="all">{lang === 'ar' ? 'جميع المصادر' : 'All Sources'}</option>
          <option value="website">{lang === 'ar' ? 'الموقع' : 'Website'}</option>
          <option value="telegram">{lang === 'ar' ? 'تيليجرام' : 'Telegram'}</option>
        </select>

        <Button variant="secondary" onClick={loadDocuments} disabled={loading} title="Refresh">
          <RefreshCw size={14} style={loading ? { animation: 'spin 1s linear infinite' } : undefined} />
        </Button>
      </div>

      {/* Action Success Notice */}
      {actionNotice && (
        <div
          style={{
            padding: '12px 16px',
            background: 'rgba(16,185,129,0.1)',
            border: '1px solid var(--emerald, #10b981)',
            borderRadius: '10px',
            color: 'var(--emerald, #10b981)',
            fontSize: '14px',
            fontWeight: 600,
          }}
        >
          {actionNotice}
        </div>
      )}

      {/* Error */}
      {error && (
        <div
          style={{
            padding: '14px 18px',
            background: 'rgba(239,68,68,0.08)',
            border: '1px solid var(--rose-text, #ef4444)',
            borderRadius: '10px',
            color: 'var(--rose-text, #ef4444)',
            fontSize: '13px',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
          }}
        >
          <AlertTriangle size={16} />
          {error}
        </div>
      )}

      {/* Documents Table */}
      <div
        className="panel"
        style={{ padding: 0, overflow: 'hidden' }}
      >
        {loading ? (
          <div style={{ padding: '48px', textAlign: 'center', color: 'var(--muted-text)' }}>
            <RefreshCw size={24} style={{ animation: 'spin 1s linear infinite', margin: '0 auto 12px', display: 'block' }} />
            {lang === 'ar' ? 'جاري التحميل...' : 'Loading documents...'}
          </div>
        ) : documents.length === 0 ? (
          <div style={{ padding: '48px' }}>
            <EmptyState message={lang === 'ar' ? 'لا توجد مستندات مطابقة.' : 'No intake documents found.'} />
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '14px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-soft)', background: 'var(--input-bg)' }}>
                  {[
                    lang === 'ar' ? 'رقم المستند' : 'Document #',
                    lang === 'ar' ? 'رقم الطلب' : 'Order #',
                    lang === 'ar' ? 'شركة التوريد' : 'Supplier',
                    lang === 'ar' ? 'العميل' : 'Customer',
                    lang === 'ar' ? 'الإجمالي' : 'Total',
                    lang === 'ar' ? 'المصدر' : 'Source',
                    lang === 'ar' ? 'الحالة' : 'Status',
                    lang === 'ar' ? 'المراجعة' : 'Review',
                    lang === 'ar' ? 'التاريخ' : 'Date',
                    lang === 'ar' ? 'إجراء' : 'Actions',
                  ].map((h) => (
                    <th
                      key={h}
                      style={{
                        padding: '12px 16px',
                        textAlign: 'start',
                        fontSize: '12px',
                        fontWeight: 700,
                        color: 'var(--muted-text)',
                        textTransform: 'uppercase',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => {
                  const needsCheck =
                    doc.status === 'needs_review' ||
                    doc.status === 'extracted' ||
                    (doc.overall_confidence !== null && Number(doc.overall_confidence) < 70) ||
                    doc.validation_warnings.length > 0 ||
                    doc.validation_errors.length > 0
                  const canDeleteDoc = doc.status !== 'approved' && doc.status !== 'processing'
                  return (
                  <tr
                    key={doc.id}
                    onClick={() => handleRowClick(doc.id)}
                    style={{
                      borderBottom: '1px solid var(--border-soft)',
                      cursor: 'pointer',
                      transition: 'background 0.12s ease',
                    }}
                    onMouseEnter={(e) => ((e.currentTarget as HTMLTableRowElement).style.background = 'rgba(63, 101, 147, 0.06)')}
                    onMouseLeave={(e) => ((e.currentTarget as HTMLTableRowElement).style.background = '')}
                  >
                    <td style={{ padding: '14px 16px', fontFamily: 'monospace', fontWeight: 600, color: 'var(--link-text)', whiteSpace: 'nowrap' }}>
                      {doc.document_number}
                    </td>
                    <td style={{ padding: '14px 16px', fontWeight: 600, color: (doc.order_number || doc.extracted_invoice_number) ? 'var(--heading-text)' : '#d97706' }}>
                      {doc.order_number || doc.extracted_invoice_number || doc.purchase_order_ref || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                    </td>
                    <td style={{ padding: '14px 16px', color: 'var(--heading-text)', fontWeight: 600, whiteSpace: 'nowrap' }}>
                      {doc.supplier_name || 'Navigen Pharm'}
                    </td>
                    <td style={{ padding: '14px 16px', color: (doc.distributor_name || doc.customer_name || doc.buyer_name) ? 'var(--heading-text)' : '#d97706', maxWidth: '220px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {doc.distributor_name || doc.customer_name || doc.buyer_name || (lang === 'ar' ? 'غير مطابق' : 'Unmatched')}
                    </td>
                    <td style={{ padding: '14px 16px', fontWeight: 700, color: 'var(--heading-text)', textAlign: 'end', whiteSpace: 'nowrap' }}>
                      {doc.total_amount ? formatCurrency(doc.total_amount) : '—'}
                    </td>
                    <td style={{ padding: '14px 16px' }}>
                      <span
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '4px',
                          padding: '3px 9px',
                          borderRadius: '4px',
                          fontSize: '12px',
                          fontWeight: 600,
                          background: doc.source === 'telegram' ? 'rgba(59,130,246,0.14)' : 'var(--input-bg)',
                          border: doc.source === 'telegram' ? '1px solid rgba(59,130,246,0.28)' : '1px solid var(--border-subtle)',
                          color: doc.source === 'telegram' ? 'var(--sky, #3b82f6)' : 'var(--text-secondary)',
                        }}
                      >
                        {doc.source === 'telegram' ? <Send size={12} /> : <Upload size={12} />}
                        {doc.source.toUpperCase()}
                      </span>
                    </td>
                    <td style={{ padding: '14px 16px' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
                        <StatusIcon status={doc.status} />
                        <StatusPill status={doc.status} />
                      </span>
                    </td>
                    <td style={{ padding: '14px 16px', fontWeight: 600, whiteSpace: 'nowrap' }}>
                      {doc.status === 'approved' ? (
                        <span style={{ color: 'var(--emerald, #10b981)', fontSize: '13px' }}>
                          {lang === 'ar' ? 'موثق' : 'Verified'}
                        </span>
                      ) : doc.status === 'failed' || doc.status === 'rejected' ? (
                        <span style={{ color: 'var(--rose-text, #ef4444)', fontSize: '13px' }}>
                          {lang === 'ar' ? 'يتطلب إجراء' : 'Needs review'}
                        </span>
                      ) : (
                        <span style={{ color: needsCheck ? '#d97706' : 'var(--emerald, #10b981)', fontSize: '13px' }}>
                          {needsCheck
                            ? (lang === 'ar' ? 'يحتاج مراجعة' : 'Needs review')
                            : (lang === 'ar' ? 'جاهز للمراجعة' : 'Ready')}
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '14px 16px', color: 'var(--muted-text)', fontSize: '13px', whiteSpace: 'nowrap' }}>
                      {formatDate(doc.created_at)}
                    </td>
                    <td style={{ padding: '14px 16px' }}>
                      {canDeleteDoc ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            setDeleteTarget(doc)
                            setDeleteReason('')
                          }}
                          title={lang === 'ar' ? 'حذف المستند' : 'Delete document'}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '4px',
                            padding: '6px 10px',
                            borderRadius: '6px',
                            border: '1px solid rgba(239,68,68,0.35)',
                            background: 'rgba(239,68,68,0.08)',
                            color: 'var(--rose-text, #ef4444)',
                            fontSize: '13px',
                            fontWeight: 600,
                            cursor: 'pointer',
                          }}
                        >
                          <Trash2 size={13} />
                          {lang === 'ar' ? 'حذف' : 'Delete'}
                        </button>
                      ) : (
                        <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                          {lang === 'ar' ? 'محمي' : 'Protected'}
                        </span>
                      )}
                    </td>
                  </tr>
                )})}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Review Drawer Modal */}
      <OcrDocumentReviewDrawer
        documentId={selectedDocId}
        isOpen={reviewDrawerOpen}
        onClose={() => setReviewDrawerOpen(false)}
        onUpdated={loadDocuments}
        canReview={canReview}
      />

      {/* Telegram Linking Modal */}
      <TelegramLinkModal
        isOpen={telegramModalOpen}
        onClose={() => setTelegramModalOpen(false)}
      />

      {/* Delete Confirmation Modal (Non-Dismissible) */}
      <StandardModal
        isOpen={Boolean(deleteTarget)}
        onClose={() => { if (!deleting) { setDeleteTarget(null); setDeleteReason('') } }}
        title={lang === 'ar' ? 'تأكيد حذف المستند' : 'Confirm Document Deletion'}
        kicker={deleteTarget?.document_number || ''}
        size="sm"
        closeOnBackdrop={false}
        closeOnEscape={false}
        closeDisabled={deleting}
        footer={
          <>
            <Button
              variant="secondary"
              type="button"
              onClick={() => { setDeleteTarget(null); setDeleteReason('') }}
              disabled={deleting}
            >
              {lang === 'ar' ? 'إلغاء' : 'Cancel'}
            </Button>
            <Button
              variant="primary"
              type="button"
              onClick={handleConfirmDelete}
              loading={deleting}
              disabled={deleting}
            >
              <Trash2 size={14} data-icon="inline-start" />
              {lang === 'ar' ? 'تأكيد الحذف' : 'Confirm Delete'}
            </Button>
          </>
        }
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', fontSize: '14px' }}>
          <p style={{ margin: 0, color: 'var(--heading-text)', lineHeight: 1.5 }}>
            {lang === 'ar'
              ? `هل أنت متأكد من حذف المستند ${deleteTarget?.document_number}؟ سيتم الاحتفاظ بسجل التدقيق وحذف المستند غير المعتمد فقط.`
              : `Are you sure you want to permanently delete ${deleteTarget?.document_number}${deleteTarget?.extracted_invoice_number ? ` (Invoice #${deleteTarget.extracted_invoice_number})` : ''}? Audit history will be preserved, and approved financial invoices remain unaffected.`}
          </p>
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px', color: 'var(--heading-text)' }}>
              {lang === 'ar' ? 'سبب الحذف (اختياري):' : 'Deletion Reason (optional):'}
            </label>
            <input
              type="text"
              value={deleteReason}
              onChange={(e) => setDeleteReason(e.target.value)}
              placeholder={lang === 'ar' ? 'مثال: صورة غير صالحة أو مكررة' : 'e.g. Unreadable scan or duplicate draft'}
              style={{ ...inputStyle, width: '100%', boxSizing: 'border-box' }}
            />
          </div>
        </div>
      </StandardModal>
    </div>
  )
}
