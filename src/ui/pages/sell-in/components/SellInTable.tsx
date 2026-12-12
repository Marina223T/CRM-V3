import { useState } from 'react'
import { ChevronRight } from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { Button } from '@/ui/design-system/components/Button'
import { formatCurrency, formatDate } from '@/lib/format'
import { useT } from '@/lib/i18n'
import type { SellInOrder } from '@/lib/sell-in/sell-in-service'

export function SellInTable({
  orders = [],
  loading = false,
  error,
  onRetry,
  onSelect,
  onCreate,
}: {
  orders?: SellInOrder[]
  loading?: boolean
  error?: string | null
  onRetry?: () => void
  onSelect: (orderId: string) => void
  onCreate: () => void
}) {
  const { t, lang } = useT()
  const [searchQuery, setSearchQuery] = useState('')

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '48px 0', color: 'var(--muted-text)' }}>
        <p>Loading sales orders...</p>
      </div>
    )
  }

  if (error) {
    return (
      <div style={{ textAlign: 'center', padding: '48px 0', color: 'var(--rose-text)' }}>
        <p>{error}</p>
        {onRetry && (
          <Button variant="secondary" onClick={onRetry} style={{ marginTop: '12px' }}>
            {t('common.retry') || 'Retry'}
          </Button>
        )}
      </div>
    )
  }

  const filteredOrders = searchQuery.trim()
    ? orders.filter(
        (order) =>
          order.order_code.toLowerCase().includes(searchQuery.toLowerCase()) ||
          (order.distributor_name && order.distributor_name.toLowerCase().includes(searchQuery.toLowerCase())),
      )
    : orders

  if (orders.length === 0) {
    return (
      <div style={{ marginTop: '24px' }}>
        <EmptyState message={t('salesOrders.emptyOrders')} />
        <div style={{ display: 'flex', justifyContent: 'center', marginTop: '12px' }}>
          <Button variant="secondary" onClick={onCreate}>
            {t('salesOrders.createFirst')}
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div style={{ marginTop: '24px' }}>
      <input
        type="search"
        placeholder={t('salesOrders.searchPlaceholder')}
        value={searchQuery}
        onChange={(e) => setSearchQuery(e.target.value)}
        style={{
          width: '100%',
          padding: '10px 14px',
          borderRadius: '10px',
          border: '1px solid var(--border-soft)',
          background: 'var(--surface-raised)',
          color: 'var(--heading-text)',
          fontSize: '14px',
          marginBottom: '12px',
          boxSizing: 'border-box',
        }}
      />
      <div className="collection-list">
        {filteredOrders.map((order) => {
          const distributorName = (lang === 'ar' && order.distributor_name_ar) ? order.distributor_name_ar : (order.distributor_name || 'Distributor')
          const units = order.lines.reduce((sum, item) => sum + Number(item.ordered_package_quantity), 0)

          return (
            <button
              key={order.id}
              type="button"
              className="collection-item"
              onClick={() => onSelect(order.id)}
            >
              <div>
                <strong>
                  {order.order_code} · {distributorName}
                </strong>
                <span>
                  {units} {t('salesOrders.units')} · {formatDate(order.order_date, lang)}
                  {order.rep_name ? ` · Rep: ${order.rep_name}` : ''}
                </span>
              </div>

              <b
                style={{
                  color: 'var(--heading-text)',
                  marginInlineEnd: '16px',
                }}
              >
                {formatCurrency(Number(order.total_amount), 'EGP', lang)}
              </b>

              <StatusPill status={order.status.charAt(0).toUpperCase() + order.status.slice(1).replace('_', ' ')} />
              <ChevronRight />
            </button>
          )
        })}
        {filteredOrders.length === 0 && (
          <div style={{ textAlign: 'center', padding: '24px', color: 'var(--muted-text)' }}>
            No matching sales orders found.
          </div>
        )}
      </div>
    </div>
  )
}
