'use client'

import { useEffect, useState } from 'react'
import {
  TrendingUp,
  DollarSign,
  Package,
  Boxes,
  AlertTriangle,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { reportsApi, type SalesDistributionReport } from '@/lib/reports/reports-service'
import { sellOutApi, type SellOutSummaryKPIs } from '@/lib/sell-out/sell-out-service'
import { sellInApi, type SellInSummaryKPIs } from '@/lib/sell-in/sell-in-service'

export interface PerformanceAnalyticsPageProps {
  role?: string
  currentUserName?: string
  onAction?: (message: string) => void
}

export function PerformanceAnalyticsPage(_props: PerformanceAnalyticsPageProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<'month' | 'quarter' | 'year'>('month')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [sellOutSummary, setSellOutSummary] = useState<SellOutSummaryKPIs | null>(null)
  const [sellInSummary, setSellInSummary] = useState<SellInSummaryKPIs | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    setUnauthorized(false)

    const now = new Date()
    const start = new Date(
      dateRange === 'year'
        ? new Date(now.getFullYear(), 0, 1)
        : dateRange === 'quarter'
          ? new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1)
          : new Date(now.getFullYear(), now.getMonth(), 1),
    )
    const fmt = (d: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo' }).format(d)
    const params = {
      start_date: fmt(start),
      end_date: fmt(now),
    }

    Promise.all([
      reportsApi.getSalesDistribution(params),
      sellOutApi.getSummaryKPIs(params),
      sellInApi.getSummaryKPIs(),
    ])
      .then(([sales, sellOut, sellIn]) => {
        if (!active) return
        setSalesReport(sales)
        setSellOutSummary(sellOut)
        setSellInSummary(sellIn)
      })
      .catch((err: any) => {
        if (!active) return
        if (err?.status === 403 || err?.statusCode === 403) {
          setUnauthorized(true)
        } else {
          setError(err instanceof Error ? err.message : 'Failed to load performance analytics')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [dateRange])

  if (loading) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        {isAr ? 'جاري تحميل تحليلات الأداء…' : 'Loading performance analytics…'}
      </div>
    )
  }

  if (unauthorized) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        <AlertTriangle style={{ margin: '0 auto 8px' }} />
        <p>{isAr ? 'غير مصرح لك بعرض هذه البيانات.' : 'You are not authorized to view performance analytics.'}</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        <p className="text-red-500">{error}</p>
      </div>
    )
  }

  const totalSellInRevenue = Number(salesReport?.kpis.total_delivered_amount_egp ?? 0)
  const totalSellInQty = Number(salesReport?.kpis.total_delivered_qty ?? 0)
  const totalSellOutQty = Number(sellOutSummary?.total_net_quantity ?? 0)
  const sellOutValue = sellOutSummary?.total_recorded_value_egp != null
    ? formatCurrency(Number(sellOutSummary.total_recorded_value_egp), 'EGP', lang)
    : '—'
  const productRows = salesReport?.by_product ?? []
  const distributorRows = salesReport?.by_distributor ?? []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px' }}>
        <div>
          <span className="eyebrow">{isAr ? 'التحليلات التجارية' : 'Commercial Analytics'}</span>
          <h2 style={{ margin: 0 }}>{isAr ? 'تحليلات الأداء' : 'Performance Analytics'}</h2>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          {(['month', 'quarter', 'year'] as const).map((range) => (
            <button
              key={range}
              type="button"
              onClick={() => setDateRange(range)}
              className={dateRange === range ? 'btn-primary' : 'btn-secondary'}
            >
              {range.toUpperCase()}
            </button>
          ))}
        </div>
      </div>

      <div className="kpi-grid">
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'إيرادات البيع الأساسي' : 'Sell-In Delivered Value'}</span>
            <DollarSign size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{formatCurrency(totalSellInRevenue, 'EGP', lang)}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'كمية البيع الأساسي' : 'Sell-In Delivered Qty'}</span>
            <Package size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{totalSellInQty.toLocaleString()}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'صافي البيع الثانوي' : 'Net Sell-Out Qty'}</span>
            <Boxes size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{totalSellOutQty.toLocaleString()}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'قيمة البيع الثانوي' : 'Sell-Out Recorded Value'}</span>
            <TrendingUp size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{sellOutValue}</strong>
        </div>
      </div>

      <div className="panel" style={{ padding: '20px' }}>
        <h3 style={{ margin: '0 0 12px' }}>{isAr ? 'أداء المنتجات' : 'Product Performance'}</h3>
        {productRows.length === 0 ? (
          <p>{isAr ? 'لا توجد بيانات منتجات لهذه الفترة.' : 'No product performance data for this period.'}</p>
        ) : (
          <div className="collection-list">
            {productRows.map((p) => (
              <div key={p.product_id} className="collection-item">
                <div>
                  <strong>{p.product_name}</strong>
                  <span>{Number(p.delivered_qty).toLocaleString()} {isAr ? 'وحدة' : 'units'}</span>
                </div>
                <b style={{ color: 'var(--ocean)' }}>{formatCurrency(Number(p.delivered_value_egp), 'EGP', lang)}</b>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel" style={{ padding: '20px' }}>
        <h3 style={{ margin: '0 0 12px' }}>{isAr ? 'أداء الموزعين' : 'Distributor Performance'}</h3>
        {distributorRows.length === 0 ? (
          <p>{isAr ? 'لا توجد بيانات موزعين لهذه الفترة.' : 'No distributor performance data for this period.'}</p>
        ) : (
          <div className="collection-list">
            {distributorRows.map((d) => (
              <div key={d.distributor_id} className="collection-item">
                <div>
                  <strong>{d.distributor_name}</strong>
                  <span>{Number(d.delivered_qty).toLocaleString()} {isAr ? 'وحدة' : 'units'}</span>
                </div>
                <b style={{ color: 'var(--ocean)' }}>{formatCurrency(Number(d.delivered_value_egp), 'EGP', lang)}</b>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export default PerformanceAnalyticsPage
