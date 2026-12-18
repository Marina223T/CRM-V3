import { useEffect, useState } from 'react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import { invoiceApi, type UninvoicedDeliveryItem } from '@/lib/invoices/invoice-service'

export function CreateManualInvoiceModal({
  isOpen,
  onClose,
  onCreated,
}: {
  isOpen: boolean
  onClose: () => void
  onCreated: () => void
}) {
  const { t, lang } = useT()
  const [deliveries, setDeliveries] = useState<UninvoicedDeliveryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [selectedOrderId, setSelectedOrderId] = useState('')
  const [invoiceQuantities, setInvoiceQuantities] = useState<Record<string, string>>({})
  const [taxRates, setTaxRates] = useState<Record<string, string>>({})
  const [notes, setNotes] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    setLoading(true)
    setError(null)
    invoiceApi
      .getUninvoicedDeliveries()
      .then((items) => {
        setDeliveries(items || [])
        // If items exist, default selectedOrderId to first order
        if (items && items.length > 0) {
          setSelectedOrderId(items[0].order_id)
        }
      })
      .catch((err) => setError(err.message || 'Failed to load uninvoiced deliveries.'))
      .finally(() => setLoading(false))
  }, [isOpen])

  // Group deliveries by order
  const distinctOrders = Array.from(
    new Map(deliveries.map((d) => [d.order_id, { id: d.order_id, code: d.order_code, dist: d.distributor_name }])).values()
  )

  const orderDeliveries = deliveries.filter((d) => d.order_id === selectedOrderId)

  // Default quantities to max available
  useEffect(() => {
    const qMap: Record<string, string> = {}
    const tMap: Record<string, string> = {}
    orderDeliveries.forEach((d) => {
      qMap[d.order_line_id] = String(d.remaining_invoicable_quantity)
      tMap[d.order_line_id] = '0'
    })
    setInvoiceQuantities(qMap)
    setTaxRates(tMap)
  }, [selectedOrderId, deliveries])

  const calculateSubtotal = () => {
    return orderDeliveries.reduce((sum, d) => {
      const q = Number(invoiceQuantities[d.order_line_id]) || 0
      const p = Number(d.agreed_unit_price) || 0
      return sum + q * p
    }, 0)
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedOrderId || submitting) return

    const linesToInvoice = orderDeliveries
      .filter((d) => Number(invoiceQuantities[d.order_line_id]) > 0)
      .map((d) => ({
        order_line_id: d.order_line_id,
        invoiced_package_quantity: Number(invoiceQuantities[d.order_line_id]),
        tax_rate: Number(taxRates[d.order_line_id]) || 0,
      }))

    if (linesToInvoice.length === 0) {
      setError('Please specify a positive quantity to invoice for at least one item.')
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      await invoiceApi.createDraft({
        order_id: selectedOrderId,
        notes: notes || undefined,
        lines: linesToInvoice,
      })
      onCreated()
    } catch (err: any) {
      setError(err.message || 'Failed to create invoice draft.')
    } finally {
      setSubmitting(false)
    }
  }

  if (!isOpen) return null

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title="Create Commercial Sales Invoice"
      kicker="Sell-In Invoicing"
      size="lg"
      isForm
      onSubmit={handleCreate}
      closeDisabled={submitting}
      error={error}
      footer={
        !loading && distinctOrders.length > 0 && selectedOrderId ? (
          <>
            <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={submitting}>
              Generate Draft Invoice
            </Button>
          </>
        ) : (
          <Button type="button" variant="secondary" onClick={onClose}>
            Close
          </Button>
        )
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>

          {loading ? (
            <div style={{ textAlign: 'center', padding: '32px 0', color: 'var(--muted-text)' }}>
              Loading uninvoiced deliveries...
            </div>
          ) : distinctOrders.length === 0 ? (
            <div style={{ textAlign: 'center', padding: '32px 0', color: 'var(--muted-text)' }}>
              No uninvoiced deliveries found. Only confirmed delivered items can be invoiced.
            </div>
          ) : (
            <>
              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
                  Source Sell-In Order *
                </label>
                <select
                  value={selectedOrderId}
                  onChange={(e) => setSelectedOrderId(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '8px 12px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--heading-text)',
                  }}
                >
                  {distinctOrders.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.code} — {o.dist}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '8px' }}>
                  Confirmed Delivered Items to Invoice
                </label>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {orderDeliveries.map((d) => (
                    <div
                      key={d.dispatch_line_id}
                      style={{
                        padding: '12px',
                        borderRadius: '8px',
                        border: '1px solid var(--border-soft)',
                        background: 'var(--surface-raised)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '6px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                        <strong>{d.product_name} ({d.product_code})</strong>
                        <span>Agreed: {formatCurrency(Number(d.agreed_unit_price), 'EGP', lang)}</span>
                      </div>
                      <div style={{ display: 'flex', gap: '12px', alignItems: 'center', fontSize: '12px', color: 'var(--muted-text)' }}>
                        <span>
                          Delivered: {d.delivered_quantity} {d.base_unit} (Avail: {d.remaining_invoicable_quantity})
                        </span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginInlineStart: 'auto' }}>
                          <label>Invoicing:</label>
                          <input
                            type="number"
                            min="0"
                            max={d.remaining_invoicable_quantity}
                            value={invoiceQuantities[d.order_line_id] || ''}
                            onChange={(e) =>
                              setInvoiceQuantities({ ...invoiceQuantities, [d.order_line_id]: e.target.value })
                            }
                            style={{
                              width: '80px',
                              padding: '4px 6px',
                              borderRadius: '4px',
                              border: '1px solid var(--border-soft)',
                              background: 'var(--surface-base)',
                              color: 'var(--heading-text)',
                              fontSize: '12px',
                            }}
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div
                style={{
                  padding: '12px 16px',
                  borderRadius: '8px',
                  backgroundColor: 'var(--surface-raised)',
                  border: '1px solid var(--border-soft)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  fontWeight: 600,
                  fontSize: '14px',
                }}
              >
                <span>Estimated Subtotal:</span>
                <strong>{formatCurrency(calculateSubtotal(), 'EGP', lang)}</strong>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: '13px', marginBottom: '4px' }}>Invoice Notes</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Commercial reference, terms, notes..."
                  style={{
                    width: '100%',
                    padding: '8px 10px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--heading-text)',
                    boxSizing: 'border-box',
                  }}
                />
              </div>
            </>
          )}
      </div>
    </StandardModal>
  )
}
