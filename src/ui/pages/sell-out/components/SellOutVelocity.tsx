import { useEffect, useState } from 'react'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { sellOutApi, type SellOutProductBreakdownItem } from '@/lib/sell-out/sell-out-service'

export function SellOutVelocity({ reportingMonth }: { reportingMonth?: string }) {
  const { lang } = useT()
  const [items, setItems] = useState<SellOutProductBreakdownItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setLoading(true)
      setError(null)
      try {
        const res = await sellOutApi.getBreakdownByProduct({ reporting_month: reportingMonth })
        if (!cancelled) setItems(res || [])
      } catch (err: any) {
        if (!cancelled) setError(err?.message || 'Failed to load product velocity.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [reportingMonth])

  if (loading) {
    return (
      <div style={{ marginTop: '24px', color: 'var(--muted-text)', fontSize: '13px' }}>
        {lang === 'ar' ? 'جاري تحميل بيانات المنتجات...' : 'Loading product sell-out velocity...'}
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ marginTop: '24px', color: '#dc2626', fontSize: '13px' }}>
        {error}
      </div>
    )
  }

  if (items.length === 0) {
    return (
      <div style={{ marginTop: '24px', color: 'var(--muted-text)', fontSize: '13px' }}>
        {lang === 'ar' ? 'لا توجد بيانات بيع مسجلة' : 'No sell-out product data recorded yet.'}
      </div>
    )
  }

  return (
    <div style={{ marginTop: '24px' }} className="collection-list">
      {items.map((p) => {
        const prodName = lang === 'ar' ? p.product_name_ar || p.product_name : p.product_name
        return (
          <div key={p.product_id} className="collection-item">
            <div>
              <strong>{prodName}</strong>
              <span>
                {Number(p.net_quantity || 0).toLocaleString()} {p.base_unit || (lang === 'ar' ? 'وحدة' : 'units')}
              </span>
            </div>
            <span style={{ color: 'var(--green-text)', fontWeight: 700 }}>
              {formatCurrency(Number(p.total_value_egp || 0))}
            </span>
          </div>
        )
      })}
    </div>
  )
}
