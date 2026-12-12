import { useEffect, useState } from 'react'
import { targetsApi, type TargetSummary } from '@/lib/targets/targets-service'

export function QuotaBreakdown() {
  const [summary, setSummary] = useState<TargetSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    targetsApi
      .getSummary()
      .then((res) => {
        if (active) {
          setSummary(res)
          setError(null)
        }
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load quota breakdown')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  if (loading) return <div style={{ marginTop: '24px' }}>Loading…</div>
  if (error) return <div style={{ marginTop: '24px' }} className="text-red-500">{error}</div>

  const entries = summary?.by_type ? Object.entries(summary.by_type) : []
  if (entries.length === 0) {
    return <div style={{ marginTop: '24px' }}>No active target breakdown</div>
  }

  return (
    <div style={{ marginTop: '24px' }} className="collection-list">
      {entries.map(([typeKey, item]) => (
        <div key={typeKey} className="collection-item">
          <div>
            <strong>{typeKey.replace(/_/g, ' ')}</strong>
            <span>
              {Number(item.achieved_value).toLocaleString()} / {Number(item.target_value).toLocaleString()}
            </span>
          </div>
          <b style={{ color: 'var(--ocean)' }}>{Math.round(Number(item.attainment_pct))}%</b>
        </div>
      ))}
    </div>
  )
}
