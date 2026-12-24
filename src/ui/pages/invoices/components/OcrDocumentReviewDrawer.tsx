import React, { useState, useEffect, useRef, useMemo } from 'react'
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
  Loader2,
} from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import {
  ocrApi,
  filterLiveOcrMessages,
  type InvoiceDocumentRecord,
  type InvoiceDocumentLineRecord,
  type RankedCustomerCandidate,
} from '@/lib/ocr/ocr-service'
import {
  recalculateOcrTotalsFromLines,
  validateOcrReviewSubmission,
  groupApprovalBlockersByCategory,
  deduplicateReviewNotes,
  computeLinePreviewCalculation,
} from '@/lib/ocr/ocr-review-helpers'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { productService, type ProductItem } from '@/lib/products/product-service'
import { invoiceApi } from '@/lib/invoices/invoice-service'
import {
  canAdminIssueInvoice,
  formatInvoiceStatusLabel,
  ISSUE_INVOICE_REFRESH_DOMAINS,
} from '@/lib/invoices/invoice-issue-helpers'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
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
  canApprove?: boolean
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
  canApprove = true,
  initialDoc = null,
}: OcrDocumentReviewDrawerProps) {
  const { lang } = useT()

  const [doc, setDoc] = useState<InvoiceDocumentRecord | null>(initialDoc)
  const [loading, setLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [activeTab, setActiveTab] = useState<'fields' | 'preview' | 'logs'>('fields')
  const [previewBlobUrl, setPreviewBlobUrl] = useState<string | null>(null)
  const [previewDocId, setPreviewDocId] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)

  // Rejection
  const [rejecting, setRejecting] = useState(false)
  const [rejectionReason, setRejectionReason] = useState('')

  // Reopen (for approved documents)
  const [reopening, setReopening] = useState(false)
  const [reopenReason, setReopenReason] = useState('')
  const [reopenError, setReopenError] = useState<string | null>(null)

  // Posting controls (direction & source warehouse) + inline approval error
  const [selectedDirection, setSelectedDirection] = useState<'' | 'sale' | 'purchase'>('')
  const [selectedSourceWarehouseId, setSelectedSourceWarehouseId] = useState('')
  const [approveError, setApproveError] = useState<string | null>(null)
  const [showIssuanceBlockers, setShowIssuanceBlockers] = useState(false)
  const [confirmIssueOpen, setConfirmIssueOpen] = useState(false)

  // Per-line manual product picker
  const [catalogProducts, setCatalogProducts] = useState<ProductItem[]>([])
  const [companyWarehouses, setCompanyWarehouses] = useState<WarehouseItem[]>([])
  const [productSearchByLine, setProductSearchByLine] = useState<Record<string, string>>({})
  const [pickingLineId, setPickingLineId] = useState<string | null>(null)

  // Lookups for real DB Employees & Customers (Distributors / Warehouses / HCOs)
  const [employees, setEmployees] = useState<Array<{ id: string; full_name: string; role: string; phone?: string | null }>>([])
  const [distributors, setDistributors] = useState<Array<{ id: string; name: string; name_ar?: string | null; code?: string | null }>>([])
  const [warehouses, setWarehouses] = useState<Array<{ id: string; distributor_id: string; warehouse_name: string; warehouse_code?: string | null }>>([])
  const [hcos, setHcos] = useState<Array<{ id: string; name: string; name_ar?: string | null }>>([])
  const [customerCandidates, setCustomerCandidates] = useState<RankedCustomerCandidate[]>([])
  const [rawOcrCustomer, setRawOcrCustomer] = useState<string | null>(null)

  // Draft invoice conversion
  const [converting, setConverting] = useState(false)
  const [distributorId, setDistributorId] = useState('')
  const [orderId, setOrderId] = useState('')

  // Editing
  const [isEditing, setIsEditing] = useState(false)
  const [editedHeader, setEditedHeader] = useState<Record<string, any>>({})
  const [editedLines, setEditedLines] = useState<InvoiceDocumentLineRecord[]>([])

  useEffect(() => {
    if (!isOpen || !doc?.id) {
      return
    }
    let cancelled = false
    let objectUrl: string | null = null
    const docId = doc.id
    const fileUrl = ocrApi.getDocumentFileUrl(docId)

    void (async () => {
      try {
        const res = await fetch(fileUrl, { credentials: 'include' })
        if (!res.ok) {
          let detail = res.statusText || 'Request failed'
          try {
            const body = await res.json()
            if (body?.detail) detail = String(body.detail)
          } catch {
            // ignore non-JSON error body
          }
          throw new Error(`HTTP ${res.status}: ${detail}`)
        }
        const blob = await res.blob()
        if (cancelled) return
        if (!blob || blob.size === 0) {
          throw new Error('Empty file response (0 bytes)')
        }
        objectUrl = URL.createObjectURL(blob)
        setPreviewBlobUrl(objectUrl)
        setPreviewError(null)
        setPreviewDocId(docId)
      } catch (err: unknown) {
        if (cancelled) return
        const msg = err instanceof Error ? err.message : 'Unable to load document preview'
        setPreviewBlobUrl(null)
        setPreviewError(msg)
        setPreviewDocId(docId)
      }
    })()

    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [isOpen, doc?.id])

  const activePreviewUrl = isOpen && doc?.id && previewDocId === doc.id ? previewBlobUrl : null
  const activePreviewError = isOpen && doc?.id && previewDocId === doc.id ? previewError : null
  const previewLoading = Boolean(isOpen && doc?.id && previewDocId !== doc.id)
  const [deletedLineIds, setDeletedLineIds] = useState<string[]>([])
  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false)
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [deleteReason, setDeleteReason] = useState('')
  const [paddleLoading, setPaddleLoading] = useState(false)
  const [paddleError, setPaddleError] = useState<string | null>(null)
  const [showTechnicalDebug, setShowTechnicalDebug] = useState(false)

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

  const [actionMessage, setActionMessage] = useState<string | null>(null)

  const loadLookups = async () => {
    try {
      const [emps, custs, whRes, prodRes] = await Promise.all([
        ocrApi.listEmployees(),
        ocrApi.listCustomers(),
        warehouseClient.list({ activeOnly: true, pageSize: 100 }).catch(() => ({ items: [] as WarehouseItem[] })),
        productService.fetchProducts({ activeOnly: true, pageSize: 200 }).catch(() => ({ items: [] as ProductItem[] })),
      ])
      setEmployees(emps || [])
      setDistributors(custs?.distributors || [])
      setWarehouses(custs?.warehouses || [])
      setHcos(custs?.hcos || [])
      const cw = whRes?.items || []
      setCompanyWarehouses(cw)
      setCatalogProducts(prodRes?.items || [])
    } catch {
      // Non-fatal lookup fallback
    }
  }

  const toEditableNumber = (v: unknown): string => {
    if (v === null || v === undefined || v === '') return ''
    const n = Number(v)
    if (!Number.isFinite(n)) return String(v)
    return String(n)
  }

  const loadDocument = async (id: string, preserveEdits = false, forceReset = false) => {
    setLoading(true)
    setError(null)
    try {
      const [res, candRes] = await Promise.all([
        ocrApi.getDocumentDetails(id),
        ocrApi.getCustomerCandidates(id).catch(() => ({ raw_ocr_customer: null, candidates: [] })),
      ])
      setDoc(res)
      setCustomerCandidates(candRes.candidates || [])
      setRawOcrCustomer(candRes.raw_ocr_customer || null)
      if (forceReset || (!isEditing && !preserveEdits)) {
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
          previous_account_balance: toEditableNumber(res.previous_account_balance ?? res.extra_fields?.previous_balance),
          current_account_balance: toEditableNumber(res.current_account_balance ?? res.extra_fields?.current_balance),
          subtotal: toEditableNumber(res.subtotal),
          discount_total: toEditableNumber(res.discount_total),
          total_amount: toEditableNumber(res.total_amount),
          currency: res.currency || 'EGP',
          direction: res.direction || '',
          source_warehouse_id: res.source_warehouse_id || '',
        })
        setEditedLines(
          (res.lines || []).map((ln) => ({
            ...ln,
            quantity: ln.quantity != null ? Number(ln.quantity) : null,
            unit_price: ln.unit_price != null ? Number(ln.unit_price) : null,
            discount: ln.discount != null ? Number(ln.discount) : null,
            discount_value: ln.discount_value != null ? Number(ln.discount_value) : null,
            line_total: ln.line_total != null ? Number(ln.line_total) : null,
          }))
        )
        setDeletedLineIds([])
        setSelectedDirection((res.direction as '' | 'sale' | 'purchase') || '')
        setSelectedSourceWarehouseId(res.source_warehouse_id || '')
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
    let cancelled = false
    Promise.resolve().then(() => {
      if (cancelled) return
      if (isOpen && documentId) {
        setIsEditing(false)
        void loadDocument(documentId, false, true)
        void loadLookups()
        setRejecting(false)
        setReopening(false)
        setReopenReason('')
        setReopenError(null)
        setApproveError(null)
        setPickingLineId(null)
        setConverting(false)
        setConfirmDiscardOpen(false)
        setConfirmDeleteOpen(false)
        setDeleteReason('')
        setActionMessage(null)
        setActiveTab('fields')
      } else {
        setDoc(null)
      }
    })
    return () => {
      cancelled = true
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
    const clientBlockers = !validateOcrReviewSubmission({
      distributorId: doc.distributor_id,
      distributorWarehouseId: doc.distributor_warehouse_id,
      hcoId: doc.hco_id,
      lines: editedLines,
    }).valid
    const hasMissingProduct = editedLines.some((l) => !l.matched_product_id)
    const hasServerBlockers = Boolean(doc.approval_validation?.blockers?.length) || doc.validation_errors.length > 0
    if (
      !selectedDirection ||
      (selectedDirection === 'sale' && !selectedSourceWarehouseId) ||
      doc.total_amount == null ||
      clientBlockers ||
      hasMissingProduct ||
      hasServerBlockers
    ) {
      setShowIssuanceBlockers(true)
      setApproveError(
        lang === 'ar'
          ? 'يرجى استكمال موانع الاعتماد الموضحة أدناه قبل اعتماد وإصدار الفاتورة.'
          : 'Resolve the invoice issuance blockers below before approving and issuing.',
      )
      return
    }
    setActionLoading(true)
    setApproveError(null)
    try {
      const desiredWh = selectedDirection === 'sale' ? (selectedSourceWarehouseId || null) : null
      if (
        selectedDirection &&
        (selectedDirection !== (doc.direction || '') || desiredWh !== (doc.source_warehouse_id || null))
      ) {
        await ocrApi.reviewDocument(doc.id, 'correct', {
          direction: selectedDirection,
          source_warehouse_id: desiredWh,
        })
      }
      await ocrApi.reviewDocument(doc.id, 'approve')
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      setApproveError(err?.message || 'Approval failed.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleApproveAndIssueLinkedInvoice = async () => {
    if (!doc || !doc.created_draft_invoice_id || !canApprove) return
    if (!canAdminIssueInvoice(canApprove ? 'admin' : 'non-admin', doc.created_draft_invoice_status || 'draft')) return
    const effectiveDir = selectedDirection || doc.direction || ''
    const effectiveWh = selectedSourceWarehouseId || doc.source_warehouse_id || ''
    if (effectiveDir === 'sale' && !effectiveWh) {
      setApproveError(
        lang === 'ar'
          ? 'يرجى تحديد مخزن الصرف (Source Warehouse) قبل اعتماد وإصدار فاتورة البيع.'
          : 'Select an internal Source Warehouse before approving and issuing a sales invoice.'
      )
      return
    }
    setActionLoading(true)
    setApproveError(null)
    try {
      const desiredWh = effectiveDir === 'sale' ? (effectiveWh || null) : null
      if (
        effectiveDir &&
        (effectiveDir !== (doc.direction || '') || desiredWh !== (doc.source_warehouse_id || null))
      ) {
        await ocrApi.reviewDocument(doc.id, 'correct', {
          direction: effectiveDir,
          source_warehouse_id: desiredWh,
        })
      }
      const issued = await invoiceApi.issueInvoice(doc.created_draft_invoice_id, desiredWh)
      setConfirmIssueOpen(false)
      await loadDocument(doc.id, false)
      onUpdated()
      emitDataChanged(...ISSUE_INVOICE_REFRESH_DOMAINS)
      const msg =
        lang === 'ar'
          ? `تم اعتماد وإصدار الفاتورة رقم ${issued.invoice_number} بنجاح.`
          : `Invoice No. ${issued.invoice_number} approved and issued.`
      setActionMessage(msg)
      showSuccessToast(msg)
    } catch (err: any) {
      const msg = showErrorToast(err, lang === 'ar' ? 'تعذر اعتماد وإصدار الفاتورة.' : 'Failed to approve and issue invoice.')
      setApproveError(msg)
    } finally {
      setActionLoading(false)
    }
  }

  const handleSelectDirection = async (nextDir: '' | 'sale' | 'purchase') => {
    const prevDir = selectedDirection
    const prevWh = selectedSourceWarehouseId
    const nextWh = nextDir === 'sale' ? selectedSourceWarehouseId : ''
    setSelectedDirection(nextDir)
    setSelectedSourceWarehouseId(nextWh)
    setEditedHeader((prev) => ({
      ...prev,
      direction: nextDir,
      source_warehouse_id: nextWh,
    }))
    setApproveError(null)
    if (!doc || !nextDir) return
    setActionLoading(true)
    try {
      await ocrApi.reviewDocument(doc.id, 'correct', {
        direction: nextDir,
        source_warehouse_id: nextDir === 'sale' ? (nextWh || null) : null,
      })
      await loadDocument(doc.id, isEditing)
      onUpdated()
    } catch (err: any) {
      setSelectedDirection(prevDir)
      setSelectedSourceWarehouseId(prevWh)
      setEditedHeader((prev) => ({
        ...prev,
        direction: prevDir,
        source_warehouse_id: prevWh,
      }))
      setApproveError(err?.message || 'Failed to update invoice direction.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSelectSourceWarehouse = async (nextWhId: string) => {
    const prevWh = selectedSourceWarehouseId
    setSelectedSourceWarehouseId(nextWhId)
    setEditedHeader((prev) => ({
      ...prev,
      source_warehouse_id: nextWhId,
    }))
    setApproveError(null)
    if (!doc) return
    setActionLoading(true)
    try {
      await ocrApi.reviewDocument(doc.id, 'correct', {
        direction: selectedDirection || 'sale',
        source_warehouse_id: nextWhId || null,
      })
      await loadDocument(doc.id, isEditing)
      onUpdated()
    } catch (err: any) {
      setSelectedSourceWarehouseId(prevWh)
      setEditedHeader((prev) => ({
        ...prev,
        source_warehouse_id: prevWh,
      }))
      setApproveError(err?.message || 'Failed to update source warehouse.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSelectLineProduct = async (lineId: string, productId: string) => {
    if (!doc || !productId) return
    setActionLoading(true)
    setApproveError(null)
    try {
      const updatedLine = await ocrApi.patchDocumentLine(doc.id, lineId, { product_id: productId })
      setPickingLineId(null)
      if (isEditing) {
        setEditedLines((prev) =>
          prev.map((l) => (l.id === lineId ? { ...l, matched_product_id: updatedLine.matched_product_id, matched_product_name: updatedLine.matched_product_name } : l))
        )
      }
      await loadDocument(doc.id, isEditing)
      onUpdated()
    } catch (err: any) {
      setApproveError(err?.message || 'Failed to update line product.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSelectCustomerCandidate = async (cand: RankedCustomerCandidate) => {
    if (!doc) return
    setActionLoading(true)
    setApproveError(null)
    try {
      const updates: Record<string, any> = {
        distributor_id: cand.kind === 'distributor' ? cand.id : cand.kind === 'distributor_warehouse' ? (cand.distributor_id || null) : null,
        distributor_warehouse_id: cand.kind === 'distributor_warehouse' ? cand.id : null,
        hco_id: cand.kind === 'hco' ? cand.id : null,
      }
      await ocrApi.reviewDocument(doc.id, 'correct', updates)
      if (isEditing) {
        setEditedHeader((prev) => ({
          ...prev,
          distributor_id: updates.distributor_id || '',
          distributor_warehouse_id: updates.distributor_warehouse_id || '',
          hco_id: updates.hco_id || '',
        }))
      }
      await loadDocument(doc.id, isEditing)
      onUpdated()
    } catch (err: any) {
      setApproveError(err?.message || 'Failed to assign customer account.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleSelectCustomerAccount = async (val: string) => {
    let nextDistId = ''
    let nextWhId = ''
    let nextHcoId = ''

    if (val.startsWith('wh:')) {
      nextWhId = val.slice(3)
      const wh = warehouses.find((w) => w.id === nextWhId)
      nextDistId = wh ? wh.distributor_id : ''
    } else if (val.startsWith('dist:')) {
      nextDistId = val.slice(5)
    } else if (val.startsWith('hco:')) {
      nextHcoId = val.slice(4)
    }

    if (isEditing) {
      setEditedHeader((prev) => ({
        ...prev,
        distributor_warehouse_id: nextWhId,
        distributor_id: nextDistId,
        hco_id: nextHcoId,
      }))
      return
    }

    if (!doc) return
    setActionLoading(true)
    setApproveError(null)
    try {
      await ocrApi.reviewDocument(doc.id, 'correct', {
        distributor_warehouse_id: nextWhId || null,
        distributor_id: nextDistId || null,
        hco_id: nextHcoId || null,
      })
      setDistributorId(nextDistId)
      await loadDocument(doc.id, false)
      onUpdated()
    } catch (err: any) {
      setApproveError(err?.message || 'Failed to update customer account.')
    } finally {
      setActionLoading(false)
    }
  }

  const handleDeleteLine = async (idx: number) => {
    const target = editedLines[idx]
    if (!target) return
    const nextLines = editedLines.filter((_, i) => i !== idx)
    setEditedLines(nextLines)

    const recalc = recalculateOcrTotalsFromLines(
      nextLines,
      doc?.tax_amount ?? null,
      Boolean(doc?.extra_fields?.vat_inclusive_lines)
    )
    setEditedHeader((prev) => ({
      ...prev,
      subtotal: recalc.subtotal,
      discount_total: recalc.discountTotal,
      tax_amount: recalc.taxAmount,
      total_amount: recalc.totalAmount ?? '',
    }))

    if (isEditing) {
      if (target.id && !String(target.id).startsWith('new-')) {
        setDeletedLineIds((prev) => [...prev, target.id])
      }
      return
    }

    if (!doc || !target.id || String(target.id).startsWith('new-')) return
    setActionLoading(true)
    setApproveError(null)
    try {
      await ocrApi.reviewDocument(doc.id, 'correct', {
        lines: [{ id: target.id, _delete: true }],
      })
      await loadDocument(doc.id, false)
      onUpdated()
    } catch (err: any) {
      setEditedLines(editedLines)
      setApproveError(err?.message || 'Failed to delete line item.')
    } finally {
      setActionLoading(false)
    }
  }

  const jumpToBlockerField = (field: string) => {
    setActiveTab('fields')
    if (field === 'total_amount' || field === 'subtotal' || field.endsWith('.amounts') || field.endsWith('.batch_number')) {
      setIsEditing(true)
    }
    const elId = field.startsWith('line_')
      ? `ocr-field-${field.split('.')[0]}`
      : `ocr-field-${field}`
    setTimeout(() => {
      const el = document.getElementById(elId)
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 50)
  }

  const handleReopen = async () => {
    if (!doc || !reopenReason.trim()) return
    setActionLoading(true)
    setReopenError(null)
    try {
      await ocrApi.reviewDocument(doc.id, 'reopen', undefined, reopenReason.trim())
      setReopening(false)
      setReopenReason('')
      await loadDocument(doc.id)
      onUpdated()
    } catch (err: any) {
      setReopenError(err?.message || 'Reopen failed.')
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

  const handleRevalidate = async () => {
    if (!doc) return
    setActionLoading(true)
    setApproveError(null)
    try {
      await ocrApi.revalidateDocument(doc.id)
      await loadDocument(doc.id, isEditing)
      onUpdated()
    } catch (err: any) {
      setApproveError(err?.message || 'Revalidation failed.')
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
        subtotal: editedHeader.subtotal === '' ? null : editedHeader.subtotal,
        discount_total: editedHeader.discount_total === '' ? null : editedHeader.discount_total,
        total_amount: editedHeader.total_amount === '' ? null : editedHeader.total_amount,
        currency: editedHeader.currency || 'EGP',
        ...(selectedDirection ? { direction: selectedDirection } : {}),
        source_warehouse_id:
          (selectedDirection || doc.direction) === 'sale'
            ? (selectedSourceWarehouseId || editedHeader.source_warehouse_id || null)
            : null,
      }
      const linePayload = [
        ...editedLines.map((l) => ({
          id: l.id && !String(l.id).startsWith('new-') ? l.id : undefined,
          product_name: l.product_name ?? l.description ?? '',
          description: l.product_name ?? l.description ?? '',
          matched_product_id: l.matched_product_id ?? null,
          quantity: l.quantity ?? null,
          unit_price: l.unit_price ?? null,
          discount_value: l.discount_value ?? null,
          discount_type: l.discount_type || null,
          line_total: l.line_total ?? null,
          batch_number: l.batch_number || null,
          expiry_date: l.expiry_date || null,
          location: l.location || null,
        })),
        ...deletedLineIds.map((delId) => ({ id: delId, _delete: true })),
      ]
      await ocrApi.reviewDocument(doc.id, 'correct', { ...sanitizedHeader, lines: linePayload })
      setIsEditing(false)
      setDeletedLineIds([])
      await loadDocument(doc.id, false, true)
      onUpdated()
    } catch (err: any) {
      setError(err?.message || 'Failed to save corrections.')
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
    const effectiveDir = selectedDirection || doc.direction || 'sale'
    const effectiveWh = selectedSourceWarehouseId || doc.source_warehouse_id || ''
    if (effectiveDir === 'sale' && !effectiveWh) {
      setApproveError(
        lang === 'ar'
          ? 'يرجى تحديد مخزن الصرف (Source Warehouse) قبل إنشاء مسودة فاتورة البيع.'
          : 'Select an internal Source Warehouse before creating a sales draft invoice.'
      )
      return
    }
    setActionLoading(true)
    try {
      const desiredWh = effectiveDir === 'sale' ? (effectiveWh || null) : null
      if (effectiveDir !== (doc.direction || '') || desiredWh !== (doc.source_warehouse_id || null)) {
        await ocrApi.reviewDocument(doc.id, 'correct', {
          direction: effectiveDir,
          source_warehouse_id: desiredWh,
        })
      }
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

  const liveValidationState = useMemo(() => {
    const srcHeader = isEditing ? editedHeader : doc
    const srcLines = isEditing ? editedLines : (doc?.lines || [])
    const totalRaw = srcHeader?.total_amount
    const totalNum = totalRaw !== null && totalRaw !== undefined && totalRaw !== '' ? Number(totalRaw) : NaN
    const ord = String(srcHeader?.order_number ?? doc?.extracted_invoice_number ?? '').trim()
    const hasCust = Boolean(srcHeader?.distributor_id || srcHeader?.hco_id || srcHeader?.distributor_warehouse_id)
    const hasInc = srcLines.some((l) => l.quantity == null || l.unit_price == null || l.line_total == null)
    return {
      hasTotal: Number.isFinite(totalNum) && totalNum > 0,
      hasOrderNumber: ord.length > 0,
      hasCustomer: hasCust,
      hasIncompleteLines: hasInc,
    }
  }, [isEditing, editedHeader, editedLines, doc])

  const liveValidationErrors = useMemo(
    () => filterLiveOcrMessages(doc?.validation_errors || [], liveValidationState),
    [doc?.validation_errors, liveValidationState]
  )
  const liveValidationWarnings = useMemo(
    () => filterLiveOcrMessages(doc?.validation_warnings || [], liveValidationState),
    [doc?.validation_warnings, liveValidationState]
  )

  const groupedBlockers = useMemo(
    () => groupApprovalBlockersByCategory(doc?.approval_validation?.blockers || [], lang),
    [doc?.approval_validation?.blockers, lang]
  )

  const dedupedNotes = useMemo(
    () =>
      deduplicateReviewNotes({
        validationErrors: liveValidationErrors,
        validationWarnings: liveValidationWarnings,
        structuredBlockers: doc?.approval_validation?.blockers || [],
        structuredWarnings: doc?.approval_validation?.warnings || [],
      }),
    [liveValidationErrors, liveValidationWarnings, doc?.approval_validation?.blockers, doc?.approval_validation?.warnings]
  )

  const affectedFields = useMemo(() => {
    const s = new Set<string>()
    for (const b of doc?.approval_validation?.blockers || []) {
      if (b.field) s.add(b.field)
    }
    return s
  }, [doc?.approval_validation?.blockers])

  const [expandedBlockerGroups, setExpandedBlockerGroups] = useState<Record<string, boolean>>({
    customer_account: true,
    inventory_availability: true,
    financial_reconciliation: true,
    document_extraction: true,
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
              {canReview && doc.status !== 'approved' && !doc.posted_at && doc.validation_errors.length > 0 && (
                <Button variant="secondary" type="button" onClick={handleRevalidate} disabled={actionLoading}>
                  <RefreshCw size={14} data-icon="inline-start" />
                  {lang === 'ar' ? 'إعادة التحقق' : 'Revalidate'}
                </Button>
              )}
              <Button variant="secondary" type="button" onClick={handleRetry} disabled={actionLoading}>
                <RefreshCw size={14} data-icon="inline-start" />
                {lang === 'ar' ? 'إعادة OCR' : 'Retry OCR'}
              </Button>
              {doc.status !== 'approved' && doc.status !== 'confirmed' && doc.status !== 'processing' && (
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
                  {showTechnicalDebug && (
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={handleReprocessPaddle}
                      disabled={actionLoading || paddleLoading}
                      loading={paddleLoading}
                    >
                      <RefreshCw size={14} data-icon="inline-start" />
                      {lang === 'ar' ? 'إعادة المعالجة بـ PaddleOCR (تجريبي)' : 'Reprocess with PaddleOCR (Test)'}
                    </Button>
                  )}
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
                  {canReview && isEditing && (
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={handleSaveCorrections}
                      disabled={actionLoading}
                      loading={actionLoading}
                    >
                      <Save size={14} data-icon="inline-start" />
                      {lang === 'ar' ? 'حفظ المراجعة' : 'Save Review'}
                    </Button>
                  )}
                  {canApprove && (
                    <Button
                      variant="primary"
                      type="button"
                      onClick={handleApprove}
                      disabled={actionLoading || isEditing}
                      loading={actionLoading}
                    >
                      <CheckCircle size={14} data-icon="inline-start" />
                      {selectedDirection === 'purchase'
                        ? lang === 'ar'
                          ? 'اعتماد فاتورة المشتريات'
                          : 'Approve Purchase Invoice'
                        : lang === 'ar'
                          ? 'اعتماد وإصدار الفاتورة'
                          : 'Approve & Issue Invoice'}
                    </Button>
                  )}
                </>
              )}

              {canReview && doc.status === 'approved' && (
                <button
                  type="button"
                  onClick={() => {
                    setReopening(true)
                    setReopenError(null)
                  }}
                  disabled={actionLoading || reopening}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 14px',
                    borderRadius: '8px',
                    border: '1px solid #d97706',
                    background: 'rgba(245, 158, 11, 0.1)',
                    color: '#b45309',
                    fontWeight: 600,
                    fontSize: '13px',
                    cursor: actionLoading || reopening ? 'not-allowed' : 'pointer',
                    opacity: actionLoading || reopening ? 0.5 : 1,
                  }}
                >
                  <RefreshCw size={14} />
                  {lang === 'ar' ? 'إعادة فتح للمراجعة' : 'Reopen'}
                </button>
              )}

              {canReview && doc.status === 'approved' && !doc.created_draft_invoice_id && (
                <Button variant="primary" type="button" onClick={() => setConverting(true)} disabled={actionLoading || converting}>
                  <FileText size={14} data-icon="inline-start" />
                  {lang === 'ar' ? 'إنشاء مسودة فاتورة' : 'Create Draft Invoice'}
                </Button>
              )}

              {canApprove &&
                doc.status === 'confirmed' &&
                Boolean(doc.created_draft_invoice_id) &&
                canAdminIssueInvoice('admin', doc.created_draft_invoice_status || 'draft') &&
                !confirmIssueOpen && (
                  <Button
                    variant="primary"
                    type="button"
                    onClick={() => {
                      setApproveError(null)
                      setConfirmIssueOpen(true)
                    }}
                    disabled={actionLoading}
                    loading={actionLoading}
                  >
                    <CheckCircle size={14} data-icon="inline-start" />
                    {lang === 'ar' ? 'اعتماد وإصدار الفاتورة' : 'Approve & Issue Invoice'}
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
                    : doc.status === 'confirmed'
                      ? (lang === 'ar' ? 'تم إنشاء فاتورة (معلقة)' : 'Invoice Created (Pending)')
                    : (doc.overall_confidence !== null && Number(doc.overall_confidence) < 70) || liveValidationWarnings.length > 0
                      ? (lang === 'ar' ? 'يحتاج مراجعة بشرية' : 'Needs review')
                      : (lang === 'ar' ? 'جاهز للمراجعة' : 'Ready for review')}
                </span>
              </div>
            </div>

            {doc.created_draft_invoice_id && (
              <div
                style={{
                  margin: '10px 16px 0',
                  padding: '10px 14px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '8px',
                  fontSize: '13px',
                }}
              >
                <span>
                  {lang === 'ar' ? 'الفاتورة المرتبطة:' : 'Linked Invoice:'}{' '}
                  <strong>{doc.order_number || doc.extracted_invoice_number || doc.created_draft_invoice_id}</strong>
                </span>
                <StatusPill status={formatInvoiceStatusLabel(doc.created_draft_invoice_status || 'draft', lang)} />
              </div>
            )}

            {confirmIssueOpen &&
              canApprove &&
              doc.status === 'confirmed' &&
              Boolean(doc.created_draft_invoice_id) &&
              canAdminIssueInvoice('admin', doc.created_draft_invoice_status || 'draft') && (
                <div
                  role="alertdialog"
                  aria-label="Confirm Approve and Issue Invoice"
                  style={{
                    margin: '10px 16px 0',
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
                        ? `تأكيد اعتماد وإصدار الفاتورة ${doc.order_number || doc.extracted_invoice_number || ''}`
                        : `Confirm Approve & Issue Invoice ${doc.order_number || doc.extracted_invoice_number || ''}`}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: '13px', lineHeight: 1.5, color: 'var(--text-secondary)' }}>
                    {selectedDirection === 'purchase'
                      ? (lang === 'ar'
                          ? 'سيتم إصدار فاتورة المشتريات وتثبيتها نهائياً دون خصم مخزون مبيعات، ولن يتم إنشاء إيصال تحصيل نقدي تلقائياً.'
                          : 'This issues the Purchase invoice as final without applying sale stock deduction, and does not create a Cash Receipt automatically.')
                      : (lang === 'ar'
                          ? 'سيتم خصم الكميات من المخزن المحدد وتسجيل حركات المخزون (Ledger)، وتثبيت الفاتورة كـ "مُصدرة"، وإنشاء المديونية (Receivable) دون إنشاء تحصيل نقدي تلقائي.'
                          : 'This will deduct stock from the selected Source Warehouse, record StockMovement ledger entries, transition the linked invoice from Pending to Issued, and establish Accounts Receivable. Cash-In remains separate (no cash receipt created).')}
                  </p>
                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                    <Button variant="secondary" type="button" onClick={() => setConfirmIssueOpen(false)} disabled={actionLoading}>
                      {lang === 'ar' ? 'تراجع' : 'Cancel'}
                    </Button>
                    <Button
                      variant="primary"
                      type="button"
                      onClick={handleApproveAndIssueLinkedInvoice}
                      loading={actionLoading}
                      disabled={actionLoading}
                    >
                      {lang === 'ar' ? 'تأكيد الاعتماد والإصدار' : 'Confirm Approve & Issue'}
                    </Button>
                  </div>
                </div>
              )}

            {error && (
              <div
                role="alert"
                style={{
                  margin: '10px 16px 0',
                  padding: '8px 12px',
                  borderRadius: '8px',
                  background: 'rgba(239, 68, 68, 0.1)',
                  border: '1px solid rgba(239, 68, 68, 0.35)',
                  color: 'var(--rose-text, #ef4444)',
                  fontSize: '12px',
                  fontWeight: 600,
                }}
              >
                {error}
              </div>
            )}

            {/* B. Invoice Issuance Blockers (grouped by category, compact summary + expandable line details) */}
            {((showIssuanceBlockers || doc.validation_errors.length > 0) || (doc.approval_validation?.blockers?.length ?? 0) > 0) &&
              doc.approval_validation &&
              doc.approval_validation.blockers.length > 0 && (
              <div
                data-testid="ocr-approval-blockers"
                style={{
                  padding: '10px 16px',
                  background: 'rgba(239,68,68,0.06)',
                  borderBottom: '1px solid var(--border-soft)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--rose-text, #ef4444)' }}>
                    {lang === 'ar'
                      ? `موانع الاعتماد الإلزامية (${doc.approval_validation.blockers.length}):`
                      : `Invoice Issuance Blockers (${doc.approval_validation.blockers.length}):`}
                  </div>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {groupedBlockers.map((grp) => (
                      <span
                        key={grp.category}
                        style={{
                          fontSize: '11px',
                          padding: '1px 8px',
                          borderRadius: '999px',
                          background: 'rgba(239,68,68,0.12)',
                          color: 'var(--rose-text, #ef4444)',
                          fontWeight: 600,
                        }}
                      >
                        {grp.label}: {grp.items.length}
                      </span>
                    ))}
                  </div>
                </div>
                {groupedBlockers.map((grp) => {
                  const isOpenGrp = expandedBlockerGroups[grp.category] !== false
                  return (
                    <div
                      key={grp.category}
                      style={{
                        border: '1px solid rgba(239,68,68,0.22)',
                        borderRadius: '6px',
                        background: 'var(--surface)',
                        padding: '6px 10px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '6px',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedBlockerGroups((prev) => ({
                            ...prev,
                            [grp.category]: !isOpenGrp,
                          }))
                        }
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          background: 'transparent',
                          border: 'none',
                          padding: 0,
                          cursor: 'pointer',
                          fontSize: '12px',
                          fontWeight: 700,
                          color: 'var(--rose-text, #ef4444)',
                          textAlign: 'start',
                        }}
                      >
                        <span>{grp.label} ({grp.items.length})</span>
                        <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                          {isOpenGrp ? (lang === 'ar' ? 'إخفاء التفاصيل' : 'Hide details') : (lang === 'ar' ? 'عرض التفاصيل' : 'Show details')}
                        </span>
                      </button>
                      {isOpenGrp && grp.items.map((b, i) => (
                        <div
                          key={`${b.code}-${i}`}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            gap: '8px',
                            flexWrap: 'wrap',
                            fontSize: '12px',
                            color: 'var(--rose-text, #ef4444)',
                            paddingTop: '4px',
                            borderTop: '1px dashed rgba(239,68,68,0.16)',
                          }}
                        >
                          <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                            <XCircle size={13} style={{ flexShrink: 0 }} />
                            <span>
                              <strong>{b.requirement}:</strong> {b.reason}
                              {b.resolution ? ` — ${b.resolution}` : ''}
                            </span>
                          </span>
                          <button
                            type="button"
                            onClick={() => jumpToBlockerField(b.field)}
                            style={{
                              fontSize: '11px',
                              padding: '2px 8px',
                              borderRadius: '4px',
                              border: '1px solid rgba(239,68,68,0.45)',
                              background: 'var(--surface)',
                              color: 'var(--heading-text)',
                              cursor: 'pointer',
                              fontWeight: 600,
                            }}
                          >
                            {lang === 'ar' ? 'انتقال للحقل' : 'Go to field'}
                          </button>
                        </div>
                      ))}
                    </div>
                  )
                })}
              </div>
            )}

            {/* A. Compact OCR Review Notes (Non-blocking warnings only — never duplicates blockers) */}
            {(dedupedNotes.errors.length > 0 ||
              dedupedNotes.warnings.length > 0 ||
              (doc.approval_validation?.warnings?.length ?? 0) > 0) && (
              <div
                data-testid="ocr-review-notes"
                style={{
                  padding: '8px 16px',
                  background: 'rgba(245,158,11,0.08)',
                  borderBottom: '1px solid rgba(245,158,11,0.25)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '4px',
                }}
              >
                <div style={{ fontSize: '11.5px', fontWeight: 700, color: '#b45309' }}>
                  {lang === 'ar'
                    ? 'ملاحظات مراجعة OCR (غير مانعة للتعديل أو الحفظ):'
                    : 'OCR Review Notes (Non-blocking — you can edit & save freely):'}
                </div>
                {dedupedNotes.errors.map((e, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--rose-text, #ef4444)', fontWeight: 600 }}>
                    <XCircle size={13} style={{ flexShrink: 0 }} /> {e}
                  </div>
                ))}
                {(doc.approval_validation?.warnings || []).map((w, i) => (
                  <div key={`aw-${i}`} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--muted-text)' }}>
                    <AlertTriangle size={12} style={{ flexShrink: 0, color: '#d97706' }} />
                    <span>{w.reason}</span>
                  </div>
                ))}
                {dedupedNotes.warnings.map((w, i) => {
                  const dupMatch = w.match(/already uploaded as\s+(DOC-[A-Za-z0-9\-]+)/i)
                  const safeMsg = formatValidationMessageForDisplay(w, lang)
                  return (
                    <div key={i} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap', fontSize: '12px', color: '#b45309' }}>
                      <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <AlertTriangle size={12} style={{ flexShrink: 0 }} /> {safeMsg}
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

            {showTechnicalDebug && (doc?.extra_fields?.engine_used || (doc as any)?.jobs?.[0]?.ocr_engine) && (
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
                {doc.extra_fields?.fallback_reason && (
                  <span style={{ color: 'var(--amber-text, #b45309)' }}>
                    <strong>{lang === 'ar' ? 'تم استخدام محرك بديل' : 'Fallback engine used'}</strong> {doc.extra_fields.fallback_reason}
                  </span>
                )}
                {doc.extra_fields?.external_used && (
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
            {showTechnicalDebug && doc.extra_fields?.paddle_test && (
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
            {showTechnicalDebug && doc.extra_fields?.reconciliation && (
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
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'تاريخ التوريد' : 'تاريخ التوريد (Supply Date)'}
                        {(doc.field_sources?.supply_date === 'inferred' || doc.extra_fields?.supply_date_year_inferred || doc.extra_fields?.invoice_date_year_inferred) && (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#fef3c7', color: '#b45309', border: '1px solid #fcd34d' }}>
                            {lang === 'ar' ? 'سنة مُستنتجة' : 'Inferred year'}
                          </span>
                        )}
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

                    {/* 4. الموظف (Employee - Optional for Sale) */}
                    <div id="ocr-field-employee" style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الموظف (اختياري لفاتورة البيع)' : 'Employee / Contact (Optional for Sale)'}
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
                            <option value="">{lang === 'ar' ? '-- بدون موظف (اختياري) --' : '-- No employee (Optional) --'}</option>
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
                        <>
                          <span dir="auto" style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                            {doc.employee_name || (lang === 'ar' ? 'غير مكتشف (اختياري)' : 'Not detected (Optional)')}
                          </span>
                          {doc.extra_fields?.raw_ocr_employee_name && (
                            <span dir="auto" style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                              {lang === 'ar' ? `النص المستخرج للتدقيق: ${doc.extra_fields.raw_ocr_employee_name}` : `Raw OCR (audit): ${doc.extra_fields.raw_ocr_employee_name}`}
                            </span>
                          )}
                          {!doc.employee_id && doc.employee_name && (
                            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                              {doc.extra_fields?.employee_hcp_distinction?.classification === 'hcp_matched'
                                ? (lang === 'ar' ? 'طبيب/جهة طبية (HCP) — لا يُعيّن كموظف ولا يمنع الاعتماد' : 'Matched HCP — not assigned as employee; does not block approval')
                                : (lang === 'ar' ? 'غير مطابق لمستخدم بالنظام — اختياري ولا يمنع اعتماد البيع' : 'Not a CRM user — optional, does not block sale approval')}
                            </span>
                          )}
                        </>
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
                      ) : doc.whatsapp ? (
                        <a
                          href={`https://wa.me/${(() => {
                            const d = doc.whatsapp.replace(/\D/g, '')
                            return d.startsWith('01') && d.length === 11 ? `2${d}` : d
                          })()}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{ fontWeight: 600, fontSize: '15px', fontFamily: 'monospace', color: 'var(--emerald, #10b981)', textDecoration: 'underline' }}
                        >
                          {doc.whatsapp}
                        </a>
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', fontFamily: 'monospace', color: '#d97706' }}>
                          {lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                        </span>
                      )}
                    </div>

                    {/* 6. العميل / الحساب والمخزن المستلم الخارجي (إلزامي للاعتماد) */}
                    <div id="ocr-field-customer" style={{ ...panelCardStyle, borderColor: affectedFields.has('customer') ? '#ef4444' : !(doc.distributor_warehouse_id || doc.distributor_id || doc.hco_id) ? '#f59e0b' : 'var(--border-soft)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px', gap: '8px' }}>
                        <span style={{ fontSize: '13px', color: 'var(--muted-text)', fontWeight: 600 }}>
                          {lang === 'ar' ? 'العميل / الحساب والمخزن المستلم (خارجي) *' : 'Customer / Account & Receiving Warehouse (External) *'}
                        </span>
                        {canReview && doc.status !== 'approved' && doc.status !== 'confirmed' && doc.status !== 'rejected' && (
                          (isEditing
                            ? Boolean(editedHeader.distributor_warehouse_id || editedHeader.distributor_id || editedHeader.hco_id)
                            : Boolean(doc.distributor_warehouse_id || doc.distributor_id || doc.hco_id)) && (
                            <button
                              type="button"
                              disabled={actionLoading}
                              onClick={() => void handleSelectCustomerAccount('')}
                              style={{
                                padding: '2px 8px',
                                borderRadius: '6px',
                                border: '1px solid var(--border-soft)',
                                background: 'transparent',
                                color: 'var(--muted-text)',
                                fontSize: '11px',
                                fontWeight: 600,
                                cursor: actionLoading ? 'not-allowed' : 'pointer',
                              }}
                            >
                              {lang === 'ar' ? 'مسح الاختيار' : 'Clear'}
                            </button>
                          )
                        )}
                      </div>

                      {canReview && doc.status !== 'approved' && doc.status !== 'confirmed' && doc.status !== 'rejected' ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                          {(() => {
                            const activeWhId = isEditing ? editedHeader.distributor_warehouse_id : doc.distributor_warehouse_id
                            const activeDistId = isEditing ? editedHeader.distributor_id : doc.distributor_id
                            const activeHcoId = isEditing ? editedHeader.hco_id : doc.hco_id
                            const selectedWh = activeWhId ? warehouses.find((w) => w.id === activeWhId) : undefined
                            const resolvedDistId = selectedWh?.distributor_id || activeDistId || ''
                            const resolvedDist = resolvedDistId ? distributors.find((d) => d.id === resolvedDistId) : undefined
                            const resolvedHco = activeHcoId ? hcos.find((h) => h.id === activeHcoId) : undefined
                            const resolvedDistLabel = resolvedDist
                              ? (resolvedDist.name_ar || resolvedDist.name)
                              : (doc.distributor_name || '')
                            const resolvedHcoLabel = resolvedHco
                              ? (resolvedHco.name_ar || resolvedHco.name)
                              : (doc.hco_name || '')
                            const selectVal = activeWhId
                              ? `wh:${activeWhId}`
                              : activeHcoId
                              ? `hco:${activeHcoId}`
                              : activeDistId
                              ? `dist:${activeDistId}`
                              : ''
                            return (
                              <>
                                <select
                                  aria-label="Receiving Warehouse (External)"
                                  dir="auto"
                                  disabled={actionLoading}
                                  value={activeWhId ? `wh:${activeWhId}` : ''}
                                  onChange={(e) => void handleSelectCustomerAccount(e.target.value)}
                                  style={fieldStyle}
                                >
                                  <option value="">
                                    {lang === 'ar' ? '-- اختر المخزن المستلم (خارجي) --' : '-- Select External Receiving Warehouse --'}
                                  </option>
                                  {warehouses.map((w) => {
                                    const owner = distributors.find((d) => d.id === w.distributor_id)
                                    const ownerName = owner ? (owner.name_ar || owner.name) : ''
                                    return (
                                      <option key={`wh:${w.id}`} value={`wh:${w.id}`}>
                                        {w.warehouse_name}{ownerName ? ` — ${ownerName}` : ''}
                                      </option>
                                    )
                                  })}
                                </select>
                                {(rawOcrCustomer || doc.customer_name || doc.buyer_name) && (
                                  <span dir="auto" style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                                    {lang === 'ar'
                                      ? `الاسم المستخرج (مرجع): ${rawOcrCustomer || doc.customer_name || doc.buyer_name}`
                                      : `OCR Extracted (Reference): ${rawOcrCustomer || doc.customer_name || doc.buyer_name}`}
                                  </span>
                                )}
                                <span style={{ fontSize: '12px', fontWeight: 600, color: selectVal ? 'var(--emerald, #10b981)' : '#d97706', display: 'block' }}>
                                  {activeWhId
                                    ? (lang === 'ar'
                                        ? `حساب الموزع المرتبط: ${resolvedDistLabel || 'مرتبط'}`
                                        : `Resolved Distributor Account: ${resolvedDistLabel || 'Linked'}`)
                                    : activeHcoId
                                    ? (lang === 'ar'
                                        ? `صيدلية (HCO): ${resolvedHcoLabel || 'مرتبط'}`
                                        : `Pharmacy HCO: ${resolvedHcoLabel || 'Linked'}`)
                                    : activeDistId
                                    ? (lang === 'ar'
                                        ? `حساب الموزع: ${resolvedDistLabel || 'مرتبط'}`
                                        : `Distributor Account: ${resolvedDistLabel || 'Linked'}`)
                                    : (lang === 'ar'
                                        ? 'لم يتم تحديد العميل / المخزن المستلم — يرجى الاختيار قبل الاعتماد'
                                        : 'No customer / external receiving warehouse selected — choose one before approval')}
                                </span>
                              </>
                            )
                          })()}
                        </div>
                      ) : (
                        <>
                          <span dir="auto" style={{ fontWeight: 600, fontSize: '15px', color: (doc.distributor_warehouse_id || doc.distributor_id || doc.hco_id) ? 'var(--heading-text)' : '#d97706', display: 'block', wordBreak: 'break-word' }}>
                            {doc.warehouse_name || doc.distributor_name || doc.hco_name || doc.customer_name || doc.buyer_name || (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                          </span>
                          {doc.distributor_name && doc.warehouse_name && (
                            <span dir="auto" style={{ fontSize: '12px', fontWeight: 600, color: 'var(--emerald, #10b981)', display: 'block', marginTop: '2px' }}>
                              {lang === 'ar' ? `حساب الموزع: ${doc.distributor_name}` : `Resolved Distributor Account: ${doc.distributor_name}`}
                            </span>
                          )}
                          {(rawOcrCustomer || doc.customer_name) && (rawOcrCustomer || doc.customer_name) !== (doc.warehouse_name || doc.distributor_name || doc.hco_name) && (
                            <span dir="auto" style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                              {lang === 'ar' ? `النص المستخرج: ${rawOcrCustomer || doc.customer_name}` : `OCR Extracted (Reference): ${rawOcrCustomer || doc.customer_name}`}
                            </span>
                          )}
                        </>
                      )}
                      {!(doc.distributor_warehouse_id || doc.distributor_id || doc.hco_id) && canReview && doc.status !== 'approved' && doc.status !== 'confirmed' && !isEditing && (
                        <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                          {customerCandidates.filter((cand) => cand.kind === 'distributor_warehouse').slice(0, 5).map((cand) => (
                            <div
                              key={`${cand.kind}:${cand.id}`}
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                                gap: '8px',
                                padding: '6px 8px',
                                borderRadius: '6px',
                                background: 'rgba(245, 158, 11, 0.08)',
                                border: '1px solid rgba(245, 158, 11, 0.25)',
                                fontSize: '12px',
                              }}
                            >
                              <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                <span dir="auto">
                                  <strong>{cand.exact_name}</strong> · {cand.score >= 85 ? (lang === 'ar' ? 'تطابق عالي' : 'Strong match') : (lang === 'ar' ? 'مطابقة مقترحة' : 'Suggested match')} [{cand.kind}]
                                </span>
                                <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                                  {cand.distributor_name ? `${lang === 'ar' ? 'الموزع' : 'Distributor'}: ${cand.distributor_name} · ` : ''}
                                  {cand.warehouse_name ? `${lang === 'ar' ? 'المخزن' : 'Warehouse'}: ${cand.warehouse_name} · ` : ''}
                                  {cand.explanation}
                                </span>
                              </div>
                              <button
                                type="button"
                                disabled={actionLoading}
                                onClick={() => handleSelectCustomerCandidate(cand)}
                                style={{
                                  padding: '3px 8px',
                                  borderRadius: '4px',
                                  border: 'none',
                                  background: '#10b981',
                                  color: '#fff',
                                  fontWeight: 600,
                                  fontSize: '11px',
                                  cursor: 'pointer',
                                  flexShrink: 0,
                                }}
                              >
                                {lang === 'ar' ? 'تحديد' : 'Select'}
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* 7. Financial Summary: Subtotal, Discount & Grand Total */}
                    <div id="ocr-field-subtotal" style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'المجموع الفرعي (قبل الخصم)' : 'Subtotal'}
                      </span>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editedHeader.subtotal ?? ''}
                          onChange={(e) => setEditedHeader({ ...editedHeader, subtotal: e.target.value === '' ? '' : parseFloat(e.target.value) })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)' }}>
                          {doc.subtotal != null ? formatCurrency(doc.subtotal, doc.currency || 'EGP') : (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>

                    <div id="ocr-field-discount_total" style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'إجمالي الخصم' : 'Discount'}
                      </span>
                      {isEditing ? (
                        <input
                          type="number"
                          step="0.01"
                          value={editedHeader.discount_total ?? ''}
                          onChange={(e) => setEditedHeader({ ...editedHeader, discount_total: e.target.value === '' ? '' : parseFloat(e.target.value) })}
                          style={fieldStyle}
                        />
                      ) : (
                        <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)' }}>
                          {doc.discount_total != null ? formatCurrency(doc.discount_total, doc.currency || 'EGP') : formatCurrency(0, doc.currency || 'EGP')}
                        </span>
                      )}
                    </div>

                    <div id="ocr-field-total_amount" style={{ ...panelCardStyle, borderColor: 'var(--ocean, #3F6593)' }}>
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
                          {doc.total_amount != null ? formatCurrency(doc.total_amount, doc.currency || 'EGP') : (lang === 'ar' ? 'غير مكتشف' : 'Not detected')}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Account Balance Fields (Explicitly separate from line totals & Cash Receipts) */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '12px' }}>
                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الحساب السابق (دائن)' : 'الحساب السابق (دائن) / Previous Balance'}
                        {doc.field_sources?.previous_account_balance === 'human_corrected' ? (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#d1fae5', color: '#065f46', border: '1px solid #6ee7b7' }}>
                            {lang === 'ar' ? 'مُصحح يدوياً' : 'Human Corrected'}
                          </span>
                        ) : (doc.field_sources?.previous_account_balance === 'derived' || doc.extra_fields?.previous_account_balance_derived) ? (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#dbeafe', color: '#1d4ed8', border: '1px solid #93c5fd' }}>
                            {lang === 'ar' ? 'مُشتق (الحالي − الإجمالي)' : 'Derived (current − total)'}
                          </span>
                        ) : doc.previous_account_balance != null ? (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#f3f4f6', color: '#374151', border: '1px solid #d1d5db' }}>
                            {lang === 'ar' ? 'مقروء من الفاتورة' : 'OCR Read'}
                          </span>
                        ) : null}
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
                        <>
                          <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                            {doc.previous_account_balance != null ? formatCurrency(doc.previous_account_balance) : '—'}
                          </span>
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                            {lang === 'ar'
                              ? 'رصيد كشف حساب — منفصل عن إجمالي الفاتورة والتحصيل النقدي'
                              : 'Statement balance — separate from invoice total & Cash-In'}
                          </span>
                        </>
                      )}
                    </div>

                    <div style={panelCardStyle}>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap', marginBottom: '6px', fontWeight: 600 }}>
                        {lang === 'ar' ? 'الحساب الحالي' : 'الحساب الحالي / Current Balance'}
                        {doc.field_sources?.current_account_balance === 'human_corrected' ? (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#d1fae5', color: '#065f46', border: '1px solid #6ee7b7' }}>
                            {lang === 'ar' ? 'مُصحح يدوياً' : 'Human Corrected'}
                          </span>
                        ) : doc.current_account_balance != null ? (
                          <span style={{ fontSize: '11px', padding: '1px 7px', borderRadius: '999px', background: '#f3f4f6', color: '#374151', border: '1px solid #d1d5db' }}>
                            {lang === 'ar' ? 'مقروء من الفاتورة' : 'OCR Read'}
                          </span>
                        ) : null}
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
                        <>
                          <span style={{ fontWeight: 600, fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                            {doc.current_account_balance != null ? formatCurrency(doc.current_account_balance) : '—'}
                          </span>
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                            {lang === 'ar'
                              ? 'رصيد كشف حساب — لا يُنشئ إيصال تحصيل تلقائياً'
                              : 'Statement balance — does not auto-create Cash-In'}
                          </span>
                        </>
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
                            {isEditing ? (lang === 'ar' ? 'حفظ المراجعة' : 'Save Review') : (lang === 'ar' ? 'تعديل البنود والبيانات' : 'Edit Fields & Items')}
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
                              ...(canReview && doc.status !== 'approved' && doc.status !== 'rejected' ? [''] : []),
                            ].map((h, i) => (
                              <th key={`${h}-${i}`} style={{ padding: '12px 12px', textAlign: 'start', fontWeight: 700, color: 'var(--muted-text)', fontSize: '13px', whiteSpace: 'nowrap' }}>{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {editedLines.length === 0 ? (
                            <tr>
                              <td colSpan={canReview && doc.status !== 'approved' && doc.status !== 'rejected' ? 8 : 7} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '14px' }}>
                                {lang === 'ar' ? 'لا توجد بنود حالياً — أضف بنداً أو أعد المعالجة قبل الاعتماد.' : 'No line items remaining. Add a row or reprocess before approval.'}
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
                              const docImgUrl = doc && doc.mime_type !== 'application/pdf' && activePreviewUrl ? activePreviewUrl : ''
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
                                    {showTechnicalDebug && ((rawTxt) || (docImgUrl && firstBbox)) && (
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
                              {showTechnicalDebug && docImgUrl && rowBbox && (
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
                                <td id={`ocr-field-line_${line.line_number}`} style={cellStyle('item', { padding: '10px 12px', minWidth: '220px' })} onClick={() => !isEditing && canReview && (missingCells.includes('item') || cellWarnings.item) && setIsEditing(true)}>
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
                                        {(() => {
                                          const matchedCat = line.matched_product_id ? catalogProducts.find((p) => p.id === line.matched_product_id) : undefined
                                          const resolvedMatchedName = line.matched_product_name || matchedCat?.name_ar || matchedCat?.name || line.extra_fields?.product_match?.corrected_value || null
                                          return line.matched_product_id && resolvedMatchedName ? (
                                            <>
                                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '2px 8px', borderRadius: '4px', background: 'rgba(16,185,129,0.1)', color: 'var(--emerald, #10b981)', fontSize: '12px', fontWeight: 600 }}>
                                                <Check size={12} /> {resolvedMatchedName}
                                              </span>
                                              {(line.is_manually_corrected || line.extra_fields?.manually_matched) && (
                                                <span style={{ fontSize: '11px', padding: '1px 6px', borderRadius: '999px', background: '#dbeafe', color: '#1d4ed8', fontWeight: 600 }}>
                                                  {lang === 'ar' ? 'تطابق يدوي' : 'Manual'}
                                                </span>
                                              )}
                                            </>
                                          ) : (
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '2px 8px', borderRadius: '4px', background: 'rgba(245, 158, 11, 0.14)', color: '#b45309', fontSize: '12px', fontWeight: 600 }}>
                                              <AlertTriangle size={12} />
                                              {Array.isArray(line.extra_fields?.suggested_product_matches) && line.extra_fields.suggested_product_matches.length > 0
                                                ? (lang === 'ar' ? 'مقترح فقط — اختر الصنف قبل الاعتماد (422)' : 'Suggested only — pick product before approve (422)')
                                                : (lang === 'ar' ? 'غير مطابق — اختر الصنف قبل الاعتماد (422)' : 'Unmatched — pick product before approve (422)')}
                                            </span>
                                          )
                                        })()}
                                        {doc.direction === 'sale' && (() => {
                                          const reqQty = Number(line.quantity || 0)
                                          const availQty = typeof line.extra_fields?.available_qty_total === 'number'
                                            ? line.extra_fields.available_qty_total
                                            : Array.isArray(line.extra_fields?.available_batches)
                                            ? line.extra_fields.available_batches.reduce((s: number, b: { available_qty?: number }) => s + Number(b.available_qty || 0), 0)
                                            : null
                                          const batchCount = Array.isArray(line.extra_fields?.available_batches) ? line.extra_fields.available_batches.length : 0
                                          const isSufficient = availQty !== null && reqQty > 0 ? availQty >= reqQty : false
                                          if (line.extra_fields?.batch_validation_state === 'no_available_stock' || (doc.source_warehouse_id && line.matched_product_id && availQty === 0)) {
                                            return (
                                              <span style={{ fontSize: '11px', padding: '2px 7px', borderRadius: '999px', background: 'rgba(239, 68, 68, 0.12)', color: '#ef4444', fontWeight: 600 }}>
                                                {lang === 'ar'
                                                  ? `المطلوب ${reqQty} · المتاح 0 · التشغيلات المؤهلة 0 (غير كافٍ)`
                                                  : `Req: ${reqQty} · Avail: 0 · Batches: 0 (Insufficient)`}
                                              </span>
                                            )
                                          }
                                          if (availQty !== null && line.matched_product_id) {
                                            return (
                                              <span style={{ fontSize: '11px', padding: '2px 7px', borderRadius: '999px', background: isSufficient ? 'rgba(16, 185, 129, 0.12)' : 'rgba(245, 158, 11, 0.12)', color: isSufficient ? '#059669' : '#d97706', fontWeight: 600 }}>
                                                {lang === 'ar'
                                                  ? `المطلوب ${reqQty} · المتاح ${availQty} · التشغيلات ${batchCount} (${isSufficient ? 'كافٍ' : 'غير كافٍ'})`
                                                  : `Req: ${reqQty} · Avail: ${availQty} · Batches: ${batchCount} (${isSufficient ? 'Sufficient' : 'Insufficient'})`}
                                              </span>
                                            )
                                          }
                                          if (!(line.batch_number || '').trim()) {
                                            return (
                                              <span style={{ fontSize: '11px', padding: '2px 7px', borderRadius: '999px', background: 'rgba(239, 68, 68, 0.12)', color: '#ef4444', fontWeight: 600 }}>
                                                {batchCount > 0
                                                  ? (lang === 'ar' ? 'اختر رقم تشغيلة صالح' : 'Select a valid batch')
                                                  : (lang === 'ar' ? 'رقم التشغيلة مفقود — مطلوب قبل اعتماد البيع' : 'Missing batch number — required for sale approval')}
                                              </span>
                                            )
                                          }
                                          return null
                                        })()}
                                        {canReview && doc.status !== 'approved' && (
                                          <button
                                            type="button"
                                            onClick={() => setPickingLineId(pickingLineId === line.id ? null : line.id)}
                                            style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '6px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)', color: 'var(--heading-text)', cursor: 'pointer', fontWeight: 600 }}
                                          >
                                            {pickingLineId === line.id
                                              ? (lang === 'ar' ? 'إغلاق' : 'Close')
                                              : line.matched_product_id
                                                ? (lang === 'ar' ? 'تغيير الصنف' : 'Change product')
                                                : (lang === 'ar' ? 'اختيار الصنف' : 'Pick product')}
                                          </button>
                                        )}
                                        {(line.location || line.extra_fields?.location) && (
                                          <span style={{ fontSize: '12px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                            {lang === 'ar' ? `الموقع: ${line.location || line.extra_fields?.location}` : `Loc: ${line.location || line.extra_fields?.location}`}
                                          </span>
                                        )}
                                      </div>
                                      {/* Top suggestions from suggested_product_matches */}
                                      {!line.matched_product_id && Array.isArray(line.extra_fields?.suggested_product_matches) && line.extra_fields.suggested_product_matches.length > 0 && (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '6px' }}>
                                          {line.extra_fields.suggested_product_matches.map((sug: any) => (
                                            <div key={sug.product_id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', padding: '4px 8px', borderRadius: '6px', background: 'rgba(245, 158, 11, 0.08)', border: '1px solid rgba(245, 158, 11, 0.25)', fontSize: '12px' }}>
                                              <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                                <span>
                                                  <strong>{sug.name_ar || sug.name}</strong> · {sug.score >= 85 ? (lang === 'ar' ? 'تطابق عالي' : 'Strong match') : (lang === 'ar' ? 'مطابقة مقترحة' : 'Suggested match')}
                                                  {sug.code ? ` · ${sug.code}` : ''}
                                                </span>
                                                {(sug.package_size_conflict || sug.dosage_form_conflict || sug.strength_conflict || sug.explanation) && (
                                                  <span style={{ fontSize: '11px', color: (sug.package_size_conflict || sug.dosage_form_conflict || sug.strength_conflict) ? '#dc2626' : 'var(--muted-text)' }}>
                                                    {sug.package_size_conflict ? (lang === 'ar' ? '[تعارض حجم العبوة] ' : '[Package size conflict] ') : ''}
                                                    {sug.dosage_form_conflict ? (lang === 'ar' ? '[تعارض الشكل الصيدلاني] ' : '[Dosage form conflict] ') : ''}
                                                    {sug.strength_conflict ? (lang === 'ar' ? '[تعارض التركيز] ' : '[Strength conflict] ') : ''}
                                                    {sug.explanation || ''}
                                                  </span>
                                                )}
                                              </div>
                                              {canReview && doc.status !== 'approved' && (
                                                <button
                                                  type="button"
                                                  disabled={actionLoading}
                                                  onClick={() => handleSelectLineProduct(line.id, sug.product_id)}
                                                  style={{ padding: '2px 8px', borderRadius: '4px', border: 'none', background: '#10b981', color: '#fff', fontWeight: 600, fontSize: '11px', cursor: 'pointer', flexShrink: 0 }}
                                                >
                                                  {lang === 'ar' ? 'اعتماد' : 'Accept'}
                                                </button>
                                              )}
                                            </div>
                                          ))}
                                        </div>
                                      )}
                                      {/* Searchable product picker */}
                                      {pickingLineId === line.id && canReview && doc.status !== 'approved' && (
                                        <div style={{ marginTop: '6px', padding: '8px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--surface-raised)', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                                          <input
                                            type="text"
                                            value={productSearchByLine[line.id] || ''}
                                            onChange={(e) => setProductSearchByLine({ ...productSearchByLine, [line.id]: e.target.value })}
                                            placeholder={lang === 'ar' ? 'ابحث عن الصنف...' : 'Search products...'}
                                            style={{ ...fieldStyle, minHeight: '32px', padding: '6px 10px', fontSize: '12px' }}
                                          />
                                          <select
                                            value={line.matched_product_id || ''}
                                            onChange={(e) => {
                                              if (e.target.value) handleSelectLineProduct(line.id, e.target.value)
                                            }}
                                            style={{ ...fieldStyle, minHeight: '34px', padding: '6px 10px', fontSize: '12px' }}
                                          >
                                            <option value="">{lang === 'ar' ? '— اختر صنفاً —' : '— Select product —'}</option>
                                            {catalogProducts
                                              .filter((p) => {
                                                const q = (productSearchByLine[line.id] || '').trim().toLowerCase()
                                                if (!q) return true
                                                return (
                                                  (p.name || '').toLowerCase().includes(q) ||
                                                  (p.name_ar || '').toLowerCase().includes(q) ||
                                                  (p.code || '').toLowerCase().includes(q)
                                                )
                                              })
                                              .map((p) => (
                                                <option key={p.id} value={p.id}>
                                                  {p.name_ar ? `${p.name_ar} — ${p.name}` : p.name} ({p.code})
                                                </option>
                                              ))}
                                          </select>
                                        </div>
                                      )}
                                    </div>
                                  )}
                                  <CellFlag role="item" />
                                </td>
                                {/* 2. الكمية */}
                                <td style={cellStyle('qty', { padding: '10px 10px' })} onClick={() => !isEditing && canReview && (missingCells.includes('qty') || cellWarnings.qty) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                      <input
                                        type="number"
                                        step="0.001"
                                        aria-label={`Line ${line.line_number} quantity`}
                                        value={line.quantity ?? ''}
                                        placeholder="—"
                                        onChange={(e) => {
                                          const n = [...editedLines]
                                          const v = e.target.value
                                          n[idx] = { ...n[idx], quantity: v === '' ? null : Number.isFinite(Number(v)) ? Number(v) : n[idx].quantity }
                                          setEditedLines(n)
                                        }}
                                        style={{ ...fieldStyle, minWidth: '88px', width: '96px' }}
                                      />
                                      {line.extra_fields?.raw_numeric_strings?.quantity != null && (
                                        <span style={{ fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.quantity}
                                        </span>
                                      )}
                                    </div>
                                  ) : (
                                    <div>
                                      <span style={{ fontFamily: 'monospace', fontSize: '15px', color: line.quantity == null ? '#d97706' : 'inherit' }}>
                                        {line.quantity != null ? Number(line.quantity) : (lang === 'ar' ? 'ناقص' : 'Missing')}
                                      </span>
                                      {line.is_manually_corrected && line.extra_fields?.raw_numeric_strings?.quantity != null && (
                                        <span style={{ display: 'block', fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.quantity}
                                        </span>
                                      )}
                                    </div>
                                  )}
                                  <CellFlag role="qty" />
                                </td>
                                {/* 3. السعر */}
                                <td style={cellStyle('unit_price', { padding: '10px 10px' })} onClick={() => !isEditing && canReview && (missingCells.includes('unit_price') || cellWarnings.unit_price) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                      <input
                                        type="number"
                                        step="0.001"
                                        aria-label={`Line ${line.line_number} unit price`}
                                        value={line.unit_price ?? ''}
                                        placeholder="—"
                                        onChange={(e) => {
                                          const n = [...editedLines]
                                          const v = e.target.value
                                          n[idx] = { ...n[idx], unit_price: v === '' ? null : Number.isFinite(Number(v)) ? Number(v) : n[idx].unit_price }
                                          setEditedLines(n)
                                        }}
                                        style={{ ...fieldStyle, minWidth: '100px', width: '110px' }}
                                      />
                                      {line.extra_fields?.raw_numeric_strings?.unit_price != null && (
                                        <span style={{ fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.unit_price}
                                        </span>
                                      )}
                                    </div>
                                  ) : (
                                    <div>
                                      <span style={{ fontFamily: 'monospace', fontSize: '15px', color: line.unit_price == null ? '#d97706' : 'inherit' }}>
                                        {line.unit_price != null ? formatCurrency(line.unit_price) : (lang === 'ar' ? 'ناقص' : 'Missing')}
                                      </span>
                                      {line.is_manually_corrected && line.extra_fields?.raw_numeric_strings?.unit_price != null && (
                                        <span style={{ display: 'block', fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.unit_price}
                                        </span>
                                      )}
                                    </div>
                                  )}
                                  <CellFlag role="unit_price" />
                                </td>
                                {/* 4. الخصم (value + type) */}
                                <td style={cellStyle('discount', { padding: '10px 10px', minWidth: '175px' })} onClick={() => !isEditing && canReview && (missingCells.includes('discount') || cellWarnings.discount) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                      <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                                        <input
                                          type="text"
                                          inputMode="decimal"
                                          aria-label={`Line ${line.line_number} discount`}
                                          value={line.discount_value ?? line.discount ?? ''}
                                          placeholder="—"
                                          onChange={(e) => {
                                            const raw = e.target.value.replace(/[^0-9.]/g, '').replace(/(\..*)\./g, '$1')
                                            const n = [...editedLines]
                                            const dv = raw === '' ? null : Number.isFinite(Number(raw)) ? Number(raw) : (n[idx].discount_value ?? null)
                                            const curType = n[idx].discount_type
                                            const qtyNum = Number(n[idx].quantity || 0)
                                            const priceNum = Number(n[idx].unit_price || 0)
                                            const computedMonetary =
                                              dv == null
                                                ? null
                                                : curType === 'percentage'
                                                ? Number(((qtyNum * priceNum * dv) / 100).toFixed(2))
                                                : curType === 'fixed'
                                                ? dv
                                                : curType === 'none'
                                                ? 0
                                                : null
                                            n[idx] = { ...n[idx], discount_value: dv, discount: computedMonetary }
                                            setEditedLines(n)
                                          }}
                                          style={{ ...fieldStyle, minWidth: '68px', width: '76px' }}
                                        />
                                        <select
                                          aria-label={`Line ${line.line_number} discount type`}
                                          value={line.discount_type === 'fixed' ? 'fixed' : line.discount_type === 'percentage' ? 'percentage' : line.discount_type === 'none' ? 'none' : ''}
                                          onChange={(e) => {
                                            const n = [...editedLines]
                                            const nextType = (e.target.value || null) as InvoiceDocumentLineRecord['discount_type']
                                            const dv = n[idx].discount_value
                                            const qtyNum = Number(n[idx].quantity || 0)
                                            const priceNum = Number(n[idx].unit_price || 0)
                                            const computedMonetary =
                                              dv == null
                                                ? null
                                                : nextType === 'percentage'
                                                ? Number(((qtyNum * priceNum * dv) / 100).toFixed(2))
                                                : nextType === 'fixed'
                                                ? dv
                                                : nextType === 'none'
                                                ? 0
                                                : null
                                            n[idx] = { ...n[idx], discount_type: nextType, discount: computedMonetary }
                                            setEditedLines(n)
                                          }}
                                          style={{ ...fieldStyle, minWidth: '88px', width: '98px', padding: '6px' }}
                                        >
                                          <option value="">{lang === 'ar' ? 'اختر النوع' : 'Confirm type'}</option>
                                          <option value="percentage">{lang === 'ar' ? 'نسبة %' : 'Percentage %'}</option>
                                          <option value="fixed">{lang === 'ar' ? 'مبلغ EGP' : 'Fixed EGP'}</option>
                                          <option value="none">{lang === 'ar' ? 'بدون' : 'None'}</option>
                                        </select>
                                      </div>
                                      {line.extra_fields?.raw_numeric_strings?.discount != null && (
                                        <span style={{ fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.discount}
                                        </span>
                                      )}
                                    </div>
                                  ) : (
                                    <div>
                                      <span style={{ fontFamily: 'monospace', fontSize: '14px', color: line.discount_value && !line.discount_type ? '#d97706' : 'inherit' }}>
                                        {line.discount_type === 'percentage' && (line.discount_value ?? line.discount_percent) != null
                                          ? `${Number(line.discount_value ?? line.discount_percent)}%`
                                          : line.discount_type === 'fixed' && line.discount_value != null
                                          ? `${Number(line.discount_value)} EGP`
                                          : line.discount_type === 'none'
                                          ? '0'
                                          : line.discount_value != null
                                          ? `${Number(line.discount_value)} (${lang === 'ar' ? 'نوع غير مؤكد' : 'unconfirmed'})`
                                          : (lang === 'ar' ? 'ناقص' : 'Missing')}
                                      </span>
                                      {line.discount_type && (
                                        <span style={{ display: 'block', fontSize: '10px', color: 'var(--muted-text)' }}>
                                          {line.discount_type === 'percentage'
                                            ? (lang === 'ar' ? 'نسبة مئوية' : 'Percentage')
                                            : line.discount_type === 'fixed'
                                            ? (lang === 'ar' ? 'مبلغ ثابت EGP' : 'Fixed EGP')
                                            : (lang === 'ar' ? 'بدون خصم' : 'No discount')}
                                        </span>
                                      )}
                                      {line.extra_fields?.raw_numeric_strings?.discount != null && (
                                        <span style={{ display: 'block', fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace' }}>
                                          OCR: {line.extra_fields.raw_numeric_strings.discount}
                                        </span>
                                      )}
                                    </div>
                                  )}
                                  <CellFlag role="discount" />
                                </td>
                                {/* 5. الإجمالي */}
                                <td style={cellStyle('total', { padding: '10px 10px', fontSize: '15px', fontWeight: 700, color: line.line_total == null ? '#d97706' : 'var(--heading-text)', fontFamily: 'monospace' })} onClick={() => !isEditing && canReview && (missingCells.includes('total') || cellWarnings.total) && setIsEditing(true)}>
                                  {(() => {
                                    const backendCalc = !isEditing
                                      ? doc?.approval_validation?.financial_summary?.line_calculations?.find((c) => c.line_number === line.line_number)
                                      : undefined
                                    const previewCalc = computeLinePreviewCalculation(line)
                                    const expTot = backendCalc?.expected_total ?? previewCalc.expectedTotal
                                    const diffVal = backendCalc?.difference ?? previewCalc.difference
                                    return isEditing ? (
                                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                                        <input
                                          type="number"
                                          step="0.01"
                                          aria-label={`Line ${line.line_number} total`}
                                          value={line.line_total ?? ''}
                                          placeholder="—"
                                          onChange={(e) => {
                                            const n = [...editedLines]
                                            const v = e.target.value
                                            n[idx] = { ...n[idx], line_total: v === '' ? null : Number.isFinite(Number(v)) ? Number(v) : n[idx].line_total }
                                            setEditedLines(n)
                                          }}
                                          style={{ ...fieldStyle, minWidth: '100px', width: '115px' }}
                                        />
                                        {expTot != null && (
                                          <span style={{ fontSize: '10px', color: diffVal != null && Math.abs(diffVal) > 0.05 ? '#dc2626' : 'var(--muted-text)', fontFamily: 'monospace', fontWeight: 500 }}>
                                            {lang === 'ar' ? 'محسوب:' : 'Calc:'} {formatCurrency(expTot)}
                                            {diffVal != null && Math.abs(diffVal) > 0.05 ? ` (${diffVal > 0 ? '+' : ''}${diffVal.toFixed(2)})` : ''}
                                          </span>
                                        )}
                                        {line.extra_fields?.raw_numeric_strings?.line_total != null && (
                                          <span style={{ fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace', fontWeight: 400 }}>
                                            OCR: {line.extra_fields.raw_numeric_strings.line_total}
                                          </span>
                                        )}
                                      </div>
                                    ) : (
                                      <div>
                                        <span>{line.line_total != null ? formatCurrency(line.line_total) : (lang === 'ar' ? 'ناقص' : 'Missing')}</span>
                                        {expTot != null && (
                                          <span style={{ display: 'block', fontSize: '10px', color: diffVal != null && Math.abs(diffVal) > 0.05 ? '#dc2626' : '#059669', fontFamily: 'monospace', fontWeight: 500 }}>
                                            {lang === 'ar' ? 'محسوب:' : 'Calc:'} {formatCurrency(expTot)}
                                            {diffVal != null && Math.abs(diffVal) > 0.05 ? ` (${lang === 'ar' ? 'فرق' : 'Diff'}: ${diffVal > 0 ? '+' : ''}${diffVal.toFixed(2)})` : ''}
                                          </span>
                                        )}
                                        {line.is_manually_corrected && line.extra_fields?.raw_numeric_strings?.line_total != null && (
                                          <span style={{ display: 'block', fontSize: '10px', color: 'var(--muted-text)', fontFamily: 'monospace', fontWeight: 400 }}>
                                            OCR: {line.extra_fields.raw_numeric_strings.line_total}
                                          </span>
                                        )}
                                      </div>
                                    )
                                  })()}
                                  <CellFlag role="total" />
                                </td>
                                {/* 6. التشغيلية */}
                                <td style={cellStyle('batch_expiry', { padding: '10px 10px', fontFamily: 'monospace', fontSize: '14px' })} onClick={() => !isEditing && canReview && (missingCells.includes('batch_expiry') || cellWarnings.batch_expiry) && setIsEditing(true)}>
                                  {isEditing ? (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                                      {Array.isArray(line.extra_fields?.available_batches) && line.extra_fields.available_batches.length > 0 ? (
                                        <select
                                          value={line.batch_number || ''}
                                          onChange={(e) => {
                                            const chosen = e.target.value || null
                                            const avail = line.extra_fields?.available_batches?.find((b: { batch_number: string; expiry_date?: string | null }) => b.batch_number === chosen)
                                            const n = [...editedLines]
                                            n[idx] = {
                                              ...n[idx],
                                              batch_number: chosen,
                                              expiry_date: avail?.expiry_date ?? n[idx].expiry_date ?? null,
                                            }
                                            setEditedLines(n)
                                          }}
                                          style={{ ...fieldStyle, width: '150px', fontSize: '12px' }}
                                        >
                                          <option value="">{lang === 'ar' ? 'اختر تشغيلة متاحة...' : 'Select warehouse batch...'}</option>
                                          {line.extra_fields.available_batches.map((b: { batch_number: string; expiry_date?: string | null; available_qty: number; is_fefo_recommended?: boolean }) => (
                                            <option key={b.batch_number} value={b.batch_number}>
                                              {b.batch_number} ({b.available_qty}){b.expiry_date ? ` · ${b.expiry_date}` : ''}{b.is_fefo_recommended ? ' [FEFO]' : ''}
                                            </option>
                                          ))}
                                        </select>
                                      ) : (
                                        doc.direction === 'sale' && doc.source_warehouse_id && line.matched_product_id && Array.isArray(line.extra_fields?.available_batches) && (
                                          <span style={{ fontSize: '11px', color: '#b45309', lineHeight: 1.3 }}>
                                            {lang === 'ar' ? 'لا يوجد رصيد متاح لهذا الصنف في المخزن المحدد' : 'No available stock in selected warehouse'}
                                          </span>
                                        )
                                      )}
                                      <input
                                        type="text"
                                        value={line.batch_number || ''}
                                        placeholder="Batch"
                                        onChange={(e) => {
                                          const n = [...editedLines]
                                          n[idx] = { ...n[idx], batch_number: e.target.value || null }
                                          setEditedLines(n)
                                        }}
                                        style={{ ...fieldStyle, width: '110px' }}
                                      />
                                    </div>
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
                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                                      <span>{line.expiry_date || '—'}</span>
                                      {(line.field_sources?.expiry_date === 'inferred' || line.extra_fields?.expiry_date_year_inferred) && (
                                        <span style={{ fontSize: '11px', padding: '1px 6px', borderRadius: '999px', background: '#fef3c7', color: '#b45309', border: '1px solid #fcd34d' }}>
                                          {lang === 'ar' ? 'سنة مُستنتجة' : 'Inferred year'}
                                        </span>
                                      )}
                                    </span>
                                  )}
                                </td>
                                {canReview && doc.status !== 'approved' && doc.status !== 'confirmed' && doc.status !== 'rejected' && (
                                  <td style={{ padding: '8px' }}>
                                    <button
                                      type="button"
                                      aria-label={`Delete line ${line.line_number}`}
                                      disabled={actionLoading}
                                      onClick={() => void handleDeleteLine(idx)}
                                      style={{ background: 'transparent', border: 'none', color: 'var(--rose-text, #ef4444)', cursor: actionLoading ? 'not-allowed' : 'pointer' }}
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

                  {/* Direction & Source Warehouse controls before Approve */}
                  {canReview && doc.status !== 'approved' && doc.status !== 'rejected' && (doc.status !== 'confirmed' || (!doc.posted_at && doc.created_draft_invoice_status === 'draft')) && (
                    <div
                      style={{
                        padding: '14px 16px',
                        background: 'var(--surface-raised)',
                        border: '1px solid var(--border-soft)',
                        borderRadius: '10px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '10px',
                      }}
                    >
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
                        <div id="ocr-field-direction">
                          <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                            {lang === 'ar' ? 'اتجاه الفاتورة (إلزامي قبل الاعتماد)' : 'Invoice Direction (Required for Approve)'}
                          </label>
                          <select
                            aria-label="Invoice Direction"
                            disabled={actionLoading}
                            value={selectedDirection}
                            onChange={(e) => void handleSelectDirection(e.target.value as '' | 'sale' | 'purchase')}
                            style={fieldStyle}
                          >
                            <option value="">{lang === 'ar' ? '— اختر الاتجاه —' : '— Select direction —'}</option>
                            <option value="sale">{lang === 'ar' ? 'بيع (Navigen باعت منتجات لعميل)' : 'Sale (Navigen sold products to a customer)'}</option>
                            <option value="purchase">{lang === 'ar' ? 'شراء (مشتريات من مورد)' : 'Purchase (supplier invoice)'}</option>
                          </select>
                          {selectedDirection === 'sale' && (
                            <span style={{ fontSize: '11px', color: 'var(--emerald, #10b981)', display: 'block', marginTop: '4px' }}>
                              {lang === 'ar'
                                ? 'بيع: نافيجين باعت منتجات للعميل — سيتم خصم المخزون من المخزن المحدد وتسجيل المديونية.'
                                : 'Sale: Navigen sold products to a customer — deducts stock from selected warehouse and creates receivable.'}
                            </span>
                          )}
                        </div>
                        {selectedDirection === 'sale' && (
                          <div id="ocr-field-source_warehouse_id">
                            <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', display: 'block', marginBottom: '4px' }}>
                              {lang === 'ar' ? 'مخزن الصرف الداخلي (Source Warehouse)' : 'Source Warehouse (Navigen Internal)'}
                            </label>
                            {companyWarehouses.length === 0 ? (
                              <div role="alert" style={{ fontSize: '12px', color: 'var(--rose-text, #ef4444)', padding: '6px 8px', borderRadius: '6px', background: 'rgba(239,68,68,0.08)' }}>
                                {lang === 'ar'
                                  ? 'لا توجد مخازن صرف نشطة مصرح بها لحسابك.'
                                  : 'No active authorized source warehouse is available for your account.'}
                              </div>
                            ) : (
                              <select
                                aria-label="Source Warehouse"
                                disabled={actionLoading}
                                value={selectedSourceWarehouseId}
                                onChange={(e) => void handleSelectSourceWarehouse(e.target.value)}
                                style={fieldStyle}
                              >
                                <option value="">{lang === 'ar' ? '— اختر المخزن —' : '— Select warehouse —'}</option>
                                {companyWarehouses.map((w) => (
                                  <option key={w.id} value={w.id}>
                                    {w.name} ({w.code})
                                  </option>
                                ))}
                              </select>
                            )}
                          </div>
                        )}
                      </div>
                      {approveError && (
                        <div
                          role="alert"
                          style={{
                            padding: '10px 12px',
                            borderRadius: '8px',
                            background: 'rgba(239,68,68,0.08)',
                            border: '1px solid rgba(239,68,68,0.35)',
                            color: 'var(--rose-text, #ef4444)',
                            fontSize: '13px',
                            fontWeight: 600,
                          }}
                        >
                          {approveError}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Reopen approved document dialog */}
                  {reopening && (
                    <div
                      role="dialog"
                      aria-label="Reopen Approved Document"
                      style={{
                        padding: '14px 16px',
                        background: 'rgba(245, 158, 11, 0.08)',
                        border: '1px solid #d97706',
                        borderRadius: '10px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '10px',
                      }}
                    >
                      <span style={{ fontSize: '12px', fontWeight: 600, color: '#b45309' }}>
                        {lang === 'ar' ? 'سبب إعادة فتح المستند المعتمد (إلزامي):' : 'Reopen Reason (Mandatory):'}
                      </span>
                      <textarea
                        rows={3}
                        value={reopenReason}
                        onChange={(e) => setReopenReason(e.target.value)}
                        placeholder={lang === 'ar' ? 'اكتب سبب إعادة الفتح...' : 'Explain why this approved document is being reopened...'}
                        style={{ ...fieldStyle, resize: 'vertical' }}
                      />
                      {reopenError && (
                        <div
                          role="alert"
                          style={{
                            padding: '10px 12px',
                            borderRadius: '8px',
                            background: 'rgba(239,68,68,0.08)',
                            border: '1px solid rgba(239,68,68,0.35)',
                            color: 'var(--rose-text, #ef4444)',
                            fontSize: '13px',
                            fontWeight: 600,
                          }}
                        >
                          {reopenError}
                        </div>
                      )}
                      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                        <Button variant="secondary" type="button" onClick={() => { setReopening(false); setReopenError(null) }}>
                          {lang === 'ar' ? 'إلغاء' : 'Cancel'}
                        </Button>
                        <button
                          type="button"
                          onClick={handleReopen}
                          disabled={actionLoading || !reopenReason.trim()}
                          style={{
                            padding: '8px 16px',
                            borderRadius: '8px',
                            border: 'none',
                            background: '#d97706',
                            color: '#fff',
                            fontWeight: 600,
                            fontSize: '13px',
                            cursor: actionLoading || !reopenReason.trim() ? 'not-allowed' : 'pointer',
                            opacity: actionLoading || !reopenReason.trim() ? 0.5 : 1,
                          }}
                        >
                          {lang === 'ar' ? 'تأكيد إعادة الفتح' : 'Confirm Reopen'}
                        </button>
                      </div>
                    </div>
                  )}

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
                    padding: '16px',
                  }}
                >
                  {previewLoading ? (
                    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '8px', color: '#cbd5e1', fontSize: '13px' }}>
                      <Loader2 size={24} className="animate-spin" />
                      <span>{lang === 'ar' ? 'جاري تحميل معاينة المستند...' : 'Loading document preview...'}</span>
                    </div>
                  ) : activePreviewError || !activePreviewUrl ? (
                    <div
                      role="alert"
                      style={{
                        maxWidth: '480px',
                        padding: '18px 20px',
                        borderRadius: '10px',
                        background: 'rgba(239, 68, 68, 0.12)',
                        border: '1px solid rgba(239, 68, 68, 0.45)',
                        color: '#fecaca',
                        textAlign: 'center',
                        fontSize: '13px',
                        lineHeight: 1.5,
                      }}
                    >
                      <div style={{ fontWeight: 700, marginBottom: '6px', color: '#fca5a5' }}>
                        {lang === 'ar' ? 'تعذر تحميل معاينة المستند' : 'Document preview could not be loaded'}
                      </div>
                      <div>
                        {lang === 'ar' ? 'معرف المستند:' : 'Document ID:'}{' '}
                        <code style={{ fontFamily: 'monospace', color: '#fff' }}>{doc.id}</code>
                      </div>
                      <div style={{ marginTop: '4px' }}>
                        {lang === 'ar' ? 'السبب:' : 'Reason:'}{' '}
                        <span>{activePreviewError || (lang === 'ar' ? 'ملف المعاينة غير متاح' : 'Preview file unavailable')}</span>
                      </div>
                    </div>
                  ) : doc.mime_type === 'application/pdf' ? (
                    <iframe
                      src={activePreviewUrl}
                      style={{ width: '100%', height: '600px', border: 'none' }}
                      title="PDF Preview"
                    />
                  ) : (
                    <img
                      src={activePreviewUrl}
                      alt="Invoice Preview"
                      onError={() => {
                        setPreviewBlobUrl(null)
                        setPreviewError('Image failed to decode in browser')
                      }}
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
    </>
  )
}
