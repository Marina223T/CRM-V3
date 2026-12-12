import React, { useState, useEffect, useRef } from 'react'
import {
  FileText,
  CheckCircle,
  XCircle,
  RefreshCw,
  AlertTriangle,
  Clock,
  Edit2,
  Save,
  Check,
  Sparkles,
  X,
  Plus,
  Trash2,
} from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import { ocrApi, type InvoiceDocumentRecord, type InvoiceDocumentLineRecord } from '@/lib/ocr/ocr-service'
import {
  formatOcrErrorMessage,
  formatValidationMessageForDisplay,
  getDocExtraFieldEntries,
  formatLineSummaryBadge,
} from '@/lib/ocr/ocr-review-view'

const _cropImageCache = new Map<string, HTMLImageElement>()

function BboxCrop({
  imageUrl,
  bbox,
  maxHeight = 28,
  title,
}: {
  imageUrl: string
  bbox: number[]
  maxHeight?: number
  title?: string
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  useEffect(() => {
    if (!imageUrl || bbox.length !== 4) return
    let cancelled = false
    const draw = (img: HTMLImageElement) => {
      if (cancelled || !canvasRef.current || !img.naturalWidth) return
      const [x0, y0, x1, y1] = bbox
      const pad = 4
      const sx = Math.max(0, x0 - pad)
      const sy = Math.max(0, y0 - pad)
      const sw = Math.max(8, Math.min(img.naturalWidth - sx, x1 - x0 + pad * 2))
      const sh = Math.max(8, Math.min(img.naturalHeight - sy, y1 - y0 + pad * 2))
      const scale = maxHeight / sh
      const dw = Math.max(24, Math.min(680, Math.round(sw * scale)))
      const dh = Math.round(maxHeight)
      const canvas = canvasRef.current
      canvas.width = dw
      canvas.height = dh
      const ctx = canvas.getContext('2d')
      if (ctx) ctx.drawImage(img, sx, sy, sw, sh, 0, 0, dw, dh)
    }
    const cached = _cropImageCache.get(imageUrl)
    if (cached && cached.complete && cached.naturalWidth > 0) {
      draw(cached)
    } else {
      const img = cached || new Image()
      img.crossOrigin = 'anonymous'
      img.onload = () => draw(img)
      if (!cached) {
        img.src = imageUrl
        _cropImageCache.set(imageUrl, img)
      }
    }
    return () => {
      cancelled = true
    }
  }, [imageUrl, bbox, maxHeight])

  return (
    <canvas
      ref={canvasRef}
      title={title}
      style={{
        display: 'block',
        maxWidth: '100%',
        height: `${maxHeight}px`,
        borderRadius: '4px',
        border: '1px solid var(--border-soft)',
        background: '#fff',
      }}
    />
  )
}

interface OcrDocumentReviewDrawerProps {
  documentId: string | null
  isOpen?: boolean
  onClose: () => void
  onUpdated: () => void
  canReview?: boolean
  initialDoc?: InvoiceDocumentRecord | null
}

const fieldStyle: React.CSSProperties = {
  padding: '10px 12px',
  borderRadius: '8px',
  border: '1px solid var(--border-soft)',
  background: 'var(--surface-raised)',
  color: 'var(--heading-text)',
  fontSize: '14px',
  minHeight: '40px',
  width: '100%',
  boxSizing: 'border-box',
}

export function OcrDocumentReviewDrawer({
  documentId,
  isOpen = true,
  onClose,
  onUpdated,
  canReview = true,
  initialDoc = null,
}: OcrDocumentReviewDrawerProps) {
  const { lang } = useT()

  const [doc, setDoc] = useState<InvoiceDocumentRecord | null>(initialDoc)
  const [loading, setLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [activeTab, setActiveTab] = useState<'fields' | 'preview' | 'logs'>('fields')

  // Rejection
  const [rejecting, setRejecting] = useState(false)
  const [rejectionReason, setRejectionReason] = useState('')

  // Lookups for real DB Employees & Customers (Distributors / Warehouses / HCOs)
  const [employees, setEmployees] = useState<Array<{ id: string; full_name: string; role: string; phone?: string | null }>>([])
  const [distributors, setDistributors] = useState<Array<{ id: string; name: string; name_ar?: string | null; code?: string | null }>>([])
  const [warehouses, setWarehouses] = useState<Array<{ id: string; distributor_id: string; warehouse_name: string; warehouse_code?: string | null }>>([])
  const [hcos, setHcos] = useState<Array<{ id: string; name: string; name_ar?: string | null }>>([])

  // Draft invoice conversion
  const [converting, setConverting] = useState(false)
  const [distributorId, setDistributorId] = useState('')
  const [orderId, setOrderId] = useState('')

  // Editing
  const [isEditing, setIsEditing] = useState(false)
  const [editedHeader, setEditedHeader] = useState<Record<string, any>>({})
  const [editedLines, setEditedLines] = useState<InvoiceDocumentLineRecord[]>([])
  const [deletedLineIds, setDeletedLineIds] = useState<string[]>([])
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false)
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [deleteReason, setDeleteReason] = useState('')
  const [confirmGeminiOpen, setConfirmGeminiOpen] = useState(false)
  const [geminiLoading, setGeminiLoading] = useState(false)
  const [geminiError, setGeminiError] = useState<string | null>(null)
  const [paddleLoading, setPaddleLoading] = useState(false)
  const [paddleError, setPaddleError] = useState<string | null>(null)

  const handleReprocessPaddle = async () => {
    if (!doc) return
    setPaddleLoading(true)
    setPaddleError(null)
    try {
      const updated = await ocrApi.reprocessPaddleTest(doc.id, lang === 'ar' ? 'ar' : 'en')
      setDoc(updated)
      onUpdated()
    } catch (err: any) {
      setPaddleError(err?.message || 'PaddleOCR test failed.')
    } finally {
      setPaddleLoading(false)
    }
  }

  const handleCompareWithGemini = async () => {
    if (!doc) return
    setGeminiLoading(true)
    setGeminiError(null)
    try {
      const updated = await ocrApi.reprocessHybrid(doc.id, true)
      setDoc(updated)
      setConfirmGeminiOpen(false)
      onUpdated()
    } catch (err: any) {
      setGeminiError(err?.message || 'Hybrid OCR failed.')
    } finally {
      setGeminiLoading(false)
    }
  }
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  const loadLookups = async () => {
    try {
      const [emps, custs] = await Promise.all([ocrApi.listEmployees(), ocrApi.listCustomers()])
      setEmployees(emps || [])
      setDistributors(custs?.distributors || [])
      setWarehouses(custs?.warehouses || [])
      setHcos(custs?.hcos || [])
    } catch {
      // Non-fatal lookup fallback
    }
  }

  const loadDocument = async (id: string) => {
    setLoading(true)
    setError(null)
    try {
      const res = await ocrApi.getDocumentDetails(id)
      setDoc(res)
      if (!isEditing) {
        setEditedHeader({
          order_number: res.order_number || res.extracted_invoice_number || res.purchase_order_ref || '',
          supplier_name: 'Navigen Pharm',
          supply_date: res.supply_date || res.extracted_invoice_date || '',
          employee_id: res.employee_id || '',
          employee_name: res.employee_name || res.extra_fields?.employee_name || '',
          whatsapp: res.whatsapp || '',
          customer_name: res.customer_name || res.buyer_name || '',
          distributor_id: res.distributor_id || '',
          distributor_warehouse_id: res.distributor_warehouse_id || '',
          hco_id: res.hco_id || '',
          previous_account_balance: res.previous_account_balance ?? res.extra_fields?.previous_balance ?? '',
          current_account_balance: res.current_account_balance ?? res.extra_fields?.current_balance ?? '',
          total_amount: res.total_amount ?? '',
          currency: res.currency || 'EGP',
        })
        setEditedLines(res.lines || [])
        setDeletedLineIds([])
      }
      if (res.distributor_id) {
        setDistributorId(res.distributor_id)
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load document details.')
    } finally {
      setLoading(false)
    }
  }

  const requestClose = () => {
    if (actionLoading) return
    if (isEditing) {
      setConfirmDiscardOpen(true)
      return
    }
    setConfirmDiscardOpen(false)
    onClose()
  }

  useEffect(() => {
    if (isOpen && documentId) {
      loadDocument(documentId)
      loadLookups()
      setIsEditing(false)
      setRejecting(false)
      setConverting(false)
      setConfirmDiscardOpen(false)
      setConfirmDeleteOpen(false)
      setDeleteReason('')
      setActionMessage(null)
      setActiveTab('fields')
    } else {
      setDoc(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, documentId])

  useEffect(() => {
    if (!isOpen || !doc || (doc.status !== 'queued' && doc.status !== 'processing')) return
    const timer = setInterval(() => {
      loadDocument(doc.id)
    }, 2500)
    return () => clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, doc?.id, doc?.status])

  const handleApprove = async () => {
    if (!doc) return
    setActionLoading(true)
    try {
      await ocrApi.reviewDocument(doc.id, 'approve')
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      alert(err.message || 'Approval failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleReject = async () => {
    if (!doc) return
    if (!rejectionReason.trim()) {
      alert(lang === 'ar' ? 'يرجى كتابة سبب الرفض.' : 'Please enter a rejection reason.')
      return
    }
    setActionLoading(true)
    try {
      await ocrApi.reviewDocument(doc.id, 'reject', undefined, rejectionReason)
      setRejecting(false)
      setRejectionReason('')
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      alert(err.message || 'Rejection failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleRetry = async () => {
    if (!doc) return
    setActionLoading(true)
    try {
      await ocrApi.reviewDocument(doc.id, 'retry')
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      alert(err.message || 'Retry failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleDeleteDocument = async () => {
    if (!doc) return
    setActionLoading(true)
    setError(null)
    try {
      await ocrApi.deleteDocument(doc.id, deleteReason.trim() || undefined)
      setConfirmDeleteOpen(false)
      setDeleteReason('')
      setIsEditing(false)
      onUpdated()
      onClose()
    } catch (err: any) {
      setActionMessage(err?.message || 'Deletion failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSaveCorrections = async () => {
    if (!doc) return
    setActionLoading(true)
    try {
      const sanitizedHeader: Record<string, any> = {
        order_number: editedHeader.order_number || null,
        supply_date: editedHeader.supply_date || null,
        employee_id: editedHeader.employee_id || null,
        employee_name: editedHeader.employee_name || null,
        whatsapp: editedHeader.whatsapp || null,
        customer_name: editedHeader.customer_name || null,
        distributor_id: editedHeader.distributor_id || null,
        distributor_warehouse_id: editedHeader.distributor_warehouse_id || null,
        hco_id: editedHeader.hco_id || null,
        previous_account_balance:
          editedHeader.previous_account_balance === '' ? null : editedHeader.previous_account_balance,
        current_account_balance:
          editedHeader.current_account_balance === '' ? null : editedHeader.current_account_balance,
        total_amount: editedHeader.total_amount === '' ? null : editedHeader.total_amount,
        currency: editedHeader.currency || 'EGP',
      }
      const linePayload = [
        ...editedLines.map((l) => ({
          id: l.id && !String(l.id).startsWith('new-') ? l.id : undefined,
          product_name: l.product_name ?? l.description ?? '',
          description: l.product_name ?? l.description ?? '',
          quantity: l.quantity,
          unit_price: l.unit_price,
          discount_value: l.discount_value ?? l.discount ?? 0,
          discount_type: l.discount_type || null,
          line_total: l.line_total,
          batch_number: l.batch_number || null,
          expiry_date: l.expiry_date || null,
          location: l.location || null,
        })),
        ...deletedLineIds.map((delId) => ({ id: delId, _delete: true })),
      ]
      await ocrApi.reviewDocument(doc.id, 'correct', { ...sanitizedHeader, lines: linePayload })
      setIsEditing(false)
      setDeletedLineIds([])
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      alert(err.message || 'Failed to save corrections.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleCreateDraft = async () => {
    if (!doc) return
    const targetDist = distributorId.trim() || doc.distributor_id || ''
    if (!targetDist) {
      alert(lang === 'ar' ? 'يرجى تحديد حساب العميل / الموزع قبل إنشاء مسودة الفاتورة.' : 'Please select a Customer / Distributor account before creating the draft invoice.')
      return
    }
    setActionLoading(true)
    try {
      const res = await ocrApi.createDraftInvoice(
        doc.id,
        targetDist,
        orderId.trim() || null,
        doc.hco_id || null,
        doc.distributor_warehouse_id || null
      )
      setActionMessage(res.message)
      setConverting(false)
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      alert(err.message || 'Draft creation failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const tabButtonStyle = (active: boolean): React.CSSProperties => ({
    padding: '10px 16px',
    background: 'none',
    border: 'none',
    borderBottom: active ? '2px solid var(--sky, #3F6593)' : '2px solid transparent',
    color: active ? 'var(--heading-text)' : 'var(--muted-text)',
    fontWeight: active ? 700 : 500,
    fontSize: '12px',
    cursor: 'pointer',
    whiteSpace: 'nowrap',
    transition: 'all 0.15s ease',
  })

  const panelCardStyle: React.CSSProperties = {
    padding: '12px 14px',
    background: 'var(--surface)',
    border: '1px solid var(--border-soft)',
    borderRadius: '8px',
  }

  return (
    <>
    <StandardModal
      isOpen={isOpen}
      onClose={requestClose}
      kicker="OCR Invoice Review"
      title={doc ? `${doc.document_number} — ${doc.status.toUpperCase()}` : 'OCR Document Review'}
      size="xl"
      closeDisabled={actionLoading}
      closeOnBackdrop={false}
      closeOnEscape={false}
      footer={
        doc && !loading && !error ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: '10px', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <Button variant="secondary" type="button" onClick={handleRetry} disabled={actionLoading}>
                <RefreshCw size={14} data-icon="inline-start" />
                {lang === 'ar' ? 'إعادة OCR' : 'Retry OCR'}
              </Button>
              {doc.status !== 'approved' && doc.status !== 'processing' && (
                <button
                  type="button"
                  onClick={() => setConfirmDeleteOpen(true)}
                  disabled={actionLoading}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 14px',
                    borderRadius: '8px',
                    border: '1px solid rgba(239,68,68,0.45)',
                    background: 'rgba(239,68,68,0.08)',
                    color: 'var(--rose-text, #ef4444)',
                    fontWeight: 600,
                    fontSize: '14px',
                    cursor: actionLoading ? 'not-allowed' : 'pointer',
                  }}
                >
                  <Trash2 size={14} />
                  {lang === 'ar' ? 'حذف المستند' : 'Delete Document'}
                </button>
              )}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              {canReview && doc.status === 'needs_review' && (
                <>
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={handleReprocessPaddle}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                    loading={paddleLoading}
                  >
                    <RefreshCw size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'إعادة المعالجة بـ PaddleOCR (تجريبي)' : 'Reprocess with PaddleOCR (Test)'}
                  </Button>
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      setGeminiError(null)
                      setConfirmGeminiOpen(true)
                    }}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                  >
                    <Sparkles size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'مقارنة مع Gemini' : 'Compare with Gemini'}
                  </Button>
                  <button
                    type="button"
                    onClick={() => setRejecting(true)}
                    disabled={actionLoading || rejecting}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                      padding: '8px 14px',
                      borderRadius: '8px',
                      border: '1px solid var(--rose-text, #ef4444)',
                      background: 'rgba(239,68,68,0.08)',
                      color: 'var(--rose-text, #ef4444)',
                      fontWeight: 600,
                      fontSize: '13px',
                      cursor: actionLoading || rejecting ? 'not-allowed' : 'pointer',
                      opacity: actionLoading || rejecting ? 0.5 : 1,
                    }}
                  >
                    <XCircle size={14} />
                    {lang === 'ar' ? 'رفض' : 'Reject'}
                  </button>
                  <Button
                    variant="primary"
                    type="button"
                    onClick={handleApprove}
                    disabled={
                      actionLoading ||
                      isEditing ||
                      !doc.distributor_id ||
                      doc.total_amount == null ||
                      doc.validation_errors.length > 0 ||
                      editedLines.some((l) => l.quantity == null || l.unit_price == null || l.line_total == null)
                    }
                    loading={actionLoading}
                  >
                    <CheckCircle size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'اعتماد الاستخراج' : 'Approve Extraction'}
                  </Button>
                </>
              )}

              {canReview && doc.status === 'approved' && !doc.created_draft_invoice_id && (
                <Button variant="primary" type="button" onClick={() => setConverting(true)} disabled={actionLoading || converting}>
                  <FileText size={14} data-icon="inline-start" />
                  {lang === 'ar' ? 'إنشاء مسودة فاتورة' : 'Create Draft Invoice'}
                </Button>
              )}

              <Button variant="secondary" type="button" onClick={requestClose}>
                <X size={14} data-icon="inline-start" />
                {lang === 'ar' ? 'إغلاق' : 'Close'}
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="secondary" type="button" onClick={requestClose}>
            {lang === 'ar' ? 'إغلاق' : 'Close'}
          </Button>
        )
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column' }}>
        {confirmDeleteOpen && doc && (
          <div
            role="alertdialog"
            style={{
              padding: '14px 16px',
              marginBottom: '12px',
              background: 'rgba(239,68,68,0.08)',
              border: '1px solid rgba(239,68,68,0.4)',
              borderRadius: '8px',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
              fontSize: '14px',
            }}
          >
            <div style={{ fontWeight: 700, color: 'var(--rose-text, #ef4444)' }}>
              {lang === 'ar'
                ? `تأكيد حذف المستند ${doc.document_number}${doc.extracted_invoice_number ? ` (فاتورة ${doc.extracted_invoice_number})` : ''}`
                : `Confirm Deletion of ${doc.document_number}${doc.extracted_invoice_number ? ` (Invoice ${doc.extracted_invoice_number})` : ''}`}
            </div>
            <p style={{ margin: 0, fontSize: '13px', color: 'var(--heading-text)' }}>
              {lang === 'ar'
                ? 'سيتم حفظ سجل التدقيق وحذف المستند غير المعتمد فقط دون التأثير على أي فواتير مالية معتمدة.'
                : 'Audit logs will be preserved and approved financial invoices will not be deleted.'}
            </p>
            <input
              type="text"
              value={deleteReason}
              onChange={(e) => setDeleteReason(e.target.value)}
              placeholder={lang === 'ar' ? 'سبب الحذف (اختياري)...' : 'Deletion reason (optional)...'}
              style={fieldStyle}
            />
            {actionMessage && (
              <div style={{ fontSize: '13px', color: 'var(--rose-text, #ef4444)', fontWeight: 600 }}>{actionMessage}</div>
            )}
            <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
              <Button variant="secondary" type="button" onClick={() => { setConfirmDeleteOpen(false); setActionMessage(null) }} disabled={actionLoading}>
                {lang === 'ar' ? 'إلغاء' : 'Cancel'}
              </Button>
              <Button variant="primary" type="button" onClick={handleDeleteDocument} loading={actionLoading} disabled={actionLoading}>
                {lang === 'ar' ? 'تأكيد الحذف' : 'Confirm Delete'}
              </Button>
            </div>
          </div>
        )}
        {confirmDiscardOpen && (
          <div
            role="alertdialog"
            style={{
              padding: '12px 16px',
              marginBottom: '12px',
              background: 'rgba(245,158,11,0.12)',
              border: '1px solid rgba(245,158,11,0.45)',
              borderRadius: '8px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '10px',
              fontSize: '12px',
            }}
          >
            <span style={{ fontWeight: 600 }}>
              {lang === 'ar'
                ? 'لديك تعديلات غير محفوظة. هل تريد تجاهلها والإغلاق؟'
                : 'You have unsaved edits. Discard changes and close?'}
            </span>
            <div style={{ display: 'flex', gap: '8px' }}>
              <Button variant="secondary" type="button" onClick={() => setConfirmDiscardOpen(false)}>
                {lang === 'ar' ? 'متابعة التعديل' : 'Keep Editing'}
              </Button>
              <Button variant="primary" type="button" onClick={() => { setConfirmDiscardOpen(false); setIsEditing(false); onClose() }}>
                {lang === 'ar' ? 'تجاهل وإغلاق' : 'Discard & Close'}
              </Button>
            </div>
          </div>
        )}
        {loading ? (
          <div style={{ padding: '48px', textAlign: 'center', color: 'var(--muted-text)' }}>
            <RefreshCw size={24} style={{ display: 'block', margin: '0 auto 12px', animation: 'spin 1s linear infinite' }} />
            {lang === 'ar' ? 'جاري تحميل بيانات الفاتورة...' : 'Loading extracted document...'}
          </div>
        ) : error || !doc ? (
          <div style={{ padding: '32px', textAlign: 'center', color: 'var(--rose-text, #ef4444)' }}>
            <AlertTriangle size={32} style={{ display: 'block', margin: '0 auto 12px' }} />
            <p>{error || 'Document not found.'}</p>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, overflow: 'hidden' }}>
            {/* Status banner */}
            <div
              style={{
                padding: '12px 16px',
                background: 'var(--surface)',
                borderBottom: '1px solid var(--border-soft)',
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '10px',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <StatusPill status={doc.status} />
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <Clock size={12} /> {formatDate(doc.created_at)}
                </span>
                <span
                  style={{
                    fontSize: '11px',
                    padding: '2px 8px',
                    borderRadius: '4px',
                    background: 'var(--surface-raised)',
                    fontFamily: 'monospace',
                    color: 'var(--muted-text)',
                  }}
                >
                  {doc.source.toUpperCase()}
                </span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
                <Sparkles size={15} style={{ color: doc.status === 'approved' ? 'var(--emerald, #10b981)' : 'var(--amber, #f59e0b)' }} />
                <span style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
                  {doc.status === 'approved'
                    ? (lang === 'ar' ? 'تم التحقق والاعتماد' : 'Verified')
                    : (doc.overall_confidence !== null && Number(doc.overall_confidence) < 70) || doc.validation_warnings.length > 0
                      ? (lang === 'ar' ? 'يحتاج مراجعة بشرية' : 'Needs review')
                      : (lang === 'ar' ? 'جاهز للمراجعة' : 'Ready for review')}
                </span>
              </div>
            </div>

            {/* Validation warnings */}
            {(doc.validation_errors.length > 0 || doc.validation_warnings.length > 0) && (
              <div
                style={{
                  padding: '10px 16px',
                  background: 'rgba(245,158,11,0.08)',
                  borderBottom: '1px solid rgba(245,158,11,0.3)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '4px',
                }}
              >
                {doc.validation_errors.map((e, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--rose-text, #ef4444)', fontWeight: 600 }}>
                    <XCircle size={13} style={{ flexShrink: 0 }} /> {e}
                  </div>
                ))}
                {doc.validation_warnings.map((w, i) => {
                  const dupMatch = w.match(/already uploaded as\s+(DOC-[A-Za-z0-9\-]+)/i)
                  const safeMsg = formatValidationMessageForDisplay(w, lang)
                  return (
                    <div key={i} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap', fontSize: '13px', color: 'var(--amber, #f59e0b)' }}>
                      <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <AlertTriangle size={14} style={{ flexShrink: 0 }} /> {safeMsg}
                      </span>
                      {dupMatch && (
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              const found = await ocrApi.getDocuments({ search: dupMatch[1], limit: 1 })
                              if (found?.[0]?.id) await loadDocument(found[0].id)
                            } catch { /* ignore */ }
                          }}
                          style={{
                            fontSize: '11px',
                            padding: '2px 8px',
                            borderRadius: '4px',
                            border: '1px solid rgba(245,158,11,0.45)',
                            background: 'var(--surface)',
                            color: 'var(--heading-text)',
                            cursor: 'pointer',
                            fontWeight: 600,
                          }}
                        >
                          {lang === 'ar' ? `فحص ${dupMatch[1]}` : `Inspect ${dupMatch[1]}`}
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            )}

            {doc.status === 'failed' && doc.jobs?.[0]?.error_message && (
              <div style={{ padding: '10px 16px', background: 'rgba(239, 68, 68, 0.08)', borderBottom: '1px solid var(--border-soft)', fontSize: '12px', color: 'var(--rose-text, #ef4444)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <XCircle size={14} style={{ flexShrink: 0 }} />
                <span>{formatOcrErrorMessage(doc.jobs[0].error_message, lang)}</span>
              </div>
            )}

              {doc && getDocExtraFieldEntries(doc.extra_fields, lang, doc).length > 0 && (
              <div style={{ padding: '8px 16px', background: 'var(--input-bg)', borderBottom: '1px solid var(--border-soft)', fontSize: '12px', display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
                {getDocExtraFieldEntries(doc.extra_fields, lang, doc).map((ent, idx) => (
                  <span key={idx}><strong>{ent.label}</strong> {ent.value}</span>
                ))}
              </div>
            )}

            {(doc?.extra_fields?.engine_used || (doc as any)?.jobs?.[0]?.ocr_engine) && (
              <div
                data-testid="ocr-engine-info"
                style={{
                  padding: '6px 16px',
                  borderBottom: '1px solid var(--border-soft)',
                  fontSize: '12px',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: '12px',
                  background: doc?.extra_fields?.fallback_reason ? 'rgba(245, 158, 11, 0.12)' : 'transparent',
                }}
              >
                <span><strong>{lang === 'ar' ? 'المحرك' : 'Engine'}</strong> {doc?.extra_fields?.engine_used || (doc as any)?.jobs?.[0]?.ocr_engine}</span>
                {doc?.extra_fields?.engine_version && (
                  <span><strong>{lang === 'ar' ? 'الإصدار' : 'Version'}</strong> {doc.extra_fields.engine_version}</span>
                )}
                {doc.extra_fields.fallback_reason && (
                  <span style={{ color: 'var(--amber-text, #b45309)' }}>
                    <strong>{lang === 'ar' ? 'تم استخدام محرك بديل' : 'Fallback engine used'}</strong> {doc.extra_fields.fallback_reason}
                  </span>
                )}
                {doc.extra_fields.external_used && (
                  <span style={{ color: 'var(--rose-text, #ef4444)' }}>
                    <strong>{lang === 'ar' ? 'ذكاء اصطناعي خارجي' : 'External AI used'}</strong>
                  </span>
                )}
              </div>
            )}

            {paddleError && (
              <div style={{ marginTop: 8, padding: 10, borderRadius: 8, background: 'rgba(239, 68, 68, 0.08)', color: 'var(--rose-text, #ef4444)', fontSize: 12 }}>
                {paddleError}
              </div>
            )}
            {doc.extra_fields?.paddle_test && (
              <div style={{ marginTop: 12, padding: 12, borderRadius: 8, border: '1px solid var(--border-soft)', background: 'var(--surface-raised)' }}>
                <div style={{ fontWeight: 600, marginBottom: 6, fontSize: 13 }}>
                  {lang === 'ar' ? 'نتيجة PaddleOCR 2.9.1 (تجريبي)' : 'PaddleOCR 2.9.1 Result (Test)'} — {doc.extra_fields.paddle_test.time_s}s
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 12 }}>
                  {(doc.extra_fields.paddle_test.tokens || []).map((tok: any, idx: number) => (
                    <span key={idx} style={{ padding: '2px 6px', borderRadius: 4, border: '1px solid var(--border-soft)', background: 'var(--surface)' }}>
                      {tok.normalized_text || tok.text}
                    </span>
                  ))}
                </div>
              </div>
            )}
            {doc.extra_fields?.reconciliation && (
              <div style={{ marginTop: 12, padding: 12, borderRadius: 8, border: '1px solid var(--border-soft)', background: 'var(--surface-raised)' }}>
                <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 13 }}>
                  {lang === 'ar' ? 'مقارنة EasyOCR مع Gemini (تتطلب مراجعة بشرية)' : 'EasyOCR vs. Gemini Comparison (Human Review Required)'}
                </div>
                <div style={{ display: 'grid', gap: 6, fontSize: 12 }}>
                  {Object.entries(doc.extra_fields.reconciliation.header || {}).map(([field, info]: [string, any]) => (
                    <div key={field} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr auto', gap: 8, padding: '4px 0', borderBottom: '1px solid var(--border-soft)' }}>
                      <span style={{ fontWeight: 500 }}>{field}</span>
                      <span>EasyOCR: {info?.easyocr_candidate ?? '—'}</span>
                      <span>Gemini: {info?.gemini_candidate ?? '—'}</span>
                      <span style={{ color: info?.conflict_status === 'disagreement' ? 'var(--danger, #dc2626)' : 'inherit' }}>
                        {info?.conflict_status}
                      </span>
                    </div>
                  ))}
                  {Array.isArray(doc.extra_fields.reconciliation.lines) && doc.extra_fields.reconciliation.lines.map((ln: any) => (
                    <div key={ln.line_index} style={{ marginTop: 6, paddingTop: 6, borderTop: '1px dashed var(--border-soft)' }}>
                      <div style={{ fontWeight: 600, marginBottom: 4 }}>
                        {lang === 'ar' ? `السطر ${ln.line_index}` : `Line ${ln.line_index}`}
                      </div>
                      {Object.entries(ln.fields || {}).map(([field, info]: [string, any]) => (
                        <div key={field} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr auto', gap: 8, padding: '2px 0' }}>
                          <span style={{ fontWeight: 500 }}>{field}</span>
                          <span>EasyOCR: {info?.easyocr_candidate ?? '—'}</span>
                          <span>Gemini: {info?.gemini_candidate ?? '—'}</span>
                          <span style={{ color: info?.conflict_status === 'disagreement' ? 'var(--danger, #dc2626)' : 'inherit' }}>
                            {info?.conflict_status}
                          </span>
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            )}
            {doc.lines?.some((l) => l.discount_percent != null || (l.extra_fields && Object.keys(l.extra_fields).length > 0)) && (
              <div style={{ padding: '6px 16px', background: 'var(--surface-raised)', borderBottom: '1px solid var(--border-soft)', fontSize: '12px', display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
                {doc.lines.map((l, idx) => (
                  <span key={l.id || idx}>{formatLineSummaryBadge(l)}</span>
                ))}
              </div>
            )}

            {/* Tab bar */}
            <div style={{ display: 'flex', borderBottom: '1px solid var(--border-soft)', background: 'var(--surface-raised)' }}>
              <button style={tabButtonStyle(activeTab === 'fields')} onClick={() => setActiveTab('fields')}>
                {lang === 'ar' ? 'البيانات المستخرجة' : 'Extracted Fields & Items'}
              </button>
              <button style={tabButtonStyle(activeTab === 'preview')} onClick={() => setActiveTab('preview')}>
                {lang === 'ar' ? 'المستند الأصلي' : 'Original Document'}
              </button>
              <button style={tabButtonStyle(activeTab === 'logs')} onClick={() => setActiveTab('logs')}>
                {lang === 'ar' ? 'سجل التدقيق' : 'Audit Log'}
              </button>
            </div>

            {/* Tab content */}
            <div style={{ flex: 1, overflowY: 'auto', padding: '20px 16px', display: 'flex', flexDirection: 'column', gap: '16px' }}>

              {/* ═══ TAB: FIELDS ═══ */}
              {activeTab === 'fields' && (
                <>
                  {/* Main Canonical Header Fields */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
                    {/* 1. رقم الطلب (Order Number) */}
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'رقم الطلب' : 'رقم الطلب (Order Number)'}
                      </span>
                      {isEditing ? (
                        <input
                          type="text"
                          value={editedHeader.order_number || ''}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => setEditedHeader({ ...editedHeader, order_number: e.target.value })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 700, fontSize: '15px', color: (doc.order_number || doc.extracted_invoice_number) ? 'var(--heading-text)' : '#d97706' }}>
                          {doc.order_number || doc.extracted_invoice_number || doc.purchase_order_ref || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>

                    {/* 2. شركة التوريد (Fixed Navigen Pharm) */}
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'شركة التوريد' : 'شركة التوريد (Supplier)'}
                      </span>
                      <span dir="auto" style={{ fontWeight: 700, fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                        Navigen Pharm
                      </span>
                      <span style={{ fontSize: '12px', color: 'var(--emerald, #10b981)', display: 'block', marginTop: '2px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'مورد ثابت معتمد' : 'Verified fixed supplier'}
                      </span>
                    </div>

                    {/* 3. تاريخ التوريد (Supply Date — No Due Date) */}
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'تاريخ التوريد' : 'تاريخ التوريد (Supply Date)'}
                      </span>
                      {isEditing ? (
                        <input
                          type="date"
                          value={editedHeader.supply_date || ''}
                          onChange={(e) => setEditedHeader({ ...editedHeader, supply_date: e.target.value })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', color: (doc.supply_date || doc.extracted_invoice_date) ? 'var(--heading-text)' : '#d97706' }}>
                          {(doc.supply_date || doc.extracted_invoice_date) ? formatDate((doc.supply_date || doc.extracted_invoice_date)!) : (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>

                    {/* 4. الموظف (Employee) */}
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الموظف' : 'الموظف (Employee)'}
                      </span>
                      {isEditing ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                          <select
                            dir="auto"
                            value={editedHeader.employee_id || ''}
                            onChange={(e) => {
                              const emp = employees.find((x) => x.id === e.target.value)
                              setEditedHeader({
                                ...editedHeader,
                                employee_id: e.target.value,
                                employee_name: emp ? emp.full_name : editedHeader.employee_name,
                              })
                            }}
                            style={fieldStyle}
                          >
                            <option value="">{lang === 'ar' ? '-- اختر موظفاً --' : '-- Select Employee --'}</option>
                            {employees.map((emp) => (
                              <option key={emp.id} value={emp.id}>{emp.full_name} ({emp.role})</option>
                            ))}
                          </select>
                          <input
                            type="text"
                            dir="auto"
                            value={editedHeader.employee_name || ''}
                            placeholder={lang === 'ar' ? 'الاسم المستخرج للموظف' : 'Extracted employee name'}
                            onChange={(e) => setEditedHeader({ ...editedHeader, employee_name: e.target.value })}
                            style={fieldStyle}
                          />
                        </div>
                      ) : (
                        <span dir="auto" style={{ fontWeight: 600, fontSize: '15px', color: doc.employee_name ? 'var(--heading-text)' : '#d97706' }}>
                          {doc.employee_name || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>

                    {/* 5. واتس (WhatsApp) */}
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'واتس' : 'واتس (WhatsApp)'}
                      </span>
                      {isEditing ? (
                        <input
                          type="text"
                          value={editedHeader.whatsapp || ''}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => setEditedHeader({ ...editedHeader, whatsapp: e.target.value })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', fontFamily: 'monospace', color: doc.whatsapp ? 'var(--heading-text)' : '#d97706' }}>
                          {doc.whatsapp || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>

                    {/* 6. العميل / الحساب (مطلوب للتحصيل) */}
                    <div style={{ ...panelCardStyle, borderColor: !doc.distributor_id ? '#f59e0b' : 'var(--border-soft)' }}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'العميل / الحساب (للتحصيل) *' : 'Customer / Account (Cash-In) *'}
                      </span>
                      {isEditing ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                          <select
                            dir="auto"
                            value={
                              editedHeader.distributor_warehouse_id
                                ? `wh:${editedHeader.distributor_warehouse_id}`
                                : editedHeader.distributor_id
                                ? `dist:${editedHeader.distributor_id}`
                                : ''
                            }
                            onChange={(e) => {
                              const val = e.target.value
                              if (val.startsWith('wh:')) {
                                const whId = val.slice(3)
                                const wh = warehouses.find((w) => w.id === whId)
                                setEditedHeader({
                                  ...editedHeader,
                                  distributor_warehouse_id: whId,
                                  distributor_id: wh ? wh.distributor_id : '',
                                  customer_name: wh ? wh.warehouse_name : editedHeader.customer_name,
                                })
                              } else if (val.startsWith('dist:')) {
                                const dId = val.slice(5)
                                const dist = distributors.find((d) => d.id === dId)
                                setEditedHeader({
                                  ...editedHeader,
                                  distributor_warehouse_id: '',
                                  distributor_id: dId,
                                  customer_name: dist ? dist.name : editedHeader.customer_name,
                                })
                              } else {
                                setEditedHeader({
                                  ...editedHeader,
                                  distributor_warehouse_id: '',
                                  distributor_id: '',
                                })
                              }
                            }}
                            style={fieldStyle}
                          >
                            <option value="">
                              {editedHeader.customer_name
                                ? (lang === 'ar' ? `-- غير مطابق (${editedHeader.customer_name}) --` : `-- Unmatched (${editedHeader.customer_name}) --`)
                                : (lang === 'ar' ? '-- اختر العميل أو المخزن --' : '-- Unmatched / Select Customer --')}
                            </option>
                            {distributors.map((d) => (
                              <option key={`dist:${d.id}`} value={`dist:${d.id}`}>
                                {d.name} {d.name_ar ? `(${d.name_ar})` : ''} [Distributor]
                              </option>
                            ))}
                            {warehouses.map((w) => (
                              <option key={`wh:${w.id}`} value={`wh:${w.id}`}>
                                {w.warehouse_name} [Warehouse]
                              </option>
                            ))}
                          </select>
                          <input
                            type="text"
                            dir="auto"
                            value={editedHeader.customer_name || ''}
                            placeholder={lang === 'ar' ? 'اسم العميل المستخرج' : 'Extracted customer text'}
                            onChange={(e) => setEditedHeader({ ...editedHeader, customer_name: e.target.value })}
                            style={fieldStyle}
                          />
                        </div>
                      ) : (
                        <>
                          <span dir="auto" style={{ fontWeight: 600, fontSize: '15px', color: doc.distributor_id ? 'var(--heading-text)' : '#d97706', display: 'block', wordBreak: 'break-word' }}>
                            {doc.distributor_name || doc.warehouse_name || doc.customer_name || doc.buyer_name || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                          </span>
                          <span style={{ fontSize: '12px', fontWeight: 600, color: doc.distributor_id ? 'var(--emerald, #10b981)' : '#d97706', display: 'block', marginTop: '2px' }}>
                            {doc.distributor_id
                              ? (lang === 'ar' ? 'حساب عميل مطابق وجاهز للتحصيل' : 'Matched DB account (Cash-In ready)')
                              : (lang === 'ar' ? 'غير مطابق — يتطلب تحديد حساب قبل الاعتماد' : 'Unmatched — select DB account before approval')}
                          </span>
                        </>
                      )}
                    </div>

                    {/* 7. Total Amount */}
                    <div style={{ ...panelCardStyle, borderColor: 'var(--ocean, #3F6593)' }}>
                      <span style={{ fontSize: '13px', color: 'var(--link-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الإجمالي النهائي' : 'Grand Total'}
                      </span>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editedHeader.total_amount ?? ''}
                          onChange={(e) => setEditedHeader({ ...editedHeader, total_amount: e.target.value === '' ? '' : parseFloat(e.target.value) })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 700, fontSize: '16px', color: 'var(--heading-text)' }}>
                          {doc.total_amount != null ? formatCurrency(doc.total_amount) : (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Account Balance Fields (Explicitly separate from line totals & Cash Receipts) */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '12px' }}>
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الحساب السابق (دائن)' : 'الحساب السابق (دائن) / Previous Balance'}
                      </span>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editedHeader.previous_account_balance ?? ''}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => setEditedHeader({ ...editedHeader, previous_account_balance: e.target.value === '' ? '' : parseFloat(e.target.value) })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)' }}>
                          {doc.previous_account_balance != null ? formatCurrency(doc.previous_account_balance) : '—'}
                        </span>
                      )}
                    </div>

                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الحساب الحالي' : 'الحساب الحالي / Current Balance'}
                      </span>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editedHeader.current_account_balance ?? ''}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => setEditedHeader({ ...editedHeader, current_account_balance: e.target.value === '' ? '' : parseFloat(e.target.value) })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)' }}>
                          {doc.current_account_balance != null ? formatCurrency(doc.current_account_balance) : '—'}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Canonical 7-Column Line Items Table */}
                  <div style={{ border: '1px solid var(--border-soft)', borderRadius: '8px', overflow: 'hidden' }}>
                    <div
                      style={{
                        padding: '12px 14px',
                        background: 'var(--surface)',
                        borderBottom: '1px solid var(--border-soft)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        gap: '8px',
                      }}
                    >
                      <span style={{ fontWeight: 700, fontSize: '15px', color: 'var(--heading-text)' }}>
                        {lang === 'ar' ? `جدول الأصناف (${editedLines.length} صنف)` : `Line Items (${editedLines.length})`}
                      </span>
                      {canReview && (
                        <div style={{ display: 'flex', gap: '8px' }}>
                          {isEditing && (
                            <Button
                              variant="secondary"
                              onClick={() =>
                                setEditedLines([
                                  ...editedLines,
                                  {
                                    id: `new-${Date.now()}`,
                                    line_number: editedLines.length + 1,
                                    description: '',
                                    product_name: '',
                                    product_code: null,
                                    matched_product_id: null,
                                    matched_product_name: null,
                                    match_confidence: null,
                                    batch_number: null,
                                    expiry_date: null,
                                    location: null,
                                    quantity: null,
                                    unit_of_measure: null,
                                    unit_price: null,
                                    discount: 0,
                                    discount_value: 0,
                                    discount_type: 'percentage',
                                    tax_rate: null,
                                    tax_amount: null,
                                    line_subtotal: null,
                                    line_total: null,
                                    line_confidence: null,
                                    is_manually_corrected: true,
                                  },
                                ])
                              }
                            >
                              <Plus size={14} data-icon="inline-start" />
                              {lang === 'ar' ? 'إضافة صنف' : 'Add Row'}
                            </Button>
                          )}
                          <Button
                            variant="secondary"
                            onClick={() => (isEditing ? handleSaveCorrections() : setIsEditing(true))}
                            disabled={actionLoading}
                          >
                            {isEditing ? <Save size={14} data-icon="inline-start" /> : <Edit2 size={14} data-icon="inline-start" />}
                            {isEditing ? (lang === 'ar' ? 'حفظ التعديلات' : 'Save Changes') : (lang === 'ar' ? 'تعديل البنود والبيانات' : 'Edit Fields & Items')}
                          </Button>
                        </div>
                      )}
                    </div>
                    <div style={{ overflowX: 'auto' }}>
                      <table style={{ width: '100%', minWidth: '920px', borderCollapse: 'collapse', fontSize: '14px' }}>
                        <thead>
                          <tr style={{ background: 'var(--input-bg)', borderBottom: '1px solid var(--border-soft)' }}>
                            {[
                              lang === 'ar' ? 'الصنف' : 'الصنف (Item)',
                              lang === 'ar' ? 'الكمية' : 'الكمية (Qty)',
                              lang === 'ar' ? 'السعر' : 'السعر (Price)',
                              lang === 'ar' ? 'الخصم' : 'الخصم (Discount)',
                              lang === 'ar' ? 'الإجمالي' : 'الإجمالي (Total)',
                              lang === 'ar' ? 'التشغيلية' : 'التشغيلية (Batch)',
                              lang === 'ar' ? 'الصلاحية' : 'الصلاحية (Expiry)',
                              ...(isEditing ? [''] : []),
                            ].map((h, i) => (
                              <th key={`${h}-${i}`} style={{ padding: '12px 12px', textAlign: 'start', fontWeight: 700, color: 'var(--muted-text)', fontSize: '13px', whiteSpace: 'nowrap' }}>{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {editedLines.length === 0 ? (
                            <tr>
                              <td colSpan={isEditing ? 8 : 7} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '14px' }}>
                                {lang === 'ar' ? 'لم يتم استخراج بنود تفصيلية.' : 'No line items detected.'}
                              </td>
                            </tr>
                          ) : (
                            editedLines.map((line, idx) => {
                              type CellAssignItem = { text?: string; bbox?: number[] }
                              const lineExtra = (line as unknown as {
                                extra_fields?: {
                                  missing_cells?: string[]
                                  cell_warnings?: Record<string, string>
                                  cell_assignments?: Record<string, CellAssignItem[]>
                                }
                              }).extra_fields
                              const missingCells = Array.isArray(lineExtra?.missing_cells) ? lineExtra.missing_cells : []
                              const cellWarnings = lineExtra?.cell_warnings && typeof lineExtra.cell_warnings === 'object' ? lineExtra.cell_warnings : {}
                              const cellAssigns = lineExtra?.cell_assignments && typeof lineExtra.cell_assignments === 'object' ? lineExtra.cell_assignments : {}
                              const docImgUrl = doc && doc.mime_type !== 'application/pdf' ? ocrApi.getDocumentFileUrl(doc.id) : ''
                              const allBboxes = Object.values(cellAssigns).flat().map((c) => c.bbox).filter((b): b is number[] => Array.isArray(b) && b.length === 4)
                              const rowBbox = allBboxes.length > 0
                                ? [
                                    Math.min(...allBboxes.map((b) => b[0])),
                                    Math.min(...allBboxes.map((b) => b[1])),
                                    Math.max(...allBboxes.map((b) => b[2])),
                                    Math.max(...allBboxes.map((b) => b[3])),
                                  ]
                                : null
                              const cellStyle = (role: string, base: React.CSSProperties): React.CSSProperties => {
                                const warn = cellWarnings[role]
                                const miss = missingCells.includes(role)
                                if (warn) return { ...base, background: 'rgba(239, 68, 68, 0.08)', boxShadow: 'inset 0 0 0 1px rgba(239, 68, 68, 0.45)', cursor: !isEditing && canReview ? 'pointer' : undefined }
                                if (miss) return { ...base, background: 'rgba(245, 158, 11, 0.08)', boxShadow: 'inset 0 0 0 1px rgba(245, 158, 11, 0.45)', cursor: !isEditing && canReview ? 'pointer' : undefined }
                                return base
                              }
                              const CellFlag = ({ role }: { role: string }) => {
                                const warn = cellWarnings[role]
                                const miss = missingCells.includes(role)
                                const assigns = cellAssigns[role] || []
                                const rawTxt = assigns.map((a) => a.text).filter(Boolean).join(' ')
                                const firstBbox = assigns.find((a) => Array.isArray(a.bbox) && a.bbox.length === 4)?.bbox
                                return (
                                  <>
                                    {(warn || miss) && (
                                      <div style={{ fontSize: '11px', marginTop: '3px', color: warn ? '#dc2626' : '#d97706', fontWeight: 600 }}>
                                        {warn || (lang === 'ar' ? 'خلية مفقودة' : 'Missing cell')}
                                      </div>
                                    )}
                                    {(rawTxt || (docImgUrl && firstBbox)) && (
                                      <div style={{ marginTop: '4px', display: 'flex', flexDirection: 'column', gap: '2px' }} title={rawTxt ? `OCR raw: ${rawTxt}` : undefined}>
                                        {rawTxt && (
                                          <span style={{ fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                            raw: {rawTxt}
                                          </span>
                                        )}
                                        {docImgUrl && firstBbox && (
                                          <BboxCrop imageUrl={docImgUrl} bbox={firstBbox} maxHeight={20} title={`Crop: ${rawTxt}`} />
                                        )}
                                      </div>
                                    )}
                                  </>
                                )
                              }
                              return (
                              <React.Fragment key={line.id || idx}>
                              {docImgUrl && rowBbox && (
                                <tr style={{ background: 'var(--input-bg)' }}>
                                  <td colSpan={isEditing ? 8 : 7} style={{ padding: '4px 12px', borderBottom: '1px dashed var(--border-soft)' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                      <span style={{ fontSize: '11px', color: 'var(--muted-text)', fontWeight: 600 }}>
                                        #{idx + 1}
                                      </span>
                                      <BboxCrop imageUrl={docImgUrl} bbox={rowBbox} maxHeight={32} title={`Row ${idx + 1} image strip`} />
                                    </div>
                                  </td>
                                </tr>
                              )}
                              <tr style={{ borderBottom: '1px solid var(--border-soft)' }}>
                                {/* 1. الصنف */}
                                <td style={cellStyle('item', { padding: '10px 12px', minWidth: '220px' })} onClick={() => !isEditing && canReview && (missingCells.includes('item') || cellWarnings.item) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <input
                                      type="text"
                                      dir="auto"
                                      value={line.product_name ?? line.description ?? ''}
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], product_name: e.target.value, description: e.target.value }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, minWidth: '200px' }}
                                    />
                                  ) : (
                                    <div>
                                      <span dir="auto" style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                                        {line.product_name || line.description || '—'}
                                      </span>
                                      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginTop: '4px', flexWrap: 'wrap' }}>
                                        {line.matched_product_name ? (
                                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '2px 8px', borderRadius: '4px', background: 'rgba(16,185,129,0.1)', color: 'var(--emerald, #10b981)', fontSize: '12px', fontWeight: 600 }}>
                                            <Check size={12} /> {line.matched_product_name}
                                          </span>
                                        ) : (
                                          <span style={{ color: 'var(--muted-text)', fontSize: '12px' }}>{lang === 'ar' ? 'غير مطابق بالكتالوج' : 'Catalog unmatched'}</span>
                                        )}
                                        {(line.location || line.extra_fields?.location) && (
                                          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                            {lang === 'ar' ? `الموقع: ${line.location || line.extra_fields?.location}` : `Loc: ${line.location || line.extra_fields?.location}`}
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  )}
                                  <CellFlag role="item" />
                                </td>
                                {/* 2. الكمية */}
                                <td style={cellStyle('qty', { padding: '10px 10px' })} onClick={() => !isEditing && canReview && (missingCells.includes('qty') || cellWarnings.qty) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <input
                                      type="number"
                                      step="0.001"
                                      value={line.quantity ?? ''}
                                      placeholder="Missing"
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], quantity: e.target.value === '' ? null : parseFloat(e.target.value) }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, width: '90px' }}
                                    />
                                  ) : (
                                    <span style={{ fontFamily: 'monospace', fontSize: '15px', color: line.quantity == null ? '#d97706' : 'inherit' }}>
                                      {line.quantity ?? (lang === 'ar' ? 'ناقص' : 'Missing')}
                                    </span>
                                  )}
                                  <CellFlag role="qty" />
                                </td>
                                {/* 3. السعر */}
                                <td style={cellStyle('unit_price', { padding: '10px 10px' })} onClick={() => !isEditing && canReview && (missingCells.includes('unit_price') || cellWarnings.unit_price) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <input
                                      type="number"
                                      step="0.001"
                                      value={line.unit_price ?? ''}
                                      placeholder="Missing"
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], unit_price: e.target.value === '' ? null : parseFloat(e.target.value) }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, width: '110px' }}
                                    />
                                  ) : (
                                    <span style={{ fontFamily: 'monospace', fontSize: '15px', color: line.unit_price == null ? '#d97706' : 'inherit' }}>
                                      {line.unit_price != null ? formatCurrency(line.unit_price) : (lang === 'ar' ? 'ناقص' : 'Missing')}
                                    </span>
                                  )}
                                  <CellFlag role="unit_price" />
                                </td>
                                {/* 4. الخصم (value + type) */}
                                <td style={cellStyle('discount', { padding: '10px 10px', minWidth: '150px' })} onClick={() => !isEditing && canReview && (missingCells.includes('discount') || cellWarnings.discount) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <div style={{ display: 'flex', gap: '4px' }}>
                                      <input
                                        type="text"
                                        inputMode="decimal"
                                        value={line.discount_value ?? line.discount ?? ''}
                                        placeholder=""
                                        onChange={(e) => {
                                          const raw = e.target.value.replace(/[^0-9.]/g, '').replace(/(\..*)\./g, '$1')
                                          const n = [...editedLines]
                                          const dv = raw === '' ? null : parseFloat(raw)
                                          n[idx] = { ...n[idx], discount_value: dv, discount: dv }
                                          setEditedLines(n)
                                        }}
                                        style={{ ...fieldStyle, width: '76px' }}
                                      />
                                      <select
                                        value={line.discount_type === 'fixed' ? 'fixed' : 'percentage'}
                                        onChange={(e) => {
                                          const n = [...editedLines]
                                          n[idx] = { ...n[idx], discount_type: e.target.value }
                                          setEditedLines(n)
                                        }}
                                        style={{ ...fieldStyle, width: '78px', padding: '6px' }}
                                      >
                                        <option value="percentage">%</option>
                                        <option value="fixed">EGP</option>
                                      </select>
                                    </div>
                                  ) : (
                                    <span style={{ fontFamily: 'monospace', fontSize: '14px', color: line.discount_value && !line.discount_type ? '#d97706' : 'inherit' }}>
                                      {line.discount_type === 'percentage' && (line.discount_value ?? line.discount_percent) != null
                                        ? `${line.discount_value ?? line.discount_percent}%`
                                        : line.discount_type === 'fixed' && line.discount_value != null
                                        ? `${line.discount_value} EGP`
                                        : line.discount_value
                                        ? `${line.discount_value} (${lang === 'ar' ? 'نوع غير مؤكد' : 'unverified'})`
                                        : (lang === 'ar' ? 'ناقص' : 'Missing')}
                                    </span>
                                  )}
                                  <CellFlag role="discount" />
                                </td>
                                {/* 5. الإجمالي */}
                                <td style={cellStyle('total', { padding: '10px 10px', fontSize: '15px', fontWeight: 700, color: line.line_total == null ? '#d97706' : 'var(--heading-text)', fontFamily: 'monospace' })} onClick={() => !isEditing && canReview && (missingCells.includes('total') || cellWarnings.total) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <input
                                      type="number"
                                      step="0.01"
                                      value={line.line_total ?? ''}
                                      placeholder="Missing"
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], line_total: e.target.value === '' ? null : parseFloat(e.target.value) }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, width: '110px' }}
                                    />
                                  ) : (
                                    line.line_total != null ? formatCurrency(line.line_total) : (lang === 'ar' ? 'ناقص' : 'Missing')
                                  )}
                                  <CellFlag role="total" />
                                </td>
                                {/* 6. التشغيلية */}
                                <td style={cellStyle('batch_expiry', { padding: '10px 10px', fontFamily: 'monospace', fontSize: '14px' })} onClick={() => !isEditing && canReview && (missingCells.includes('batch_expiry') || cellWarnings.batch_expiry) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <input
                                      type="text"
                                      value={line.batch_number || ''}
                                      placeholder="Batch"
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], batch_number: e.target.value || null }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, width: '96px' }}
                                    />
                                  ) : (
                                    line.batch_number || '—'
                                  )}
                                </td>
                                {/* 7. الصلاحية */}
                                <td style={{ padding: '10px 10px', fontFamily: 'monospace', fontSize: '14px' }}>
                                  {isEditing ? (
                                    <input
                                      type="date"
                                      value={line.expiry_date || ''}
                                      onChange={(e) => {
                                        const n = [...editedLines]
                                        n[idx] = { ...n[idx], expiry_date: e.target.value || null }
                                        setEditedLines(n)
                                      }}
                                      style={{ ...fieldStyle, width: '140px' }}
                                    />
                                  ) : (
                                    line.expiry_date || '—'
                                  )}
                                </td>
                                {isEditing && (
                                  <td style={{ padding: '8px' }}>
                                    <Button
                    variant="secondary"
                    type="button"
                    onClick={handleReprocessPaddle}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                    loading={paddleLoading}
                  >
                    <RefreshCw size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'إعادة المعالجة بـ PaddleOCR (تجريبي)' : 'Reprocess with PaddleOCR (Test)'}
                  </Button>
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      setGeminiError(null)
                      setConfirmGeminiOpen(true)
                    }}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                  >
                    <Sparkles size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'مقارنة مع Gemini' : 'Compare with Gemini'}
                  </Button>
                  <button
                                      type="button"
                                      onClick={() => {
                                        const target = editedLines[idx]
                                        if (target?.id && !String(target.id).startsWith('new-')) {
                                          setDeletedLineIds([...deletedLineIds, target.id])
                                        }
                                        setEditedLines(editedLines.filter((_, i) => i !== idx))
                                      }}
                                      style={{ background: 'transparent', border: 'none', color: 'var(--rose-text, #ef4444)', cursor: 'pointer' }}
                                    >
                                      <Trash2 size={15} />
                                    </button>
                                  </td>
                                )}
                              </tr>
                              </React.Fragment>
                              )
                            })
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Rejection input panel */}
                  {rejecting && (
                    <div
                      style={{
                        padding: '14px 16px',
                        background: 'rgba(239,68,68,0.06)',
                        border: '1px solid var(--rose-text, #ef4444)',
                        borderRadius: '10px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '10px',
                      }}
                    >
                      <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--rose-text, #ef4444)' }}>
                        {lang === 'ar' ? 'سبب رفض المستند (إلزامي):' : 'Rejection Reason (Mandatory):'}
                      </span>
                      <textarea
                        rows={3}
                        value={rejectionReason}
                        onChange={(e) => setRejectionReason(e.target.value)}
                        placeholder={lang === 'ar' ? 'اكتب سبب رفض الفاتورة...' : 'Explain why this extraction is rejected...'}
                        style={{ ...fieldStyle, resize: 'vertical' }}
                      />
                      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                        <Button variant="secondary" onClick={() => setRejecting(false)}>
                          {lang === 'ar' ? 'إلغاء' : 'Cancel'}
                        </Button>
                        <Button
                    variant="secondary"
                    type="button"
                    onClick={handleReprocessPaddle}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                    loading={paddleLoading}
                  >
                    <RefreshCw size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'إعادة المعالجة بـ PaddleOCR (تجريبي)' : 'Reprocess with PaddleOCR (Test)'}
                  </Button>
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      setGeminiError(null)
                      setConfirmGeminiOpen(true)
                    }}
                    disabled={actionLoading || geminiLoading || paddleLoading}
                  >
                    <Sparkles size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'مقارنة مع Gemini' : 'Compare with Gemini'}
                  </Button>
                  <button
                          onClick={handleReject}
                          disabled={actionLoading || !rejectionReason.trim()}
                          style={{
                            padding: '8px 16px',
                            borderRadius: '8px',
                            border: 'none',
                            background: 'var(--rose-text, #ef4444)',
                            color: '#fff',
                            fontWeight: 600,
                            fontSize: '13px',
                            cursor: actionLoading || !rejectionReason.trim() ? 'not-allowed' : 'pointer',
                            opacity: actionLoading || !rejectionReason.trim() ? 0.5 : 1,
                          }}
                        >
                          {lang === 'ar' ? 'تأكيد الرفض' : 'Confirm Rejection'}
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Draft invoice conversion panel */}
                  {converting && (
                    <div
                      style={{
                        padding: '14px 16px',
                        background: 'rgba(16,185,129,0.06)',
                        border: '1px solid var(--emerald, #10b981)',
                        borderRadius: '10px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '12px',
                      }}
                    >
                      <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--emerald, #10b981)' }}>
                        {lang === 'ar' ? 'تحويل المستند المعتمد إلى مسودة فاتورة:' : 'Convert Approved OCR Document to Draft Invoice:'}
                      </span>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                        <div>
                          <label style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                            {lang === 'ar' ? 'العميل / الموزع *:' : 'Customer / Distributor *:'}
                          </label>
                          <select
                            value={distributorId || doc.distributor_id || ''}
                            onChange={(e) => setDistributorId(e.target.value)}
                            style={fieldStyle}
                          >
                            <option value="">{lang === 'ar' ? '-- اختر العميل --' : '-- Select Customer / Distributor --'}</option>
                            {distributors.map((d) => (
                              <option key={d.id} value={d.id}>{d.name} {d.name_ar ? `(${d.name_ar})` : ''}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                            {lang === 'ar' ? 'أمر التوريد (اختياري):' : 'Sell-in Order ID (Optional):'}
                          </label>
                          <input type="text" value={orderId} onChange={(e) => setOrderId(e.target.value)} placeholder="Optional Sell-in Order UUID" style={fieldStyle} />
                        </div>
                      </div>
                      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                        <Button variant="secondary" onClick={() => setConverting(false)}>
                          {lang === 'ar' ? 'إلغاء' : 'Cancel'}
                        </Button>
                        <Button
                          variant="primary"
                          onClick={handleCreateDraft}
                          disabled={actionLoading || !(distributorId.trim() || doc.distributor_id)}
                          loading={actionLoading}
                        >
                          {lang === 'ar' ? 'إنشاء مسودة الفاتورة' : 'Create Draft Invoice'}
                        </Button>
                      </div>
                    </div>
                  )}
                </>
              )}

              {/* ═══ TAB: PREVIEW ═══ */}
              {activeTab === 'preview' && (
                <div
                  style={{
                    minHeight: '500px',
                    border: '1px solid var(--border-soft)',
                    borderRadius: '10px',
                    overflow: 'hidden',
                    background: '#1e1e1e',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  {doc.mime_type === 'application/pdf' ? (
                    <iframe
                      src={ocrApi.getDocumentFileUrl(doc.id)}
                      style={{ width: '100%', height: '600px', border: 'none' }}
                      title="PDF Preview"
                    />
                  ) : (
                    <img
                      src={ocrApi.getDocumentFileUrl(doc.id)}
                      alt="Invoice Preview"
                      style={{ maxHeight: '600px', objectFit: 'contain', margin: 'auto' }}
                    />
                  )}
                </div>
              )}

              {/* ═══ TAB: LOGS ═══ */}
              {activeTab === 'logs' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <h4 style={{ margin: 0, fontSize: '11px', fontWeight: 600, color: 'var(--muted-text)', textTransform: 'uppercase' }}>
                    {lang === 'ar' ? 'سجل التدقيق البشري' : 'Human Review Logs'}
                  </h4>
                  <div style={{ border: '1px solid var(--border-soft)', borderRadius: '8px', overflow: 'hidden' }}>
                    {(doc.review_logs || []).length === 0 ? (
                      <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '12px' }}>
                        {lang === 'ar' ? 'لا يوجد سجلات بعد.' : 'No review logs yet.'}
                      </div>
                    ) : (
                      doc.review_logs?.map((log) => (
                        <div
                          key={log.id}
                          style={{
                            padding: '12px 14px',
                            borderBottom: '1px solid var(--border-soft)',
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'flex-start',
                            gap: '12px',
                          }}
                        >
                          <div>
                            <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--link-text)', textTransform: 'uppercase' }}>
                              {log.action}
                            </span>
                            {log.notes && <p style={{ margin: '4px 0 0', fontSize: '12px', color: 'var(--muted-text)' }}>{log.notes}</p>}
                            {log.field_name && (
                              <p style={{ margin: '3px 0 0', fontSize: '11px', color: 'var(--muted-text)' }}>
                                <code style={{ fontFamily: 'monospace' }}>{log.field_name}:</code>{' '}
                                {log.previous_value || 'null'} → <strong>{log.new_value}</strong>
                              </p>
                            )}
                          </div>
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)', flexShrink: 0 }}>
                            {formatDate(log.created_at)}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </StandardModal>
    <StandardModal
      isOpen={confirmGeminiOpen}
      onClose={() => !geminiLoading && setConfirmGeminiOpen(false)}
      title={lang === 'ar' ? 'تأكيد المقارنة مع Gemini' : 'Confirm External Gemini Comparison'}
      size="sm"
    >
      <div style={{ display: 'grid', gap: '12px', fontSize: '13px', color: 'var(--body-text)' }}>
        <p style={{ margin: 0 }}>
          {lang === 'ar'
            ? 'سيتم إرسال مستند الفاتورة المحدد فقط إلى واجهة Google Gemini API للمقارنة.'
            : 'Only the selected invoice document will be sent to Google Gemini API for comparison.'}
        </p>
        <ul style={{ margin: 0, paddingInlineStart: '18px', display: 'grid', gap: '4px' }}>
          <li>{lang === 'ar' ? 'هذه عملية اختيارية وتظل نتائج EasyOCR متاحة.' : 'This is optional; existing EasyOCR results remain available.'}</li>
          <li>{lang === 'ar' ? 'نتائج Gemini هي مقترحات وتتطلب مراجعة بشرية.' : 'Gemini outputs are suggestions and require human review.'}</li>
          <li>{lang === 'ar' ? 'لن يتم اعتماد الفاتورة أو إنشاء أي قيد مالي تلقائياً.' : 'No invoice will be approved or financially processed automatically.'}</li>
        </ul>
        {geminiError && (
          <div style={{ color: 'var(--danger, #dc2626)', fontSize: '12px' }}>{geminiError}</div>
        )}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '8px' }}>
          <Button variant="secondary" type="button" onClick={() => setConfirmGeminiOpen(false)} disabled={geminiLoading}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          <Button variant="primary" type="button" onClick={handleCompareWithGemini} loading={geminiLoading}>
            {lang === 'ar' ? 'تأكيد وإرسال' : 'Confirm & Compare'}
          </Button>
        </div>
      </div>
    </StandardModal>
    </>
  )
}
