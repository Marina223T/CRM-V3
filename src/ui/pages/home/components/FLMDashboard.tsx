'use client'

import { useEffect, useState } from 'react'
import {
  TrendingUp,
  Award,
  CalendarCheck,
  Users,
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

interface FLMDashboardProps {
  user: User | null
  onAction?: (s: string) => void
  onOpen?: (s: string) => void
  setActive: (tab: any) => void
  onNavigateWithFilter?: (tab: string, params?: Record<string, string>) => void
}

export function FLMDashboard({ user }: FLMDashboardProps) {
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
          setError(err instanceof Error ? err.message : 'Failed to load FLM dashboard data')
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
        {isAr ? 'جاري تحميل لوحة مشرف الخط الأول…' : 'Loading First-Line Manager dashboard…'}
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
  const repRows = visitsReport?.by_rep ?? []

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="panel" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px' }}>
        <div>
          <span className="eyebrow">{user?.businessUnit || (isAr ? 'الفريق الميداني' : 'Field Team')}</span>
          <h2 style={{ margin: 0 }}>{isAr ? 'لوحة مشرف الخط الأول' : 'First-Line Manager Dashboard'}</h2>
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
            <span className="eyebrow">{isAr ? 'مبيعات الفريق المسلمة' : 'Team Delivered Sales'}</span>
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
          <strong style={{ fontSize: '1.5rem', display: 'block', marginTop: '8px' }}>{visitCompletionPct}% ({completedVisits}/{totalVisits})</strong>
        </div>
      </div>

      <div className="panel" style={{ padding: '20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px' }}>
          <Users size={18} />
          <h3 style={{ margin: 0 }}>{isAr ? 'أداء المناديب التابعين' : 'Assigned Reps Performance'}</h3>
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
