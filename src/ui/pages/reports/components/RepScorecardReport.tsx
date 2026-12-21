'use client'

import { useState, useEffect } from 'react'
import { Award, Users, CheckCircle2, Gift, Wallet, Target } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { reportsApi, type VisitsMedicalReport, type TargetsPerformanceReport } from '@/lib/reports/reports-service'
import { fetchBudgetsOverview, type ApiBudgetOverview } from '@/lib/budgets/budgets-service'
import { formatCurrencyCompact } from '@/lib/format'
import type { ReportFiltersState } from './ReportFilters'

export interface RepScorecardReportProps {
  filters: ReportFiltersState
  role?: string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
}

export function RepScorecardReport({ filters }: RepScorecardReportProps) {
  const { lang } = useT()
  const [visitsData, setVisitsData] = useState<VisitsMedicalReport | null>(null)
  const [targetsData, setTargetsData] = useState<TargetsPerformanceReport | null>(null)
  const [budgetData, setBudgetData] = useState<ApiBudgetOverview | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    Promise.all([
      reportsApi.getVisitsMedical({}),
      reportsApi.getTargetsPerformance({}),
      fetchBudgetsOverview().catch(() => null),
    ])
      .then(([v, t, b]) => {
        if (!cancelled) {
          setVisitsData(v)
          setTargetsData(t)
          setBudgetData(b)
          setLoading(false)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err))
          setLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [filters])

  if (loading) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div style={{ height: '100px', borderRadius: '16px', background: 'var(--surface-raised, #f1f5f9)', animation: 'pulse 1.5s infinite' }} />
        <div style={{ height: '300px', borderRadius: '16px', background: 'var(--surface-raised, #f1f5f9)', animation: 'pulse 1.5s infinite' }} />
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ padding: '24px', borderRadius: '16px', background: 'rgba(225,29,72,0.06)', border: '1px solid rgba(225,29,72,0.2)', color: 'var(--rose, #e11d48)' }}>
        {error}
      </div>
    )
  }

  const visitsKpis = visitsData?.kpis
  const targetsKpis = targetsData?.kpis

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 4 Scorecard KPI Capsules */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--purple-text, #7c3aed)' }}>
            <Award size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'تحقيق الأهداف' : 'Target Attainment'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--purple-text, #7c3aed)', marginTop: '6px' }}>
            {targetsKpis?.overall_attainment_pct ? `${parseFloat(targetsKpis.overall_attainment_pct).toFixed(1)}%` : '—'}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'متوسط إنجاز الحصص المستهدفة' : 'Overall target quota achievement'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--emerald, #10b981)' }}>
            <CheckCircle2 size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'الزيارات المنفذة' : 'Completed Visits'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '6px' }}>
            {visitsKpis?.completed_visits || 0}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `نسبة الإنجاز ${visitsKpis?.completion_rate_pct ? parseFloat(visitsKpis.completion_rate_pct).toFixed(1) : 0}%` : `Completion rate: ${visitsKpis?.completion_rate_pct ? parseFloat(visitsKpis.completion_rate_pct).toFixed(1) : 0}%`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--sky, #0284c7)' }}>
            <Users size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'تغطية الأطباء' : 'Physician Coverage'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {visitsKpis?.hcp_coverage_count || 0}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'طبيب تمت زيارتهم' : 'Distinct HCPs covered'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--ocean, #0284c7)' }}>
            <Gift size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'العينات الموزعة' : 'Samples Given'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {parseFloat(visitsKpis?.total_samples_distributed || '0').toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'وحدات عينات طبية مسلمة' : 'Medical samples distributed'}
          </span>
        </div>
      </div>

      {/* Rep Activity Breakdown Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'مؤشرات الأداء التفصيلية لكل مندوب' : 'Individual Representative Performance Scorecard'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المندوب' : 'Representative'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'إجمالي الزيارات' : 'Visits'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'المنفذ' : 'Completed'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'الملغى' : 'Cancelled'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'العينات' : 'Samples'}</th>
              </tr>
            </thead>
            <tbody>
              {visitsData?.by_rep.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد بيانات للفترة المحددة' : 'No records found for the selected period'}
                  </td>
                </tr>
              ) : (
                visitsData?.by_rep.map((r) => (
                  <tr key={r.rep_id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '12px', fontWeight: 600 }}>{r.rep_name}</td>
                    <td style={{ padding: '12px', textAlign: 'end' }}>{r.total_visits}</td>
                    <td style={{ padding: '12px', textAlign: 'end', fontWeight: 600, color: 'var(--emerald, #10b981)' }}>{r.completed_visits}</td>
                    <td style={{ padding: '12px', textAlign: 'end', color: r.cancelled_visits > 0 ? 'var(--rose, #e11d48)' : 'var(--muted-text)' }}>{r.cancelled_visits}</td>
                    <td style={{ padding: '12px', textAlign: 'end', fontWeight: 600 }}>{parseFloat(r.samples_count).toLocaleString()}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Connected Target & Budget Summary */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: 0, color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'ملخص الهدف والميزانية' : 'Target & Expense Budget Summary'}
        </h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '14px' }}>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #e2e8f0)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 700, color: '#2563eb', marginBottom: '6px' }}>
              <Target size={14} /> {lang === 'ar' ? 'المستهدف' : 'Sales / Activity Target'}
            </div>
            {targetsData && targetsData.items.length > 0 ? (
              <div style={{ fontSize: '13px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <div>{lang === 'ar' ? 'الإجمالي:' : 'Target:'} <strong>{formatCurrencyCompact(targetsData.items.reduce((s, t) => s + Number(t.target_value || 0), 0), 'EGP', lang)}</strong></div>
                <div>{lang === 'ar' ? 'المحقق:' : 'Achieved:'} <strong>{formatCurrencyCompact(targetsData.items.reduce((s, t) => s + Number(t.achieved_value || 0), 0), 'EGP', lang)}</strong> ({targetsKpis?.overall_attainment_pct ? `${parseFloat(targetsKpis.overall_attainment_pct).toFixed(1)}%` : '0%'})</div>
              </div>
            ) : (
              <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{lang === 'ar' ? 'غير معين' : 'Not assigned'}</div>
            )}
          </div>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #e2e8f0)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 700, color: '#059669', marginBottom: '6px' }}>
              <Wallet size={14} /> {lang === 'ar' ? 'الميزانية' : 'Expense Budget'}
            </div>
            {budgetData && budgetData.budgets.length > 0 ? (
              <div style={{ fontSize: '13px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <div>{lang === 'ar' ? 'المخصص:' : 'Allocated:'} <strong>{formatCurrencyCompact(Number(budgetData.total_assigned || 0), 'EGP', lang)}</strong></div>
                <div>{lang === 'ar' ? 'المنصرف:' : 'Spent:'} <strong>{formatCurrencyCompact(Number(budgetData.total_spent || 0), 'EGP', lang)}</strong> · {lang === 'ar' ? 'المتاح:' : 'Available:'} <strong style={{ color: '#059669' }}>{formatCurrencyCompact(Number(budgetData.total_remaining || 0), 'EGP', lang)}</strong></div>
              </div>
            ) : (
              <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>{lang === 'ar' ? 'غير معين' : 'Not assigned'}</div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
