'use client'

import { useEffect, useState } from 'react'
import {
  TrendingUp,
  AlertTriangle,
  Activity,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrencyCompact } from '@/lib/format'
import { reportsApi } from '@/lib/reports/reports-service'
import type {
  SalesDistributionReport,
  InventoryReport,
} from '@/lib/reports/reports-service'
import type { User } from '@/lib/auth/types'
import { loadMarketingDashboardData } from './marketing-dashboard-helpers'

interface MarketingDashboardProps {
  user: User | null
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: any) => void
  onNavigateWithFilter?: (tab: string, params?: Record<string, string>) => void
}

export function MarketingDashboard({ user }: MarketingDashboardProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<'month' | 'quarter' | 'year'>('month')
  const [loading, setLoading] = useState(true)
  const [salesError, setSalesError] = useState<string | null>(null)
  const [inventoryError, setInventoryError] = useState<string | null>(null)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [inventoryReport, setInventoryReport] = useState<InventoryReport | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setSalesError(null)
    setInventoryError(null)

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

    loadMarketingDashboardData(reportsApi, params)
      .then((res) => {
        if (!active) return
        setSalesReport(res.salesReport)
        setInventoryReport(res.inventoryReport)
        setSalesError(res.salesError)
        setInventoryError(res.inventoryError)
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
        {isAr ? 'جاري تحميل لوحة التسويق…' : 'Loading Marketing dashboard…'}
      </div>
    )
  }

  const totalSales = Number(salesReport?.kpis.total_delivered_amount_egp ?? 0)
  const sellOutNetQty = Number(salesReport?.kpis.sell_out_net_qty ?? 0)
  const nearExpiryStock = Number(inventoryReport?.kpis.near_expiry_stock_base_units ?? 0)
  const productRows = (salesReport?.by_product ?? []).slice(0, 6)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px' }}>
        <div>
          <span className="eyebrow">{user?.name || (isAr ? 'إدارة التسويق' : 'Marketing')}</span>
          <h2 style={{ margin: 0 }}>{isAr ? 'لوحة مدير التسويق' : 'Marketing Manager Dashboard'}</h2>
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
            <span className="eyebrow">{isAr ? 'قيمة المبيعات المسلمة' : 'Delivered Sell-In Value'}</span>
            <TrendingUp size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>
            {salesError ? '—' : formatCurrencyCompact(totalSales, 'EGP', lang)}
          </strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'صافي كمية البيع الثانوي' : 'Net Sell-Out Quantity'}</span>
            <Activity size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>
            {salesError ? '—' : sellOutNetQty.toLocaleString()}
          </strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'مخزون قريب الانتهاء' : 'Near-Expiry Stock'}</span>
            <AlertTriangle size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>
            {inventoryError ? '—' : nearExpiryStock.toLocaleString()}
          </strong>
          {inventoryError && (
            <span style={{ fontSize: '0.8rem', color: 'var(--muted)' }}>
              {isAr ? 'تعذر تحميل بيانات المخزون.' : 'Inventory data unavailable.'}
            </span>
          )}
        </div>
      </div>

      <div className="panel" style={{ padding: '20px' }}>
        <h3 style={{ margin: '0 0 12px' }}>{isAr ? 'أداء المنتجات' : 'Product Commercial Performance'}</h3>
        {salesError ? (
          <p>{isAr ? 'تعذر تحميل بيانات المبيعات لهذه الفترة.' : 'Sales performance data is currently unavailable.'}</p>
        ) : productRows.length === 0 ? (
          <p>{isAr ? 'لا توجد بيانات منتجات لهذه الفترة.' : 'No product performance data for this period.'}</p>
        ) : (
          <div className="collection-list">
            {productRows.map((p) => (
              <div key={p.product_id} className="collection-item">
                <div>
                  <strong>{p.product_name}</strong>
                  <span>{Number(p.delivered_qty).toLocaleString()} {isAr ? 'وحدة' : 'units'}</span>
                </div>
                <b style={{ color: 'var(--ocean)' }}>{formatCurrencyCompact(Number(p.delivered_value_egp), 'EGP', lang)}</b>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
