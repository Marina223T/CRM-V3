import { useCallback, useEffect, useState } from 'react'
import { ArrowUpRight, Plus, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { useT } from '@/lib/i18n'
import { sellInApi, type SellInOrder, type SellInSummaryKPIs } from '@/lib/sell-in/sell-in-service'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { SellInMetrics } from './components/SellInMetrics'
import { SellInTable } from './components/SellInTable'
import { CreateSalesOrderDrawer } from './components/CreateSalesOrderDrawer'
import { SalesOrderDetailDrawer } from './components/SalesOrderDetailDrawer'

export default function SellInPage({
  onAction,
}: {
  onAction?: (message: string) => void
}) {
  const { t } = useT()
  const [createOpen, setCreateOpen] = useState(false)
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null)
  const [notice, setNotice] = useState('')

  const notify = (msg: string) => {
    showSuccessToast(msg)
    if (onAction) onAction(msg)
  }

  const {
    data: sellInBundle,
    loading,
    error,
    reload: loadData,
  } = useLiveResource(
    async () => {
      const [ordersRes, kpisRes] = await Promise.all([
        sellInApi.getOrders({ page_size: 100 }),
        sellInApi.getSummaryKPIs(),
      ])
      return { orders: ordersRes.items || [], kpis: kpisRes }
    },
    ['sell-in', 'invoices', 'stock'],
    [],
    { errorFallback: 'Failed to connect to primary sales server.' },
  )

  const orders = sellInBundle?.orders || []
  const kpis = sellInBundle?.kpis || null

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <ArrowUpRight /> {t('sellIn.eyebrow')}
          </span>
          <h1>{t('sellIn.title')}</h1>
          <p className="story">{t('sellIn.story')}</p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <Button variant="secondary" onClick={loadData} disabled={loading}>
            <RefreshCw size={16} data-icon="inline-start" /> Refresh
          </Button>
          <Button variant="primary" onClick={() => setCreateOpen(true)}>
            <Plus data-icon="inline-start" />
            {t('salesOrders.createTitle')}
          </Button>
        </div>
      </div>

      <div style={{ marginTop: '36px' }}>
        <SellInMetrics kpis={kpis} />
        <SellInTable
          orders={orders}
          loading={loading}
          error={error}
          onRetry={loadData}
          onSelect={setSelectedOrderId}
          onCreate={() => setCreateOpen(true)}
        />
      </div>

      {createOpen && (
        <CreateSalesOrderDrawer
          isOpen={createOpen}
          onClose={() => setCreateOpen(false)}
          onSaved={() => {
            setCreateOpen(false)
            notify(t('salesOrders.createSuccess') || 'Sales order created successfully.')
            loadData()
          }}
        />
      )}

      {selectedOrderId && (
        <SalesOrderDetailDrawer
          orderId={selectedOrderId}
          onClose={() => setSelectedOrderId(null)}
          onAction={(msg) => {
            notify(msg)
            loadData()
          }}
        />
      )}

      {notice && !onAction && <Toast message={notice} />}
    </section>
  )
}
