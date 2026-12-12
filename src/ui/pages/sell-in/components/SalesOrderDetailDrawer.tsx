import { useEffect, useState, type CSSProperties } from 'react'
import { Check, Truck, X } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Modal, StandardModal } from '@/ui/design-system/components/Modal'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import { sellInApi, type SellInOrder } from '@/lib/sell-in/sell-in-service'

const rowStyle: CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  gap: '12px',
  fontSize: '13px',
  padding: '6px 0',
  borderBottom: '1px solid var(--border-soft)',
}

const mutedStyle: CSSProperties = { color: 'var(--muted-text)' }

interface WarehouseOption {
  id: string
  name: string
  code: string
}

interface BatchOption {
  id: string
  batch_number: string
  expiry_date: string
  quantity: string
  warehouse_id: string
}

export function SalesOrderDetailDrawer({
  orderId,
  onClose,
  onAction,
}: {
  orderId: string
  onClose: () => void
  onAction: (message: string) => void
}) {
  const { t, lang } = useT()
  const { user } = useAuth()

  const [order, setOrder] = useState<SellInOrder | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'approve' | 'reject' | 'dispatch' | null>(null)

  // Dialogs
  const [confirmApprove, setConfirmApprove] = useState(false)
  const [rejectOpen, setRejectOpen] = useState(false)
  const [rejectionReason, setRejectionReason] = useState('')
  const [dispatchOpen, setDispatchOpen] = useState(false)

  // Dispatch modal state
  const [companyWarehouses, setCompanyWarehouses] = useState<WarehouseOption[]>([])
  const [selectedWarehouseId, setSelectedWarehouseId] = useState('')
  const [dispatchQuantities, setDispatchQuantities] = useState<Record<string, { batchId: string; qty: string }>>({})
  const [availableBatches, setAvailableBatches] = useState<Record<string, BatchOption[]>>({})

  const canApprove =
    user?.role === 'admin' ||
    user?.role === 'business_unit_manager' ||
    user?.role === 'first_line_manager'

  const loadOrder = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await sellInApi.getOrder(orderId)
      setOrder(data)
    } catch (err: any) {
      setError(err.message || 'Failed to load order.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadOrder()
  }, [orderId])

  // Load company warehouses when dispatching
  useEffect(() => {
    if (dispatchOpen) {
      fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'}/warehouses?page_size=100`, { credentials: 'include' })
        .then((r) => r.json())
        .then((res) => {
          const whs = res.items || []
          setCompanyWarehouses(whs)
          if (whs.length > 0 && !selectedWarehouseId) {
            setSelectedWarehouseId(whs[0].id)
          }
        })
        .catch((err) => console.error('Failed to load company warehouses', err))
    }
  }, [dispatchOpen])

  // Load batches when warehouse changes
  useEffect(() => {
    if (dispatchOpen && selectedWarehouseId && order) {
      // Fetch available batches for products in order
      order.lines.forEach((line) => {
        fetch(`/api/v1/inventory/batches?product_id=${line.product_id}&warehouse_id=${selectedWarehouseId}`, {
          credentials: 'include',
        })
          .then((r) => r.json())
          .then((batchesRes) => {
            const bList = Array.isArray(batchesRes) ? batchesRes : batchesRes.items || []
            setAvailableBatches((prev) => ({ ...prev, [line.id]: bList }))
            if (bList.length > 0) {
              setDispatchQuantities((prev) => ({
                ...prev,
                [line.id]: {
                  batchId: prev[line.id]?.batchId || bList[0].id,
                  qty: prev[line.id]?.qty || String(line.remaining_dispatch_quantity),
                },
              }))
            }
          })
          .catch((e) => console.error(e))
      })
    }
  }, [dispatchOpen, selectedWarehouseId, order])

  const handleApprove = async () => {
    if (busy) return
    setBusy('approve')
    try {
      await sellInApi.approveOrder(orderId)
      setConfirmApprove(false)
      onAction('Sales order approved successfully.')
      loadOrder()
    } catch (err: any) {
      setError(err.message || 'Failed to approve order.')
      setConfirmApprove(false)
    } finally {
      setBusy(null)
    }
  }

  const handleReject = async () => {
    if (busy || !rejectionReason.trim()) return
    setBusy('reject')
    try {
      await sellInApi.rejectOrder(orderId, rejectionReason)
      setRejectOpen(false)
      onAction('Sales order rejected.')
      loadOrder()
    } catch (err: any) {
      setError(err.message || 'Failed to reject order.')
    } finally {
      setBusy(null)
    }
  }

  const handleConfirmDispatch = async () => {
    if (!order || busy || !selectedWarehouseId) return
    setBusy('dispatch')
    try {
      const linesToDispatch = order.lines
        .filter((l) => Number(l.remaining_dispatch_quantity) > 0)
        .map((l) => {
          const cfg = dispatchQuantities[l.id]
          if (!cfg || !cfg.batchId || Number(cfg.qty) <= 0) {
            throw new Error(`Please select batch and positive quantity for product ${l.product_name || l.product_code}.`)
          }
          return {
            order_line_id: l.id,
            batch_id: cfg.batchId,
            package_quantity: Number(cfg.qty),
          }
        })

      if (linesToDispatch.length === 0) {
        throw new Error('All lines are already dispatched.')
      }

      await sellInApi.dispatchStock(order.id, {
        source_warehouse_id: selectedWarehouseId,
        lines: linesToDispatch,
      })

      setDispatchOpen(false)
      onAction('Stock dispatched successfully from warehouse.')
      loadOrder()
    } catch (err: any) {
      setError(err.message || 'Failed to dispatch stock.')
    } finally {
      setBusy(null)
    }
  }

  if (loading) {
    return (
      <StandardModal isOpen title={t('salesOrders.orderDetails')} kicker="Loading..." onClose={onClose} size="lg">
        <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)' }}>
          Loading order details...
        </div>
      </StandardModal>
    )
  }

  if (!order) {
    return (
      <StandardModal isOpen title={t('salesOrders.orderDetails')} kicker="Not Found" onClose={onClose} size="lg">
        <div style={{ padding: '24px', textAlign: 'center', color: 'var(--rose-text)' }}>
          {error || 'Sales order not found.'}
        </div>
      </StandardModal>
    )
  }

  const distributorName = (lang === 'ar' && order.distributor_name_ar) ? order.distributor_name_ar : (order.distributor_name || 'Distributor')

  return (
    <StandardModal
      isOpen
      title={t('salesOrders.orderDetails')}
      kicker={order.order_code}
      onClose={onClose}
      size="lg"
      error={error}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={busy !== null}>
            {t('common.close')}
          </Button>
          {order.status === 'pending' && canApprove && (
            <>
              <Button
                variant="secondary"
                type="button"
                onClick={() => setRejectOpen(true)}
                disabled={busy !== null}
              >
                <X size={16} data-icon="inline-start" /> Reject
              </Button>
              <Button
                variant="primary"
                type="button"
                onClick={() => setConfirmApprove(true)}
                disabled={busy !== null}
              >
                <Check size={16} data-icon="inline-start" /> Approve
              </Button>
            </>
          )}

          {(order.status === 'approved' || order.status === 'partially_dispatched') && (
            <Button
              variant="primary"
              type="button"
              onClick={() => setDispatchOpen(true)}
              disabled={busy !== null}
            >
              <Truck size={16} data-icon="inline-start" /> Prepare & Dispatch Stock
            </Button>
          )}
        </>
      }
    >
      <div>
        <div style={rowStyle}>
          <span style={mutedStyle}>Distributor</span>
          <strong>{distributorName}</strong>
        </div>
        <div style={rowStyle}>
          <span style={mutedStyle}>Destination Warehouse Depot</span>
          <strong>{order.distributor_warehouse_name || '—'}</strong>
        </div>
        <div style={rowStyle}>
          <span style={mutedStyle}>Sales Representative</span>
          <strong>{order.rep_name || '—'}</strong>
        </div>
        <div style={{ ...rowStyle, alignItems: 'center' }}>
          <span style={mutedStyle}>Status</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <StatusPill status={order.status.charAt(0).toUpperCase() + order.status.slice(1).replace('_', ' ')} />
          </span>
        </div>
        <div style={rowStyle}>
          <span style={mutedStyle}>Order Date</span>
          <span>{formatDate(order.order_date, lang)}</span>
        </div>
        {order.approved_by_name && (
          <div style={rowStyle}>
            <span style={mutedStyle}>Approved By</span>
            <span>{order.approved_by_name} ({formatDate(order.approved_at || '', lang)})</span>
          </div>
        )}
        {order.status === 'rejected' && order.rejection_reason && (
          <div style={rowStyle}>
            <span style={mutedStyle}>Rejection Reason</span>
            <span>{order.rejection_reason}</span>
          </div>
        )}
      </div>

      <div style={{ padding: '0 24px 16px' }}>
        <strong style={{ display: 'block', marginBottom: '8px', fontSize: '13px' }}>
          Ordered Items & Quantities
        </strong>
        {order.lines.map((item) => (
          <div key={item.id} style={{ ...rowStyle, flexDirection: 'column', gap: '4px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <strong>{item.product_name || item.product_code}</strong>
              <strong>{formatCurrency(Number(item.line_total), 'EGP', lang)}</strong>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', color: 'var(--muted-text)' }}>
              <span>
                Ordered: {item.ordered_package_quantity} {item.package_type || 'packs'} ({item.ordered_quantity} {item.base_unit})
              </span>
              <span>
                Dispatched: {item.dispatched_quantity} | Delivered: {item.delivered_quantity}
              </span>
            </div>
          </div>
        ))}

        <div style={{ ...rowStyle, borderBottom: 'none', marginTop: '12px' }}>
          <span style={mutedStyle}>Subtotal</span>
          <span>{formatCurrency(Number(order.subtotal), 'EGP', lang)}</span>
        </div>
        {Number(order.discount_amount) > 0 && (
          <div style={rowStyle}>
            <span style={mutedStyle}>Discount ({order.discount_type})</span>
            <span style={{ color: 'var(--green-text, #16a34a)' }}>
              −{formatCurrency(Number(order.discount_amount), 'EGP', lang)}
            </span>
          </div>
        )}
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '15px', fontWeight: 600, padding: '8px 0', borderTop: '1px solid var(--border-soft)' }}>
          <span>Total Order Value</span>
          <strong>{formatCurrency(Number(order.total_amount), 'EGP', lang)}</strong>
        </div>
      </div>

      {/* Approve Confirmation Modal */}
      <Modal isOpen={confirmApprove} onClose={() => setConfirmApprove(false)}>
        <div style={{ padding: '24px' }}>
          <h3 style={{ margin: '0 0 8px', fontSize: '16px' }}>Approve Sales Order</h3>
          <p style={{ margin: '0 0 20px', fontSize: '13px', color: 'var(--muted-text)' }}>
            Are you sure you want to approve sales order {order.order_code}? This will permit company warehouse staff to allocate and dispatch stock.
          </p>
          <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setConfirmApprove(false)} disabled={busy !== null}>
              Cancel
            </Button>
            <Button variant="primary" onClick={handleApprove} loading={busy === 'approve'}>
              Confirm Approval
            </Button>
          </div>
        </div>
      </Modal>

      {/* Reject Modal */}
      <Modal isOpen={rejectOpen} onClose={() => setRejectOpen(false)}>
        <div style={{ padding: '24px' }}>
          <h3 style={{ margin: '0 0 8px', fontSize: '16px' }}>Reject Sales Order</h3>
          <textarea
            value={rejectionReason}
            onChange={(e) => setRejectionReason(e.target.value)}
            placeholder="Reason for rejection..."
            rows={3}
            style={{ width: '100%', boxSizing: 'border-box', marginBottom: '12px' }}
          />
          <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setRejectOpen(false)} disabled={busy !== null}>
              Cancel
            </Button>
            <Button variant="primary" onClick={handleReject} loading={busy === 'reject'} disabled={!rejectionReason.trim()}>
              Confirm Rejection
            </Button>
          </div>
        </div>
      </Modal>

      {/* Dispatch Modal */}
      <Modal isOpen={dispatchOpen} onClose={() => setDispatchOpen(false)}>
        <div style={{ padding: '24px', maxWidth: '600px', width: '100%' }}>
          <h3 style={{ margin: '0 0 8px', fontSize: '16px' }}>Dispatch Stock from Warehouse</h3>
          <p style={{ fontSize: '13px', color: 'var(--muted-text)', marginBottom: '16px' }}>
            Select source company warehouse and allocated batches to deduct inventory and issue dispatch.
          </p>

          <div style={{ marginBottom: '16px' }}>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
              Source Company Warehouse *
            </label>
            <select
              value={selectedWarehouseId}
              onChange={(e) => setSelectedWarehouseId(e.target.value)}
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: '6px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface-raised)',
                color: 'var(--heading-text)',
              }}
            >
              {companyWarehouses.map((wh) => (
                <option key={wh.id} value={wh.id}>
                  {wh.name} ({wh.code})
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginBottom: '20px' }}>
            {order.lines.map((line) => {
              const remaining = Number(line.remaining_dispatch_quantity)
              if (remaining <= 0) return null
              const batches = availableBatches[line.id] || []
              const currentCfg = dispatchQuantities[line.id] || { batchId: '', qty: '' }

              return (
                <div
                  key={line.id}
                  style={{
                    padding: '10px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                  }}
                >
                  <div style={{ fontWeight: 600, fontSize: '13px', marginBottom: '4px' }}>
                    {line.product_name} (Remaining: {remaining} {line.base_unit})
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <select
                      value={currentCfg.batchId}
                      onChange={(e) =>
                        setDispatchQuantities((prev) => ({
                          ...prev,
                          [line.id]: { ...prev[line.id], batchId: e.target.value },
                        }))
                      }
                      style={{
                        flex: 1,
                        padding: '6px 8px',
                        borderRadius: '4px',
                        border: '1px solid var(--border-soft)',
                        background: 'var(--surface-base)',
                        color: 'var(--heading-text)',
                        fontSize: '12px',
                      }}
                    >
                      <option value="">Select batch...</option>
                      {batches.map((b) => (
                        <option key={b.id} value={b.id}>
                          Batch {b.batch_number} (Exp: {b.expiry_date}) - Avail: {b.quantity}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      max={remaining}
                      min="1"
                      placeholder="Qty"
                      value={currentCfg.qty}
                      onChange={(e) =>
                        setDispatchQuantities((prev) => ({
                          ...prev,
                          [line.id]: { ...prev[line.id], qty: e.target.value },
                        }))
                      }
                      style={{
                        width: '80px',
                        padding: '6px 8px',
                        borderRadius: '4px',
                        border: '1px solid var(--border-soft)',
                        background: 'var(--surface-base)',
                        color: 'var(--heading-text)',
                        fontSize: '12px',
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
            <Button variant="secondary" onClick={() => setDispatchOpen(false)} disabled={busy !== null}>
              Cancel
            </Button>
            <Button variant="primary" onClick={handleConfirmDispatch} loading={busy === 'dispatch'}>
              Confirm Dispatch & Issue Stock
            </Button>
          </div>
        </div>
      </Modal>
    </StandardModal>
  )
}
