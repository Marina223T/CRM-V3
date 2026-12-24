'use client'

import { useState, useMemo, useEffect, useCallback } from 'react'
import {
  Activity,
  Plus,
  Boxes,
  Warehouse as WarehouseIcon,
  Package,
  DollarSign,
  PieChart,
  Calendar,
  MapPin,
  User,
  ChevronRight,
  RefreshCw,
  AlertCircle,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { API_BASE } from '@/lib/api/base-url'
import { createSubmissionKey } from '@/lib/feedback/mutation-feedback'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Toast } from '@/ui/design-system/components/Toast'
import { SellOutToolbar, type SellOutFiltersState } from './components/SellOutToolbar'
import { RecordWarehouseSellOutDrawer } from './components/RecordWarehouseSellOutDrawer'
import { WarehouseSellOutDetailDrawer } from './components/WarehouseSellOutDetailDrawer'
import { AreaAggregationView } from './components/AreaAggregationView'
import {
  sellOutApi,
  type SellOutTransactionRecord,
  type SellOutSummaryKPIs,
  type DistributorWarehouseRecord,
} from '@/lib/sell-out/sell-out-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { showSuccessToast } from '@/lib/feedback/mutation-feedback'
import type { WarehouseSellOutReport, SellOutReportItem } from '@/types/domain'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import { fetchEligibleUsers, type EligibleUserOption } from '@/lib/crm/eligible-users'
import type { UserRole } from '@/lib/auth/types'

export interface SellOutPageProps {
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
  onAction?: (msg: string) => void
}

export default function SellOutPage({
  role = 'admin',
  currentUserName = 'Alex Morgan',
  currentUserId,
  businessUnit,
  onAction,
}: SellOutPageProps) {
  const { t, lang } = useT()

  // Real backend data state
  const [reports, setReports] = useState<WarehouseSellOutReport[]>([])
  const [kpiData, setKpiData] = useState<SellOutSummaryKPIs | null>(null)
  const [realWarehouses, setRealWarehouses] = useState<DistributorWarehouseRecord[]>([])
  const [realProducts, setRealProducts] = useState<Array<{ id: string; name: string; name_ar?: string }>>([])
  const [realReps, setRealReps] = useState<EligibleUserOption[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [fetchError, setFetchError] = useState<string | null>(null)

  const [activeTab, setActiveTab] = useState<'warehouse-view' | 'area-aggregation'>('warehouse-view')

  const [searchQuery, setSearchQuery] = useState('')
  const [activeFilters, setActiveFilters] = useState<SellOutFiltersState>({
    reportingMonth: 'All Months',
    area: 'All Areas',
    warehouseId: 'All Warehouses',
    repId: 'All Representatives',
    productName: 'All Products',
  })

  // Drawers & Selected report
  const [isEntryDrawerOpen, setIsEntryDrawerOpen] = useState(false)
  const [entryIdempotencyKey, setEntryIdempotencyKey] = useState<string>(() => createSubmissionKey())
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null)
  const [editingReport, setEditingReport] = useState<WarehouseSellOutReport | null>(null)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const showToast = (msg: string) => {
    showSuccessToast(msg)
    onAction?.(msg)
  }

  // Load real data from PostgreSQL backend
  const loadData = useCallback(async () => {
    setIsLoading(true)
    setFetchError(null)
    try {
      const monthFilter = activeFilters.reportingMonth === 'All Months' ? undefined : activeFilters.reportingMonth
      const [txRes, kpiRes, whRes, prodRes, repsRes] = await Promise.all([
        sellOutApi.listTransactions({
          reporting_month: monthFilter,
          page_size: 200,
        }),
        sellOutApi.getSummaryKPIs({
          reporting_month: monthFilter,
        }),
        sellOutApi.listDistributorWarehouses(),
        fetch(`${API_BASE}/products?page_size=100`, {
          credentials: 'include',
        })
          .then((r) => (r.ok ? r.json() : { items: [] }))
          .catch(() => ({ items: [] })),
        fetchEligibleUsers(role).catch(() => []),
      ])
      setRealReps(repsRes)

      // Map backend SellOutTransactionRecord to frontend WarehouseSellOutReport
      const mappedReports: WarehouseSellOutReport[] = (txRes.items || []).map((t) => ({
        id: t.id,
        reportingMonth: t.reporting_month,
        warehouseId: t.distributor_warehouse_id,
        warehouseCode: t.warehouse_code || 'WH-EXT',
        warehouseName: t.warehouse_name || 'Distributor Warehouse',
        warehouseName_ar: undefined,
        area: t.warehouse_governorate || 'Area',
        area_ar: undefined,
        governorate: t.warehouse_governorate || 'Governorate',
        governorate_ar: undefined,
        repId: t.rep_id,
        repName: t.rep_name || 'Representative',
        repName_ar: undefined,
        items: (t.lines || []).map((l) => ({
          productId: l.product_id,
          productName: l.product_name || 'Product',
          productName_ar: l.product_name_ar || undefined,
          quantity: Number(l.package_quantity || l.quantity || 0),
          totalValueEgp: l.total_value_egp !== null && l.total_value_egp !== undefined ? Number(l.total_value_egp) : undefined,
        })),
        notes: t.notes || undefined,
        submissionDate: t.sale_date,
        updatedAt: t.updated_at,
        transactionType: t.transaction_type,
      }))

      setReports(mappedReports)
      setKpiData(kpiRes)
      setRealWarehouses(whRes || [])
      const prods = (prodRes.items || prodRes || []).map((p: any) => ({
        id: p.id,
        name: p.name,
        name_ar: p.name_ar,
      }))
      setRealProducts(prods)
    } catch (err: any) {
      console.error('Failed to load Sell-Out data:', err)
      setFetchError(err?.message || 'Failed to connect to Sell-Out service.')
    } finally {
      setIsLoading(false)
    }
  }, [activeFilters.reportingMonth])

  useEffect(() => {
    loadData()
  }, [loadData])

  useLiveRefresh(['sell-out', 'products'], loadData)

  // Derive unique filter lists
  const availableMonths = useMemo(() => {
    const set = new Set<string>()
    reports.forEach((r) => set.add(r.reportingMonth))
    return Array.from(set).sort().reverse()
  }, [reports])

  const availableAreas = useMemo(() => {
    const map = new Map<string, string>()
    reports.forEach((r) => {
      const id = r.area || r.governorate
      const name = lang === 'ar' && r.area_ar ? r.area_ar : r.area
      map.set(id, name)
    })
    return Array.from(map.entries()).map(([id, name]) => ({ id, name }))
  }, [reports, lang])

  const availableWarehouses = useMemo(() => {
    return realWarehouses.map((w) => ({
      id: w.id,
      name: lang === 'ar' && w.name_ar ? w.name_ar : w.name,
      code: w.code,
    }))
  }, [realWarehouses, lang])

  const availableReps = useMemo(() => {
    const map = new Map<string, string>()
    realReps.forEach((u) => {
      map.set(u.id, `${u.name} (${u.roleLabel})`)
    })
    reports.forEach((r) => {
      if (!map.has(r.repId)) {
        map.set(r.repId, r.repName)
      }
    })
    return Array.from(map.entries()).map(([id, name]) => ({ id, name }))
  }, [realReps, reports])

  const availableProducts = useMemo(() => {
    if (realProducts.length > 0) {
      return realProducts.map((p) => (lang === 'ar' && p.name_ar ? p.name_ar : p.name))
    }
    const set = new Set<string>()
    reports.forEach((r) => r.items.forEach((it) => set.add(it.productName)))
    return Array.from(set)
  }, [realProducts, reports, lang])

  // Filtered reports matching user query & toolbar filters
  const filteredReports = useMemo(() => {
    return reports.filter((r) => {
      // 1. Month filter
      if (activeFilters.reportingMonth !== 'All Months') {
        if (r.reportingMonth !== activeFilters.reportingMonth) return false
      }

      // 2. Area filter
      if (activeFilters.area !== 'All Areas') {
        const areaKey = r.area || r.governorate
        if (areaKey !== activeFilters.area && r.area !== activeFilters.area) return false
      }

      // 3. Warehouse filter
      if (activeFilters.warehouseId !== 'All Warehouses') {
        if (r.warehouseId !== activeFilters.warehouseId) return false
      }

      // 4. Representative filter
      if (activeFilters.repId !== 'All Representatives') {
        if (r.repId !== activeFilters.repId && r.repName !== activeFilters.repId) return false
      }

      // 5. Product filter
      if (activeFilters.productName !== 'All Products') {
        const hasProduct = r.items.some((it) => {
          const matchEn = it.productName.toLowerCase() === activeFilters.productName.toLowerCase()
          const matchAr = it.productName_ar && it.productName_ar === activeFilters.productName
          return matchEn || matchAr
        })
        if (!hasProduct) return false
      }

      // 6. Search query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim()
        const matchWh = r.warehouseName.toLowerCase().includes(q) || (r.warehouseName_ar && r.warehouseName_ar.includes(q))
        const matchCode = r.warehouseCode.toLowerCase().includes(q)
        const matchArea = r.area.toLowerCase().includes(q) || (r.area_ar && r.area_ar.includes(q))
        const matchRep = r.repName.toLowerCase().includes(q) || (r.repName_ar && r.repName_ar.includes(q))
        const matchProd = r.items.some(
          (it) => it.productName.toLowerCase().includes(q) || (it.productName_ar && it.productName_ar.includes(q))
        )
        if (!matchWh && !matchCode && !matchArea && !matchRep && !matchProd) return false
      }

      return true
    })
  }, [reports, activeFilters, searchQuery])

  // Summary KPIs computation (Uses backend kpiData when available, fallback to filtered sum)
  const kpis = useMemo(() => {
    let totalQuantity = 0
    let totalRecordedEgp = 0
    let hasEgp = false
    const reportingWhSet = new Set<string>()
    const productsSoldSet = new Set<string>()

    filteredReports.forEach((r) => {
      reportingWhSet.add(r.warehouseId)
      r.items.forEach((it: any) => {
        totalQuantity += it.quantity
        if (it.quantity > 0) productsSoldSet.add(it.productName)
        if (it.totalValueEgp !== undefined && it.totalValueEgp !== null) {
          totalRecordedEgp += it.totalValueEgp
          hasEgp = true
        }
      })
    })

    const totalActiveHubs = realWarehouses.length || reportingWhSet.size
    const reportedHubsCount = reportingWhSet.size

    return {
      totalQuantity: kpiData ? Number(kpiData.total_net_quantity) : totalQuantity,
      totalRecordedEgp: kpiData && kpiData.total_recorded_value_egp !== null && kpiData.total_recorded_value_egp !== undefined
        ? Number(kpiData.total_recorded_value_egp)
        : hasEgp ? totalRecordedEgp : null,
      reportingWarehouses: kpiData ? kpiData.reporting_warehouses_count : reportedHubsCount,
      totalActiveHubs,
      productsSold: kpiData ? kpiData.products_sold_count : productsSoldSet.size,
    }
  }, [filteredReports, realWarehouses, kpiData])

  // Selected report for detail drawer
  const selectedReport = useMemo(() => {
    return reports.find((r) => r.id === selectedReportId) || null
  }, [reports, selectedReportId])

  // Save report handler: Sends real PostgreSQL transaction
  const handleSaveReport = async (data: {
    id?: string
    reportingMonth: string
    warehouseId: string
    distributorId?: string
    warehouseCode: string
    warehouseName: string
    warehouseName_ar?: string
    area: string
    area_ar?: string
    governorate: string
    governorate_ar?: string
    repId: string
    repName: string
    repName_ar?: string
    items: (SellOutReportItem & { productId?: string; totalValueEgp?: number })[]
    notes?: string
  }) => {
    const targetWh = realWarehouses.find((w) => w.id === data.warehouseId)
    const distId = data.distributorId || targetWh?.distributor_id

    if (!distId) {
      throw new Error('Please select a valid distributor warehouse.')
    }

    const payload = {
      distributor_id: distId,
      distributor_warehouse_id: data.warehouseId,
      rep_id: role === 'rep' ? undefined : (data.repId && data.repId !== 'self' ? data.repId : undefined),
      sale_date: `${data.reportingMonth}-15`,
      notes: data.notes,
      idempotency_key: entryIdempotencyKey,
      lines: data.items.map((it) => {
        const prod = realProducts.find((p) => p.name === it.productName || p.id === it.productId)
        return {
          product_id: prod?.id || it.productId || '',
          package_quantity: it.quantity,
          total_value_egp: it.totalValueEgp,
        }
      }),
    }

    await sellOutApi.createTransaction(payload)
    setEntryIdempotencyKey(createSubmissionKey())
    emitDataChanged('sell-out', 'dashboard', 'reports')
    showToast(t('sellOut.toast.saved'))
    setIsEntryDrawerOpen(false)
    setEditingReport(null)
    await loadData()
  }

  const handleOpenEdit = (report: WarehouseSellOutReport) => {
    setSelectedReportId(null)
    setEditingReport(report)
    setIsEntryDrawerOpen(true)
  }

  // Flattened records for warehouse-level table view
  interface FlatRow {
    reportId: string
    warehouseCode: string
    warehouseName: string
    warehouseName_ar?: string
    area: string
    area_ar?: string
    governorate: string
    governorate_ar?: string
    repName: string
    repName_ar?: string
    productName: string
    productName_ar?: string
    quantity: number
    reportingMonth: string
    submissionDate: string
  }

  const flatRows: FlatRow[] = useMemo(() => {
    const rows: FlatRow[] = []
    filteredReports.forEach((r) => {
      const targetItems =
        activeFilters.productName !== 'All Products'
          ? r.items.filter((it) => {
              const matchEn = it.productName.toLowerCase() === activeFilters.productName.toLowerCase()
              const matchAr = it.productName_ar && it.productName_ar === activeFilters.productName
              return matchEn || matchAr
            })
          : r.items

      targetItems.forEach((it) => {
        rows.push({
          reportId: r.id,
          warehouseCode: r.warehouseCode,
          warehouseName: r.warehouseName,
          warehouseName_ar: r.warehouseName_ar,
          area: r.area,
          area_ar: r.area_ar,
          governorate: r.governorate,
          governorate_ar: r.governorate_ar,
          repName: r.repName,
          repName_ar: r.repName_ar,
          productName: it.productName,
          productName_ar: it.productName_ar,
          quantity: it.quantity,
          reportingMonth: r.reportingMonth,
          submissionDate: r.submissionDate,
        })
      })
    })
    return rows
  }, [filteredReports, activeFilters.productName])

  return (
    <section className="content" style={{ display: 'flex', flexDirection: 'column', gap: '22px' }}>
      {/* Page Header */}
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <Activity size={16} /> {t('sellOut.eyebrow')}
          </span>
          <h1>{t('sellOut.title')}</h1>
          <p className="story">{t('sellOut.story')}</p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Button variant="secondary" onClick={() => loadData()} disabled={isLoading} title="Refresh">
            <RefreshCw size={15} className={isLoading ? 'animate-spin' : ''} />
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              setEditingReport(null)
              setIsEntryDrawerOpen(true)
            }}
          >
            <Plus data-icon="inline-start" /> {t('sellOut.recordNew')}
          </Button>
        </div>
      </div>

      {/* Error Banner */}
      {fetchError && (
        <div
          style={{
            padding: '14px 18px',
            borderRadius: '12px',
            background: 'rgba(239, 68, 68, 0.08)',
            border: '1px solid rgba(239, 68, 68, 0.25)',
            color: '#dc2626',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            fontSize: '13.5px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertCircle size={18} />
            <span>{fetchError}</span>
          </div>
          <Button variant="secondary" onClick={() => loadData()}>
            {t('common.retry') || 'Retry'}
          </Button>
        </div>
      )}

      {/* Summary KPI Strip */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        {/* KPI 1: Total Sell-out Quantity */}
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('sellOut.kpi.totalQuantity')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0' }}>
                {kpis.totalQuantity.toLocaleString()}{' '}
                <small style={{ fontSize: '14px', color: 'var(--muted-text)', fontWeight: 600 }}>
                  {kpiData ? (lang === 'ar' ? 'وحدة أساسية' : 'base units') : t('sellOut.kpi.boxes')}
                </small>
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(27, 53, 84, 0.10)',
                color: 'var(--navy, #1B3554)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Boxes size={20} />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
            {activeFilters.reportingMonth !== 'All Months'
              ? `${activeFilters.reportingMonth} period`
              : 'Across all reporting periods'}
          </p>
        </div>

        {/* KPI 2: Total Recorded Value in EGP */}
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                Total Recorded Value
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0' }}>
                {kpis.totalRecordedEgp !== null ? (
                  <>
                    {kpis.totalRecordedEgp.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}{' '}
                    <small style={{ fontSize: '14px', color: 'var(--muted-text)', fontWeight: 600 }}>EGP</small>
                  </>
                ) : (
                  <span style={{ fontSize: '16px', color: 'var(--muted-text)', fontWeight: 500 }}>
                    Not Recorded
                  </span>
                )}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(16, 185, 129, 0.12)',
                color: '#10b981',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <DollarSign size={20} />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
            Excluding transactions without recorded value
          </p>
        </div>

        {/* KPI 3: Number of Reporting Warehouses */}
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('sellOut.kpi.reportingWarehouses')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0' }}>
                {kpis.reportingWarehouses}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(5, 150, 105, 0.12)',
                color: '#059669',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <WarehouseIcon size={20} />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
            of {kpis.totalActiveHubs} active external hubs
          </p>
        </div>

        {/* KPI 4: Products Sold */}
        <div className="panel" style={{ padding: '20px' }}>
          <div className="panel-head" style={{ marginBottom: '8px' }}>
            <div>
              <span className="eyebrow" style={{ fontSize: '11px' }}>
                {t('sellOut.kpi.productsSold')}
              </span>
              <h3 style={{ fontSize: '24px', margin: '4px 0 0' }}>
                {kpis.productsSold}
              </h3>
            </div>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                background: 'rgba(37, 99, 235, 0.12)',
                color: '#2563eb',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <Package size={20} />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
            Active SKUs in field distribution
          </p>
        </div>
      </div>

      {/* Internal Navigation Tabs (Warehouse-Level vs Area Aggregation) */}
      <div
        role="tablist"
        aria-label={t('sellOut.title')}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          paddingBottom: '12px',
          borderBottom: '1px solid var(--border-soft)',
        }}
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'warehouse-view'}
          onClick={() => setActiveTab('warehouse-view')}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 18px',
            borderRadius: '99px',
            fontSize: '13.5px',
            fontWeight: activeTab === 'warehouse-view' ? 700 : 500,
            cursor: 'pointer',
            transition: 'all 0.18s ease',
            border:
              activeTab === 'warehouse-view'
                ? '1px solid var(--navy, #1B3554)'
                : '1px solid var(--border-soft)',
            background:
              activeTab === 'warehouse-view'
                ? 'rgba(27, 53, 84, 0.10)'
                : 'var(--surface)',
            color:
              activeTab === 'warehouse-view'
                ? 'var(--navy, #1B3554)'
                : 'var(--muted-text)',
          }}
        >
          <WarehouseIcon size={16} />
          <span>{t('sellOut.tabs.warehouseView')}</span>
          <span
            style={{
              fontSize: '11px',
              fontWeight: 700,
              padding: '1px 7px',
              borderRadius: '99px',
              background: 'var(--surface-raised)',
              color: 'var(--heading-text)',
            }}
          >
            {flatRows.length}
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'area-aggregation'}
          onClick={() => setActiveTab('area-aggregation')}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 18px',
            borderRadius: '99px',
            fontSize: '13.5px',
            fontWeight: activeTab === 'area-aggregation' ? 700 : 500,
            cursor: 'pointer',
            transition: 'all 0.18s ease',
            border:
              activeTab === 'area-aggregation'
                ? '1px solid var(--navy, #1B3554)'
                : '1px solid var(--border-soft)',
            background:
              activeTab === 'area-aggregation'
                ? 'rgba(27, 53, 84, 0.10)'
                : 'var(--surface)',
            color:
              activeTab === 'area-aggregation'
                ? 'var(--navy, #1B3554)'
                : 'var(--muted-text)',
          }}
        >
          <PieChart size={16} />
          <span>{t('sellOut.tabs.areaAggregation')}</span>
        </button>
      </div>

      {/* Toolbar & Filters (Shared across both tabs) */}
      <SellOutToolbar
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        activeFilters={activeFilters}
        onApplyFilters={setActiveFilters}
        onClearFilters={() =>
          setActiveFilters({
            reportingMonth: 'All Months',
            area: 'All Areas',
            warehouseId: 'All Warehouses',
            repId: 'All Representatives',
            productName: 'All Products',
          })
        }
        availableMonths={availableMonths}
        availableAreas={availableAreas}
        availableWarehouses={availableWarehouses}
        availableReps={availableReps}
        availableProducts={availableProducts}
      />

      {/* Tab 1: Warehouse-Level Records */}
      {activeTab === 'warehouse-view' ? (
        isLoading ? (
          <div style={{ padding: '60px', textAlign: 'center', color: 'var(--muted-text)' }}>
            <RefreshCw size={24} className="animate-spin" style={{ margin: '0 auto 12px' }} />
            <p>Loading Sell-Out records...</p>
          </div>
        ) : flatRows.length === 0 ? (
          <div style={{ marginTop: '20px' }}>
            <EmptyState message={t('sellOut.empty')} />
            <div style={{ display: 'flex', justifyContent: 'center', marginTop: '12px' }}>
              <Button
                variant="secondary"
                onClick={() => {
                  setSearchQuery('')
                  setActiveFilters({
                    reportingMonth: 'All Months',
                    area: 'All Areas',
                    warehouseId: 'All Warehouses',
                    repId: 'All Representatives',
                    productName: 'All Products',
                  })
                }}
              >
                {t('sellOut.toolbar.clearFilters')}
              </Button>
            </div>
          </div>
        ) : (
          <div className="collection-list">
            {flatRows.map((row, idx) => {
              const displayWh =
                lang === 'ar' && row.warehouseName_ar ? row.warehouseName_ar : row.warehouseName
              const displayArea =
                lang === 'ar' && row.area_ar ? row.area_ar : row.area
              const displayRep =
                lang === 'ar' && row.repName_ar ? row.repName_ar : row.repName
              const displayProd =
                lang === 'ar' && row.productName_ar ? row.productName_ar : row.productName

              return (
                <div
                  key={`${row.reportId}-${row.productName}-${idx}`}
                  className="collection-item"
                  onClick={() => setSelectedReportId(row.reportId)}
                  role="button"
                  tabIndex={0}
                  style={{
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '14px 18px',
                    borderRadius: '16px',
                    transition: 'transform 0.15s ease',
                  }}
                >
                  {/* Warehouse & Code */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '14px', flex: 1.4 }}>
                    <div
                      className="item-icon"
                      style={{ background: 'rgba(27, 53, 84, 0.08)' }}
                    >
                      <WarehouseIcon size={18} />
                    </div>
                    <div>
                      <strong style={{ fontSize: '14.5px', color: 'var(--heading-text)' }}>
                        {displayWh}
                      </strong>
                      <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px' }}>
                        {row.warehouseCode} · {row.reportingMonth}
                      </span>
                    </div>
                  </div>

                  {/* Area / Governorate */}
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <MapPin size={13} style={{ color: 'var(--muted-text)' }} />
                      <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
                        {displayArea}
                      </span>
                    </div>
                    <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                      {lang === 'ar' ? row.governorate_ar : row.governorate}
                    </span>
                  </div>

                  {/* Sales Representative */}
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <User size={13} style={{ color: 'var(--muted-text)' }} />
                      <span style={{ fontSize: '13px', color: 'var(--heading-text)' }}>
                        {displayRep}
                      </span>
                    </div>
                    <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                      {t('sellOut.table.rep')}
                    </span>
                  </div>

                  {/* Product & Quantity */}
                  <div style={{ flex: 1.2, textAlign: 'end', marginInlineEnd: '14px' }}>
                    <strong style={{ fontSize: '14px', color: 'var(--heading-text)', display: 'block' }}>
                      {displayProd}
                    </strong>
                    <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--navy, #1B3554)' }}>
                      {row.quantity.toLocaleString()} {t('sellOut.kpi.boxes')}
                    </span>
                  </div>

                  {/* Submission Date & Chevron */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                    <span style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                      {formatDate(row.submissionDate, lang)}
                    </span>
                    <ChevronRight size={18} style={{ color: 'var(--sky, #0284c7)' }} />
                  </div>
                </div>
              )
            })}
          </div>
        )
      ) : (
        /* Tab 2: Area-Level Aggregation */
        <AreaAggregationView
          reports={filteredReports}
          reportingMonth={activeFilters.reportingMonth}
        />
      )}

      {/* Warehouse Sell-out Detail Drawer */}
      <WarehouseSellOutDetailDrawer
        report={selectedReport}
        isOpen={Boolean(selectedReportId)}
        onClose={() => setSelectedReportId(null)}
        onEdit={handleOpenEdit}
        canEdit={role === 'admin' || selectedReport?.repName.toLowerCase() === currentUserName.toLowerCase()}
      />

      {/* Add / Edit Warehouse Sell-out Drawer */}
      <RecordWarehouseSellOutDrawer
        isOpen={isEntryDrawerOpen}
        onClose={() => {
          setIsEntryDrawerOpen(false)
          setEditingReport(null)
        }}
        onSave={handleSaveReport}
        existingReport={editingReport}
        currentUserName={currentUserName}
        role={role}
        availableWarehouses={realWarehouses}
        availableProducts={realProducts}
        availableReps={realReps}
      />

      {/* Toast Feedback */}
      {toastMessage && <Toast message={toastMessage} />}
    </section>
  )
}
