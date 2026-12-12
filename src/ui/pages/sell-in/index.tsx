import { useCallback, useEffect, useState } from 'react'
import { ArrowUpRight, Plus, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { useT } from '@/lib/i18n'
import { sellInApi, type SellInOrder, type SellInSummaryKPIs } from '@/lib/sell-in/sell-in-service'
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

  const [orders, setOrders] = useState<SellInOrder[]>([])
  const [kpis, setKpis] = useState<SellInSummaryKPIs | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const notify = (message: string) => {
    onAction?.(message)
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2600)
  }

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [ordersRes, kpisRes] = await Promise.all([
        sellInApi.getOrders({ page_size: 100 }),
        sellInApi.getSummaryKPIs(),
      ])
      setOrders(ordersRes.items || [])
      setKpis(kpisRes)
    } catch (err: any) {
      console.error('Failed to load Sell-In data:', err)
      setError(err.message || 'Failed to connect to primary sales server.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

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
