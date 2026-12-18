'use client'

import { useState, useEffect, useCallback } from 'react'
import { FileText, DollarSign, Clock, CheckCircle2 } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi, type FinancialReport } from '@/lib/reports/reports-service'
import { buildReportApiParams, type ReportFiltersState } from './ReportFilters'

export interface InvoicesApprovalsReportProps {
  filters: ReportFiltersState
}

export function InvoicesApprovalsReport({ filters }: InvoicesApprovalsReportProps) {
  const { lang } = useT()
  const [data, setData] = useState<FinancialReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadReport = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await reportsApi.getFinancial(buildReportApiParams(filters))
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => {
    void loadReport()
  }, [loadReport])

  useLiveRefresh(['invoices', 'cash-in', 'reports'], () => {
    void loadReport()
  })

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
  const aging = data?.aging

  const formatEGP = (val: string | number | null | undefined) => {
    const n = parseFloat(String(val || 0))
    return new Intl.NumberFormat(lang === 'ar' ? 'ar-EG' : 'en-EG', {
      style: 'currency',
      currency: 'EGP',
      maximumFractionDigits: 0,
    }).format(n)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 4 Financial Status Capsules */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--sky, #0284c7)' }}>
            <FileText size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'إجمالي الفواتير الصادرة' : 'Total Invoiced'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {formatEGP(kpis?.total_invoiced_egp)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `إشعارات خصم: ${formatEGP(kpis?.total_credited_egp)}` : `Credit Notes: ${formatEGP(kpis?.total_credited_egp)}`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--emerald, #10b981)' }}>
            <CheckCircle2 size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'التحصيلات النقدية المؤكدة' : 'Confirmed Collections'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '6px' }}>
            {formatEGP(kpis?.total_collected_egp)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `نسبة التحصيل: ${kpis?.overall_collection_rate_pct ? parseFloat(kpis.overall_collection_rate_pct).toFixed(1) : 0}%` : `Collection rate: ${kpis?.overall_collection_rate_pct ? parseFloat(kpis.overall_collection_rate_pct).toFixed(1) : 0}%`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--amber, #f59e0b)' }}>
            <Clock size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'المستحقات المتبقية' : 'Remaining Receivables'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--amber, #f59e0b)', marginTop: '6px' }}>
            {formatEGP(kpis?.total_remaining_receivable_egp)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'أرصدة غير مسددة بالكامل' : 'Outstanding balance across distributors'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--rose, #e11d48)' }}>
            <DollarSign size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'متأخرات > 90 يوم' : 'Overdue (> 90d)'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--rose, #e11d48)', marginTop: '6px' }}>
            {formatEGP(aging?.bucket_90_plus)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'أرصدة حرجة تجاوزت 90 يوماً' : 'Critical aging bucket (>90 days)'}
          </span>
        </div>
      </div>

      {/* Aging Breakdown Bar */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'أعمار الديون والذمم المدينة (Aging Buckets)' : 'Accounts Receivable Aging Buckets'}
        </h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px', textAlign: 'center' }}>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'rgba(2,132,199,0.06)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>0 - 30 {lang === 'ar' ? 'يوم' : 'Days'}</span>
            <strong style={{ fontSize: '16px', color: 'var(--sky, #0284c7)' }}>{formatEGP(aging?.current_0_30)}</strong>
          </div>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'rgba(16,185,129,0.06)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>31 - 60 {lang === 'ar' ? 'يوم' : 'Days'}</span>
            <strong style={{ fontSize: '16px', color: 'var(--emerald, #10b981)' }}>{formatEGP(aging?.bucket_31_60)}</strong>
          </div>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'rgba(245,158,11,0.06)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>61 - 90 {lang === 'ar' ? 'يوم' : 'Days'}</span>
            <strong style={{ fontSize: '16px', color: 'var(--amber, #f59e0b)' }}>{formatEGP(aging?.bucket_61_90)}</strong>
          </div>
          <div style={{ padding: '14px', borderRadius: '12px', background: 'rgba(225,29,72,0.06)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>+90 {lang === 'ar' ? 'يوم' : 'Days'}</span>
            <strong style={{ fontSize: '16px', color: 'var(--rose, #e11d48)' }}>{formatEGP(aging?.bucket_90_plus)}</strong>
          </div>
        </div>
      </div>

      {/* Distributor AR Summary Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'مطابقة ومستحقات الموزعين' : 'Distributor Accounts Receivable Reconciliation'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'الموزع' : 'Distributor'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'إجمالي الفواتير' : 'Invoiced'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'إشعارات الخصم' : 'Credited'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'المدفوع' : 'Paid'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'المتبقي' : 'Remaining'}</th>
              </tr>
            </thead>
            <tbody>
              {data?.distributor_ar.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد فواتير أو مستحقات مسجلة' : 'No receivables recorded'}
                  </td>
                </tr>
              ) : (
                data?.distributor_ar.map((d) => (
                  <tr key={d.distributor_id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '12px', fontWeight: 600 }}>{d.distributor_name}</td>
                    <td style={{ padding: '12px', textAlign: 'end' }}>{formatEGP(d.total_invoiced)}</td>
                    <td style={{ padding: '12px', textAlign: 'end', color: 'var(--rose, #e11d48)' }}>{formatEGP(d.total_credited)}</td>
                    <td style={{ padding: '12px', textAlign: 'end', color: 'var(--emerald, #10b981)' }}>{formatEGP(d.total_paid)}</td>
                    <td style={{ padding: '12px', textAlign: 'end', fontWeight: 700, color: 'var(--amber, #f59e0b)' }}>
                      {formatEGP(d.remaining_receivable)}
                    </td>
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
