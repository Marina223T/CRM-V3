import { ArrowUpRight } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import type { SellInSummaryKPIs } from '@/lib/sell-in/sell-in-service'

export function SellInMetrics({ kpis }: { kpis?: SellInSummaryKPIs | null }) {
  const { t, lang } = useT()

  const totalRev = kpis
    ? formatCurrency(Number(kpis.total_revenue_egp), 'EGP', lang)
    : '—'
  const unitsDelivered = kpis ? `${Number(kpis.total_units_delivered).toLocaleString()} units` : '—'
  const pendingCount = kpis ? kpis.pending_approvals_count : 0
  const awaitingDispCount = kpis ? kpis.approved_awaiting_dispatch_count : 0
  const fulfilledCount = kpis ? kpis.fulfilled_count : 0

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '16px', marginBottom: '24px' }}>
      <div className="panel chart-panel">
        <div className="panel-head">
          <div>
            <span className="eyebrow">{t('sellIn.metrics.eyebrow')}</span>
            <h3>{t('sellIn.metrics.title')}</h3>
          </div>
        </div>
        <div className="chart-total">
          <strong>{totalRev}</strong>
          <span>
            <ArrowUpRight /> {fulfilledCount} fulfilled
          </span>
        </div>
        <p style={{ marginTop: '12px', color: 'var(--muted-text)', fontSize: '13px' }}>
          {t('sellIn.metrics.intakeLabel', { amount: unitsDelivered })}
        </p>
      </div>

      <div className="panel" style={{ padding: '20px', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
          Pending Approvals
        </span>
        <strong style={{ fontSize: '28px', color: pendingCount > 0 ? 'var(--amber-text, #f59e0b)' : 'var(--heading-text)', marginTop: '4px' }}>
          {pendingCount}
        </strong>
        <span style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '4px' }}>
          Orders awaiting review
        </span>
      </div>

      <div className="panel" style={{ padding: '20px', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <span style={{ fontSize: '12px', color: 'var(--muted-text)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
          Awaiting Dispatch
        </span>
        <strong style={{ fontSize: '28px', color: awaitingDispCount > 0 ? 'var(--blue-text, #3b82f6)' : 'var(--heading-text)', marginTop: '4px' }}>
          {awaitingDispCount}
        </strong>
        <span style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '4px' }}>
          Approved orders ready for warehouse
        </span>
      </div>
    </div>
  )
}
