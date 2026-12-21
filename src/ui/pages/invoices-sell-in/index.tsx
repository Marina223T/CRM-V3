import { useState, useEffect, useMemo } from 'react'
import { FileText, ArrowUpRight, Plus, Receipt, CheckCircle2, FileSpreadsheet, ScanLine } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Chip } from '@/ui/design-system/components/Chip'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Toast } from '@/ui/design-system/components/Toast'
import { InvoiceToolbar, type InvoiceFiltersState, STATUS_KEYS, DATE_KEYS, SOURCE_KEYS } from '@/ui/pages/invoices/components/InvoiceToolbar'
import { InvoiceListItem } from '@/ui/pages/invoices/components/InvoiceListItem'
import type { StoredInvoice, InvoiceCalculatedSummary, CollectionInvoice, InvoicePaymentStatus } from '@/types/domain'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { CreateManualInvoiceModal } from '@/ui/pages/invoices/components/CreateManualInvoiceModal'
import { invoiceApi, type InvoiceRecord as ApiInvoiceRecord } from '@/lib/invoices/invoice-service'
import { canPerformAction, useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'

import { PaidInvoicesView, type PaidInvoiceRecord } from './components/PaidInvoicesView'
import { sellInApi } from '@/lib/sell-in/sell-in-service'
import { SellInMetrics } from '@/ui/pages/sell-in/components/SellInMetrics'
import { SellInTable } from '@/ui/pages/sell-in/components/SellInTable'
import { CreateSalesOrderDrawer } from '@/ui/pages/sell-in/components/CreateSalesOrderDrawer'
import { SalesOrderDetailDrawer } from '@/ui/pages/sell-in/components/SalesOrderDetailDrawer'
import { OcrDocumentInbox } from '@/ui/pages/invoices/components/OcrDocumentInbox'
import { OcrUploadModal } from '@/ui/pages/invoices/components/OcrUploadModal'

export interface InvoicesSellInPageProps {
  initialTab?: 'invoices' | 'paid' | 'sell-in' | 'ocr'
  initialOcrDocId?: string | null
  onClearInitialOcrDocId?: () => void
  onAddInvoice?: () => void
  onItemInvoice?: (invoice: StoredInvoice) => void
  invoiceFilter?: string | null
  onClearInvoiceFilter?: () => void
  role?: import('@/lib/auth/types').UserRole | string
  currentUserName?: string
  onAction?: (message: string) => void
}

export default function InvoicesSellInPage({
  initialTab = 'invoices',
  initialOcrDocId = null,
  onClearInitialOcrDocId,
  onAddInvoice,
  onItemInvoice,
  invoiceFilter,
  onClearInvoiceFilter,
  role = 'admin',
  onAction,
}: InvoicesSellInPageProps) {
  const { t, lang } = useT()
  const { user } = useAuth()
  const [isExporting, setIsExporting] = useState(false)
  const [activeTab, setActiveTab] = useState<'invoices' | 'paid' | 'sell-in' | 'ocr'>(initialTab)
  const [createManualOpen, setCreateManualOpen] = useState(false)

  useEffect(() => {
    if (initialTab) {
      setActiveTab(initialTab)
    }
  }, [initialTab])

  const { data: liveInvoicesRes } = useLiveResource(
    () => invoiceApi.getInvoices({ page_size: 100 }),
    ['invoices', 'cash-in', 'sell-in'],
  )

  const {
    data: sellInBundle,
    loading: sellInLoading,
    error: sellInError,
    reload: reloadSellIn,
  } = useLiveResource(
    async () => {
      const [ordersRes, kpisRes] = await Promise.all([
        sellInApi.getOrders({ page_size: 100 }),
        sellInApi.getSummaryKPIs(),
      ])
      return { orders: ordersRes.items || [], kpis: kpisRes }
    },
    ['sell-in', 'invoices', 'stock'],
    [],
    { enabled: activeTab === 'sell-in', errorFallback: 'Failed to connect to primary sales server.' },
  )

  const sellInOrders = sellInBundle?.orders || []
  const sellInKpis = sellInBundle?.kpis || null

  const [searchQuery, setSearchQuery] = useState('')
  const [viewMode, setViewMode] = useState<'list' | 'cards'>('list')
  const [activeFilters, setActiveFilters] = useState<InvoiceFiltersState>({
    status: invoiceFilter || 'All statuses',
    dateRange: 'All time',
    source: 'All sources',
  })

  const roleScopedInvoices: StoredInvoice[] = useMemo(() => {
    const items: ApiInvoiceRecord[] = liveInvoicesRes?.items || []
    return items.map((inv) => {
      const total = Number(inv.total_amount || 0)
      const remaining = Number(inv.remaining_receivable ?? total)
      const credited = Number(inv.credited_amount || 0)
      const paid = Math.max(0, total - credited - remaining)
      const customerName = inv.customer_name || inv.distributor_name || inv.hco_name || 'Customer'
      const statusLabel =
        inv.status === 'fully_paid'
          ? 'Approved'
          : inv.status === 'voided'
          ? 'Rejected'
          : inv.status === 'draft'
          ? 'Pending'
          : 'Approved'
      const issueDt = inv.issue_date || ''
      const nowDt = new Date()
      const todayStr = nowDt.toISOString().slice(0, 10)
      const thisMonthPrefix = todayStr.slice(0, 7)
      const sevenDaysAgoStr = new Date(nowDt.getTime() - 7 * 86400000).toISOString().slice(0, 10)
      const computedDateRange: StoredInvoice['dateRange'] =
        issueDt === todayStr
          ? 'Today'
          : issueDt >= sevenDaysAgoStr
          ? 'Last 7 days'
          : issueDt.startsWith(thisMonthPrefix)
          ? 'This month'
          : 'Last month'
      return {
        id: inv.id,
        name: `${inv.invoice_number} · ${customerName}`,
        meta: `${inv.issue_date || ''} · ${inv.currency || 'EGP'} ${total.toLocaleString()}`,
        status: statusLabel,
        amount: `${inv.currency || 'EGP'} ${total.toLocaleString()}`,
        repName: inv.created_by_name || '',
        dateRange: computedDateRange,
        source: inv.source_ocr_document_id ? 'Web upload' : 'Sales order',
        invoiceNumber: inv.invoice_number,
        customerId: inv.distributor_id || inv.hco_id || '',
        customerName,
        originalAmount: total,
        currency: inv.currency || 'EGP',
        issueDate: inv.issue_date || '',
        dueDate: inv.due_date || '',
        paidAmount: paid,
        remainingBalance: remaining,
        paymentStatus: inv.status,
        subtotal: Number(inv.subtotal || 0),
        totalDiscount: Number(inv.discount_amount || 0),
        totalTax: Number(inv.tax_amount || 0),
      }
    })
  }, [liveInvoicesRes])

  const invoiceSummaries = useMemo<PaidInvoiceRecord[]>(() => {
    const today = new Date().toISOString().slice(0, 10)
    return roleScopedInvoices.map((inv) => {
      const colInv: CollectionInvoice = {
        id: inv.id,
        invoiceNumber: inv.invoiceNumber,
        customerId: inv.customerId,
        customerName: inv.customerName,
        issueDate: inv.issueDate,
        dueDate: inv.dueDate,
        originalAmount: inv.originalAmount,
        currency: inv.currency,
        repName: inv.repName,
        status: inv.status,
      }
      const paidAmount = inv.paidAmount || 0
      const remainingBalance = inv.remainingBalance ?? Math.max(0, inv.originalAmount - paidAmount)
      const isOverdue = Boolean(inv.dueDate && inv.dueDate < today && remainingBalance > 0)
      let paymentStatus: InvoicePaymentStatus = 'Unpaid'
      if (remainingBalance <= 0 && inv.originalAmount > 0) paymentStatus = 'Paid'
      else if (isOverdue) paymentStatus = 'Overdue'
      else if (paidAmount > 0) paymentStatus = 'Partially Paid'

      const summary: InvoiceCalculatedSummary = {
        invoice: colInv,
        paidAmount,
        remainingBalance,
        effectiveBalance: remainingBalance,
        isOverpaid: false,
        overpaidAmount: 0,
        paymentStatus,
        isOverdue,
        daysOverdue: 0,
        allocationsCount: paidAmount > 0 ? 1 : 0,
      }
      return { invoice: inv, summary }
    })
  }, [roleScopedInvoices])

  // Fast lookup map by invoice name
  const invoicePaymentMap = useMemo(() => {
    const map = new Map<string, InvoiceCalculatedSummary>()
    invoiceSummaries.forEach(({ invoice, summary }) => {
      map.set(invoice.name, summary)
    })
    return map
  }, [invoiceSummaries])

  // Fully Paid invoices: remaining balance reaches zero and has positive paid amount (or original amount was 0)
  const paidInvoices = useMemo(() => {
    return invoiceSummaries.filter(({ summary }) => {
      return summary.paymentStatus === 'Paid' || (summary.remainingBalance <= 0 && summary.paidAmount > 0)
    })
  }, [invoiceSummaries])

  const displayedInvoices = roleScopedInvoices.filter((invoice) => {
    if (searchQuery) {
      const matchName = invoice.name.toLowerCase().includes(searchQuery.toLowerCase())
      const matchMeta = invoice.meta.toLowerCase().includes(searchQuery.toLowerCase())
      if (!matchName && !matchMeta) return false
    }

    const effectiveStatus = invoiceFilter || activeFilters.status
    if (effectiveStatus !== 'All statuses') {
      const pSummary = invoicePaymentMap.get(invoice.name)
      const pStatus = pSummary?.paymentStatus
      const matchApproval = invoice.status.toLowerCase() === effectiveStatus.toLowerCase()
      const matchPayment = pStatus?.toLowerCase() === effectiveStatus.toLowerCase()
      if (!matchApproval && !matchPayment) {
        return false
      }
    }

    if (activeFilters.dateRange !== 'All time') {
      const dr = activeFilters.dateRange
      const invDate = invoice.issueDate
      if (!invDate) return false
      const nowDt = new Date()
      const todayStr = nowDt.toISOString().slice(0, 10)
      if (dr === 'Today' && invDate !== todayStr) return false
      if (dr === 'Last 7 days') {
        const sevenDaysAgo = new Date(nowDt.getTime() - 7 * 86400000).toISOString().slice(0, 10)
        if (invDate < sevenDaysAgo) return false
      }
      if (dr === 'This month' && !invDate.startsWith(todayStr.slice(0, 7))) return false
      if (dr === 'Last month') {
        const lm = new Date(nowDt.getFullYear(), nowDt.getMonth() - 1, 1)
        const lmPrefix = `${lm.getFullYear()}-${String(lm.getMonth() + 1).padStart(2, '0')}`
        if (!invDate.startsWith(lmPrefix)) return false
      }
    }

    if (activeFilters.source !== 'All sources' && invoice.source !== activeFilters.source) {
      return false
    }

    return true
  })

  const [sortField, setSortField] = useState<'id' | 'status'>('id')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

  const toggleSort = (field: 'id' | 'status') => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
    } else {
      setSortField(field)
      setSortOrder('desc')
    }
  }

  const sortedInvoices = [...displayedInvoices].sort((a, b) => {
    if (sortField === 'id') {
      const cmp = a.name.localeCompare(b.name)
      return sortOrder === 'desc' ? -cmp : cmp
    } else {
      const cmp = a.status.localeCompare(b.status)
      return sortOrder === 'desc' ? -cmp : cmp
    }
  })

  const removeStatus = () => {
    setActiveFilters((prev) => ({ ...prev, status: 'All statuses' }))
    if (onClearInvoiceFilter) onClearInvoiceFilter()
  }

  const removeDateRange = () => setActiveFilters((prev) => ({ ...prev, dateRange: 'All time' }))
  const removeSource = () => setActiveFilters((prev) => ({ ...prev, source: 'All sources' }))

  const effectiveStatus = invoiceFilter || activeFilters.status
  const hasAnyFilter =
    effectiveStatus !== 'All statuses' ||
    activeFilters.dateRange !== 'All time' ||
    activeFilters.source !== 'All sources'

  // --- Sell-in Tab State ---
  const [createOrderOpen, setCreateOrderOpen] = useState(false)
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)
  const [notice, setNotice] = useState('')

  // --- OCR Tab State ---
  const [ocrUploadOpen, setOcrUploadOpen] = useState(false)
  const [ocrFocusDocId, setOcrFocusDocId] = useState<string | null>(null)

  const notify = (message: string) => {
    onAction?.(message)
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2600)
  }

  const pendingInvoicesCount = roleScopedInvoices.filter((inv) => inv.status === 'Pending').length

  return (
    <section className="content" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Page Introduction Header */}
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            {activeTab === 'invoices' ? <FileText /> : activeTab === 'paid' ? <CheckCircle2 /> : <ArrowUpRight />} {t('invoicesSellIn.eyebrow')}
          </span>
          <h1>{t('invoicesSellIn.title')}</h1>
          <p className="story">{t('invoicesSellIn.story')}</p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {activeTab === 'invoices' ? (
            <>
              <Button
                variant="secondary"
                disabled={isExporting}
                onClick={async () => {
                  if (isExporting) return
                  if (!canPerformAction('canExport', (user?.role || role) as import('@/lib/auth/types').UserRole, user)) {
                    notify(lang === 'ar' ? 'ليس لديك صلاحية تصدير البيانات.' : "You don't have permission to export data.")
                    return
                  }
                  setIsExporting(true)
                  try {
                    const res = await invoiceApi.downloadConfirmedExport()
                    notify(
                      lang === 'ar'
                        ? `تم تصدير ${res.count} فاتورة مؤكدة بنجاح.`
                        : `Exported ${res.count} confirmed invoice(s) to Excel.`,
                    )
                  } catch (err: unknown) {
                    const status = (err as { status?: number })?.status
                    if (status === 403) {
                      notify(lang === 'ar' ? 'ليس لديك صلاحية تصدير البيانات.' : "You don't have permission to export data.")
                    } else if (status === 404) {
                      notify(lang === 'ar' ? 'لا توجد فواتير مؤكدة متاحة للتصدير.' : 'No confirmed invoices available to export.')
                    } else {
                      notify(err instanceof Error ? err.message : String(err))
                    }
                  } finally {
                    setIsExporting(false)
                  }
                }}
                style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                title={lang === 'ar' ? 'تصدير كافة الفواتير المؤكدة إلى ملف إكسيل' : 'Export all confirmed invoices to Excel'}
              >
                <FileSpreadsheet size={15} color="currentColor" />
                <span>{lang === 'ar' ? 'تصدير الفواتير المؤكدة (إكسيل)' : 'Export Confirmed (Excel)'}</span>
              </Button>
              {role !== 'rep' && (
                <Button variant="secondary" onClick={() => setCreateManualOpen(true)} style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
                  <Plus data-icon="inline-start" /> {lang === 'ar' ? 'إنشاء فاتورة يدوية' : 'Create Invoice'}
                </Button>
              )}
              <Button variant="primary" onClick={onAddInvoice} style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
                <Plus data-icon="inline-start" /> {t('invoices.addNew')}
              </Button>
            </>
          ) : activeTab === 'sell-in' ? (
            <Button variant="primary" onClick={() => setCreateOrderOpen(true)}>
              <Plus data-icon="inline-start" /> {t('salesOrders.createTitle')}
            </Button>
          ) : null}
        </div>
      </div>

      {/* Internal Navigation Tabs (Invoices, Paid Invoices, Sell-in) */}
      <div
        role="tablist"
        aria-label={t('invoicesSellIn.title')}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          paddingBottom: '12px',
          borderBottom: '1px solid var(--border-soft)',
          overflowX: 'auto',
        }}
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'invoices'}
          onClick={() => setActiveTab('invoices')}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 18px',
            borderRadius: '99px',
            fontSize: '13.5px',
            fontWeight: activeTab === 'invoices' ? 700 : 500,
            cursor: 'pointer',
            transition: 'all 0.18s ease',
            border: activeTab === 'invoices'
              ? '1px solid var(--ocean)'
              : '1px solid var(--border-soft)',
            background: activeTab === 'invoices'
              ? 'rgba(63, 101, 147, 0.14)'
              : 'var(--surface)',
            color: activeTab === 'invoices'
              ? 'var(--heading-text)'
              : 'var(--muted-text)',
            whiteSpace: 'nowrap',
          }}
        >
          <FileText size={16} />
          <span>{t('invoicesSellIn.tabInvoices')}</span>
          {pendingInvoicesCount > 0 && (
            <span
              style={{
                fontSize: '11px',
                fontWeight: 700,
                padding: '1px 7px',
                borderRadius: '99px',
                background: 'var(--amber, #f59e0b)',
                color: '#000F22',
                lineHeight: 1.2,
              }}
            >
              {pendingInvoicesCount}
            </span>
          )}
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'paid'}
          onClick={() => setActiveTab('paid')}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 18px',
            borderRadius: '99px',
            fontSize: '13.5px',
            fontWeight: activeTab === 'paid' ? 700 : 500,
            cursor: 'pointer',
            transition: 'all 0.18s ease',
            border: activeTab === 'paid'
              ? '1px solid var(--emerald, #10b981)'
              : '1px solid var(--border-soft)',
            background: activeTab === 'paid'
              ? 'rgba(16, 185, 129, 0.10)'
              : 'var(--surface)',
            color: activeTab === 'paid'
              ? 'var(--emerald, #10b981)'
              : 'var(--muted-text)',
            whiteSpace: 'nowrap',
          }}
        >
          <CheckCircle2 size={16} />
          <span>{t('invoicesSellIn.tabPaid')}</span>
          {paidInvoices.length > 0 && (
            <span
              style={{
                fontSize: '11px',
                fontWeight: 700,
                padding: '1px 7px',
                borderRadius: '99px',
                background: activeTab === 'paid' ? 'var(--emerald, #10b981)' : 'rgba(16, 185, 129, 0.18)',
                color: activeTab === 'paid' ? '#ffffff' : 'var(--emerald, #10b981)',
                lineHeight: 1.2,
              }}
            >
              {paidInvoices.length}
            </span>
          )}
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'sell-in'}
          onClick={() => setActiveTab('sell-in')}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 18px',
            borderRadius: '99px',
            fontSize: '13.5px',
            fontWeight: activeTab === 'sell-in' ? 700 : 500,
            cursor: 'pointer',
            transition: 'all 0.18s ease',
            border: activeTab === 'sell-in'
              ? '1px solid var(--ocean)'
              : '1px solid var(--border-soft)',
            background: activeTab === 'sell-in'
              ? 'rgba(63, 101, 147, 0.14)'
              : 'var(--surface)',
            color: activeTab === 'sell-in'
              ? 'var(--heading-text)'
              : 'var(--muted-text)',
            whiteSpace: 'nowrap',
          }}
        >
          <ArrowUpRight size={16} />
          <span>{t('invoicesSellIn.tabSellIn')}</span>
        </button>

        {/* OCR Intake tab — available to admin/business_unit_manager/first_line_manager */}
        {(role === 'admin' || role === 'business_unit_manager' || role === 'first_line_manager') && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'ocr'}
            onClick={() => setActiveTab('ocr')}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              padding: '8px 18px',
              borderRadius: '99px',
              fontSize: '13.5px',
              fontWeight: activeTab === 'ocr' ? 700 : 500,
              cursor: 'pointer',
              transition: 'all 0.18s ease',
              border: activeTab === 'ocr'
                ? '1px solid var(--purple-text, #7c3aed)'
                : '1px solid var(--border-soft)',
              background: activeTab === 'ocr'
                ? 'rgba(139, 92, 246, 0.14)'
                : 'var(--surface)',
              color: activeTab === 'ocr'
                ? 'var(--purple-text, #7c3aed)'
                : 'var(--muted-text)',
              whiteSpace: 'nowrap',
            }}
          >
            <ScanLine size={16} />
            <span>{lang === 'ar' ? 'وارد OCR' : 'OCR Intake'}</span>
          </button>
        )}
      </div>

      {/* TAB 1: INVOICES CONTENT (Outstanding & Partially Paid & Pending & Approved) */}
      {activeTab === 'invoices' && (
        <div role="tabpanel" aria-label={t('invoicesSellIn.tabInvoices')}>
          <InvoiceToolbar
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            viewMode={viewMode}
            onToggleView={() => setViewMode(viewMode === 'list' ? 'cards' : 'list')}
            activeFilters={activeFilters}
            onApplyFilters={(f) => {
              setActiveFilters(f)
              if (invoiceFilter && f.status !== invoiceFilter && onClearInvoiceFilter) {
                onClearInvoiceFilter()
              }
            }}
            onClearFilters={() => {
              setActiveFilters({
                status: 'All statuses',
                dateRange: 'All time',
                source: 'All sources',
              })
              if (onClearInvoiceFilter) onClearInvoiceFilter()
            }}
          />

          {/* Applied Removable Filter Chips */}
          {hasAnyFilter && (
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px', margin: '0 0 16px' }}>
              <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>{t('invoices.activeFilters')}</span>
              {effectiveStatus !== 'All statuses' && (
                <Chip active onClick={removeStatus} title={t('invoices.clearStatusFilter')}>
                  {STATUS_KEYS[effectiveStatus] ? t(STATUS_KEYS[effectiveStatus] as any) : effectiveStatus} &times;
                </Chip>
              )}
              {activeFilters.dateRange !== 'All time' && (
                <Chip active onClick={removeDateRange} title={t('invoices.clearDateRangeFilter')}>
                  {DATE_KEYS[activeFilters.dateRange] ? t(DATE_KEYS[activeFilters.dateRange] as any) : activeFilters.dateRange} &times;
                </Chip>
              )}
              {activeFilters.source !== 'All sources' && (
                <Chip active onClick={removeSource} title={t('invoices.clearSourceFilter')}>
                  {SOURCE_KEYS[activeFilters.source] ? t(SOURCE_KEYS[activeFilters.source] as any) : activeFilters.source} &times;
                </Chip>
              )}
            </div>
          )}

          {/* Sortable Column Headers */}
          {viewMode === 'list' && (
            <div style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 16px', fontSize: '11px', color: 'var(--muted-text)', fontWeight: 600 }}>
              <button
                onClick={() => toggleSort('id')}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'inherit', fontWeight: 600, padding: 0 }}
              >
                {t('invoices.table.invoice')} {sortField === 'id' ? (sortOrder === 'desc' ? '▼' : '▲') : ''}
              </button>
              <button
                onClick={() => toggleSort('status')}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'inherit', fontWeight: 600, padding: 0 }}
              >
                {t('invoices.table.status')} {sortField === 'status' ? (sortOrder === 'desc' ? '▼' : '▲') : ''}
              </button>
            </div>
          )}

          {/* Collection items in List or Cards layout */}
          <div
            className="collection-list"
            style={
              viewMode === 'cards'
                ? { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '14px' }
                : undefined
            }
          >
            {sortedInvoices.length > 0 ? (
              sortedInvoices.map((invoice) => {
                const pSummary = invoicePaymentMap.get(invoice.name)
                return (
                  <InvoiceListItem
                    key={invoice.name}
                    item={invoice}
                    paidAmount={pSummary?.paidAmount}
                    remainingBalance={pSummary?.remainingBalance}
                    paymentStatus={pSummary?.paymentStatus}
                    onClick={() => onItemInvoice?.(invoice)}
                  />
                )
              })
            ) : (
              <EmptyState message={t('invoices.noMatches')} />
            )}
          </div>
        </div>
      )}

      {/* TAB 2: PAID INVOICES DEDICATED SECTION */}
      {activeTab === 'paid' && (
        <div role="tabpanel" aria-label={t('invoicesSellIn.tabPaid')}>
          <PaidInvoicesView
            paidInvoices={paidInvoices}
            onItemInvoice={onItemInvoice}
            role={role === 'admin' ? 'admin' : 'rep'}
          />
        </div>
      )}

      {/* TAB 3: SELL-IN CONTENT */}
      {activeTab === 'sell-in' && (
        <div role="tabpanel" aria-label={t('invoicesSellIn.tabSellIn')}>
          <SellInMetrics kpis={sellInKpis} />
          <div style={{ marginTop: '24px' }}>
            <SellInTable
              orders={sellInOrders}
              loading={sellInLoading}
              error={sellInError}
              onRetry={reloadSellIn}
              onSelect={setSelectedOrderId}
              onCreate={() => setCreateOrderOpen(true)}
            />
          </div>
        </div>
      )}

      {/* TAB 4: OCR INTAKE */}
      {activeTab === 'ocr' && (
        <div role="tabpanel" aria-label="OCR Invoice Intake">
          <OcrDocumentInbox
            onOpenUpload={() => setOcrUploadOpen(true)}
            role={role}
            focusDocumentId={ocrFocusDocId || initialOcrDocId}
            onFocusHandled={() => {
              setOcrFocusDocId(null)
              onClearInitialOcrDocId?.()
            }}
          />
        </div>
      )}

      {/* Sell-in Modals / Drawers */}
      {createOrderOpen && (
        <CreateSalesOrderDrawer
          onClose={() => setCreateOrderOpen(false)}
          onSaved={() => {
            setCreateOrderOpen(false)
            reloadSellIn()
            notify(t('salesOrders.createSuccess'))
          }}
        />
      )}

      {selectedOrderId && (
        <SalesOrderDetailDrawer
          orderId={selectedOrderId}
          onClose={() => setSelectedOrderId(null)}
          onAction={(msg) => {
            reloadSellIn()
            notify(msg)
          }}
        />
      )}

      {notice && !onAction && <Toast message={notice} />}

      {/* Manual Invoice Creation Modal */}
      {createManualOpen && (
        <CreateManualInvoiceModal
          isOpen={createManualOpen}
          onClose={() => setCreateManualOpen(false)}
          onCreated={() => {
            setCreateManualOpen(false)
            emitDataChanged('invoices', 'sell-in', 'cash-in', 'dashboard', 'reports')
            notify(lang === 'ar' ? 'تم إنشاء مسودة الفاتورة بنجاح.' : 'Draft invoice created successfully.')
          }}
        />
      )}

      {/* OCR Upload Modal */}
      <OcrUploadModal
        isOpen={ocrUploadOpen}
        onClose={() => setOcrUploadOpen(false)}
        onUploaded={(docId) => {
          setOcrFocusDocId(docId)
          notify(lang === 'ar' ? 'تم رفع المستند بنجاح — جارٍ معالجة OCR.' : 'Document uploaded — OCR processing queued.')
        }}
        onInspectExisting={(docId) => {
          setActiveTab('ocr')
          setOcrFocusDocId(docId)
          setOcrUploadOpen(false)
        }}
      />
    </section>
  )
}
