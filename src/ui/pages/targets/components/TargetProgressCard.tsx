import { useEffect, useState } from 'react'
import { ProgressRing } from '@/ui/design-system/components/ProgressRing'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { targetsApi, type TargetSummary } from '@/lib/targets/targets-service'

export function TargetProgressCard() {
  const { t, lang } = useT()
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
        if (active) setError(err instanceof Error ? err.message : 'Failed to load target summary')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const pct = summary?.overall_attainment_pct != null ? Math.round(Number(summary.overall_attainment_pct)) : 0
  const salesStr = summary ? formatCurrency(Number(summary.total_achieved_value ?? 0), 'EGP', lang) : '—'
  const goalStr = summary ? formatCurrency(Number(summary.total_target_value ?? 0), 'EGP', lang) : '—'

  return (
    <div className="panel target-panel" style={{ textAlign: 'center' }}>
      <span className="eyebrow">{t('targets.progress.eyebrow')}</span>
      <h3 style={{ marginTop: '8px' }}>{t('targets.progress.title')}</h3>
      {loading ? (
        <div style={{ padding: '24px 0' }}>Loading…</div>
      ) : error ? (
        <div className="text-red-500" style={{ padding: '24px 0' }}>{error}</div>
      ) : !summary || summary.total_targets === 0 ? (
        <div style={{ padding: '24px 0' }}>No targets configured</div>
      ) : (
        <>
          <ProgressRing percent={pct} />
          <div className="target-foot">
            <span>{salesStr} <small>{t('targets.progress.ofGoal', { goal: goalStr })}</small></span>
            <span className="green-text">{summary.total_targets} active</span>
          </div>
        </>
      )}
    </div>
  )
}
