'use client'

import { useState, useEffect, useMemo, useCallback } from 'react'
import {
  BadgeDollarSign,
  Plus,
  Building,
  AlertCircle,
  FileText,
  Search,
  X,
  RefreshCw,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { cashInApi } from '@/lib/cash-in/cash-in-service'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { showSuccessToast, emitDataChanged } from '@/lib/feedback/mutation-feedback'
import type { CashInKPIs, CashReceiptRecord, DistributorARSummary } from '@/lib/cash-in/cash-in-service'
import { RecordCollectionDrawer } from './components/RecordCollectionDrawer'
import { OutstandingInvoicesView } from './components/OutstandingInvoicesView'
import { CustomerStatementView } from './components/CustomerStatementView'
import { OverdueCollectionsView } from './components/OverdueCollectionsView'
import {
  getInvoiceCustomerId,
  isOutstandingInvoice,
  type OutstandingStatusFilter,
} from './cash-in-helpers'
import type { UserRole } from '@/lib/auth/types'

export interface CashInPageProps {
  role?: UserRole | string
  currentUserName?: string
  onAction?: (msg: string) => void
}

const EMPTY_KPIS: CashInKPIs = {
  total_collected: '0.00',
  receipt_count: 0,
  outstanding_receivables: '0.00',
  overdue_receivables: '0.00',
  collection_rate: '0.00',
}

export default function CashInPage({
  role = 'admin',
  currentUserName = 'Alex Morgan',
  onAction,
}: CashInPageProps) {
  const { t, lang } = useT()

  // ── Live API state ──────────────────────────────────────────────────────────
  const [kpis, setKpis] = useState<CashInKPIs>(EMPTY_KPIS)
  const [kpisLoading, setKpisLoading] = useState(true)
  const [kpisError, setKpisError] = useState<string | null>(null)

  const [receipts, setReceipts] = useState<CashReceiptRecord[]>([])
  const [receiptsLoading, setReceiptsLoading] = useState(true)
  const [receiptsError, setReceiptsError] = useState<string | null>(null)
  const [receiptsTotal, setReceiptsTotal] = useState(0)

  const [distributorSummary, setDistributorSummary] = useState<DistributorARSummary[]>([])
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([])
  const [invoicesLoading, setInvoicesLoading] = useState(true)
  const [invoicesError, setInvoicesError] = useState<string | null>(null)

  // ── UI state ────────────────────────────────────────────────────────────────
  const [activeTab, setActiveTab] = useState<'outstanding' | 'statement' | 'overdue' | 'receipts'>('outstanding')
  const [searchQuery, setSearchQuery] = useState('')
  const [outstandingStatusFilter, setOutstandingStatusFilter] = useState<OutstandingStatusFilter>('all')
  const [isRecordDrawerOpen, setIsRecordDrawerOpen] = useState(false)
  const [preselectedDistributorId, setPreselectedDistributorId] = useState<string | null>(null)
  const [preselectedInvoiceId, setPreselectedInvoiceId] = useState<string | null>(null)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const showToast = (msg: string) => {
    showSuccessToast(msg)
    onAction?.(msg)
  }

  // ── Load KPIs ───────────────────────────────────────────────────────────────
  const loadKpis = useCallback(async () => {
    setKpisLoading(true)
    setKpisError(null)
    try {
      const data = await cashInApi.getKPIs()
      setKpis(data)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to load KPIs'
      setKpisError(msg)
    } finally {
      setKpisLoading(false)
    }
  }, [])

  // ── Load Receipts ───────────────────────────────────────────────────────────
  const loadReceipts = useCallback(async () => {
    setReceiptsLoading(true)
    setReceiptsError(null)
    try {
      const data = await cashInApi.listReceipts({ page: 1, page_size: 50 })
      setReceipts(data.items)
      setReceiptsTotal(data.total)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to load receipts'
      setReceiptsError(msg)
    } finally {
      setReceiptsLoading(false)
    }
  }, [])

  // ── Load Distributor Summary ────────────────────────────────────────────────
  const loadDistributorSummary = useCallback(async () => {
    try {
      const data = await cashInApi.getDistributorSummary()
      setDistributorSummary(data.items)
    } catch {
      // Non-critical — tabs still function
    }
  }, [])

  // ── Load Invoices (paginated to include all issued/outstanding invoices) ────
  const loadInvoices = useCallback(async () => {
    setInvoicesLoading(true)
    setInvoicesError(null)
    try {
      const first = await invoiceApi.getInvoices({ page: 1, page_size: 100 })
      const all = [...(first.items || [])]
      const totalPages = first.total_pages || 1
      for (let p = 2; p <= totalPages; p += 1) {
        const next = await invoiceApi.getInvoices({ page: p, page_size: 100 })
        all.push(...(next.items || []))
      }
      setInvoices(all)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to load invoices'
      setInvoicesError(msg)
    } finally {
      setInvoicesLoading(false)
    }
  }, [])

  useEffect(() => {
    loadKpis()
    loadReceipts()
    loadDistributorSummary()
    loadInvoices()
  }, [loadKpis, loadReceipts, loadDistributorSummary, loadInvoices])

  useLiveRefresh(['cash-in', 'invoices'], () => {
    void loadKpis()
    void loadReceipts()
    void loadDistributorSummary()
    void loadInvoices()
  })

  // ── Handlers ────────────────────────────────────────────────────────────────
  const handleReceiptCreated = useCallback((receipt: CashReceiptRecord) => {
    showToast(
      lang === 'ar'
        ? `تم تسجيل التحصيل بنجاح (${receipt.receipt_number}) بمبلغ ${formatCurrency(Number(receipt.amount), 'EGP', lang)}`
        : `Payment receipt ${receipt.receipt_number} recorded successfully (${formatCurrency(Number(receipt.amount), 'EGP', lang)})`
    )
    loadKpis()
    loadReceipts()
    loadDistributorSummary()
    loadInvoices()
    emitDataChanged('cash-in', 'invoices', 'dashboard', 'reports')
  }, [lang, loadKpis, loadReceipts, loadDistributorSummary, loadInvoices])

  const handleVoidReceipt = useCallback(async (receiptId: string, reason: string) => {
    try {
      await cashInApi.voidReceipt(receiptId, reason)
      showToast(lang === 'ar' ? 'تم إلغاء الإيصال بنجاح' : 'Receipt voided successfully')
      loadKpis()
      loadReceipts()
      loadDistributorSummary()
      loadInvoices()
      emitDataChanged('cash-in', 'invoices', 'dashboard', 'reports')
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to void receipt'
      showToast(`Error: ${msg}`)
    }
  }, [lang, loadKpis, loadReceipts, loadDistributorSummary, loadInvoices])

  const handleOpenCollectForDistributor = (distributorId: string) => {
    setPreselectedDistributorId(distributorId)
    setPreselectedInvoiceId(null)
    setIsRecordDrawerOpen(true)
  }

  const handleOpenCollectForInvoice = (inv: InvoiceRecord) => {
    const customerId = getInvoiceCustomerId(inv)
    setPreselectedDistributorId(customerId || null)
    setPreselectedInvoiceId(inv.id)
    setIsRecordDrawerOpen(true)
  }

  // ── Derived counts for tab badges ────────────────────────────────────────────
  const outstandingCount = useMemo(
    () => invoices.filter(isOutstandingInvoice).length,
    [invoices]
  )
  const overdueCount = useMemo(() =>
    distributorSummary.filter(d => Number(d.overdue) > 0).length,
    [distributorSummary]
  )

  const renderKpiValue = (val: string | number, loading: boolean, color?: string) => {
    if (loading) return <span style={{ color: 'var(--muted-text)', fontSize: '16px' }}>—</span>
    return (
      <strong style={{ fontSize: '22px', fontWeight: 800, color: color || 'var(--heading-text)', display: 'block' }}>
        {typeof val === 'string' ? formatCurrency(Number(val), 'EGP', lang) : formatCurrency(val, 'EGP', lang)}
      </strong>
    )
  }

  return (
    <section className="cash-in-page" style={{ paddingBottom: '60px' }}>
      {/* Page Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '16px', marginBottom: '24px' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div style={{ width: '38px', height: '38px', borderRadius: '12px', background: 'rgba(2, 132, 199, 0.1)', color: 'var(--sky, #0284c7)', display: 'grid', placeItems: 'center' }}>
              <BadgeDollarSign size={22} />
            </div>
            <h1 style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)', margin: 0 }}>
              {t('cashIn.title')}
            </h1>
          </div>
          <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: '6px 0 0 0' }}>
            {t('cashIn.subtitle')}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
          <button
            type="button"
            onClick={() => { loadKpis(); loadReceipts(); loadDistributorSummary(); loadInvoices() }}
            style={{ border: 0, background: 'transparent', cursor: 'pointer', color: 'var(--muted-text)', padding: '8px', borderRadius: '8px' }}
            title={lang === 'ar' ? 'تحديث' : 'Refresh'}
          >
            <RefreshCw size={17} />
          </button>
          <Button
            variant="primary"
            onClick={() => { setPreselectedDistributorId(null); setPreselectedInvoiceId(null); setIsRecordDrawerOpen(true) }}
            style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', height: '42px', padding: '0 18px', borderRadius: '14px', fontWeight: 700 }}
          >
            <Plus size={17} />
            <span>{t('cashIn.actions.recordPayment')}</span>
          </Button>
        </div>
      </div>

      {/* KPI Error Banner */}
      {kpisError && (
        <div style={{ padding: '12px 16px', borderRadius: '12px', background: 'rgba(225,29,72,0.07)', border: '1px solid rgba(225,29,72,0.25)', color: 'var(--rose, #e11d48)', marginBottom: '20px', fontSize: '13px' }}>
          <AlertCircle size={15} style={{ display: 'inline', marginInlineEnd: '6px' }} />
          {lang === 'ar' ? 'تعذّر تحميل البيانات المالية' : 'Failed to load financial data'}: {kpisError}
        </div>
      )}

      {/* KPI Cards Strip */}
      <div className="kpi-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '14px', marginBottom: '28px' }}>
        {/* KPI 1: Total Collected */}
        <div className="kpi-card" style={{ padding: '18px 20px', borderRadius: '18px', background: 'var(--card-bg, #ffffff)', border: '1px solid var(--border-card, #e2e8f0)', boxShadow: 'var(--card-shadow)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>{t('cashIn.kpi.totalCollected')}</span>
            <BadgeDollarSign size={16} style={{ color: 'var(--green-text, #10b981)' }} />
          </div>
          {renderKpiValue(kpis.total_collected, kpisLoading, 'var(--green-text, #10b981)')}
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px', display: 'block' }}>{kpis.receipt_count} {lang === 'ar' ? 'إيصال' : 'receipts'}</span>
        </div>

        {/* KPI 2: Outstanding Receivables */}
        <div className="kpi-card" style={{ padding: '18px 20px', borderRadius: '18px', background: 'var(--card-bg, #ffffff)', border: '1px solid var(--border-card, #e2e8f0)', boxShadow: 'var(--card-shadow)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>{t('cashIn.kpi.outstandingBalance')}</span>
            <Building size={16} style={{ color: 'var(--sky, #0284c7)' }} />
          </div>
          {renderKpiValue(kpis.outstanding_receivables, kpisLoading, 'var(--heading-text)')}
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px', display: 'block' }}>{t('cashIn.kpi.outstandingBalanceDesc')}</span>
        </div>

        {/* KPI 3: Overdue */}
        <div className="kpi-card" style={{ padding: '18px 20px', borderRadius: '18px', background: Number(kpis.overdue_receivables) > 0 ? 'rgba(225, 29, 72, 0.05)' : 'var(--card-bg, #ffffff)', border: Number(kpis.overdue_receivables) > 0 ? '1.5px solid rgba(225, 29, 72, 0.35)' : '1px solid var(--border-card, #e2e8f0)', boxShadow: 'var(--card-shadow)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>{t('cashIn.kpi.overdueAmount')}</span>
            <AlertCircle size={16} style={{ color: 'var(--rose-text, #e11d48)' }} />
          </div>
          {renderKpiValue(kpis.overdue_receivables, kpisLoading, 'var(--rose-text, #e11d48)')}
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px', display: 'block' }}>{t('cashIn.kpi.overdueAmountDesc')}</span>
        </div>

        {/* KPI 4: Collection Rate */}
        <div className="kpi-card" style={{ padding: '18px 20px', borderRadius: '18px', background: 'var(--card-bg, #ffffff)', border: '1px solid var(--border-card, #e2e8f0)', boxShadow: 'var(--card-shadow)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'معدل التحصيل' : 'Collection Rate'}</span>
            <FileText size={16} style={{ color: 'var(--sky, #0284c7)' }} />
          </div>
          {kpisLoading
            ? <span style={{ color: 'var(--muted-text)', fontSize: '16px' }}>—</span>
            : <strong style={{ fontSize: '22px', fontWeight: 800, color: 'var(--sky, #0284c7)', display: 'block' }}>{Number(kpis.collection_rate).toFixed(1)}%</strong>
          }
          <span style={{ fontSize: '11px', color: 'var(--muted-text)', marginTop: '4px', display: 'block' }}>
            {lang === 'ar' ? 'المحصّل ÷ إجمالي الفواتير' : 'Collected ÷ Total Invoiced'}
          </span>
        </div>
      </div>

      {/* Tabs Navigation */}
      <div style={{ display: 'flex', gap: '8px', borderBottom: '1px solid var(--border-card, #e2e8f0)', marginBottom: '20px', overflowX: 'auto' }}>
        {(['outstanding', 'statement', 'overdue', 'receipts'] as const).map((tab) => {
          const isActive = activeTab === tab
          const isOverdue = tab === 'overdue'
          const color = isOverdue ? 'var(--rose, #e11d48)' : 'var(--sky, #0284c7)'
          const labels: Record<string, string> = {
            outstanding: t('cashIn.tabs.outstanding'),
            statement: t('cashIn.tabs.statement'),
            overdue: t('cashIn.tabs.overdue'),
            receipts: lang === 'ar' ? 'الإيصالات' : 'Receipts',
          }
          const badge = tab === 'outstanding' ? outstandingCount : tab === 'overdue' ? overdueCount : tab === 'receipts' ? receiptsTotal : 0
          return (
            <button
              key={tab}
              type="button"
              onClick={() => setActiveTab(tab)}
              style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '10px 18px', border: 0, borderBottom: isActive ? `2.5px solid ${color}` : '2.5px solid transparent', background: 'transparent', color: isActive ? color : 'var(--muted-text)', fontWeight: isActive ? 700 : 500, fontSize: '13.5px', cursor: 'pointer', whiteSpace: 'nowrap' }}
            >
              {tab === 'outstanding' && <FileText size={16} />}
              {tab === 'statement' && <Building size={16} />}
              {tab === 'overdue' && <AlertCircle size={16} />}
              {tab === 'receipts' && <BadgeDollarSign size={16} />}
              <span>{labels[tab]}</span>
              {badge > 0 && (
                <span style={{ padding: '2px 7px', borderRadius: '99px', fontSize: '11px', background: isOverdue ? 'rgba(225,29,72,0.12)' : 'rgba(2,132,199,0.12)', color: isActive ? color : 'var(--muted-text)', fontWeight: 700 }}>
                  {badge}
                </span>
              )}
            </button>
          )
        })}
      </div>

      {/* Search Bar */}
      {(activeTab === 'outstanding' || activeTab === 'overdue' || activeTab === 'receipts') && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '14px' }}>
          <div style={{ position: 'relative', flex: '1 1 260px', maxWidth: '420px' }}>
            <Search size={16} style={{ position: 'absolute', top: '50%', transform: 'translateY(-50%)', insetInlineStart: '14px', color: 'var(--muted-text)', pointerEvents: 'none' }} />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={lang === 'ar' ? 'البحث...' : 'Search by invoice #, distributor...'}
              style={{ width: '100%', height: '40px', paddingInlineStart: '38px', paddingInlineEnd: searchQuery ? '36px' : '14px', borderRadius: '12px', border: '1px solid var(--border-input, #cbd5e1)', background: 'var(--card-bg, #ffffff)', color: 'var(--heading-text)', fontSize: '13.5px' }}
            />
            {searchQuery && (
              <button type="button" onClick={() => setSearchQuery('')} style={{ position: 'absolute', top: '50%', transform: 'translateY(-50%)', insetInlineEnd: '10px', border: 0, background: 'transparent', color: 'var(--muted-text)', cursor: 'pointer', padding: '4px', borderRadius: '6px', display: 'grid', placeItems: 'center' }}>
                <X size={14} />
              </button>
            )}
          </div>
        </div>
      )}

      {/* Tab Content */}
      {activeTab === 'outstanding' && (
        <OutstandingInvoicesView
          invoices={invoices}
          loading={invoicesLoading}
          error={invoicesError}
          onRetry={loadInvoices}
          onCollectInvoice={handleOpenCollectForInvoice}
          searchQuery={searchQuery}
          statusFilter={outstandingStatusFilter}
          onStatusFilterChange={setOutstandingStatusFilter}
        />
      )}

      {activeTab === 'statement' && (
        <CustomerStatementView
          receipts={receipts}
          distributorSummary={distributorSummary}
          invoices={invoices}
          invoicesLoading={invoicesLoading}
          onCollectPayment={handleOpenCollectForDistributor}
        />
      )}

      {activeTab === 'overdue' && (
        <OverdueCollectionsView
          distributorSummary={distributorSummary}
          loading={receiptsLoading}
          onCollect={handleOpenCollectForDistributor}
          searchQuery={searchQuery}
        />
      )}

      {activeTab === 'receipts' && (
        <div>
          {receiptsError && (
            <div style={{ padding: '12px 16px', borderRadius: '12px', background: 'rgba(225,29,72,0.07)', border: '1px solid rgba(225,29,72,0.25)', color: 'var(--rose,#e11d48)', marginBottom: '16px', fontSize: '13px' }}>
              <AlertCircle size={15} style={{ display: 'inline', marginInlineEnd: '6px' }} />
              {lang === 'ar' ? 'خطأ في تحميل الإيصالات' : 'Error loading receipts'}: {receiptsError}
            </div>
          )}
          {!receiptsLoading && receipts.length === 0 && !receiptsError && (
            <div style={{ textAlign: 'center', padding: '64px 24px', color: 'var(--muted-text)' }}>
              <BadgeDollarSign size={48} style={{ opacity: 0.3, marginBottom: '16px' }} />
              <p style={{ fontSize: '15px', fontWeight: 600 }}>{lang === 'ar' ? 'لا توجد إيصالات بعد' : 'No receipts yet'}</p>
              <p style={{ fontSize: '13px', marginTop: '6px' }}>{lang === 'ar' ? 'سيظهر سجل التحصيلات الحقيقية هنا' : 'Real cash receipts will appear here once recorded'}</p>
            </div>
          )}
          {receipts.filter(r => !searchQuery || r.receipt_number.toLowerCase().includes(searchQuery.toLowerCase()) || ((r.distributor_name || r.hco_name || '')).toLowerCase().includes(searchQuery.toLowerCase())).map(receipt => (
            <div key={receipt.id} style={{ padding: '16px 20px', borderRadius: '14px', background: 'var(--card-bg, #ffffff)', border: '1px solid var(--border-card, #e2e8f0)', marginBottom: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: '14px', color: 'var(--heading-text)' }}>{receipt.receipt_number}</div>
                <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px' }}>{receipt.distributor_name || receipt.hco_name || 'Customer'} · {receipt.receipt_date}</div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                <span style={{ fontWeight: 800, fontSize: '15px', color: receipt.status === 'voided' ? 'var(--muted-text)' : 'var(--green-text, #10b981)', textDecoration: receipt.status === 'voided' ? 'line-through' : 'none' }}>
                  {formatCurrency(Number(receipt.amount), 'EGP', lang)}
                </span>
                <span style={{ padding: '3px 10px', borderRadius: '999px', fontSize: '11px', fontWeight: 700, background: receipt.status === 'voided' ? 'rgba(100,116,139,0.12)' : 'rgba(16,185,129,0.12)', color: receipt.status === 'voided' ? 'var(--muted-text)' : 'var(--green-text, #10b981)' }}>
                  {receipt.status === 'voided' ? (lang === 'ar' ? 'ملغى' : 'Voided') : (lang === 'ar' ? 'مؤكد' : 'Confirmed')}
                </span>
                {receipt.status === 'confirmed' && (
                  <button
                    type="button"
                    onClick={async () => {
                      const reason = window.prompt(lang === 'ar' ? 'سبب الإلغاء (إلزامي)' : 'Void reason (required)')
                      if (reason && reason.trim().length >= 3) {
                        await handleVoidReceipt(receipt.id, reason.trim())
                      }
                    }}
                    style={{ padding: '5px 12px', borderRadius: '8px', border: '1px solid rgba(225,29,72,0.4)', background: 'transparent', color: 'var(--rose,#e11d48)', fontSize: '12px', cursor: 'pointer', fontWeight: 600 }}
                  >
                    {lang === 'ar' ? 'إلغاء' : 'Void'}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Record Collection Drawer */}
      <RecordCollectionDrawer
        isOpen={isRecordDrawerOpen}
        onClose={() => { setIsRecordDrawerOpen(false); setPreselectedDistributorId(null); setPreselectedInvoiceId(null) }}
        onReceiptCreated={handleReceiptCreated}
        preselectedDistributorId={preselectedDistributorId}
        preselectedInvoiceId={preselectedInvoiceId}
        lang={lang}
      />

      {toastMessage && <Toast message={toastMessage} />}
    </section>
  )
}
