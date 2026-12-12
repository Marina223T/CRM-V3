'use client'

import { useEffect, useState } from 'react'
import {
  TrendingUp,
  Award,
  CalendarCheck,
  Package,
  AlertTriangle,
} from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrencyCompact } from '@/lib/format'
import { reportsApi } from '@/lib/reports/reports-service'
import type {
  SalesDistributionReport,
  VisitsMedicalReport,
  TargetsPerformanceReport,
} from '@/lib/reports/reports-service'
import type { User } from '@/lib/auth/types'

interface RepDashboardProps {
  user: User | null
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: any) => void
  onNavigateWithFilter?: (tab: string, params?: Record<string, string>) => void
}

export function RepDashboard({ user }: RepDashboardProps) {
  const { lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState<'month' | 'quarter' | 'year'>('month')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [unauthorized, setUnauthorized] = useState(false)

  const [salesReport, setSalesReport] = useState<SalesDistributionReport | null>(null)
  const [visitsReport, setVisitsReport] = useState<VisitsMedicalReport | null>(null)
  const [targetsReport, setTargetsReport] = useState<TargetsPerformanceReport | null>(null)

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
    ])
      .then(([sales, visits, targets]) => {
        if (!active) return
        setSalesReport(sales)
        setVisitsReport(visits)
        setTargetsReport(targets)
      })
      .catch((err: any) => {
        if (!active) return
        if (err?.status === 403 || err?.statusCode === 403) {
          setUnauthorized(true)
        } else {
          setError(err instanceof Error ? err.message : 'Failed to load Rep dashboard data')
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
        {isAr ? 'جاري تحميل لوحة المندوب…' : 'Loading Representative dashboard…'}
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
  const attainmentPct = targetsReport?.kpis.overall_attainment_pct != null
    ? Math.round(Number(targetsReport.kpis.overall_attainment_pct))
    : null
  const visitCompletionPct = visitsReport?.kpis.completion_rate_pct != null
    ? Math.round(Number(visitsReport.kpis.completion_rate_pct))
    : 0
  const completedVisits = visitsReport?.kpis.completed_visits ?? 0
  const totalVisits = visitsReport?.kpis.total_visits ?? 0
  const samplesDistributed = Number(visitsReport?.kpis.total_samples_distributed ?? 0)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px' }}>
        <div>
          <span className="eyebrow">{user?.name || (isAr ? 'مندوب المبيعات' : 'Sales Representative')}</span>
          <h2 style={{ margin: 0 }}>{isAr ? 'لوحة المندوب الطبي' : 'Representative Dashboard'}</h2>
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
            <span className="eyebrow">{isAr ? 'مبيعاتي المسلمة' : 'My Delivered Sales'}</span>
            <TrendingUp size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{formatCurrencyCompact(totalSales, 'EGP', lang)}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'تحقيق الهدف' : 'Target Attainment'}</span>
            <Award size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{attainmentPct != null ? `${attainmentPct}%` : (isAr ? 'لا يوجد هدف' : 'No target set')}</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'إتمام الزيارات' : 'Visit Completion'}</span>
            <CalendarCheck size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{visitCompletionPct}% ({completedVisits}/{totalVisits})</strong>
        </div>
        <div className="panel" style={{ padding: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="eyebrow">{isAr ? 'العينات الموزعة' : 'Samples Distributed'}</span>
            <Package size={16} />
          </div>
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{samplesDistributed.toLocaleString()}</strong>
        </div>
      </div>
    </div>
  )
}
