import { useState, useRef, useMemo, useEffect } from 'react'
import {
  Upload,
  CheckCircle2,
  AlertCircle,
  FileSpreadsheet,
  Plus,
  Trash2,
  RefreshCw,
  Eye,
  ZoomIn,
  ZoomOut,
  HelpCircle,
  Sparkles,
  ArrowRight,
  ArrowLeft,
  X,
  FileText,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useT } from '@/lib/i18n'
import { emitDataChanged, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { crmService } from '@/lib/crm/crm-service'
import { sellOutApi } from '@/lib/sell-out/sell-out-service'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import {
  applyCustomerAccountSelection,
  getLineItemValidationErrors,
  hasSelectedCustomerAccount,
  isEligibleInvoicingClient,
  resolveCustomerAccountForPayload,
  validateConfirmInvoiceModal,
} from '@/lib/ocr/ocr-review-helpers'
import {
  recalculateInvoiceTotals,
  createEmptyInvoiceItem,
  type ExtractedInvoiceItem,
} from '@/lib/ocr/invoice-helpers'
import {
  formatValidationMessageForDisplay,
  mapOcrDocumentToFormState,
  type CustomerCandidate,
  type EmployeeCandidate,
} from '@/lib/ocr/ocr-review-view'
import { DuplicateDocumentError, filterLiveOcrMessages, ocrApi, type InvoiceDocumentRecord } from '@/lib/ocr/ocr-service'
import { exportSingleInvoiceToExcel } from '@/lib/export/excelInvoiceExport'
import { canPerformAction, useAuth } from '@/lib/auth'

export interface UploadInvoiceModalProps {
  isOpen: boolean
  onClose: () => void
  onSave: () => void
  currentUserName?: string
  currentUserId?: string
  role?: string
}

export function UploadInvoiceModal({
  isOpen,
  onClose,
  onSave,
  currentUserName = 'Alex Morgan',
  currentUserId,
  role = 'admin',
}: UploadInvoiceModalProps) {
  const { t, lang } = useT()
  const { user } = useAuth()
  const isManagerRole = ['admin', 'business_unit_manager'].includes(role)
  const isAuthorized = isManagerRole || role === 'rep'
  const [dbCustomers, setDbCustomers] = useState<Array<CustomerCandidate & { type?: string }>>([])
  const [dbEmployees, setDbEmployees] = useState<EmployeeCandidate[]>([])
  const [duplicateUploadAlert, setDuplicateUploadAlert] = useState<{
    existingDocumentId?: string
    existingDocumentNumber?: string
    existingStatus?: string
  } | null>(null)

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    Promise.allSettled([
      crmService.fetchUnifiedClients({ category: 'hco', limit: 200 }),
      sellOutApi.listDistributors({ is_active: true, page_size: 200 }),
      ocrApi.listCustomers(),
      ocrApi.listEmployees(),
    ]).then(([clientsRes, distsRes, ocrCustRes, empRes]) => {
      if (cancelled) return
      const merged: Array<CustomerCandidate & { type?: string }> = []
      const seen = new Set<string>()
      if (ocrCustRes.status === 'fulfilled') {
        for (const d of ocrCustRes.value.distributors || []) {
          if (!d?.id || seen.has(d.id)) continue
          seen.add(d.id)
          merged.push({ id: d.id, name: d.name, name_ar: d.name_ar || undefined, type: 'Distributor', kind: 'distributor' })
        }
        for (const w of ocrCustRes.value.warehouses || []) {
          if (!w?.id || seen.has(w.id)) continue
          seen.add(w.id)
          merged.push({ id: w.id, name: w.warehouse_name, distributorId: w.distributor_id, type: 'Warehouse', kind: 'warehouse' })
        }
        for (const h of (ocrCustRes.value.hcos || []) as Array<{ id: string; name: string; name_ar?: string | null; hco_type?: string | null }>) {
          if (!h?.id || seen.has(h.id)) continue
          if (h.hco_type && h.hco_type.toLowerCase() !== 'pharmacy') continue
          seen.add(h.id)
          merged.push({ id: h.id, name: h.name, name_ar: h.name_ar || undefined, type: (h.hco_type || 'HCO').toUpperCase(), kind: 'hco' })
        }
      }
      if (distsRes.status === 'fulfilled') {
        for (const d of distsRes.value || []) {
          if (!d?.id || seen.has(d.id)) continue
          seen.add(d.id)
          merged.push({ id: d.id, name: d.name, name_ar: d.name_ar || undefined, type: 'Distributor', kind: 'distributor' })
        }
      }
      if (clientsRes.status === 'fulfilled') {
        for (const c of clientsRes.value.items || []) {
          if (!c?.id || seen.has(c.id)) continue
          if (!isEligibleInvoicingClient(c)) continue
          seen.add(c.id)
          merged.push({ id: c.id, name: c.name, name_ar: c.name_ar || undefined, type: (c.entity_type || c.client_category || 'HCO').toUpperCase(), kind: 'hco' })
        }
      }
      setDbCustomers(merged)
      if (empRes.status === 'fulfilled') {
        setDbEmployees(empRes.value || [])
      }
    })
    return () => {
      cancelled = true
    }
  }, [isOpen])

  // Workflow stages: 'upload' | 'extracting' | 'review'
  const [stage, setStage] = useState<'upload' | 'extracting' | 'review'>('upload')
  const [file, setFile] = useState<{ name: string; size: string; dataUrl?: string } | null>(null)
  const [extractionProgress, setExtractionProgress] = useState(0)
  const [extractionStepText, setExtractionStepText] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  // Extracted & Editable Invoice State (never pre-filled with mock defaults)
  const [ocrDocumentId, setOcrDocumentId] = useState<string | null>(null)
  const [ocrDocumentNumber, setOcrDocumentNumber] = useState<string | null>(null)
  const [ocrOverallConfidence, setOcrOverallConfidence] = useState<number | null>(null)
  const [ocrValidationErrors, setOcrValidationErrors] = useState<string[]>([])
  const [ocrValidationWarnings, setOcrValidationWarnings] = useState<string[]>([])
  const [ocrRawText, setOcrRawText] = useState<string>('')
  const [showRawText, setShowRawText] = useState(false)
  const [showTechnicalDebug] = useState(false)
  const [extractedHeaderTotal, setExtractedHeaderTotal] = useState<number | null>(null)

  const [orderNumber, setOrderNumber] = useState('')
  const [duplicateDocNumber, setDuplicateDocNumber] = useState<string | null>(null)
  const [duplicateDocPreview, setDuplicateDocPreview] = useState<InvoiceDocumentRecord | null>(null)
  const [loadingDuplicate, setLoadingDuplicate] = useState(false)
  const [selectedCustomerId, setSelectedCustomerId] = useState('')
  const [selectedWarehouseId, setSelectedWarehouseId] = useState('')
  const [sourceWarehouses, setSourceWarehouses] = useState<WarehouseItem[]>([])
  const [warehouseLoadError, setWarehouseLoadError] = useState<string | null>(null)
  const [sourceWarehouseId, setSourceWarehouseId] = useState('')
  const [selectedHcoId, setSelectedHcoId] = useState('')
  const [customerName, setCustomerName] = useState('')
  const supplierName = 'Navigen Pharm'
  const [supplyDate, setSupplyDate] = useState('')
  const [employeeId, setEmployeeId] = useState('')
  const [employeeName, setEmployeeName] = useState('')
  const [whatsapp, setWhatsapp] = useState('')
  const [previousAccountBalance, setPreviousAccountBalance] = useState('')
  const [currentAccountBalance, setCurrentAccountBalance] = useState('')
  const [currency, setCurrency] = useState('EGP')
  const [paymentTerms, setPaymentTerms] = useState('')
  const [items, setItems] = useState<ExtractedInvoiceItem[]>([])
  const [confidenceMap, setConfidenceMap] = useState<Record<string, number>>({})
  const [uncertainFields, setUncertainFields] = useState<string[]>([])

  // Image preview zoom level
  const [imageZoom, setImageZoom] = useState(1)
  const [activeTab, setActiveTab] = useState<'review' | 'image'>('review')

  const [confirmDiscardOpen, setConfirmDiscardOpen] = useState(false)
  const [isDirty, setIsDirty] = useState(false)
  const [backendStatus, setBackendStatus] = useState<string | null>(null)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [pollPendingDocId, setPollPendingDocId] = useState<string | null>(null)

  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const progressTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const pollAbortRef = useRef<boolean>(false)

  // Totals calculated dynamically from items (incomplete rows are never forced to 0)
  const { subtotal, totalDiscount, totalTax, grandTotal, hasIncompleteLines } = useMemo(() => {
    return recalculateInvoiceTotals(items)
  }, [items])

  const lineIssues = useMemo(() => getLineItemValidationErrors(items), [items])

  const liveValidationState = useMemo(
    () => ({
      hasTotal: Number.isFinite(grandTotal) && grandTotal > 0,
      hasOrderNumber: orderNumber.trim().length > 0,
      hasCustomer: Boolean(selectedCustomerId || selectedHcoId || selectedWarehouseId),
      hasIncompleteLines,
      hasLineMathMismatch: lineIssues.length > 0,
      lineCount: items.length,
    }),
    [grandTotal, orderNumber, selectedCustomerId, selectedHcoId, selectedWarehouseId, hasIncompleteLines, lineIssues.length, items.length]
  )
  const liveValidationErrors = useMemo(
    () => filterLiveOcrMessages(ocrValidationErrors, liveValidationState),
    [ocrValidationErrors, liveValidationState]
  )
  const liveValidationWarnings = useMemo(
    () => filterLiveOcrMessages(ocrValidationWarnings, liveValidationState),
    [ocrValidationWarnings, liveValidationState]
  )

  const customerResolution = useMemo(
    () =>
      resolveCustomerAccountForPayload(
        { selectedCustomerId, selectedWarehouseId, selectedHcoId },
        dbCustomers
      ),
    [selectedCustomerId, selectedWarehouseId, selectedHcoId, dbCustomers]
  )

  const confirmValidation = useMemo(
    () =>
      validateConfirmInvoiceModal({
        isAuthorized,
        ocrDocumentId,
        orderNumber,
        hasAccount: customerResolution.hasAccount,
        itemsCount: items.length,
        hasIncompleteLines,
        lineIssues,
        liveValidationErrors,
        grandTotal,
      }),
    [
      isAuthorized,
      ocrDocumentId,
      orderNumber,
      customerResolution.hasAccount,
      items.length,
      hasIncompleteLines,
      lineIssues,
      liveValidationErrors,
      grandTotal,
    ]
  )

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      try {
        setWarehouseLoadError(null)
        const allItems: WarehouseItem[] = []
        let page = 1
        let totalPages = 1
        do {
          const res = await warehouseClient.list({ activeOnly: true, page, pageSize: 100 })
          allItems.push(...(res.items || []))
          totalPages = res.total_pages || 1
          page += 1
        } while (page <= totalPages)
        if (!cancelled) setSourceWarehouses(allItems)
      } catch (err) {
        if (!cancelled) {
          setSourceWarehouses([])
          setWarehouseLoadError(err instanceof Error ? err.message : 'Failed to load warehouses.')
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen])

  if (!isOpen) return null

  const resetAll = () => {
    pollAbortRef.current = true
    if (progressTimerRef.current) clearInterval(progressTimerRef.current)
    if (fileInputRef.current) fileInputRef.current.value = ''
    setStage('upload')
    setFile(null)
    setExtractionProgress(0)
    setExtractionStepText('')
    setIsSubmitting(false)
    setErrorMessage(null)
    setConfirmDiscardOpen(false)
    setIsDirty(false)
    setBackendStatus(null)
    setElapsedSeconds(0)
    setPollPendingDocId(null)
    setOcrDocumentId(null)
    setOcrDocumentNumber(null)
    setOcrOverallConfidence(null)
    setOcrValidationErrors([])
    setOcrValidationWarnings([])
    setOcrRawText('')
    setShowRawText(false)
    setExtractedHeaderTotal(null)
    setOrderNumber('')
    setDuplicateDocNumber(null)
    setDuplicateDocPreview(null)
    setDuplicateUploadAlert(null)
    setLoadingDuplicate(false)
    setSelectedCustomerId('')
    setSelectedWarehouseId('')
    setSelectedHcoId('')
    setSourceWarehouseId('')
    setCustomerName('')
    setSupplyDate('')
    setEmployeeId('')
    setEmployeeName('')
    setWhatsapp('')
    setPreviousAccountBalance('')
    setCurrentAccountBalance('')
    setCurrency('EGP')
    setPaymentTerms('')
    setItems([])
    setConfidenceMap({})
    setUncertainFields([])
    setImageZoom(1)
  }

  const handleClose = () => {
    resetAll()
    onClose()
  }

  const requestClose = () => {
    if (isSubmitting) return
    if (isDirty || stage === 'extracting') {
      setConfirmDiscardOpen(true)
      return
    }
    handleClose()
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0]
    if (!selected) return

    const sizeStr =
      selected.size > 1024 * 1024
        ? `${(selected.size / (1024 * 1024)).toFixed(1)} MB`
        : `${Math.round(selected.size / 1024)} KB`

    const reader = new FileReader()
    reader.onload = (event) => {
      const dataUrl = event.target?.result as string
      const fileData = { name: selected.name, size: sizeStr, dataUrl }
      setFile(fileData)
      startExtraction(fileData)
    }
    reader.readAsDataURL(selected)
  }

  const pollUntilTerminal = async (docId: string) => {
    const pollStart = Date.now()
    const maxWaitMs = 240_000
    let doc = await ocrApi.getDocumentDetails(docId)

    while ((doc.status === 'queued' || doc.status === 'processing') && !pollAbortRef.current) {
      const elapsed = Math.floor((Date.now() - pollStart) / 1000)
      setElapsedSeconds(elapsed)
      setBackendStatus(doc.status)
      if (doc.status === 'queued') {
        setExtractionProgress(35)
        setExtractionStepText(
          lang === 'ar'
            ? `في قائمة الانتظار (${doc.document_number}) — جاري بدء المعالجة المحلية...`
            : `Queued (${doc.document_number}) — waiting for local OCR worker...`
        )
      } else {
        setExtractionProgress(Math.min(92, 45 + Math.floor(elapsed * 0.7)))
        setExtractionStepText(
          lang === 'ar'
            ? `جاري قراءة النص واستخراج البنود محلياً (${elapsed} ثانية)...`
            : `Running local Arabic/English OCR extraction (${elapsed}s elapsed)...`
        )
      }

      if (Date.now() - pollStart >= maxWaitMs) {
        setPollPendingDocId(doc.id)
        setStage('upload')
        setErrorMessage(
          lang === 'ar'
            ? `لا تزال معالجة OCR جارية للمستند ${doc.document_number}. اضغط "متابعة الانتظار" دون إعادة الرفع.`
            : `OCR is still processing document ${doc.document_number}. Click "Continue Waiting" to resume without re-uploading.`
        )
        return
      }

      await new Promise((r) => setTimeout(r, 2000))
      if (pollAbortRef.current) return
      doc = await ocrApi.getDocumentDetails(doc.id)
    }

    if (pollAbortRef.current) return

    if (doc.status === 'failed') {
      setPollPendingDocId(doc.id)
      setBackendStatus('failed')
      throw new Error(doc.jobs?.[0]?.error_message || 'OCR extraction failed.')
    }

    if (doc.status !== 'needs_review' && doc.status !== 'extracted' && doc.status !== 'approved' && doc.status !== 'rejected') {
      throw new Error(`Unexpected document status '${doc.status}' returned from OCR service.`)
    }

    const mapped = mapOcrDocumentToFormState(doc, dbCustomers, dbEmployees)
    if (progressTimerRef.current) clearInterval(progressTimerRef.current)
    setExtractionProgress(100)
    setBackendStatus(doc.status)
    setPollPendingDocId(null)
    setDuplicateUploadAlert(null)
    setExtractionStepText(lang === 'ar' ? 'اكتمل الاستخراج بنجاح!' : 'Extraction completed successfully!')

    setOcrDocumentId(mapped.documentId)
    setOcrDocumentNumber(mapped.documentNumber)
    setOcrOverallConfidence(mapped.overallConfidence)
    setOcrValidationErrors(mapped.validationErrors)
    setOcrValidationWarnings(mapped.validationWarnings)
    setOcrRawText(mapped.rawText)
    setExtractedHeaderTotal(mapped.totalAmount)

    setOrderNumber(mapped.orderNumber)
    setDuplicateDocNumber(mapped.duplicateDocumentNumber)
    setDuplicateDocPreview(null)
    setSupplyDate(mapped.supplyDate)
    setEmployeeId(mapped.employeeId)
    setEmployeeName(mapped.employeeName)
    setWhatsapp(mapped.whatsapp)
    setCustomerName(mapped.customerName)
    setSelectedCustomerId(mapped.selectedCustomerId)
    setSelectedWarehouseId(mapped.selectedWarehouseId)
    setSelectedHcoId(mapped.selectedHcoId)
    setSourceWarehouseId(doc.source_warehouse_id || '')
    setPreviousAccountBalance(mapped.previousAccountBalance != null ? String(mapped.previousAccountBalance) : '')
    setCurrentAccountBalance(mapped.currentAccountBalance != null ? String(mapped.currentAccountBalance) : '')
    setCurrency(mapped.currency || 'EGP')
    setPaymentTerms(mapped.paymentTerms)
    setItems(mapped.items)
    setConfidenceMap(mapped.confidenceMap)
    setUncertainFields(mapped.uncertainFields)
    setIsDirty(false)
    setStage('review')
  }

  const handleInspectExistingDuplicateDoc = async (docId: string) => {
    setErrorMessage(null)
    setStage('extracting')
    setBackendStatus('loading')
    setExtractionStepText(lang === 'ar' ? 'جاري تحميل المستند الموجود...' : 'Loading existing document...')
    try {
      const existing = await ocrApi.getDocumentDetails(docId)
      if (existing.status === 'queued' || existing.status === 'processing') {
        await pollUntilTerminal(existing.id)
        return
      }
      const mapped = mapOcrDocumentToFormState(existing, dbCustomers, dbEmployees)
      setExtractionProgress(100)
      setBackendStatus(existing.status)
      setPollPendingDocId(existing.status === 'failed' ? existing.id : null)
      setDuplicateUploadAlert(null)
      setOcrDocumentId(mapped.documentId)
      setOcrDocumentNumber(mapped.documentNumber)
      setOcrOverallConfidence(mapped.overallConfidence)
      setOcrValidationErrors(mapped.validationErrors)
      setOcrValidationWarnings(mapped.validationWarnings)
      setOcrRawText(mapped.rawText)
      setExtractedHeaderTotal(mapped.totalAmount)
      setOrderNumber(mapped.orderNumber)
      setDuplicateDocNumber(mapped.duplicateDocumentNumber)
      setDuplicateDocPreview(null)
      setSupplyDate(mapped.supplyDate)
      setEmployeeId(mapped.employeeId)
      setEmployeeName(mapped.employeeName)
      setWhatsapp(mapped.whatsapp)
      setCustomerName(mapped.customerName)
      setSelectedCustomerId(mapped.selectedCustomerId)
      setSelectedWarehouseId(mapped.selectedWarehouseId)
      setSelectedHcoId(mapped.selectedHcoId)
      setSourceWarehouseId(existing.source_warehouse_id || '')
      setPreviousAccountBalance(mapped.previousAccountBalance != null ? String(mapped.previousAccountBalance) : '')
      setCurrentAccountBalance(mapped.currentAccountBalance != null ? String(mapped.currentAccountBalance) : '')
      setCurrency(mapped.currency || 'EGP')
      setPaymentTerms(mapped.paymentTerms)
      setItems(mapped.items)
      setConfidenceMap(mapped.confidenceMap)
      setUncertainFields(mapped.uncertainFields)
      setIsDirty(false)
      setStage('review')
    } catch (err: any) {
      setStage('upload')
      setErrorMessage(err?.message || 'Failed to load existing document.')
    }
  }

  const startExtraction = async (fileData: { name: string; size: string; dataUrl?: string }) => {
    pollAbortRef.current = false
    setStage('extracting')
    setExtractionProgress(15)
    setBackendStatus('uploading')
    setElapsedSeconds(0)
    setPollPendingDocId(null)
    setDuplicateUploadAlert(null)
    setExtractionStepText(lang === 'ar' ? 'جاري رفع ملف الفاتورة...' : 'Uploading invoice document...')
    setErrorMessage(null)

    if (progressTimerRef.current) clearInterval(progressTimerRef.current)

    try {
      if (!fileData.dataUrl) {
        throw new Error('No document file content available for OCR upload.')
      }

      const res = await fetch(fileData.dataUrl)
      const blob = await res.blob()
      const uploadFile = new File([blob], fileData.name || 'invoice.jpg', { type: blob.type || 'image/jpeg' })
      const uploadedDoc = await ocrApi.uploadDocument(uploadFile, true)
      if (pollAbortRef.current) return

      setOcrDocumentId(uploadedDoc.id)
      setOcrDocumentNumber(uploadedDoc.document_number)
      setBackendStatus(uploadedDoc.status)
      setExtractionProgress(30)
      setExtractionStepText(
        lang === 'ar'
          ? `تم الرفع (${uploadedDoc.document_number}) — جاري استخراج البيانات...`
          : `Uploaded (${uploadedDoc.document_number}) — awaiting OCR extraction...`
      )

      await pollUntilTerminal(uploadedDoc.id)
    } catch (err: any) {
      if (progressTimerRef.current) clearInterval(progressTimerRef.current)
      if (err instanceof DuplicateDocumentError) {
        setDuplicateUploadAlert({
          existingDocumentId: err.existingDocumentId,
          existingDocumentNumber: err.existingDocumentNumber,
          existingStatus: err.existingStatus,
        })
        if (err.existingStatus === 'failed' && err.existingDocumentId) {
          setPollPendingDocId(err.existingDocumentId)
          setBackendStatus('failed')
        }
      }
      setStage('upload')
      setErrorMessage(
        err?.message ||
          (lang === 'ar'
            ? 'تعذر استخراج بيانات الفاتورة. يرجى المحاولة مرة أخرى.'
            : 'Failed to extract invoice data. Please try again.')
      )
    }
  }

  const handleResumePolling = async () => {
    if (!pollPendingDocId) return
    pollAbortRef.current = false
    setErrorMessage(null)
    setStage('extracting')
    try {
      await pollUntilTerminal(pollPendingDocId)
    } catch (err: any) {
      setStage('upload')
      setErrorMessage(err?.message || 'Failed to check OCR status.')
    }
  }

  const handleRetryFailedOcr = async () => {
    if (!pollPendingDocId) return
    pollAbortRef.current = false
    setErrorMessage(null)
    setStage('extracting')
    setBackendStatus('queued')
    setExtractionProgress(25)
    setExtractionStepText(lang === 'ar' ? 'جاري إعادة تشغيل OCR...' : 'Restarting OCR extraction...')
    try {
      await ocrApi.reviewDocument(pollPendingDocId, 'retry')
      await pollUntilTerminal(pollPendingDocId)
    } catch (err: any) {
      setStage('upload')
      setErrorMessage(err?.message || 'Retry failed.')
    }
  }

  const handleAddItemRow = () => {
    setIsDirty(true)
    setItems((prev) => [...prev, createEmptyInvoiceItem()])
  }

  const handleRemoveItemRow = (id: string) => {
    setIsDirty(true)
    setItems((prev) => prev.filter((it) => it.id !== id))
  }

  const handleInspectDuplicate = async () => {
    if (!duplicateDocNumber) return
    setLoadingDuplicate(true)
    try {
      const matches = await ocrApi.getDocuments({ search: duplicateDocNumber, limit: 1 })
      if (matches && matches.length > 0) {
        const detail = await ocrApi.getDocumentDetails(matches[0].id)
        setDuplicateDocPreview(detail)
      }
    } catch {
      // Non-fatal preview failure
    } finally {
      setLoadingDuplicate(false)
    }
  }

  const handleItemChange = (id: string, field: keyof ExtractedInvoiceItem, value: number | string | null) => {
    setIsDirty(true)
    setItems((prev) =>
      prev.map((it) => {
        if (it.id !== id) return it
        const updated: ExtractedInvoiceItem = { ...it, [field]: value }
        if (field === 'quantity' || field === 'unitPrice' || field === 'discount' || field === 'discountValue' || field === 'discountType' || field === 'tax') {
          const q = updated.quantity
          const p = updated.unitPrice
          const tx = updated.tax
          const missing: string[] = []
          if (q === null || q === undefined) missing.push('quantity')
          if (p === null || p === undefined) missing.push('unit_price')
          if (q !== null && q !== undefined && p !== null && p !== undefined) {
            const sub = q * p
            let effDisc = Number(updated.discount ?? 0)
            if (updated.discountType === 'percentage' && updated.discountValue != null) {
              effDisc = Number((sub * (Math.max(0, Number(updated.discountValue)) / 100)).toFixed(2))
            } else if (updated.discountType === 'fixed' && updated.discountValue != null) {
              effDisc = Math.max(0, Number(updated.discountValue))
            } else if (updated.discountType === 'none') {
              effDisc = 0
            }
            updated.discount = effDisc
            updated.lineTotal = Number(Math.max(0, sub - effDisc + (tx ?? 0)).toFixed(2))
            updated.isIncomplete = false
            updated.missingFields = []
            updated.isUncertain = false
            updated.confidence = 100
          } else {
            missing.push('line_total')
            updated.lineTotal = null
            updated.isIncomplete = true
            updated.missingFields = missing
            updated.isUncertain = true
          }
        } else {
          updated.isUncertain = Boolean(updated.isIncomplete)
          if (!updated.isIncomplete) updated.confidence = 100
        }
        return updated
      })
    )
  }

  const handleExportSingleExcel = () => {
    if (!canPerformAction('canExport', user?.role, user)) {
      setErrorMessage(lang === 'ar' ? 'ليس لديك صلاحية تصدير البيانات.' : "You don't have permission to export data.")
      return
    }
    const activeCustomer = dbCustomers.find((c) => c.id === (selectedWarehouseId || selectedHcoId || selectedCustomerId))
    exportSingleInvoiceToExcel({
      id: orderNumber.trim() || 'INV-DRAFT',
      customerId: selectedCustomerId || selectedHcoId || '',
      originalAmount: grandTotal,
      name: orderNumber.trim() || 'INV-DRAFT',
      meta: '',
      source: 'Web upload',
      dateRange: 'This month',
      invoiceNumber: orderNumber.trim() || 'INV-DRAFT',
      customerName: activeCustomer?.name || customerName || 'Customer',
      supplierName,
      issueDate: supplyDate,
      dueDate: '',
      currency,
      paymentTerms,
      items: items.map((item) => ({
        ...item,
        quantity: item.quantity ?? 0,
        unitPrice: item.unitPrice ?? 0,
        discount: item.discount ?? 0,
        tax: item.tax ?? 0,
        total: item.lineTotal ?? 0,
      })),
      subtotal,
      totalDiscount,
      totalTax,
      status: 'Pending',
      repName: employeeName || currentUserName,
    })
  }

  const handleConfirmInvoice = async () => {
    setErrorMessage(null)
    if (isSubmitting) return

    if (!confirmValidation.valid) {
      setErrorMessage(
        confirmValidation.error ||
          (lang === 'ar' ? 'يرجى استكمال الحقول المطلوبة قبل الحفظ.' : 'Please resolve the validation blockers before saving.')
      )
      return
    }

    if (!ocrDocumentId) return

    const {
      effectiveDistributorId,
      effectiveWarehouseId,
      effectiveHcoId,
    } = customerResolution

    setIsSubmitting(true)

    try {
      const updatesPayload: Record<string, any> = {
        order_number: orderNumber.trim() || null,
        supply_date: supplyDate || null,
        employee_id: employeeId || null,
        employee_name: employeeName.trim() || null,
        whatsapp: whatsapp.trim() || null,
        customer_name: customerName.trim() || null,
        distributor_id: effectiveDistributorId,
        distributor_warehouse_id: effectiveWarehouseId,
        source_warehouse_id: sourceWarehouseId || null,
        hco_id: effectiveHcoId,
        previous_account_balance: previousAccountBalance !== '' ? Number(previousAccountBalance) : null,
        current_account_balance: currentAccountBalance !== '' ? Number(currentAccountBalance) : null,
        currency: currency || 'EGP',
        subtotal,
        discount_total: totalDiscount,
        tax_amount: totalTax,
        total_amount: grandTotal,
        lines: items.map((it) => ({
          id: it.id && !String(it.id).startsWith('item-') && !String(it.id).startsWith('ocr-line-') ? it.id : undefined,
          product_name: it.productName || 'Unspecified Product',
          description: it.productName || 'Unspecified Product',
          quantity: it.quantity,
          unit_price: it.unitPrice,
          discount_value: it.discountValue ?? it.discount ?? 0,
          discount_type: it.discountType || 'none',
          discount: it.discount ?? 0,
          tax_amount: it.tax ?? 0,
          line_total: it.lineTotal,
          batch_number: it.batchNumber || null,
          expiry_date: it.expiryDate || null,
          location: it.location || null,
        })),
      }

      // Persist reviewed corrections and create a Pending ('draft') Invoice in a single atomic, idempotent step.
      // Approval/Issuing remains a separate Admin-only action in the Invoices module.
      const confirmRes = await ocrApi.confirmInvoice(ocrDocumentId, updatesPayload)
      emitDataChanged('invoices', 'sell-in')
      showSuccessToast(
        confirmRes.message ||
          (lang === 'ar'
            ? `تم إنشاء الفاتورة المعلقة (${confirmRes.invoice_number}) بنجاح.`
            : `Pending invoice (${confirmRes.invoice_number}) created successfully.`)
      )

      handleClose()
      onSave()
    } catch (err: any) {
      setIsSubmitting(false)
      setErrorMessage(err?.message || 'Failed to save reviewed OCR invoice.')
    }
  }

  return (
    <StandardModal
      isOpen={isOpen}
      title={lang === 'ar' ? 'رفع ومراجعة الفاتورة الذكية' : 'Smart Invoice Upload & OCR Review'}
      kicker={lang === 'ar' ? 'التعرف الضوئي على المستندات' : 'Intelligent Document Extraction'}
      onClose={requestClose}
      size="lg"
      closeDisabled={isSubmitting}
      closeOnBackdrop={false}
      closeOnEscape={false}
      footer={
        stage === 'review' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', width: '100%' }}>
            {errorMessage && (
              <div
                role="alert"
                style={{
                  padding: '8px 12px',
                  borderRadius: '8px',
                  background: 'rgba(239, 68, 68, 0.1)',
                  border: '1px solid rgba(239, 68, 68, 0.35)',
                  color: 'var(--rose-text, #ef4444)',
                  fontSize: '12px',
                  fontWeight: 600,
                }}
              >
                {errorMessage}
              </div>
            )}
            {confirmValidation.blockers.length > 0 && !errorMessage && (
              <div
                role="status"
                style={{
                  padding: '8px 12px',
                  borderRadius: '8px',
                  background: 'rgba(245, 158, 11, 0.1)',
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                  color: '#b45309',
                  fontSize: '12px',
                  fontWeight: 600,
                }}
              >
                {lang === 'ar'
                  ? `الاعتماد محجوب: ${confirmValidation.blockers[0]}`
                  : `Approval blocked: ${confirmValidation.blockers[0]}`}
              </div>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <Button variant="secondary" type="button" onClick={requestClose} disabled={isSubmitting}>
                {lang === 'ar' ? 'إلغاء' : 'Cancel'}
              </Button>
              <Button
                variant="primary"
                type="button"
                onClick={handleConfirmInvoice}
                disabled={isSubmitting || !isAuthorized}
                loading={isSubmitting}
              >
                <CheckCircle2 size={16} data-icon="inline-start" />
                {isSubmitting
                  ? (lang === 'ar' ? 'جارٍ الحفظ والتسجيل...' : 'Saving Invoice...')
                  : (lang === 'ar' ? 'تأكيد وحفظ الفاتورة في النظام' : 'Confirm & Save Invoice')}
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="secondary" type="button" onClick={requestClose} disabled={isSubmitting}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
        )
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        {confirmDiscardOpen && (
          <div
            role="alertdialog"
            aria-label="Discard unsaved changes"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '10px',
              padding: '12px 14px',
              borderRadius: '10px',
              background: 'rgba(245, 158, 11, 0.12)',
              border: '1px solid rgba(245, 158, 11, 0.45)',
              fontSize: '13px',
            }}
          >
            <span style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
              {lang === 'ar'
                ? 'لديك تعديلات غير محفوظة أو عملية قيد التشغيل. هل تريد تجاهل التعديلات والإغلاق؟'
                : 'You have unsaved OCR changes or active processing. Discard and close?'}
            </span>
            <div style={{ display: 'flex', gap: '8px' }}>
              <Button variant="secondary" type="button" onClick={() => setConfirmDiscardOpen(false)}>
                {lang === 'ar' ? 'متابعة التعديل' : 'Keep Editing'}
              </Button>
              <Button variant="primary" type="button" onClick={handleClose}>
                {lang === 'ar' ? 'تجاهل وإغلاق' : 'Discard & Close'}
              </Button>
            </div>
          </div>
        )}
        {/* Error notification banner */}
        {!isAuthorized && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '12px 14px',
              borderRadius: '8px',
              background: 'rgba(239, 68, 68, 0.1)',
              border: '1px solid rgba(239, 68, 68, 0.3)',
              color: 'var(--rose-text, #ef4444)',
              fontSize: '13px',
              fontWeight: 600,
            }}
          >
            <AlertCircle size={18} />
            <span>
              {lang === 'ar'
                ? 'غير مصرح: لا تملك صلاحية رفع أو إنشاء فواتير جديدة.'
                : 'Unauthorized: Your role does not have permission to upload or create invoices.'}
            </span>
          </div>
        )}

        {errorMessage && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '8px',
              padding: '10px 14px',
              borderRadius: '8px',
              background: 'rgba(239, 68, 68, 0.1)',
              border: '1px solid rgba(239, 68, 68, 0.3)',
              color: 'var(--rose-text, #ef4444)',
              fontSize: '13px',
              fontWeight: 500,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <AlertCircle size={16} />
              <span>{errorMessage}</span>
            </div>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {duplicateUploadAlert?.existingDocumentId && (
                <Button
                  variant="secondary"
                  type="button"
                  onClick={() => handleInspectExistingDuplicateDoc(duplicateUploadAlert.existingDocumentId!)}
                >
                  <Eye size={14} style={{ marginInlineEnd: '4px' }} />
                  {lang === 'ar'
                    ? `فحص المستند الموجود (${duplicateUploadAlert.existingDocumentNumber || 'DOC'})`
                    : `Inspect ${duplicateUploadAlert.existingDocumentNumber || 'Existing Document'}`}
                </Button>
              )}
              {pollPendingDocId && (
                <>
                  {backendStatus === 'failed' ? (
                    <Button variant="secondary" type="button" onClick={handleRetryFailedOcr}>
                      <RefreshCw size={13} style={{ marginInlineEnd: '4px' }} />
                      {lang === 'ar' ? 'إعادة المحاولة' : 'Retry OCR'}
                    </Button>
                  ) : (
                    <Button variant="secondary" type="button" onClick={handleResumePolling}>
                      <RefreshCw size={13} style={{ marginInlineEnd: '4px' }} />
                      {lang === 'ar' ? 'متابعة الانتظار' : 'Continue Waiting'}
                    </Button>
                  )}
                </>
              )}
            </div>
          </div>
        )}

        {/* STAGE 1: UPLOAD ZONE */}
        {stage === 'upload' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div
              className="upload-zone"
              onClick={() => fileInputRef.current?.click()}
              style={{
                cursor: 'pointer',
                border: '2px dashed var(--border-soft, #cbd5e1)',
                borderRadius: '16px',
                padding: '36px 20px',
                textAlign: 'center',
                background: 'var(--surface-raised, rgba(0,0,0,0.02))',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '12px',
                transition: 'border-color 0.2s',
              }}
            >
              <div
                style={{
                  width: '56px',
                  height: '56px',
                  borderRadius: '50%',
                  background: 'var(--ocean-tint, rgba(2, 132, 199, 0.1))',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: 'var(--ocean, #0284c7)',
                }}
              >
                <Upload size={28} />
              </div>
              <div>
                <strong style={{ fontSize: '15px', color: 'var(--heading-text)', display: 'block', marginBottom: '4px' }}>
                  {lang === 'ar' ? 'اسحب وأفلت صورة الفاتورة هنا، أو انقر للاختيار' : 'Drag & drop invoice image here, or browse files'}
                </strong>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                  {lang === 'ar'
                    ? 'يدعم صور الفواتير بجميع التنسيقات (PNG, JPG, JPEG, WEBP) بمختلف اللغات والتخطيطات'
                    : 'Supports invoice images (PNG, JPG, JPEG, WEBP) across flexible layouts and multi-item tables'}
                </span>
              </div>
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                accept="image/*,.pdf"
                style={{ display: 'none' }}
              />
              <Button variant="secondary" type="button" onClick={(e) => { e.stopPropagation(); fileInputRef.current?.click() }}>
                {lang === 'ar' ? 'اختيار ملف الفاتورة' : 'Select Invoice File'}
              </Button>
            </div>

            {/* Template-free flexibility note */}
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '10px',
                background: 'var(--paper, #fff)',
                border: '1px solid var(--border-subtle, #e2e8f0)',
                fontSize: '12px',
                color: 'var(--muted-text)',
                display: 'flex',
                alignItems: 'flex-start',
                gap: '10px',
              }}
            >
              <Sparkles size={18} color="var(--ocean, #0284c7)" style={{ flexShrink: 0, marginTop: '2px' }} />
              <div>
                <strong style={{ color: 'var(--heading-text)', display: 'block', marginBottom: '2px' }}>
                  {lang === 'ar' ? 'مرونة المعالجة والتعرف الذكي' : 'Template-Agnostic Extraction'}
                </strong>
                <span>
                  {lang === 'ar'
                    ? 'النموذج مصمم لاستيعاب الفواتير الطبية والمستودعات بمختلف التصاميم وعدد البنود المتغير دون التقيد بقالب ثابت.'
                    : 'Engineered to handle varied supplier layouts, dynamic product tables, discounts, and tax structures seamlessly.'}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* STAGE 2: OCR EXTRACTION LOADING */}
        {stage === 'extracting' && (
          <div
            style={{
              padding: '40px 20px',
              textAlign: 'center',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '18px',
            }}
          >
            <div
              style={{
                width: '64px',
                height: '64px',
                borderRadius: '50%',
                background: 'rgba(2, 132, 199, 0.12)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--ocean, #0284c7)',
                animation: 'spin 2s linear infinite',
              }}
            >
              <RefreshCw size={32} />
            </div>

            <div>
              <h4 style={{ margin: '0 0 6px', fontSize: '17px', fontWeight: 600 }}>
                {backendStatus === 'uploading'
                  ? (lang === 'ar' ? 'جاري رفع ملف الفاتورة...' : 'Uploading Invoice Document...')
                  : backendStatus === 'queued'
                    ? (lang === 'ar' ? 'تم استلام الملف — في قائمة انتظار OCR' : 'Document Queued — Waiting for OCR...')
                    : (lang === 'ar' ? 'جاري تحليل واستخراج بيانات الفاتورة...' : 'Extracting Invoice Data with Local OCR...')}
              </h4>
              <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text)' }}>
                {extractionStepText}
              </p>
              {ocrDocumentNumber && (
                <p style={{ margin: '6px 0 0', fontSize: '12px', fontFamily: 'monospace', color: 'var(--heading-text)' }}>
                  {ocrDocumentNumber} · {String(backendStatus || 'processing').toUpperCase()} · {elapsedSeconds}s
                </p>
              )}
            </div>

            <div style={{ width: '100%', maxWidth: '380px', height: '8px', background: 'var(--border-soft, #e2e8f0)', borderRadius: '99px', overflow: 'hidden' }}>
              <div
                style={{
                  height: '100%',
                  width: `${extractionProgress}%`,
                  background: 'var(--ocean, #0284c7)',
                  borderRadius: '99px',
                  transition: 'width 0.3s ease-out',
                }}
              />
            </div>
            <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>{extractionProgress}%</span>
          </div>
        )}

        {/* STAGE 3: REVIEW & EDITING STAGE */}
        {stage === 'review' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Header Control Bar: Document Info & Actions */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                flexWrap: 'wrap',
                gap: '10px',
                padding: '12px 16px',
                borderRadius: '12px',
                background: 'var(--paper, #fff)',
                border: '1px solid var(--border-subtle, #e2e8f0)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div
                  style={{
                    width: '36px',
                    height: '36px',
                    borderRadius: '8px',
                    background: 'rgba(22, 163, 74, 0.1)',
                    color: 'var(--green-text, #16a34a)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <CheckCircle2 size={20} />
                </div>
                <div>
                  <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                    {file?.name || 'invoice-document.jpg'} ({file?.size || '1.1 MB'})
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px' }}>
                    {ocrDocumentNumber ? `OCR Doc: ${ocrDocumentNumber}` : ''}
                    {ocrDocumentId ? ` (${ocrDocumentId.slice(0, 8)}…)` : ''}
                    {liveValidationWarnings.length > 0 || (ocrOverallConfidence !== null && ocrOverallConfidence < 70)
                      ? ` · ${lang === 'ar' ? 'يحتاج مراجعة' : 'Needs review'}`
                      : ocrDocumentNumber
                        ? ` · ${lang === 'ar' ? 'جاهز للمراجعة' : 'Ready for review'}`
                        : ''}
                    {!ocrDocumentNumber ? (lang === 'ar' ? 'مرحلة التحقق والمراجعة المحاسبية' : 'Extraction Stage: Ready for Review & Verification') : ''}
                  </div>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                {/* Replace File Button */}
                <Button
                  variant="secondary"
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  style={{ height: '32px', fontSize: '12px', padding: '0 10px' }}
                >
                  <RefreshCw size={13} style={{ marginInlineEnd: '4px' }} />
                  {lang === 'ar' ? 'استبدال المستند' : 'Replace Image'}
                </Button>
                {/* Export to Excel for this single reviewed invoice */}
                <Button
                  variant="secondary"
                  type="button"
                  onClick={handleExportSingleExcel}
                  style={{
                    height: '32px',
                    fontSize: '12px',
                    padding: '0 10px',
                    color: 'var(--green-text, #16a34a)',
                    borderColor: 'rgba(22, 163, 74, 0.4)',
                  }}
                >
                  <FileSpreadsheet size={14} style={{ marginInlineEnd: '4px' }} />
                  {lang === 'ar' ? 'تصدير لإكسيل (XML)' : 'Export Excel (XML)'}
                </Button>
              </div>
            </div>

            {/* Validation Errors, Warnings & Raw OCR Text */}
            {(liveValidationErrors.length > 0 || liveValidationWarnings.length > 0 || (showTechnicalDebug && Boolean(ocrRawText))) && (
              <div
                style={{
                  padding: '10px 14px',
                  borderRadius: '10px',
                  background: 'rgba(245, 158, 11, 0.08)',
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '4px',
                  fontSize: '12px',
                }}
              >
                {liveValidationErrors.map((errMsg, i) => (
                  <div key={`err-${i}`} style={{ color: 'var(--rose-text, #ef4444)', fontWeight: 600 }}>
                    • {errMsg}
                  </div>
                ))}
                {liveValidationWarnings.map((warnMsg, i) => (
                  <div key={`warn-${i}`} style={{ color: '#d97706', fontSize: '13px' }}>
                    • {formatValidationMessageForDisplay(warnMsg, lang)}
                  </div>
                ))}
                {duplicateDocNumber && (
                  <div style={{ marginTop: '4px', display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <Button
                      variant="secondary"
                      type="button"
                      onClick={handleInspectDuplicate}
                      loading={loadingDuplicate}
                      style={{ height: '26px', fontSize: '11px', padding: '0 10px' }}
                    >
                      <Eye size={12} style={{ marginInlineEnd: '4px' }} />
                      {lang === 'ar' ? `فحص المستند الموجود (${duplicateDocNumber})` : `Inspect Existing Document (${duplicateDocNumber})`}
                    </Button>
                    {duplicateDocPreview && (
                      <span style={{ fontSize: '11px', color: 'var(--heading-text)' }}>
                        {duplicateDocPreview.document_number} · Status: <strong>{duplicateDocPreview.status}</strong>
                        {duplicateDocPreview.total_amount != null ? ` · Total: ${duplicateDocPreview.total_amount}` : ''}
                      </span>
                    )}
                  </div>
                )}
                {showTechnicalDebug && ocrRawText && (
                  <div style={{ marginTop: '4px' }}>
                    <button
                      type="button"
                      onClick={() => setShowRawText((v) => !v)}
                      style={{
                        background: 'none',
                        border: 'none',
                        padding: 0,
                        color: 'var(--ocean, #0284c7)',
                        fontSize: '11px',
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      {showRawText
                        ? (lang === 'ar' ? 'إخفاء النص المستخرج الخام' : 'Hide Raw OCR Text')
                        : (lang === 'ar' ? 'عرض النص المستخرج الخام' : 'Show Raw OCR Text')}
                    </button>
                    {showRawText && (
                      <pre
                        dir="auto"
                        style={{
                          marginTop: '6px',
                          padding: '8px 10px',
                          background: 'var(--surface)',
                          borderRadius: '6px',
                          border: '1px solid var(--border-soft)',
                          fontSize: '11px',
                          whiteSpace: 'pre-wrap',
                          maxHeight: '160px',
                          overflowY: 'auto',
                        }}
                      >
                        {ocrRawText}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Mobile / Tablet Tab switch for Document Image vs Form */}
            <div
              style={{
                display: 'flex',
                gap: '8px',
                borderBottom: '1px solid var(--border-soft, #e2e8f0)',
                paddingBottom: '8px',
              }}
            >
              <button
                type="button"
                onClick={() => setActiveTab('review')}
                style={{
                  background: activeTab === 'review' ? 'var(--ocean, #0284c7)' : 'transparent',
                  color: activeTab === 'review' ? '#fff' : 'var(--muted-text)',
                  border: 'none',
                  borderRadius: '6px',
                  padding: '6px 14px',
                  fontSize: '13px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                <FileText size={15} />
                <span>{lang === 'ar' ? 'بيانات الفاتورة والأصناف' : 'Invoice Data & Line Items'}</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab('image')}
                style={{
                  background: activeTab === 'image' ? 'var(--ocean, #0284c7)' : 'transparent',
                  color: activeTab === 'image' ? '#fff' : 'var(--muted-text)',
                  border: 'none',
                  borderRadius: '6px',
                  padding: '6px 14px',
                  fontSize: '13px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                <Eye size={15} />
                <span>{lang === 'ar' ? 'معاينة صورة المستند الأصلية' : 'Document Image Preview'}</span>
              </button>
            </div>

            {/* TAB 1: FORM REVIEW & DYNAMIC ITEMS TABLE */}
            {activeTab === 'review' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                {/* SECTION 1: HEADER FIELDS */}
                <div
                  style={{
                    background: 'var(--paper, #fff)',
                    border: '1px solid var(--border-subtle, #e2e8f0)',
                    borderRadius: '12px',
                    padding: '16px',
                  }}
                >
                  <h4 style={{ margin: '0 0 14px', fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                    {lang === 'ar' ? '1. الحقول الرئيسية للفاتورة' : '1. Canonical Invoice Fields'}
                  </h4>

                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                      gap: '16px',
                    }}
                  >
                    {/* 1. رقم الطلب (Order Number) */}
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                        <label style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'رقم الطلب (اختياري)' : 'رقم الطلب (Order Number - Optional)'}
                        </label>
                        <span style={{ fontSize: '12px', color: orderNumber ? '#16a34a' : 'var(--muted-text)', fontWeight: 600 }}>
                          {orderNumber ? (lang === 'ar' ? 'تم التحقق' : 'Verified') : (lang === 'ar' ? 'اختياري' : 'Optional')}
                        </span>
                      </div>
                      <input
                        type="text"
                        value={orderNumber}
                        placeholder={lang === 'ar' ? 'اختياري — أدخل رقم الطلب إن وجد' : 'Optional — enter order number if available'}
                        onChange={(e) => { setIsDirty(true); setOrderNumber(e.target.value) }}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-soft, #cbd5e1)',
                          background: 'var(--surface-raised)',
                          color: 'var(--heading-text)',
                          fontSize: '15px',
                        }}
                      />
                    </div>

                    {/* Source Warehouse */}
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                        <label style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'مخزن الصرف (Source Warehouse)' : 'Source Warehouse'}
                        </label>
                      </div>
                      <select
                        value={sourceWarehouseId}
                        onChange={(e) => { setIsDirty(true); setSourceWarehouseId(e.target.value) }}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-soft, #cbd5e1)',
                          background: 'var(--surface-raised)',
                          color: 'var(--heading-text)',
                          fontSize: '14px',
                        }}
                      >
                        <option value="">
                          {lang === 'ar' ? 'اختر مخزن الصرف (مطلوب عند الإصدار)...' : 'Select source warehouse (required to issue)...'}
                        </option>
                        {sourceWarehouses.map((w) => (
                          <option key={w.id} value={w.id}>
                            {w.name} ({w.code})
                          </option>
                        ))}
                      </select>
                      {warehouseLoadError ? (
                        <div style={{ fontSize: '12px', color: '#b91c1c', marginTop: '4px' }}>
                          {warehouseLoadError}
                        </div>
                      ) : sourceWarehouses.length === 0 ? (
                        <div style={{ fontSize: '12px', color: '#b91c1c', marginTop: '4px' }}>
                          {lang === 'ar'
                            ? 'لا توجد مخازن صرف نشطة مصرح بها لحسابك.'
                            : 'No active authorized source warehouse is available for your account.'}
                        </div>
                      ) : null}
                    </div>

                    {/* 2. شركة التوريد (Fixed Navigen Pharm) */}
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                        <label style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'شركة التوريد' : 'شركة التوريد (Supplier)'}
                        </label>
                        <span style={{ fontSize: '12px', color: '#16a34a', fontWeight: 600 }}>
                          {lang === 'ar' ? 'مورد ثابت' : 'Fixed'}
                        </span>
                      </div>
                      <input
                        type="text"
                        readOnly
                        value={supplierName}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-soft, #cbd5e1)',
                          background: 'var(--surface)',
                          color: 'var(--heading-text)',
                          fontWeight: 700,
                          fontSize: '15px',
                        }}
                      />
                    </div>

                    {/* 3. تاريخ التوريد (Supply Date — No Due Date) */}
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                        <label style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'تاريخ التوريد *' : 'تاريخ التوريد (Supply Date) *'}
                        </label>
                        {!supplyDate && (
                          <span style={{ fontSize: '12px', color: '#d97706', fontWeight: 600 }}>
                            {lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          </span>
                        )}
                      </div>
                      <input
                        type="date"
                        value={supplyDate}
                        onChange={(e) => { setIsDirty(true); setSupplyDate(e.target.value) }}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: !supplyDate ? '1px solid #f59e0b' : '1px solid var(--border-soft, #cbd5e1)',
                          background: 'var(--surface-raised)',
                          color: 'var(--heading-text)',
                          fontSize: '15px',
                        }}
                      />
                    </div>

                    {/* 4. الموظف (Employee) */}
                    <div>
                      <label style={{ fontSize: '14px', fontWeight: 600, display: 'block', marginBottom: '6px', color: 'var(--heading-text)' }}>
                        {lang === 'ar' ? 'الموظف' : 'الموظف (Employee)'}
                      </label>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                        {dbEmployees.length > 0 && (
                          <select
                            dir="auto"
                            value={employeeId}
                            onChange={(e) => {
                              setIsDirty(true)
                              setEmployeeId(e.target.value)
                              const emp = dbEmployees.find((x) => x.id === e.target.value)
                              if (emp) setEmployeeName(emp.full_name)
                            }}
                            style={{
                              width: '100%',
                              minHeight: '42px',
                              padding: '10px 12px',
                              borderRadius: '8px',
                              border: '1px solid var(--border-soft, #cbd5e1)',
                              background: 'var(--surface-raised)',
                              color: 'var(--heading-text)',
                              fontSize: '14px',
                            }}
                          >
                            <option value="">{lang === 'ar' ? '-- اختر الموظف أو راجع الاسم المستخرج --' : '-- Select Employee or verify extracted text --'}</option>
                            {dbEmployees.map((emp) => (
                              <option key={emp.id} value={emp.id}>{emp.full_name} ({emp.role})</option>
                            ))}
                          </select>
                        )}
                        <input
                          type="text"
                          dir="auto"
                          value={employeeName}
                          placeholder={lang === 'ar' ? 'اسم الموظف المستخرج' : 'Extracted employee name'}
                          onChange={(e) => { setIsDirty(true); setEmployeeName(e.target.value) }}
                          style={{
                            width: '100%',
                            minHeight: '42px',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: '1px solid var(--border-soft, #cbd5e1)',
                            background: 'var(--surface-raised)',
                            color: 'var(--heading-text)',
                            fontSize: '14px',
                          }}
                        />
                      </div>
                    </div>

                    {/* 5. واتس (WhatsApp) */}
                    <div>
                      <label style={{ fontSize: '14px', fontWeight: 600, display: 'block', marginBottom: '6px', color: 'var(--heading-text)' }}>
                        {lang === 'ar' ? 'واتس' : 'واتس (WhatsApp)'}
                      </label>
                      <input
                        type="text"
                        value={whatsapp}
                        placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                        onChange={(e) => { setIsDirty(true); setWhatsapp(e.target.value) }}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-soft, #cbd5e1)',
                          background: 'var(--surface-raised)',
                          color: 'var(--heading-text)',
                          fontSize: '15px',
                        }}
                      />
                    </div>

                    {/* 6. العميل / الحساب (مطلوب للتحصيل) */}
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                        <label style={{ fontSize: '14px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'العميل / الحساب (تحصيل النقدية) *' : 'Customer / Account (Cash-In) *'}
                        </label>
                        <span style={{ fontSize: '12px', color: hasSelectedCustomerAccount({ selectedCustomerId, selectedWarehouseId, selectedHcoId }) ? '#16a34a' : '#d97706', fontWeight: 600 }}>
                          {hasSelectedCustomerAccount({ selectedCustomerId, selectedWarehouseId, selectedHcoId })
                            ? (lang === 'ar' ? 'مطابق' : 'Verified')
                            : (lang === 'ar' ? 'غير مطابق' : 'Unmatched')}
                        </span>
                      </div>
                      <select
                        aria-label="CRM Customer Account"
                        dir="auto"
                        value={selectedWarehouseId || selectedHcoId || selectedCustomerId}
                        onChange={(e) => {
                          setIsDirty(true)
                          const next = applyCustomerAccountSelection(e.target.value, dbCustomers)
                          setSelectedCustomerId(next.selectedCustomerId)
                          setSelectedWarehouseId(next.selectedWarehouseId)
                          setSelectedHcoId(next.selectedHcoId)
                        }}
                        style={{
                          width: '100%',
                          minHeight: '42px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: !hasSelectedCustomerAccount({ selectedCustomerId, selectedWarehouseId, selectedHcoId }) ? '1px solid #f59e0b' : '1px solid var(--border-soft, #cbd5e1)',
                          fontSize: '14px',
                          background: 'var(--surface)',
                          color: 'var(--heading-text)',
                        }}
                      >
                        <option value="">
                          {customerName
                            ? (lang === 'ar' ? `-- اختر الحساب (النص المستخرج: ${customerName}) --` : `-- Select CRM Account (Extracted: ${customerName}) --`)
                            : (lang === 'ar' ? '-- اختر العميل (غير محدد) --' : '-- Unmatched / Select Customer --')}
                        </option>
                        {dbCustomers.map((cust) => (
                          <option key={cust.id} value={cust.id}>
                            {cust.name} {cust.name_ar ? `(${cust.name_ar})` : ''} {cust.type ? `[${cust.type}]` : ''}
                          </option>
                        ))}
                      </select>
                      {customerName && (
                        <span dir="auto" style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block', marginTop: '4px' }}>
                          {lang === 'ar' ? `الاسم المستخرج (مرجع): ${customerName}` : `OCR Extracted (Reference): ${customerName}`}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {/* SECTION 2: CANONICAL 7-COLUMN DYNAMIC INVOICE ITEMS TABLE */}
                <div
                  style={{
                    background: 'var(--paper, #fff)',
                    border: '1px solid var(--border-subtle, #e2e8f0)',
                    borderRadius: '12px',
                    padding: '18px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
                    <div>
                      <h4 style={{ margin: '0 0 2px', fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                        {lang === 'ar' ? '2. جدول الأصناف وبنود الفاتورة' : '2. Canonical Invoice Line Items'}
                      </h4>
                      <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
                        {lang === 'ar' ? 'الصنف · الكمية · السعر · الخصم · الإجمالي · التشغيلية · الصلاحية' : 'الصنف · الكمية · السعر · الخصم · الإجمالي · التشغيلية · الصلاحية'}
                      </span>
                    </div>

                    <Button
                      variant="secondary"
                      type="button"
                      onClick={handleAddItemRow}
                      style={{ height: '38px', fontSize: '13px', padding: '0 14px' }}
                    >
                      <Plus size={15} style={{ marginInlineEnd: '6px' }} />
                      {lang === 'ar' ? 'إضافة صنف' : 'Add Line Item'}
                    </Button>
                  </div>

                  <div style={{ overflowX: 'auto' }}>
                    <table style={{ width: '100%', minWidth: '940px', borderCollapse: 'collapse', fontSize: '14px' }}>
                      <thead>
                        <tr style={{ background: 'var(--surface-raised, rgba(0,0,0,0.02))', borderBottom: '1px solid var(--border-soft, #cbd5e1)' }}>
                          <th style={{ padding: '10px 10px', minWidth: '220px', textAlign: 'start' }}>{lang === 'ar' ? 'الصنف *' : 'الصنف (Item) *'}</th>
                          <th style={{ padding: '10px 8px', width: '95px', textAlign: 'center' }}>{lang === 'ar' ? 'الكمية' : 'الكمية (Qty)'}</th>
                          <th style={{ padding: '10px 8px', width: '115px', textAlign: 'center' }}>{lang === 'ar' ? 'السعر' : 'السعر (Price)'}</th>
                          <th style={{ padding: '10px 8px', width: '155px', textAlign: 'center' }}>{lang === 'ar' ? 'الخصم' : 'الخصم (Disc.)'}</th>
                          <th style={{ padding: '10px 10px', width: '125px', textAlign: 'end' }}>{lang === 'ar' ? 'الإجمالي' : 'الإجمالي (Total)'}</th>
                          <th style={{ padding: '10px 8px', width: '110px', textAlign: 'center' }}>{lang === 'ar' ? 'التشغيلية' : 'التشغيلية (Batch)'}</th>
                          <th style={{ padding: '10px 8px', width: '145px', textAlign: 'center' }}>{lang === 'ar' ? 'الصلاحية' : 'الصلاحية (Expiry)'}</th>
                          <th style={{ padding: '10px 6px', width: '44px', textAlign: 'center' }}></th>
                        </tr>
                      </thead>
                      <tbody>
                        {items.length === 0 ? (
                          <tr>
                            <td colSpan={8} style={{ textAlign: 'center', padding: '24px', color: 'var(--muted-text)', fontSize: '14px' }}>
                              {lang === 'ar'
                                ? 'لم يتم اكتشاف بنود آلياً. يمكنك فحص النص المستخرج الخام أو الضغط على "+ إضافة صنف".'
                                : 'No line items were automatically detected. Click "+ Add Line Item" to enter manually.'}
                            </td>
                          </tr>
                        ) : (
                          items.map((item) => {
                            const rowIssue = lineIssues.find((li) => li.lineId === item.id)
                            return (
                            <tr
                              key={item.id}
                              style={{
                                borderBottom: '1px solid var(--border-subtle, #f1f5f9)',
                                background: rowIssue || item.isUncertain ? 'rgba(245, 158, 11, 0.05)' : 'transparent',
                              }}
                            >
                              {/* 1. الصنف */}
                              <td style={{ padding: '8px' }}>
                                <input
                                  type="text"
                                  dir="auto"
                                  value={item.productName}
                                  placeholder={lang === 'ar' ? 'اسم الصنف' : 'Item description'}
                                  onChange={(e) => handleItemChange(item.id, 'productName', e.target.value)}
                                  style={{
                                    width: '100%',
                                    minHeight: '40px',
                                    padding: '8px 10px',
                                    borderRadius: '6px',
                                    border: '1px solid var(--border-soft, #cbd5e1)',
                                    background: 'var(--surface-raised)',
                                    color: 'var(--heading-text)',
                                    fontSize: '14px',
                                  }}
                                />
                                {item.location && (
                                  <span style={{ fontSize: '12px', color: 'var(--muted-text)', display: 'block', marginTop: '3px', fontFamily: 'monospace' }}>
                                    {lang === 'ar' ? `الموقع: ${item.location}` : `Location: ${item.location}`}
                                  </span>
                                )}
                                {item.isIncomplete && (
                                  <span style={{ fontSize: '12px', color: '#dc2626', fontWeight: 600, display: 'block', marginTop: '4px' }}>
                                    {lang === 'ar'
                                      ? `غير مكتمل (${(item.missingFields || []).join(', ')}) — يحتاج مراجعة`
                                      : `Incomplete (missing: ${(item.missingFields || []).join(', ')}) — Needs review`}
                                  </span>
                                )}
                                {rowIssue && !item.isIncomplete && (
                                  <span style={{ fontSize: '12px', color: '#dc2626', fontWeight: 600, display: 'block', marginTop: '4px' }}>
                                    {rowIssue.message}
                                  </span>
                                )}
                              </td>
                              {/* 2. الكمية */}
                              <td style={{ padding: '8px 6px' }}>
                                <input
                                  type="number"
                                  min="0"
                                  step="0.001"
                                  value={item.quantity ?? ''}
                                  placeholder={lang === 'ar' ? 'ناقص' : 'Missing'}
                                  onChange={(e) => handleItemChange(item.id, 'quantity', e.target.value === '' ? null : Math.max(0, parseFloat(e.target.value)))}
                                  style={{
                                    width: '100%',
                                    minWidth: '72px',
                                    minHeight: '40px',
                                    padding: '8px 6px',
                                    borderRadius: '6px',
                                    border: item.quantity === null ? '1px solid #f59e0b' : '1px solid var(--border-soft, #cbd5e1)',
                                    background: 'var(--surface-raised)',
                                    color: 'var(--heading-text)',
                                    fontSize: '14px',
                                    textAlign: 'center',
                                  }}
                                />
                              </td>
                              {/* 3. السعر */}
                              <td style={{ padding: '8px 6px' }}>
                                <input
                                  type="number"
                                  step="0.001"
                                  min="0"
                                  value={item.unitPrice ?? ''}
                                  placeholder={lang === 'ar' ? 'ناقص' : 'Missing'}
                                  onChange={(e) => handleItemChange(item.id, 'unitPrice', e.target.value === '' ? null : Math.max(0, parseFloat(e.target.value)))}
                                  style={{
                                    width: '100%',
                                    minHeight: '40px',
                                    padding: '8px 8px',
                                    borderRadius: '6px',
                                    border: item.unitPrice === null ? '1px solid #f59e0b' : '1px solid var(--border-soft, #cbd5e1)',
                                    background: 'var(--surface-raised)',
                                    color: 'var(--heading-text)',
                                    fontSize: '14px',
                                    textAlign: 'right',
                                  }}
                                />
                              </td>
                              {/* 4. الخصم (Value + Type) */}
                              <td style={{ padding: '8px 6px' }}>
                                <div style={{ display: 'flex', gap: '4px' }}>
                                  <input
                                    type="text"
                                    inputMode="decimal"
                                    value={item.discountValue ?? item.discount ?? ''}
                                    placeholder=""
                                    onChange={(e) => {
                                      const raw = e.target.value.replace(/[^0-9.]/g, '').replace(/(\..*)\./g, '$1')
                                      handleItemChange(item.id, 'discountValue', raw === '' ? null : parseFloat(raw))
                                    }}
                                    style={{
                                      width: '74px',
                                      minHeight: '40px',
                                      padding: '8px 6px',
                                      borderRadius: '6px',
                                      border: '1px solid var(--border-soft, #cbd5e1)',
                                      background: 'var(--surface-raised)',
                                      color: 'var(--heading-text)',
                                      fontSize: '14px',
                                      textAlign: 'right',
                                    }}
                                  />
                                  <select
                                    value={item.discountType || ''}
                                    onChange={(e) => handleItemChange(item.id, 'discountType', e.target.value)}
                                    style={{
                                      width: '72px',
                                      minHeight: '40px',
                                      padding: '6px 4px',
                                      borderRadius: '6px',
                                      border: (item.discountValue ?? 0) > 0 && !item.discountType ? '1px solid #f59e0b' : '1px solid var(--border-soft, #cbd5e1)',
                                      background: 'var(--surface)',
                                      color: 'var(--heading-text)',
                                      fontSize: '13px',
                                    }}
                                  >
                                    <option value="">{lang === 'ar' ? 'اختر النوع' : 'Select'}</option>
                                    <option value="percentage">%</option>
                                    <option value="fixed">{currency || 'EGP'}</option>
                                    <option value="none">{lang === 'ar' ? 'بدون خصم' : 'None'}</option>
                                  </select>
                                </div>
                              </td>
                              {/* 5. الإجمالي */}
                              <td style={{ padding: '10px 10px', textAlign: 'end', fontWeight: 700, fontSize: '15px', color: 'var(--heading-text)' }}>
                                {item.lineTotal !== null
                                  ? item.lineTotal.toLocaleString('en-US', { minimumFractionDigits: 2 })
                                  : <span style={{ color: '#d97706', fontSize: '14px' }}>{lang === 'ar' ? 'ناقص' : 'Missing'}</span>}
                              </td>
                              {/* 6. التشغيلية */}
                              <td style={{ padding: '8px 6px' }}>
                                <input
                                  type="text"
                                  value={item.batchNumber || ''}
                                  placeholder="—"
                                  onChange={(e) => handleItemChange(item.id, 'batchNumber', e.target.value)}
                                  style={{
                                    width: '100%',
                                    minWidth: '72px',
                                    minHeight: '40px',
                                    padding: '8px 6px',
                                    borderRadius: '6px',
                                    border: !(item.batchNumber || '').trim()
                                      ? '1px solid rgba(245, 158, 11, 0.7)'
                                      : '1px solid var(--border-soft, #cbd5e1)',
                                    background: 'var(--surface-raised)',
                                    color: 'var(--heading-text)',
                                    fontSize: '14px',
                                    textAlign: 'center',
                                  }}
                                />
                                {!(item.batchNumber || '').trim() && (
                                  <div style={{ fontSize: '10px', color: '#d97706', marginTop: '2px', fontWeight: 600 }}>
                                    {lang === 'ar' ? 'رقم التشغيلة مفقود' : 'Batch missing'}
                                  </div>
                                )}
                              </td>
                              {/* 7. الصلاحية */}
                              <td style={{ padding: '8px 6px' }}>
                                <input
                                  type="date"
                                  value={item.expiryDate || ''}
                                  onChange={(e) => handleItemChange(item.id, 'expiryDate', e.target.value)}
                                  style={{
                                    width: '100%',
                                    minWidth: '72px',
                                    minHeight: '40px',
                                    padding: '8px 6px',
                                    borderRadius: '6px',
                                    border: '1px solid var(--border-soft, #cbd5e1)',
                                    background: 'var(--surface-raised)',
                                    color: 'var(--heading-text)',
                                    fontSize: '13px',
                                  }}
                                />
                              </td>
                              <td style={{ padding: '6px 4px', textAlign: 'center' }}>
                                <button
                                  type="button"
                                  onClick={() => handleRemoveItemRow(item.id)}
                                  style={{
                                    background: 'transparent',
                                    border: 'none',
                                    color: 'var(--muted-text)',
                                    cursor: 'pointer',
                                    padding: '4px',
                                  }}
                                  title="Delete Row"
                                >
                                  <Trash2 size={14} />
                                </button>
                              </td>
                            </tr>
                            )
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* SECTION 3: ACCOUNT STATEMENT BALANCES & FINANCIAL SUMMARY */}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '16px', alignItems: 'start' }}>
                  <div
                    style={{
                      background: 'var(--paper, #fff)',
                      border: '1px solid var(--border-subtle, #e2e8f0)',
                      borderRadius: '12px',
                      padding: '16px',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '12px',
                    }}
                  >
                    <h4 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                      {lang === 'ar' ? '3. أرصدة حساب العميل (من كشف الفاتورة)' : '3. Account Balance Statement'}
                    </h4>
                    <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                      {lang === 'ar' ? 'تُحفظ للعلم والمراجعة ولا تُحتسب كتحصيل نقدي' : 'Reference balances only — separate from invoice totals and Cash Receipts'}
                    </span>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                      <div>
                        <label style={{ fontSize: '13px', fontWeight: 600, display: 'block', marginBottom: '6px', color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'الحساب السابق (دائن)' : 'الحساب السابق (دائن)'}
                        </label>
                        <input
                          type="number"
                          step="0.01"
                          value={previousAccountBalance}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => { setIsDirty(true); setPreviousAccountBalance(e.target.value) }}
                          style={{
                            width: '100%',
                            minHeight: '42px',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: '1px solid var(--border-soft, #cbd5e1)',
                            background: 'var(--surface-raised)',
                            color: 'var(--heading-text)',
                            fontSize: '15px',
                          }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '13px', fontWeight: 600, display: 'block', marginBottom: '6px', color: 'var(--heading-text)' }}>
                          {lang === 'ar' ? 'الحساب الحالي' : 'الحساب الحالي'}
                        </label>
                        <input
                          type="number"
                          step="0.01"
                          value={currentAccountBalance}
                          placeholder={lang === 'ar' ? 'غير مكتشف' : 'Not detected'}
                          onChange={(e) => { setIsDirty(true); setCurrentAccountBalance(e.target.value) }}
                          style={{
                            width: '100%',
                            minHeight: '42px',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: '1px solid var(--border-soft, #cbd5e1)',
                            background: 'var(--surface-raised)',
                            color: 'var(--heading-text)',
                            fontSize: '15px',
                          }}
                        />
                      </div>
                    </div>
                  </div>

                  <div
                    style={{
                      background: 'var(--paper, #fff)',
                      border: '1px solid var(--border-subtle, #e2e8f0)',
                      borderRadius: '12px',
                      padding: '16px',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '8px',
                    }}
                  >
                    <h4 style={{ margin: '0 0 8px', fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                      {lang === 'ar' ? '4. ملخص الإجماليات الحسابية' : '4. Invoice Financial Summary'}
                    </h4>

                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '14px', color: 'var(--muted-text)' }}>
                    <span>{lang === 'ar' ? 'المجموع الفرعي (Subtotal):' : 'Subtotal:'}</span>
                    <strong style={{ color: 'var(--heading-text)' }}>{currency} {subtotal.toLocaleString('en-US', { minimumFractionDigits: 2 })}</strong>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '14px', color: 'var(--muted-text)' }}>
                    <span>{lang === 'ar' ? 'إجمالي الخصم (Discount):' : 'Total Discount:'}</span>
                    <strong style={{ color: 'var(--green-text, #16a34a)' }}>- {currency} {totalDiscount.toLocaleString('en-US', { minimumFractionDigits: 2 })}</strong>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '14px', color: 'var(--muted-text)' }}>
                    <span>{lang === 'ar' ? 'إجمالي الضريبة (Tax):' : 'Total Tax:'}</span>
                    <strong style={{ color: 'var(--heading-text)' }}>+ {currency} {totalTax.toLocaleString('en-US', { minimumFractionDigits: 2 })}</strong>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      borderTop: '1px solid var(--border-soft, #cbd5e1)',
                      paddingTop: '10px',
                      marginTop: '6px',
                    }}
                  >
                    <span style={{ fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
                      {lang === 'ar' ? 'المبلغ الإجمالي النهائي:' : 'Grand Total:'}
                    </span>
                    <span style={{ fontSize: '17px', fontWeight: 700, color: 'var(--ocean, #0284c7)' }}>
                      {currency || 'EGP'} {grandTotal.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                    </span>
                  </div>
                  {extractedHeaderTotal !== null && (
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', color: 'var(--muted-text)' }}>
                      <span>{lang === 'ar' ? 'إجمالي الرأس المستخرج (OCR):' : 'OCR Extracted Header Total:'}</span>
                      <strong>{currency || 'EGP'} {extractedHeaderTotal.toLocaleString('en-US', { minimumFractionDigits: 2 })}</strong>
                    </div>
                  )}
                  </div>
                </div>

              </div>
            )}

            {/* TAB 2: ORIGINAL IMAGE PREVIEW */}
            {activeTab === 'image' && (
              <div
                style={{
                  background: 'var(--paper, #fff)',
                  border: '1px solid var(--border-subtle, #e2e8f0)',
                  borderRadius: '12px',
                  padding: '16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '12px',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
                    {lang === 'ar' ? 'المستند الأصلي المرفوع' : 'Original Scanned Document'}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <button
                      type="button"
                      onClick={() => setImageZoom((z) => Math.max(0.6, z - 0.2))}
                      style={{ background: 'var(--surface)', border: '1px solid var(--border-soft)', color: 'var(--heading-text)', borderRadius: '6px', padding: '4px 8px', cursor: 'pointer' }}
                    >
                      <ZoomOut size={14} />
                    </button>
                    <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{Math.round(imageZoom * 100)}%</span>
                    <button
                      type="button"
                      onClick={() => setImageZoom((z) => Math.min(2.5, z + 0.2))}
                      style={{ background: 'var(--surface)', border: '1px solid var(--border-soft)', color: 'var(--heading-text)', borderRadius: '6px', padding: '4px 8px', cursor: 'pointer' }}
                    >
                      <ZoomIn size={14} />
                    </button>
                  </div>
                </div>

                <div
                  style={{
                    maxHeight: '480px',
                    overflow: 'auto',
                    border: '1px solid var(--border-soft, #cbd5e1)',
                    borderRadius: '8px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    background: '#0f172a',
                    padding: '16px',
                  }}
                >
                  {file?.dataUrl ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={file.dataUrl}
                      alt="Uploaded Invoice Scan"
                      style={{
                        transform: `scale(${imageZoom})`,
                        transformOrigin: 'top center',
                        transition: 'transform 0.2s ease',
                        maxWidth: '100%',
                        borderRadius: '4px',
                        boxShadow: '0 4px 20px rgba(0,0,0,0.5)',
                      }}
                    />
                  ) : (
                    <div style={{ color: '#94a3b8', fontSize: '13px', textAlign: 'center' }}>
                      {lang === 'ar' ? 'لا توجد صورة مستند للمعاينة' : 'No document image available for preview.'}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </StandardModal>
  )
}
