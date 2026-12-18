import { useState, type CSSProperties } from 'react'
import { ClipboardCheck } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { formatCurrency } from '@/lib/format'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { inventoryClient } from '@/lib/inventory/inventory-service'
import { productService } from '@/lib/products/product-service'
import { useT } from '@/lib/i18n'

export interface StockDetailSheetProps {
  isOpen?: boolean
  onClose: () => void
  onOpenStockCount: () => void
  productName?: string
  role?: 'admin' | 'rep'
  currentUserName?: string
}

const MOVEMENT_CHIP: Record<string, { background: string; color: string }> = {
  receipt: { background: 'rgba(22, 163, 74, 0.15)', color: 'var(--green-text)' },
  sell_in: { background: 'rgba(2, 132, 199, 0.15)', color: 'var(--link-text, var(--ocean))' },
  sell_out: { background: 'rgba(168, 85, 247, 0.15)', color: 'var(--purple-text, #a855f7)' },
  sample: { background: 'rgba(245, 158, 11, 0.15)', color: 'var(--amber-text, #d97706)' },
  other: { background: 'rgba(100, 116, 139, 0.15)', color: 'var(--muted-text, #64748b)' },
}

export function StockDetailSheet({
  isOpen = true,
  onClose,
  onOpenStockCount,
  productName = '',
}: StockDetailSheetProps) {
  const { t, lang } = useT()
  const [tab, setTab] = useState<'warehouse' | 'movements'>('warehouse')

  const { data, loading } = useLiveResource(
    async () => {
      const [prodRes, balRes, movRes] = await Promise.allSettled([
        productService.fetchProducts({ search: productName || undefined, pageSize: 50 }),
        inventoryClient.listBalances({ search: productName || undefined, pageSize: 100 }),
        inventoryClient.listMovements({ pageSize: 100 }),
      ])
      const items = prodRes.status === 'fulfilled' ? (prodRes.value.items || []) : []
      const matched = productName
        ? items.find((p) => p.name.toLowerCase() === productName.toLowerCase()) || items[0] || null
        : items[0] || null
      const balances = balRes.status === 'fulfilled' ? (balRes.value.items || []) : []
      const allMovs = movRes.status === 'fulfilled' ? (movRes.value.items || []) : []
      const movements = matched
        ? allMovs.filter((m) => m.product_id === matched.id || m.product_name === matched.name)
        : allMovs
      return { product: matched, balances, movements }
    },
    ['stock', 'products', 'warehouses'],
    [isOpen, productName],
    { enabled: isOpen },
  )

  if (!isOpen) return null

  const product = data?.product ?? null
  const balances = data?.balances ?? []
  const movements = data?.movements ?? []

  const totalOnHand = balances.reduce((sum, b) => sum + Number(b.quantity || 0), 0)
  const totalAvailable = balances.reduce((sum, b) => sum + Number(b.available_quantity || 0), 0)
  const totalReserved = balances.reduce((sum, b) => sum + Number(b.reserved_quantity || 0), 0)
  const totalQuarantine = balances.reduce((sum, b) => sum + Number(b.quarantine_quantity || 0), 0)
  const totalDamaged = balances.reduce((sum, b) => sum + Number(b.damaged_quantity || 0), 0)
  const price = Number((product as any)?.current_price ?? (product as any)?.price ?? 0)

  const cellStyle: CSSProperties = {
    padding: '10px 12px',
    borderRadius: '12px',
    background: 'var(--bg-subtle, rgba(148,163,184,0.08))',
    border: '1px solid var(--border-soft)',
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      kicker={t('stock.detail.kicker')}
      title={product?.name || productName || (lang === 'ar' ? 'تفاصيل المخزون' : 'Stock Details')}
      size="lg"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: '10px' }}>
          <div style={cellStyle}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'الإجمالي' : 'On Hand'}
            </span>
            <strong style={{ fontSize: '16px' }}>{totalOnHand.toLocaleString()}</strong>
          </div>
          <div style={cellStyle}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'المتاح' : 'Available'}
            </span>
            <strong style={{ fontSize: '16px' }}>{totalAvailable.toLocaleString()}</strong>
          </div>
          <div style={cellStyle}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'المحجوز' : 'Reserved'}
            </span>
            <strong style={{ fontSize: '16px' }}>{totalReserved.toLocaleString()}</strong>
          </div>
          <div style={cellStyle}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'السعر' : 'Unit Price'}
            </span>
            <strong style={{ fontSize: '16px' }}>{formatCurrency(price)}</strong>
          </div>
          {(totalQuarantine > 0 || totalDamaged > 0) && (
            <div style={{ flex: 1, minWidth: '140px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {lang === 'ar' ? 'الحجر / التالف' : 'Quarantine / Damaged'}
              </span>
              <strong style={{ fontSize: '14px', color: '#d97706' }}>
                {totalQuarantine.toLocaleString()} Q / {totalDamaged.toLocaleString()} D
              </strong>
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: '8px', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', gap: '8px' }}>
            <Button variant={tab === 'warehouse' ? 'primary' : 'secondary'} type="button" onClick={() => setTab('warehouse')}>
              {lang === 'ar' ? 'الأرصدة بالمستودعات' : 'Warehouse Balances'}
            </Button>
            <Button variant={tab === 'movements' ? 'primary' : 'secondary'} type="button" onClick={() => setTab('movements')}>
              {lang === 'ar' ? 'حركات المخزون' : 'Movements'}
            </Button>
          </div>
          <Button variant="secondary" type="button" onClick={onOpenStockCount}>
            <ClipboardCheck size={14} /> {lang === 'ar' ? 'جرد' : 'Stock Count'}
          </Button>
        </div>

        {loading ? (
          <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'جاري التحميل...' : 'Loading stock details...'}
          </div>
        ) : tab === 'warehouse' ? (
          balances.length === 0 ? (
            <EmptyState
              message={lang === 'ar' ? 'لم يتم تسجيل أرصدة لهذا المنتج بعد.' : 'No stock balances recorded for this product yet.'}
            />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {balances.map((b) => (
                <div key={b.id} style={{ ...cellStyle, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div>
                    <strong>{b.warehouse_name || 'Warehouse'}</strong>
                    <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                      {b.batch_number ? `Batch ${b.batch_number}` : 'No batch'} {b.expiry_date ? `· Exp ${b.expiry_date}` : ''}
                    </div>
                  </div>
                  <strong>{Number(b.available_quantity || 0).toLocaleString()}</strong>
                </div>
              ))}
            </div>
          )
        ) : movements.length === 0 ? (
          <EmptyState
            message={lang === 'ar' ? 'لم يتم تسجيل حركات مخزنية لهذا المنتج بعد.' : 'No stock movements recorded yet.'}
          />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {movements.map((m) => {
              const chip = MOVEMENT_CHIP[m.movement_type] || MOVEMENT_CHIP.other
              const whName = m.destination_warehouse_name || m.source_warehouse_name || '—'
              return (
                <div key={m.id} style={{ ...cellStyle, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div>
                    <span style={{ ...chip, padding: '2px 8px', borderRadius: '99px', fontSize: '11px', fontWeight: 700 }}>
                      {m.movement_type}
                    </span>
                    <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
                      {whName} · {m.created_at?.slice(0, 10) || ''}
                    </div>
                  </div>
                  <strong>{Number(m.quantity || 0).toLocaleString()}</strong>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </StandardModal>
  )
}
