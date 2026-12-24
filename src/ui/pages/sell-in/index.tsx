import { useState } from 'react'
import { ArrowUpRight, RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import { sellInApi } from '@/lib/sell-in/sell-in-service'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { SellInMetrics } from './components/SellInMetrics'
import { SellInTable } from './components/SellInTable'
import { SalesOrderDetailDrawer } from './components/SalesOrderDetailDrawer'

const ELIGIBLE_INVOICE_STATUSES = new Set([
  'issued',
  'partially_credited',
  'fully_credited',
  'partially_paid',
  'fully_paid',
])

export default function SellInPage({
  onAction,
}: {
  onAction?: (message: string) => void
}) {
  const { t, lang } = useT()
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
      const [ordersRes, kpisRes, invoicesRes] = await Promise.all([
        sellInApi.getOrders({ page_size: 100 }),
        sellInApi.getSummaryKPIs(),
        invoiceApi.getInvoices({ page_size: 100 }),
      ])
      return {
        orders: ordersRes.items || [],
        kpis: kpisRes,
        invoices: (invoicesRes.items || []).filter((inv) => ELIGIBLE_INVOICE_STATUSES.has(inv.status)),
      }
    },
    ['sell-in', 'invoices', 'cash-in', 'stock'],
    [],
    { errorFallback: 'Failed to connect to primary sales server.' },
  )

  const orders = sellInBundle?.orders || []
  const kpis = sellInBundle?.kpis || null
  const eligibleInvoices: InvoiceRecord[] = sellInBundle?.invoices || []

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
            <RefreshCw size={16} data-icon="inline-start" /> {lang === 'ar' ? 'تحديث' : 'Refresh'}
          </Button>
        </div>
      </div>

      <div style={{ marginTop: '28px' }}>
        <SellInMetrics kpis={kpis} invoices={eligibleInvoices} />

        {/* Eligible Issued Invoices Breakdown */}
        {eligibleInvoices.length > 0 && (
          <div className="panel" style={{ padding: '20px', marginBottom: '24px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 600, color: 'var(--heading-text)' }}>
                {lang === 'ar' ? 'تفاصيل الفواتير المصدرة' : 'Issued Invoices Breakdown'}
              </h3>
              <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {eligibleInvoices.length} {lang === 'ar' ? 'فاتورة' : 'invoices'}
              </span>
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13.5px' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border-soft)', color: 'var(--muted-text)', textAlign: 'start' }}>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'start' }}>{lang === 'ar' ? 'رقم الفاتورة' : 'Invoice #'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'start' }}>{lang === 'ar' ? 'التاريخ' : 'Date'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'start' }}>{lang === 'ar' ? 'العميل / المخزن' : 'Customer / Warehouse'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'القيمة' : 'Amount'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'المحصل' : 'Collected'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'المتبقي' : 'Outstanding'}</th>
                    <th style={{ padding: '10px 8px', fontWeight: 600, textAlign: 'end' }}>{lang === 'ar' ? 'الحالة' : 'Status'}</th>
                  </tr>
                </thead>
                <tbody>
                  {eligibleInvoices.map((inv) => {
                    const netTotal = Math.max(0, Number(inv.total_amount || 0) - Number(inv.credited_amount || 0))
                    const outstanding = Math.max(0, Number(inv.remaining_receivable ?? netTotal))
                    const collected = Math.max(0, netTotal - outstanding)
                    const customerLabel = inv.customer_name || inv.distributor_name || inv.hco_name || '—'
                    const pillStatus =
                      inv.status === 'fully_paid'
                        ? 'completed'
                        : inv.status === 'partially_paid'
                        ? 'pending'
                        : inv.status === 'partially_credited'
                        ? 'Credited'
                        : 'Issued'
                    return (
                      <tr key={inv.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                        <td style={{ padding: '12px 8px', fontWeight: 600, color: 'var(--heading-text)' }}>
                          {inv.invoice_number}
                        </td>
                        <td style={{ padding: '12px 8px', color: 'var(--muted-text)' }}>
                          {inv.issue_date ? formatDate(inv.issue_date, lang) : '—'}
                        </td>
                        <td style={{ padding: '12px 8px', color: 'var(--heading-text)' }}>{customerLabel}</td>
                        <td style={{ padding: '12px 8px', textAlign: 'end', fontVariantNumeric: 'tabular-nums' }}>
                          {formatCurrency(netTotal, inv.currency || 'EGP', lang)}
                        </td>
                        <td style={{ padding: '12px 8px', textAlign: 'end', color: 'var(--emerald, #10b981)', fontVariantNumeric: 'tabular-nums' }}>
                          {formatCurrency(collected, inv.currency || 'EGP', lang)}
                        </td>
                        <td style={{ padding: '12px 8px', textAlign: 'end', color: outstanding > 0 ? 'var(--amber-text, #f59e0b)' : 'var(--muted-text)', fontVariantNumeric: 'tabular-nums' }}>
                          {formatCurrency(outstanding, inv.currency || 'EGP', lang)}
                        </td>
                        <td style={{ padding: '12px 8px', textAlign: 'end' }}>
                          <StatusPill status={pillStatus} />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {(orders.length > 0 || error) && (
          <SellInTable
            orders={orders}
            loading={loading}
            error={error}
            onRetry={loadData}
            onSelect={setSelectedOrderId}
          />
        )}
      </div>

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
