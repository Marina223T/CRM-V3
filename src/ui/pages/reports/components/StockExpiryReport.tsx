'use client'

import { useState, useEffect, useCallback } from 'react'
import { AlertCircle, Clock, ShieldCheck, Warehouse } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { reportsApi, type InventoryReport } from '@/lib/reports/reports-service'
import { buildReportApiParams, type ReportFiltersState } from './ReportFilters'

export interface StockExpiryReportProps {
  filters: ReportFiltersState
}

export function StockExpiryReport({ filters }: StockExpiryReportProps) {
  const { lang } = useT()
  const [data, setData] = useState<InventoryReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadReport = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await reportsApi.getInventory(buildReportApiParams(filters))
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

  useLiveRefresh(['stock', 'warehouses', 'invoices', 'reports'], () => {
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
  const totalStock = parseFloat(kpis?.total_stock_base_units || '0')
  const healthyStock = parseFloat(kpis?.healthy_stock_base_units || '0')
  const nearExpiryStock = parseFloat(kpis?.near_expiry_stock_base_units || '0')
  const expiredStock = parseFloat(kpis?.expired_stock_base_units || '0')

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 4 Stock Risk Status Capsules */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
          gap: '16px',
        }}
      >
        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--sky, #0284c7)' }}>
            <Warehouse size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'إجمالي المخزون' : 'Total Stock'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '6px' }}>
            {totalStock.toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? `موزع على ${kpis?.total_batches_count || 0} تشغيلة` : `Across ${kpis?.total_batches_count || 0} batches`}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--emerald, #10b981)' }}>
            <ShieldCheck size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'تشغيلات سليمة (> 90 يوم)' : 'Healthy Stock (> 90d)'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--emerald, #10b981)', marginTop: '6px' }}>
            {healthyStock.toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'صلاحية ممتازة للاستخدام' : 'Safe shelf-life status'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--amber, #f59e0b)' }}>
            <Clock size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'قريب الانتهاء (FEFO)' : 'Near Expiry (<= 90d)'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--amber, #f59e0b)', marginTop: '6px' }}>
            {nearExpiryStock.toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'أولوية الصرف والتحريك' : 'Priority for FEFO dispatch'}
          </span>
        </div>

        <div className="panel" style={{ padding: '20px 24px', borderRadius: '20px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--rose, #e11d48)' }}>
            <AlertCircle size={16} />
            <span style={{ fontSize: '12px', fontWeight: 600 }}>{lang === 'ar' ? 'منتهي الصلاحية' : 'Expired Stock'}</span>
          </div>
          <div style={{ fontSize: '26px', fontWeight: 800, color: 'var(--rose, #e11d48)', marginTop: '6px' }}>
            {expiredStock.toLocaleString()}
          </div>
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'محجوز لمنع الصرف' : 'Quarantined / non-issuable'}
          </span>
        </div>
      </div>

      {/* Stock Balances with Batch FEFO Expiry Status Table */}
      <div className="panel" style={{ padding: '20px', borderRadius: '18px', border: '1px solid var(--border-subtle, #e2e8f0)', background: 'var(--card-bg, #fff)' }}>
        <h3 style={{ fontSize: '15px', fontWeight: 700, margin: '0 0 16px', color: 'var(--heading-text)' }}>
          {lang === 'ar' ? 'أرصدة المخزون حسب المستوى وصلاحية التشغيلات (FEFO)' : 'Stock Balances by Level & Batch Expiry'}
        </h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1.5px solid var(--border-subtle, #e2e8f0)', textAlign: 'start' }}>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المستوى' : 'Level'}</th>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المالك / المستودع' : 'Owner / Warehouse'}</th>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'المنتج' : 'Product'}</th>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'رقم التشغيلة' : 'Batch #'}</th>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'تاريخ الانتهاء' : 'Expiry Date'}</th>
                <th style={{ padding: '10px 12px', textAlign: 'end' }}>{lang === 'ar' ? 'الكمية' : 'Quantity'}</th>
                <th style={{ padding: '10px 12px' }}>{lang === 'ar' ? 'الحالة' : 'Status'}</th>
              </tr>
            </thead>
            <tbody>
              {data?.stock_balances.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد أرصدة مخزون مسجلة' : 'No inventory records found'}
                  </td>
                </tr>
              ) : (
                data?.stock_balances.map((s, idx) => (
                  <tr key={`${s.level || 'warehouse'}-${s.owner_name || s.warehouse_name}-${s.batch_number}-${idx}`} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                    <td style={{ padding: '12px', textTransform: 'uppercase', fontSize: '11px', fontWeight: 700, color: 'var(--muted-text)' }}>
                      {s.level === 'bum' ? 'BUM' : s.level === 'rep' ? 'Rep' : 'Warehouse'}
                    </td>
                    <td style={{ padding: '12px', fontWeight: 600 }}>{s.owner_name || s.warehouse_name}</td>
                    <td style={{ padding: '12px' }}>{s.product_name}</td>
                    <td style={{ padding: '12px', fontFamily: 'monospace' }}>{s.batch_number || '—'}</td>
                    <td style={{ padding: '12px' }}>{s.expiry_date || '—'}</td>
                    <td style={{ padding: '12px', textAlign: 'end', fontWeight: 700 }}>
                      {parseFloat(s.quantity).toLocaleString()} {s.base_unit}
                    </td>
                    <td style={{ padding: '12px' }}>
                      <span
                        style={{
                          fontSize: '11px',
                          padding: '3px 8px',
                          borderRadius: '4px',
                          fontWeight: 600,
                          background:
                            s.expiry_status === 'healthy'
                              ? 'rgba(16,185,129,0.1)'
                              : s.expiry_status === 'near_expiry'
                              ? 'rgba(245,158,11,0.1)'
                              : 'rgba(225,29,72,0.1)',
                          color:
                            s.expiry_status === 'healthy'
                              ? 'var(--emerald, #10b981)'
                              : s.expiry_status === 'near_expiry'
                              ? 'var(--amber, #f59e0b)'
                              : 'var(--rose, #e11d48)',
                        }}
                      >
                        {s.expiry_status === 'healthy'
                          ? (lang === 'ar' ? 'سليم' : 'Healthy')
                          : s.expiry_status === 'near_expiry'
                          ? (lang === 'ar' ? 'وشيك الانتهاء' : 'Near Expiry')
                          : (lang === 'ar' ? 'منتهي الصلاحية' : 'Expired')}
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
