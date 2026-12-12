import { useEffect, useState } from 'react'
import { Activity } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { sellOutApi, type SellOutSummaryKPIs } from '@/lib/sell-out/sell-out-service'

export function SellOutMetrics() {
  const { t, lang } = useT()
  const [data, setData] = useState<SellOutSummaryKPIs | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    sellOutApi
      .getSummaryKPIs()
      .then((res) => {
        if (active) {
          setData(res)
          setError(null)
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load sell-out metrics')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const dispensedStr =
    data?.total_recorded_value_egp != null ? formatCurrency(Number(data.total_recorded_value_egp), 'EGP', lang) : '—'

  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <span className="eyebrow">{t('sellOut.metrics.eyebrow')}</span>
          <h3>{t('sellOut.metrics.title')}</h3>
        </div>
        <Activity />
      </div>
      <div className="chart-total">
        {loading ? (
          <span>Loading…</span>
        ) : error ? (
          <span className="text-red-500">{error}</span>
        ) : (
          <>
            <strong>{dispensedStr}</strong>
            <span>{t('sellOut.metrics.acrossPharmacies', { count: data?.reporting_distributors_count ?? 0 })}</span>
          </>
        )}
      </div>
    </div>
  )
}
