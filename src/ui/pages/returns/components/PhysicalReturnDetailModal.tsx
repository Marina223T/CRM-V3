'use client'

import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, PackageCheck, ShieldAlert, XCircle } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatDate } from '@/lib/format'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { returnApi, type ReturnRequestRecord } from '@/lib/returns/return-service'

interface PhysicalReturnDetailModalProps {
  returnId: string | null
  role?: string
  onClose: () => void
  onUpdated: () => void
}

export function PhysicalReturnDetailModal({
  returnId,
  role = 'admin',
  onClose,
  onUpdated,
}: PhysicalReturnDetailModalProps) {
  const [ret, setRet] = useState<ReturnRequestRecord | null>(null)
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Receiving inputs
  const [recvWarehouseId, setRecvWarehouseId] = useState('')
  const [recvQtys, setRecvQtys] = useState<Record<string, string>>({})
  const [recvBatchNums, setRecvBatchNums] = useState<Record<string, string>>({})
  const [recvExpiryDates, setRecvExpiryDates] = useState<Record<string, string>>({})

  // Inspection inputs per receipt line
  const [inspSplits, setInspSplits] = useState<
    Record<string, { saleable: string; quarantine: string; damaged: string; notes: string }>
  >({})

  // Rejection reason
  const [rejectReason, setRejectReason] = useState('')

  const load = async () => {
    if (!returnId) return
    setLoading(true)
    setError(null)
    try {
      const [detail, whRes] = await Promise.all([
        returnApi.getReturn(returnId),
        warehouseClient.list({ activeOnly: true, pageSize: 100 }),
      ])
      setRet(detail)
      setWarehouses(whRes.items || [])
      setRecvWarehouseId(detail.receiving_warehouse_id || whRes.items?.[0]?.id || '')
    } catch (err: any) {
      setError(err?.message || 'Failed to load return request.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      if (!returnId) {
        setRet(null)
        return
      }
      await load()
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [returnId])

  const isAdmin = role === 'admin'

  const handleReceive = async () => {
    if (!ret || !recvWarehouseId) return
    const lines = ret.lines
      .map((l) => {
        const qty = Number(recvQtys[l.id] || 0)
        if (!Number.isFinite(qty) || qty <= 0) return null
        return {
          return_request_line_id: l.id,
          received_package_quantity: qty,
          batch_id: !recvBatchNums[l.id]?.trim() ? l.batch_id || undefined : undefined,
          batch_number: recvBatchNums[l.id]?.trim() || undefined,
          expiry_date: recvExpiryDates[l.id] || undefined,
        }
      })
      .filter(Boolean) as any[]

    if (lines.length === 0) {
      setError('Enter a received quantity > 0 for at least one line.')
      return
    }

    setBusy(true)
    setError(null)
    try {
      const updated = await returnApi.receiveGoods(ret.id, {
        warehouse_id: recvWarehouseId,
        idempotency_key: `rrcpt-${ret.id}-${Date.now()}`,
        lines,
      })
      setRet(updated)
      setRecvQtys({})
      showSuccessToast('Goods received into warehouse quarantine.')
      onUpdated()
    } catch (err: any) {
      const msg = err?.message || 'Failed to receive return goods.'
      setError(msg)
      showErrorToast(msg)
    } finally {
      setBusy(false)
    }
  }

  const handleInspectLine = async (receiptLineId: string, receivedQty: string) => {
    if (!ret) return
    const entry = inspSplits[receiptLineId] || {
      saleable: receivedQty,
      quarantine: '0',
      damaged: '0',
      notes: '',
    }
    setBusy(true)
    setError(null)
    try {
      const updated = await returnApi.inspectGoods(ret.id, {
        lines: [
          {
            receipt_line_id: receiptLineId,
            saleable_quantity: Number(entry.saleable || 0),
            quarantine_quantity: Number(entry.quarantine || 0),
            damaged_quantity: Number(entry.damaged || 0),
            inspection_notes: entry.notes || undefined,
          },
        ],
      })
      setRet(updated)
      showSuccessToast('Inspection disposition saved.')
      onUpdated()
    } catch (err: any) {
      const msg = err?.message || 'Failed to save inspection disposition.'
      setError(msg)
      showErrorToast(msg)
    } finally {
      setBusy(false)
    }
  }

  const handleApproveCredit = async () => {
    if (!ret) return
    setBusy(true)
    setError(null)
    try {
      const updated = await returnApi.approveCredit(ret.id)
      setRet(updated)
      showSuccessToast(`Credit note ${updated.credit_note_number} approved.`)
      onUpdated()
    } catch (err: any) {
      const msg = err?.message || 'Failed to approve financial credit.'
      setError(msg)
      showErrorToast(msg)
    } finally {
      setBusy(false)
    }
  }

  const handleReject = async () => {
    if (!ret || rejectReason.trim().length < 2) {
      setError('Enter a rejection reason (at least 2 characters).')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const updated = await returnApi.rejectReturn(ret.id, rejectReason.trim())
      setRet(updated)
      showSuccessToast('Return request rejected.')
      onUpdated()
    } catch (err: any) {
      const msg = err?.message || 'Failed to reject return request.'
      setError(msg)
      showErrorToast(msg)
    } finally {
      setBusy(false)
    }
  }

  return (
    <StandardModal
      isOpen={Boolean(returnId)}
      onClose={onClose}
      title={ret ? `${ret.return_number} — Physical Return & Inspection` : 'Return Request'}
      size="xl"
    >
      <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
        {loading && !ret && <div style={{ color: 'var(--muted)' }}>Loading return details...</div>}

        {error && (
          <div style={{ padding: '10px', borderRadius: '8px', background: 'rgba(239,68,68,0.1)', color: '#ef4444', display: 'flex', gap: '8px', alignItems: 'center', fontSize: '0.85rem' }}>
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        {ret && (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
              <div style={{ fontSize: '0.85rem' }}>
                <strong>Invoice:</strong> {ret.invoice_number || ret.invoice_id} ·{' '}
                <strong>Customer:</strong> {ret.distributor_name || '—'} ·{' '}
                <strong>Requested:</strong> {formatDate(ret.created_at)} by {ret.requested_by_name || '—'}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>Request:</span>
                <StatusPill status={ret.request_status || ret.status} />
                <span style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>Receiving:</span>
                <StatusPill status={ret.receiving_status || 'not_received'} />
                <span style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>Inspection:</span>
                <StatusPill status={ret.inspection_status || 'not_started'} />
                <span style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>Financial:</span>
                <StatusPill status={ret.financial_status || 'pending'} />
                {ret.credit_note_number && (
                  <span style={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--accent)' }}>
                    CN: {ret.credit_note_number}
                  </span>
                )}
              </div>
            </div>

            {/* Line Quantities Summary */}
            <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '10px' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                    <th style={{ padding: '8px 10px' }}>Product</th>
                    <th style={{ padding: '8px 10px' }}>Orig. Batch</th>
                    <th style={{ padding: '8px 10px' }}>Requested</th>
                    <th style={{ padding: '8px 10px' }}>Received</th>
                    <th style={{ padding: '8px 10px' }}>Saleable</th>
                    <th style={{ padding: '8px 10px' }}>Quarantine</th>
                    <th style={{ padding: '8px 10px' }}>Damaged</th>
                  </tr>
                </thead>
                <tbody>
                  {ret.lines.map((l) => (
                    <tr key={l.id} style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={{ padding: '8px 10px', fontWeight: 600 }}>{l.product_name || l.product_id}</td>
                      <td style={{ padding: '8px 10px' }}>{l.original_batch_number || '—'}</td>
                      <td style={{ padding: '8px 10px' }}>{Number(l.requested_quantity).toFixed(2)} {l.base_unit}</td>
                      <td style={{ padding: '8px 10px' }}>{Number(l.received_quantity).toFixed(2)}</td>
                      <td style={{ padding: '8px 10px', color: '#16a34a', fontWeight: 600 }}>{Number(l.saleable_quantity).toFixed(2)}</td>
                      <td style={{ padding: '8px 10px', color: '#d97706', fontWeight: 600 }}>{Number(l.quarantine_quantity).toFixed(2)}</td>
                      <td style={{ padding: '8px 10px', color: '#dc2626', fontWeight: 600 }}>{Number(l.damaged_quantity).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Warehouse Receiving Section (Admin Only) */}
            {isAdmin && ret.financial_status !== 'rejected' && ret.request_status !== 'cancelled' && (
              <div style={{ padding: '12px', border: '1px solid var(--border)', borderRadius: '10px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong style={{ fontSize: '0.9rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <PackageCheck size={16} /> Warehouse Physical Receiving (Places into Quarantine)
                  </strong>
                  <select
                    value={recvWarehouseId}
                    onChange={(e) => setRecvWarehouseId(e.target.value)}
                    style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)' }}
                  >
                    {warehouses.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.code} · {w.name}
                      </option>
                    ))}
                  </select>
                </div>
                {ret.lines.map((l) => {
                  const rem = Math.max(0, Number(l.requested_quantity) - Number(l.received_quantity))
                  if (rem <= 0) return null
                  return (
                    <div key={l.id} style={{ display: 'grid', gridTemplateColumns: '1.5fr 100px 1fr 130px', gap: '8px', alignItems: 'center', fontSize: '0.82rem' }}>
                      <span>{l.product_name} (Remaining: {rem.toFixed(2)})</span>
                      <input
                        type="number"
                        min="0"
                        step="any"
                        placeholder="Qty"
                        value={recvQtys[l.id] || ''}
                        onChange={(e) => setRecvQtys((p) => ({ ...p, [l.id]: e.target.value }))}
                        style={{ padding: '6px', borderRadius: '6px', border: '1px solid var(--border)' }}
                      />
                      <input
                        type="text"
                        placeholder={l.original_batch_number ? `Batch (${l.original_batch_number})` : 'Batch #'}
                        value={recvBatchNums[l.id] || ''}
                        onChange={(e) => setRecvBatchNums((p) => ({ ...p, [l.id]: e.target.value }))}
                        style={{ padding: '6px', borderRadius: '6px', border: '1px solid var(--border)' }}
                      />
                      <input
                        type="date"
                        value={recvExpiryDates[l.id] || ''}
                        onChange={(e) => setRecvExpiryDates((p) => ({ ...p, [l.id]: e.target.value }))}
                        style={{ padding: '6px', borderRadius: '6px', border: '1px solid var(--border)' }}
                      />
                    </div>
                  )
                })}
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <Button type="button" onClick={handleReceive} disabled={busy}>
                    Receive into Quarantine
                  </Button>
                </div>
              </div>
            )}

            {/* Inspection & Disposition Section (Admin Only) */}
            {isAdmin && ret.receipts.length > 0 && (
              <div style={{ padding: '12px', border: '1px solid var(--border)', borderRadius: '10px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <strong style={{ fontSize: '0.9rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <ShieldAlert size={16} /> Quality Inspection & Stock Disposition
                </strong>
                {ret.receipts.map((rcpt) =>
                  rcpt.lines.map((rl) => {
                    const split = inspSplits[rl.id] || {
                      saleable: String(Number(rl.saleable_quantity)),
                      quarantine: String(Number(rl.quarantine_quantity)),
                      damaged: String(Number(rl.damaged_quantity)),
                      notes: rl.inspection_notes || '',
                    }
                    return (
                      <div key={rl.id} style={{ padding: '8px', borderRadius: '8px', border: '1px solid var(--border)', display: 'grid', gridTemplateColumns: '1.5fr 80px 80px 80px 1fr auto', gap: '8px', alignItems: 'center', fontSize: '0.8rem' }}>
                        <div>
                          <div style={{ fontWeight: 600 }}>{rl.product_name} ({Number(rl.received_quantity).toFixed(2)})</div>
                          <div style={{ color: 'var(--muted)' }}>
                            {rcpt.receipt_number} · Batch: {rl.batch_number || '—'} · <StatusPill status={rl.inspection_status} />
                          </div>
                        </div>
                        <input
                          type="number"
                          min="0"
                          step="any"
                          title="Saleable"
                          value={split.saleable}
                          onChange={(e) => setInspSplits((p) => ({ ...p, [rl.id]: { ...split, saleable: e.target.value } }))}
                          style={{ padding: '5px', borderRadius: '6px', border: '1px solid var(--border)' }}
                        />
                        <input
                          type="number"
                          min="0"
                          step="any"
                          title="Quarantine"
                          value={split.quarantine}
                          onChange={(e) => setInspSplits((p) => ({ ...p, [rl.id]: { ...split, quarantine: e.target.value } }))}
                          style={{ padding: '5px', borderRadius: '6px', border: '1px solid var(--border)' }}
                        />
                        <input
                          type="number"
                          min="0"
                          step="any"
                          title="Damaged"
                          value={split.damaged}
                          onChange={(e) => setInspSplits((p) => ({ ...p, [rl.id]: { ...split, damaged: e.target.value } }))}
                          style={{ padding: '5px', borderRadius: '6px', border: '1px solid var(--border)' }}
                        />
                        <input
                          type="text"
                          placeholder="Inspection notes"
                          value={split.notes}
                          onChange={(e) => setInspSplits((p) => ({ ...p, [rl.id]: { ...split, notes: e.target.value } }))}
                          style={{ padding: '5px', borderRadius: '6px', border: '1px solid var(--border)' }}
                        />
                        <Button type="button" variant="secondary" onClick={() => handleInspectLine(rl.id, rl.received_quantity)} disabled={busy}>
                          Apply
                        </Button>
                      </div>
                    )
                  })
                )}
              </div>
            )}

            {/* Admin-Only Financial Credit Note Approval */}
            {isAdmin && !ret.credit_note_id && ret.status !== 'rejected' && ret.status !== 'cancelled' && (
              <div style={{ padding: '12px', border: '1px solid var(--border)', borderRadius: '10px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flex: 1 }}>
                  <input
                    type="text"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                    placeholder="Rejection reason (if rejecting)"
                    style={{ flex: 1, minWidth: '200px', padding: '7px 10px', borderRadius: '6px', border: '1px solid var(--border)' }}
                  />
                  <Button type="button" variant="secondary" onClick={handleReject} disabled={busy}>
                    <XCircle size={14} /> Reject
                  </Button>
                </div>
                <Button type="button" onClick={handleApproveCredit} disabled={busy}>
                  <CheckCircle2 size={14} /> Approve Financial Credit Note (Admin)
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </StandardModal>
  )
}
