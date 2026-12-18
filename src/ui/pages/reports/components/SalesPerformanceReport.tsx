'use client'

import { useState, useEffect, useCallback } from 'react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi, type SalesDistributionReport, type TargetsPerformanceReport } from '@/lib/reports/reports-service'
import { buildReportApiParams, type ReportFiltersState } from './ReportFilters'

export interface SalesPerformanceReportProps {
  filters: ReportFiltersState
}

export function SalesPerformanceReport({ filters }: SalesPerformanceReportProps) {
  const { lang } = useT()
  const [salesData, setSalesData] = useState<SalesDistributionReport | null>(null)
  const [targetsData, setTargetsData] = useState<TargetsPerformanceReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadReport = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const apiParams = buildReportApiParams(filters)
      const [s, t] = await Promise.all([
        reportsApi.getSalesDistribution(apiParams),
        reportsApi.getTargetsPerformance(apiParams),
      ])
      setSalesData(s)
      setTargetsData(t)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => {
    void loadReport()
  }, [loadReport])

  useLiveRefresh(['invoices', 'sell-in', 'sell-out', 'targets', 'reports'], () => {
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

  const kpis = salesData?.kpis
  const targetKpis = targetsData?.kpis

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
      {/* 3 Stat Capsules */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <span style={{ fontSize: '12px', fontWeight: 500, color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'إجمالي قيمة المبيعات المسلمة' : 'Delivered Sales Value'}
          </span>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '4px' }}>
            {formatEGP(kpis?.total_delivered_amount_egp)}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `طلبات بقيمة: ${formatEGP(kpis?.total_ordered_amount_egp)}` : `Ordered: ${formatEGP(kpis?.total_ordered_amount_egp)}`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <span style={{ fontSize: '12px', fontWeight: 500, color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'نسبة الوفاء بالتسليم' : 'Order Fulfillment Rate'}
          </span>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--sky, #0284c7)', marginTop: '4px' }}>
            {kpis?.fulfillment_rate_pct ? `${parseFloat(kpis.fulfillment_rate_pct).toFixed(1)}%` : '—'}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `تسليم ${parseFloat(kpis?.total_delivered_qty || '0').toLocaleString()} وحدة` : `${parseFloat(kpis?.total_delivered_qty || '0').toLocaleString()} units delivered`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <span style={{ fontSize: '12px', fontWeight: 500, color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'إنجاز المستهدفات' : 'Target Attainment'}
          </span>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--purple-text, #7c3aed)', marginTop: '4px' }}>
            {targetKpis?.overall_attainment_pct ? `${parseFloat(targetKpis.overall_attainment_pct).toFixed(1)}%` : '—'}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `${targetKpis?.achieved_targets_count || 0} من ${targetKpis?.total_targets_count || 0} مستهدف محقق` : `${targetKpis?.achieved_targets_count || 0} of ${targetKpis?.total_targets_count || 0} targets achieved`}
          </span>
        </div>
      </div>

      {/* Product-wise Performance Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'الأداء المالي والكمي بحسب المنتج' : 'Product Sales Performance'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المنتج' : 'Product'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'الكمية المسلمة' : 'Delivered Qty'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'القيمة المسلمة (ج.م)' : 'Delivered Value (EGP)'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'صافي بيع الصيدليات' : 'Net Sell-out Qty'}</th>
              </tr>
            </thead>
            <tbody>
              {salesData?.by_product.length === 0 ? (
                <tr>
                  <td colSpan={4} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد بيانات للفترة المحددة' : 'No records found for the selected period'}
                  </td>
                </tr>
              ) : (
                salesData?.by_product.map((p) => (
                  <tr key={p.product_id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '12px', fontWeight: 600 }}>{p.product_name}</td>
                    <td style={{ padding: '12px', textAlign: 'end' }}>{parseFloat(p.delivered_qty).toLocaleString()}</td>
                    <td style={{ padding: '12px', textAlign: 'end', fontWeight: 700, color: 'var(--emerald, #10b981)' }}>
                      {formatEGP(p.delivered_value_egp)}
                    </td>
                    <td style={{ padding: '12px', textAlign: 'end' }}>{parseFloat(p.sell_out_net_qty).toLocaleString()}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Orders and Dispatches Log */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'سجل توريدات الموزعين الفعلية' : 'Delivered Sales Orders & Dispatches'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'رقم الطلب' : 'Order'}</th>
                <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'الموزع' : 'Distributor'}</th>
                <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'المندوب' : 'Rep'}</th>
                <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'المنتج' : 'Product'}</th>
                <th style={{ padding: '8px 10px', textAlign: 'end' }}>{lang === 'ar' ? 'المطلوب' : 'Ordered'}</th>
                <th style={{ padding: '8px 10px', textAlign: 'end' }}>{lang === 'ar' ? 'المسلم' : 'Delivered'}</th>
                <th style={{ padding: '8px 10px', textAlign: 'end' }}>{lang === 'ar' ? 'القيمة (ج.م)' : 'Value (EGP)'}</th>
                <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'الحالة' : 'Status'}</th>
              </tr>
            </thead>
            <tbody>
              {salesData?.items.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد توريدات مسجلة' : 'No dispatches recorded'}
                  </td>
                </tr>
              ) : (
                salesData?.items.slice(0, 50).map((it, idx) => (
                  <tr key={`${it.order_code}-${idx}`} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '10px', fontWeight: 600 }}>{it.order_code}</td>
                    <td style={{ padding: '10px' }}>{it.distributor_name}</td>
                    <td style={{ padding: '10px', color: 'var(--muted-text)' }}>{it.rep_name || '—'}</td>
                    <td style={{ padding: '10px' }}>{it.product_name}</td>
                    <td style={{ padding: '10px', textAlign: 'end' }}>{parseFloat(it.ordered_qty).toLocaleString()}</td>
                    <td style={{ padding: '10px', textAlign: 'end', fontWeight: 600 }}>{parseFloat(it.delivered_qty).toLocaleString()}</td>
                    <td style={{ padding: '10px', textAlign: 'end', fontWeight: 700 }}>{formatEGP(it.delivered_value_egp)}</td>
                    <td style={{ padding: '10px' }}>
                      <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '4px', background: it.status === 'delivered' ? 'rgba(16,185,129,0.1)' : 'rgba(2,132,199,0.1)', color: it.status === 'delivered' ? 'var(--emerald, #10b981)' : 'var(--sky, #0284c7)' }}>
                        {it.status}
                      </span>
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
