'use client'

import { useState, useEffect, useCallback } from 'react'
import { AlertTriangle, TrendingUp, ShoppingBag, ArrowDownLeft } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi, type SalesDistributionReport } from '@/lib/reports/reports-service'
import { buildReportApiParams, type ReportFiltersState } from './ReportFilters'

export interface SellInVsSellOutReportProps {
  filters: ReportFiltersState
}

export function SellInVsSellOutReport({ filters }: SellInVsSellOutReportProps) {
  const { lang } = useT()
  const [data, setData] = useState<SalesDistributionReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadReport = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await reportsApi.getSalesDistribution(buildReportApiParams(filters))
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

  useLiveRefresh(['invoices', 'sell-in', 'sell-out', 'reports'], () => {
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
  const sellInQty = parseFloat(kpis?.total_delivered_qty || '0')
  const sellOutGross = parseFloat(kpis?.sell_out_gross_qty || '0')
  const sellOutReturns = parseFloat(kpis?.sell_out_returned_qty || '0')
  const sellOutNet = parseFloat(kpis?.sell_out_net_qty || '0')

  const sellThroughRate = sellInQty > 0 ? (sellOutNet / sellInQty) * 100 : 0

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 3 Summary Stats */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--ocean, #0284c7)' }}>
            <TrendingUp size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'توريدات الموزعين (Sell-in)' : 'Wholesale Sell-in Intake'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {sellInQty.toLocaleString()} <span style={{ fontSize: '13px', fontWeight: 500, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'وحدة' : 'units'}</span>
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'الكميات المسلمة فعلياً لمستودعات الموزعين' : 'Confirmed stock delivered to distributors'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--emerald, #10b981)' }}>
            <ShoppingBag size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'صافي صرف الصيدليات (Sell-out)' : 'Net Pharmacy Sell-out'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '6px' }}>
            {sellOutNet.toLocaleString()} <span style={{ fontSize: '13px', fontWeight: 500, color: 'var(--muted-text)' }}>{lang === 'ar' ? 'وحدة' : 'units'}</span>
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `إجمالي المبيعات ${sellOutGross.toLocaleString()} - مرتجعات ${sellOutReturns.toLocaleString()}` : `Gross: ${sellOutGross.toLocaleString()} | Returns: ${sellOutReturns.toLocaleString()}`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--purple-text, #7c3aed)' }}>
            <ArrowDownLeft size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'معدل السحب والاستهلاك' : 'Sell-Through Velocity'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--purple-text, #7c3aed)', marginTop: '6px' }}>
            {sellThroughRate.toFixed(1)}%
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'نسبة سحب الصيدليات من مخزون الموزعين' : 'Pharmacy absorption of distributor inventory'}
          </span>
        </div>
      </div>

      {/* Product-wise Comparison Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'مقارنة التوريد وسحب السوق لكل منتج' : 'Product Sell-in vs. Sell-out Breakdown'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المنتج' : 'Product'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'توريد للموزع (Sell-in)' : 'Sell-in Units'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'صرف الصيدليات (Sell-out)' : 'Sell-out Net'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'معدل السحب' : 'Sell-Through'}</th>
              </tr>
            </thead>
            <tbody>
              {data?.by_product.length === 0 ? (
                <tr>
                  <td colSpan={4} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد بيانات للفترة المحددة' : 'No records found for the selected period'}
                  </td>
                </tr>
              ) : (
                data?.by_product.map((p) => {
                  const pIn = parseFloat(p.delivered_qty)
                  const pOut = parseFloat(p.sell_out_net_qty)
                  const pRate = pIn > 0 ? (pOut / pIn) * 100 : 0
                  return (
                    <tr key={p.product_id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                      <td style={{ padding: '12px', fontWeight: 600 }}>{p.product_name}</td>
                      <td style={{ padding: '12px', textAlign: 'end' }}>{pIn.toLocaleString()}</td>
                      <td style={{ padding: '12px', textAlign: 'end', fontWeight: 600, color: 'var(--emerald, #10b981)' }}>
                        {pOut.toLocaleString()}
                      </td>
                      <td style={{ padding: '12px', textAlign: 'end', fontWeight: 700 }}>
                        <span style={{ padding: '2px 8px', borderRadius: '4px', background: pRate >= 80 ? 'rgba(16,185,129,0.1)' : 'rgba(2,132,199,0.1)', color: pRate >= 80 ? 'var(--emerald, #10b981)' : 'var(--ocean, #0284c7)' }}>
                          {pRate.toFixed(1)}%
                        </span>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Issued Invoices Sales (Distributor + HCO / Standalone OCR) */}
      {(data?.invoiced_items?.length ?? 0) > 0 && (
        <div className="panel" style={{ padding: '24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '8px' }}>
            <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 700, color: 'var(--heading-text)' }}>
              {lang === 'ar' ? 'المبيعات المفوترة المعتمدة (شاملة الصيدليات والموزعين)' : 'Issued Invoice Sales (Distributor & HCO)'}
            </h3>
            <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--sky, #0284c7)' }}>
              {lang === 'ar' ? 'الإجمالي:' : 'Total:'} EGP {parseFloat(data?.invoiced_total_egp || '0').toLocaleString()} ({data?.invoiced_count ?? 0})
            </span>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-subtle, #e2e8f0)', color: 'var(--muted-text)', textAlign: 'start' }}>
                  <th style={{ padding: '10px 12px', fontWeight: 600 }}>{lang === 'ar' ? 'الفاتورة' : 'Invoice #'}</th>
                  <th style={{ padding: '10px 12px', fontWeight: 600 }}>{lang === 'ar' ? 'العميل' : 'Customer'}</th>
                  <th style={{ padding: '10px 12px', fontWeight: 600 }}>{lang === 'ar' ? 'الصنف' : 'Product'}</th>
                  <th style={{ padding: '10px 12px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'الكمية' : 'Qty'}</th>
                  <th style={{ padding: '10px 12px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'الصافي (ج.م)' : 'Net (EGP)'}</th>
                </tr>
              </thead>
              <tbody>
                {data?.invoiced_items?.map((item, idx) => (
                  <tr key={`${item.invoice_id}-${idx}`} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '10px 12px', fontWeight: 600 }}>{item.invoice_number}</td>
                    <td style={{ padding: '10px 12px' }}>
                      {item.counterparty_name}{' '}
                      <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>[{item.counterparty_type.toUpperCase()}]</span>
                    </td>
                    <td style={{ padding: '10px 12px' }}>{item.product_name || '—'}</td>
                    <td style={{ padding: '10px 12px', textAlign: 'end' }}>{parseFloat(item.quantity).toLocaleString()}</td>
                    <td style={{ padding: '10px 12px', textAlign: 'end', fontWeight: 700 }}>{parseFloat(item.net_amount_egp).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
