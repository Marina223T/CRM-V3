import { ArrowRight, History, RefreshCw, RotateCcw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Skeleton } from '@/ui/design-system/components/Skeleton'
import type { StockMovementItem } from '@/lib/inventory/inventory-service'
import {
  canReverseMovement,
  formatMovementDateParts,
  formatMovementRoute,
  formatMovementTypeMeta,
  type MovementBadgeTone,
} from './stock-movement-helpers'

export interface StockMovementsTableProps {
  movements: StockMovementItem[]
  loading: boolean
  role: string
  onRefresh: () => void
  onRequestReverse: (movement: StockMovementItem) => void
}

const BADGE_STYLES: Record<
  MovementBadgeTone,
  { background: string; color: string; border: string }
> = {
  emerald: {
    background: 'rgba(16, 185, 129, 0.14)',
    color: 'var(--emerald, #059669)',
    border: 'rgba(16, 185, 129, 0.32)',
  },
  blue: {
    background: 'rgba(59, 130, 246, 0.14)',
    color: '#2563eb',
    border: 'rgba(59, 130, 246, 0.32)',
  },
  amber: {
    background: 'rgba(245, 158, 11, 0.14)',
    color: '#d97706',
    border: 'rgba(245, 158, 11, 0.34)',
  },
  purple: {
    background: 'rgba(139, 92, 246, 0.14)',
    color: '#7c3aed',
    border: 'rgba(139, 92, 246, 0.32)',
  },
  rose: {
    background: 'rgba(239, 68, 68, 0.14)',
    color: '#dc2626',
    border: 'rgba(239, 68, 68, 0.32)',
  },
  indigo: {
    background: 'rgba(99, 102, 241, 0.14)',
    color: '#4f46e5',
    border: 'rgba(99, 102, 241, 0.32)',
  },
  slate: {
    background: 'rgba(100, 116, 139, 0.14)',
    color: 'var(--muted-text)',
    border: 'rgba(100, 116, 139, 0.3)',
  },
}

const TH_STYLE: React.CSSProperties = {
  padding: '11px 14px',
  fontSize: '11px',
  fontWeight: 700,
  textTransform: 'uppercase',
  letterSpacing: '0.05em',
  color: 'var(--muted-text)',
  textAlign: 'left',
  whiteSpace: 'nowrap',
  borderBottom: '1px solid var(--border-card)',
  background: 'var(--surface-raised)',
}

const TD_STYLE: React.CSSProperties = {
  padding: '12px 14px',
  fontSize: '13px',
  color: 'var(--heading-text)',
  verticalAlign: 'middle',
  borderBottom: '1px solid var(--border-subtle)',
}

export function StockMovementsTable({
  movements,
  loading,
  role,
  onRefresh,
  onRequestReverse,
}: StockMovementsTableProps) {
  const isAdmin = role === 'admin'

  return (
    <section
      className="panel"
      aria-label="Immutable Stock Movement History"
      style={{ marginTop: '16px', padding: '18px' }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '12px',
          flexWrap: 'wrap',
          marginBottom: '14px',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--heading-text)' }}>
              Immutable Stock Movement History
            </h3>
            {!loading && (
              <span
                style={{
                  fontSize: '11.5px',
                  fontWeight: 600,
                  padding: '2px 8px',
                  borderRadius: '999px',
                  background: 'var(--surface-raised)',
                  border: '1px solid var(--border-soft)',
                  color: 'var(--muted-text)',
                  fontVariantNumeric: 'tabular-nums',
                }}
              >
                {movements.length}
              </span>
            )}
          </div>
          <p style={{ margin: '3px 0 0', fontSize: '12.5px', color: 'var(--muted-text)' }}>
            Append-only audit trail of stock receipts, transfers, sell-outs, adjustments, rep allocations, and reversals.
          </p>
        </div>

        <Button variant="secondary" onClick={onRefresh} disabled={loading}>
          <RefreshCw size={14} style={{ marginRight: '6px' }} />
          Refresh
        </Button>
      </div>

      {loading ? (
        <div
          aria-busy="true"
          aria-label="Loading stock movements"
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
            padding: '12px',
            borderRadius: '12px',
            border: '1px solid var(--border-card)',
            background: 'var(--surface)',
          }}
        >
          {[0, 1, 2, 3].map((idx) => (
            <div
              key={idx}
              style={{
                display: 'grid',
                gridTemplateColumns: '110px 110px 1.4fr 1.4fr 90px 1.2fr',
                gap: '12px',
                alignItems: 'center',
                padding: '6px 4px',
              }}
            >
              <Skeleton width="90px" height="22px" />
              <Skeleton width="88px" height="16px" />
              <Skeleton width="100%" height="18px" />
              <Skeleton width="100%" height="16px" />
              <Skeleton width="70px" height="18px" />
              <Skeleton width="100%" height="16px" />
            </div>
          ))}
        </div>
      ) : movements.length === 0 ? (
        <EmptyState
          icon={History}
          message="No stock movements recorded yet. Receipts, transfers, sell-outs, adjustments, and rep allocations will appear here as immutable ledger entries."
        />
      ) : (
        <div
          style={{
            overflowX: 'auto',
            borderRadius: '12px',
            border: '1px solid var(--border-card)',
            background: 'var(--surface)',
          }}
        >
          <table
            className="data-table stock-ledger-table"
            style={{
              width: '100%',
              minWidth: '980px',
              borderCollapse: 'separate',
              borderSpacing: 0,
            }}
          >
            <thead>
              <tr>
                <th style={{ ...TH_STYLE, width: '130px' }}>Type</th>
                <th style={{ ...TH_STYLE, width: '120px' }}>Date</th>
                <th style={{ ...TH_STYLE, minWidth: '200px' }}>Product &amp; Batch</th>
                <th style={{ ...TH_STYLE, minWidth: '210px' }}>From → To</th>
                <th style={{ ...TH_STYLE, width: '115px', textAlign: 'right' }}>Quantity</th>
                <th style={{ ...TH_STYLE, minWidth: '210px' }}>Actor &amp; Reason</th>
                {isAdmin && (
                  <th style={{ ...TH_STYLE, width: '115px', textAlign: 'right' }}>Action</th>
                )}
              </tr>
            </thead>
            <tbody>
              {movements.map((m) => {
                const typeMeta = formatMovementTypeMeta(m.movement_type)
                const badgeStyle = BADGE_STYLES[typeMeta.tone]
                const dateParts = formatMovementDateParts(m.created_at)
                const route = formatMovementRoute(
                  m.source_warehouse_name,
                  m.destination_warehouse_name
                )
                const reversible = canReverseMovement(m, role)

                return (
                  <tr key={m.id} className="stock-ledger-row">
                    <td style={TD_STYLE}>
                      <span
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          padding: '3px 9px',
                          borderRadius: '999px',
                          fontSize: '11.5px',
                          fontWeight: 600,
                          whiteSpace: 'nowrap',
                          background: badgeStyle.background,
                          color: badgeStyle.color,
                          border: `1px solid ${badgeStyle.border}`,
                        }}
                      >
                        {typeMeta.label}
                      </span>
                    </td>

                    <td style={{ ...TD_STYLE, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      <div style={{ fontWeight: 600, fontSize: '12.5px', color: 'var(--heading-text)' }}>
                        {dateParts.date}
                      </div>
                      {dateParts.time && (
                        <div style={{ fontSize: '11.5px', color: 'var(--muted-text)', marginTop: '2px' }}>
                          {dateParts.time}
                        </div>
                      )}
                    </td>

                    <td style={TD_STYLE}>
                      <div
                        title={m.product_name || m.product_id}
                        style={{
                          fontWeight: 600,
                          color: 'var(--heading-text)',
                          maxWidth: '240px',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {m.product_name || m.product_id}
                      </div>
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          flexWrap: 'wrap',
                          marginTop: '3px',
                          fontSize: '11.5px',
                          color: 'var(--muted-text)',
                        }}
                      >
                        {m.product_code && <span>{m.product_code}</span>}
                        {m.product_code && <span>·</span>}
                        <span>Batch: {m.batch_number || '—'}</span>
                      </div>
                    </td>

                    <td style={TD_STYLE}>
                      <div
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '6px',
                          flexWrap: 'wrap',
                          fontSize: '12.5px',
                          color: 'var(--heading-text)',
                        }}
                      >
                        <span
                          title={route.source}
                          style={{
                            maxWidth: '120px',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            color: route.source === '—' ? 'var(--muted-text)' : 'var(--heading-text)',
                          }}
                        >
                          {route.source}
                        </span>
                        <ArrowRight size={13} style={{ color: 'var(--muted-text)', flexShrink: 0 }} />
                        <span
                          title={route.destination}
                          style={{
                            maxWidth: '120px',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            color: route.destination === '—' ? 'var(--muted-text)' : 'var(--heading-text)',
                          }}
                        >
                          {route.destination}
                        </span>
                      </div>
                    </td>

                    <td style={{ ...TD_STYLE, textAlign: 'right', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      <span style={{ fontWeight: 700, fontSize: '13.5px', color: 'var(--heading-text)' }}>
                        {Number(m.quantity).toLocaleString()}
                      </span>{' '}
                      <span style={{ fontSize: '11.5px', color: 'var(--muted-text)', fontWeight: 500 }}>
                        {m.base_unit || 'unit'}
                      </span>
                    </td>

                    <td style={TD_STYLE}>
                      <div
                        title={m.actor_name || 'System'}
                        style={{
                          fontWeight: 600,
                          fontSize: '12.5px',
                          color: 'var(--heading-text)',
                          maxWidth: '220px',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {m.actor_name || '—'}
                      </div>
                      <div
                        title={m.reason || 'No reason recorded'}
                        style={{
                          marginTop: '2px',
                          fontSize: '12px',
                          color: 'var(--muted-text)',
                          maxWidth: '240px',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {m.reason || '—'}
                      </div>
                    </td>

                    {isAdmin && (
                      <td style={{ ...TD_STYLE, textAlign: 'right', whiteSpace: 'nowrap' }}>
                        {reversible ? (
                          <Button
                            type="button"
                            variant="secondary"
                            onClick={() => onRequestReverse(m)}
                            style={{ padding: '6px 10px', fontSize: '12px' }}
                          >
                            <RotateCcw size={13} style={{ marginRight: '5px' }} />
                            Reverse
                          </Button>
                        ) : (
                          <span
                            style={{
                              display: 'inline-block',
                              padding: '3px 8px',
                              borderRadius: '6px',
                              fontSize: '11px',
                              fontWeight: 600,
                              color: 'var(--muted-text)',
                              background: 'var(--surface-raised)',
                              border: '1px solid var(--border-subtle)',
                            }}
                          >
                            {m.is_reversed ? 'Reversed' : 'Reversal'}
                          </span>
                        )}
                      </td>
                    )}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
