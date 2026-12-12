'use client'

import { useState, useEffect } from 'react'
import { Users, Building2, Gift, CheckCircle2 } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { reportsApi, type VisitsMedicalReport } from '@/lib/reports/reports-service'
import type { ReportFiltersState } from './ReportFilters'

export interface VisitCoverageReportProps {
  filters: ReportFiltersState
}

export function VisitCoverageReport({ filters }: VisitCoverageReportProps) {
  const { lang } = useT()
  const [data, setData] = useState<VisitsMedicalReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    reportsApi
      .getVisitsMedical({})
      .then((res) => {
        if (!cancelled) {
          setData(res)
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

  const kpis = data?.kpis

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 4 Summary KPIs */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--sky, #0284c7)' }}>
            <CheckCircle2 size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'الزيارات المنفذة' : 'Completed Visits'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {kpis?.completed_visits || 0}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `نسبة الإنجاز ${kpis?.completion_rate_pct ? parseFloat(kpis.completion_rate_pct).toFixed(1) : 0}% من ${kpis?.total_visits || 0} زيارة` : `Completion rate: ${kpis?.completion_rate_pct ? parseFloat(kpis.completion_rate_pct).toFixed(1) : 0}%`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--purple-text, #7c3aed)' }}>
            <Users size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'تغطية الأطباء (HCPs)' : 'Physicians Covered'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {kpis?.hcp_coverage_count || 0}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'طبيب تمت زيارتهم فعلياً' : 'Distinct medical practitioners visited'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--ocean, #0284c7)' }}>
            <Building2 size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'تغطية المؤسسات (HCOs)' : 'Institutions Covered'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {kpis?.hco_coverage_count || 0}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'مستشفيات ومراكز طبية تمت زيارتها' : 'Hospitals and clinics visited'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--emerald, #10b981)' }}>
            <Gift size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'العينات الموزعة' : 'Samples Distributed'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '6px' }}>
            {parseFloat(kpis?.total_samples_distributed || '0').toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'عينات طبية موثقة غير ملغاة' : 'Validated non-reversed medical samples'}
          </span>
        </div>
      </div>

      {/* Field Rep Performance & Activity Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'نشاط المندوبين والتغطية الميدانية' : 'Field Representative Activity & Coverage'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المندوب' : 'Representative'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'إجمالي المخطط' : 'Total Planned'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'المنفذ' : 'Completed'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'الملغى' : 'Cancelled'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'العينات' : 'Samples'}</th>
              </tr>
            </thead>
            <tbody>
              {data?.by_rep.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد بيانات للفترة المحددة' : 'No records found for the selected period'}
                  </td>
                </tr>
              ) : (
                data?.by_rep.map((r) => (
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
    </div>
  )
}
