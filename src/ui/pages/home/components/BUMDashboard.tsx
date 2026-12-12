'use client'

import { useEffect, useState } from 'react'
import {
  TrendingUp,
  Award,
  CalendarCheck,
  Package,
  Users,
  DollarSign,
  AlertTriangle,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrencyCompact } from '@/lib/format'
import { reportsApi } from '@/lib/reports/reports-service'
import type {
  SalesDistributionReport,
  VisitsMedicalReport,
  TargetsPerformanceReport,
  FinancialReport,
  InventoryReport,
} from '@/lib/reports/reports-service'
import {
  ActionCenter,
  type ActionCenterItem,
} from './DashboardShared'

interface BUMDashboardProps {
  user: any
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: any) => void
  onNavigateWithFilter?: (tab: string, params?: Record<string, string>) => void
}

export function BUMDashboard({ user, setActive, onNavigateWithFilter }: BUMDashboardProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<'month' | 'quarter' | 'year'>('month')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [visitsReport, setVisitsReport] = useState<VisitsMedicalReport | null>(null)
  const [targetsReport, setTargetsReport] = useState<TargetsPerformanceReport | null>(null)
  const [financialReport, setFinancialReport] = useState<FinancialReport | null>(null)
  const [inventoryReport, setInventoryReport] = useState<InventoryReport | null>(null)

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
      reportsApi.getVisitsMedical(params),
      reportsApi.getTargetsPerformance(params),
      reportsApi.getFinancial(params),
      reportsApi.getInventory({}),
    ])
      .then(([sales, visits, targets, financial, inventory]) => {
        if (!active) return
        setSalesReport(sales)
        setVisitsReport(visits)
        setTargetsReport(targets)
        setFinancialReport(financial)
        setInventoryReport(inventory)
      })
      .catch((err: any) => {
        if (!active) return
        if (err?.status === 403 || err?.statusCode === 403) {
          setUnauthorized(true)
        } else {
          setError(err instanceof Error ? err.message : 'Failed to load BUM dashboard data')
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
        {isAr ? 'جاري تحميل لوحة وحدة الأعمال…' : 'Loading Business Unit dashboard…'}
      </div>
    )
  }

  if (unauthorized) {
    return (
      <div className="panel" style={{ padding: '32px', textAlign: 'center' }}>
        <AlertTriangle style={{ margin: '0 auto 8px' }} />
        <p>{isAr ? 'غير مصرح لك بعرض هذه البيانات.' : 'You are not authorized to view this dashboard.'}</p>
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

  const totalSales = Number(salesReport?.kpis.total_delivered_amount_egp ?? 0)
  const totalCashIn = Number(financialReport?.kpis.total_collected_egp ?? 0)
  const outstandingReceivables = Number(financialReport?.kpis.total_remaining_receivable_egp ?? 0)
  const attainmentPct = targetsReport?.kpis.overall_attainment_pct != null
    ? Math.round(Number(targetsReport.kpis.overall_attainment_pct))
    : null
  const visitCompletionPct = visitsReport?.kpis.completion_rate_pct != null
    ? Math.round(Number(visitsReport.kpis.completion_rate_pct))
    : 0
  const nearExpiryStock = Number(inventoryReport?.kpis.near_expiry_stock_base_units ?? 0)

  const actionItems: ActionCenterItem[] = [
    {
      id: 'outstanding-receivables',
      title: isAr ? 'مستحقات نقدية بحاجة لمتابعة' : 'Outstanding BU Receivables',
      count: formatCurrencyCompact(outstandingReceivables, 'EGP', lang),
      description: isAr ? 'مبالغ فواتير مستحقة التحصيل لدى عملاء الوحدة' : 'Customer account balances requiring collection follow-up',
      severity: outstandingReceivables > 50000 ? 'critical' : 'info',
      icon: DollarSign,
      actionLabel: isAr ? 'التحصيلات' : 'View Cash In',
      onClick: () => setActive('Cash In'),
    },
    {
      id: 'expiring-batches-bu',
      title: isAr ? 'تشغيلات تقترب من الصلاحية' : 'BU Stock Near Expiry',
      count: nearExpiryStock.toLocaleString(),
      description: isAr ? 'وحدات تقترب من انتهاء الصلاحية' : 'Base units approaching expiry requiring commercial push',
      severity: nearExpiryStock > 0 ? 'warning' : 'success',
      icon: Package,
      actionLabel: isAr ? 'تقرير الصلاحية' : 'Expiry Report',
      onClick: () => onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'stock-expiry' }) : setActive('Reports'),
    },
  ]

  const repRows = (visitsReport?.by_rep ?? []).slice(0, 5)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px' }}>
        <div>
          <span className="eyebrow">{user?.businessUnit || (isAr ? 'وحدة الأعمال' : 'Business Unit')}</span>
          <h2 style={{ margin: 0 }}>{isAr ? 'لوحة مدير وحدة الأعمال' : 'Business Unit Manager Dashboard'}</h2>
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
            <span className="eyebrow">{isAr ? 'إجمالي المبيعات المسلمة' : 'Delivered Sell-In Value'}</span>
            <TrendingUp size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{formatCurrencyCompact(totalSales, 'EGP', lang)}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'نسبة تحقيق الأهداف' : 'Target Attainment'}</span>
            <Award size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{attainmentPct != null ? `${attainmentPct}%` : (isAr ? 'لا يوجد هدف' : 'No target set')}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'إتمام الزيارات' : 'Visit Completion'}</span>
            <CalendarCheck size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{visitCompletionPct}%</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'التحصيلات النقدية' : 'Cash Collected'}</span>
            <DollarSign size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{formatCurrencyCompact(totalCashIn, 'EGP', lang)}</strong>
        </div>
      </div>

      <ActionCenter items={actionItems} />

      <div className="panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
          <Users size={18} />
          <h3 style={{ margin: 0 }}>{isAr ? 'أداء المناديب' : 'Team Visit Performance'}</h3>
        </div>
        {repRows.length === 0 ? (
          <p>{isAr ? 'لا توجد بيانات زيارات لهذه الفترة.' : 'No visit activity recorded for this period.'}</p>
        ) : (
          <div className="collection-list">
            {repRows.map((r) => (
              <div key={r.rep_id} className="collection-item">
                <div>
                  <strong>{r.rep_name}</strong>
                  <span>{r.completed_visits} / {r.total_visits} {isAr ? 'زيارة' : 'visits'}</span>
                </div>
                <b style={{ color: 'var(--ocean)' }}>{r.total_visits > 0 ? Math.round((r.completed_visits / r.total_visits) * 100) : 0}%</b>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
