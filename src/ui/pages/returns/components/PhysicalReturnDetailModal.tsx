'use client'

import { useEffect, useState } from 'react'
import { CheckCircle2, PackageCheck, ShieldAlert, XCircle } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatDate } from '@/lib/format'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { returnApi, type ReturnRequestRecord } from '@/lib/returns/return-service'
import {
  applyDispositionPreset,
  getInitialDispositionDraft,
  getReturnCustomerDisplay,
  getReturnInvoiceDisplay,
  isAdminRole,
  validateDispositionDraft,
  type InspectionDispositionDraft,
} from '../returns-helpers'
import './PhysicalReturnDetailModal.css'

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
  const [inspSplits, setInspSplits] = useState<Record<string, InspectionDispositionDraft>>({})

  // Rejection reason
  const [rejectReason, setRejectReason] = useState('')

  const isAdmin = isAdminRole(role)

  const syncSplitsFromReturn = (detail: ReturnRequestRecord) => {
    const next: Record<string, InspectionDispositionDraft> = {}
    for (const rcpt of detail.receipts || []) {
      for (const rl of rcpt.lines || []) {
        next[rl.id] = getInitialDispositionDraft(rl)
      }
    }
    setInspSplits(next)
  }

  const load = async () => {
    if (!returnId) return
    setLoading(true)
    setError(null)
    try {
      const detail = await returnApi.getReturn(returnId)
      setRet(detail)
      syncSplitsFromReturn(detail)
      if (isAdmin) {
        const whRes = await warehouseClient.list({ activeOnly: true, pageSize: 100 })
        setWarehouses(whRes.items || [])
        setRecvWarehouseId(detail.receiving_warehouse_id || whRes.items?.[0]?.id || '')
      } else {
        setWarehouses([])
        setRecvWarehouseId(detail.receiving_warehouse_id || '')
      }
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
        setInspSplits({})
        setRecvQtys({})
        setRejectReason('')
        setError(null)
        return
      }
      await load()
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [returnId])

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
      syncSplitsFromReturn(updated)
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

  const handleInspectLine = async (
    receiptLineId: string,
    rlFallback: {
      received_quantity: string
      saleable_quantity: string
      quarantine_quantity: string
      damaged_quantity: string
      inspection_notes?: string | null
    }
  ) => {
    if (!ret) return
    const entry = inspSplits[receiptLineId] || getInitialDispositionDraft(rlFallback)
    const check = validateDispositionDraft(entry, rlFallback.received_quantity)
    if (!check.valid) {
      setError(check.error || 'Invalid disposition quantities.')
      return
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
            inspection_notes: entry.notes.trim() || undefined,
          },
        ],
      })
      setRet(updated)
      syncSplitsFromReturn(updated)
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

  const hasUnreceivedLines = Boolean(
    ret?.lines.some((l) => Number(l.requested_quantity) - Number(l.received_quantity) > 0.0001)
  )

  return (
    <StandardModal
      isOpen={Boolean(returnId)}
      onClose={onClose}
      kicker="Physical Return & Inspection"
      title={ret ? ret.return_number : 'Return Request'}
      description={ret ? `Reason: ${ret.reason}` : undefined}
      size="xl"
      error={error}
      closeDisabled={busy}
      footer={
        <div style={{ display: 'flex', justifyContent: 'flex-end', width: '100%' }}>
          <Button type="button" variant="secondary" onClick={onClose} disabled={busy}>
            Close
          </Button>
        </div>
      }
    >
      <div className="prd-container">
        {loading && !ret && (
          <div style={{ padding: '24px 0', textAlign: 'center', color: 'var(--text-muted)' }}>
            Loading return details...
          </div>
        )}

        {ret && (
          <>
            {/* A. Return Summary Header */}
            <section className="prd-card" aria-label="Return summary">
              <div className="prd-meta-grid">
                <div>
                  <div className="prd-meta-label">Invoice</div>
                  <div className="prd-meta-value">{getReturnInvoiceDisplay(ret)}</div>
                </div>
                <div>
                  <div className="prd-meta-label">Customer</div>
                  <div className="prd-meta-value">{getReturnCustomerDisplay(ret)}</div>
                </div>
                <div>
                  <div className="prd-meta-label">Requested</div>
                  <div className="prd-meta-value">
                    {formatDate(ret.created_at)}
                    {ret.requested_by_name ? ` · ${ret.requested_by_name}` : ''}
                  </div>
                </div>
                <div>
                  <div className="prd-meta-label">Return Reason</div>
                  <div className="prd-meta-value" data-testid="prd-return-reason">{ret.reason}</div>
                </div>
                {ret.receiving_warehouse_name && (
                  <div>
                    <div className="prd-meta-label">Receiving Warehouse</div>
                    <div className="prd-meta-value">{ret.receiving_warehouse_name}</div>
                  </div>
                )}
              </div>

              <div className="prd-status-strip">
                <div className="prd-status-item">
                  <span className="prd-status-label">Request</span>
                  <div><StatusPill status={ret.request_status || ret.status} /></div>
                </div>
                <div className="prd-status-item">
                  <span className="prd-status-label">Receiving</span>
                  <div><StatusPill status={ret.receiving_status || 'not_received'} /></div>
                </div>
                <div className="prd-status-item">
                  <span className="prd-status-label">Inspection</span>
                  <div><StatusPill status={ret.inspection_status || 'not_started'} /></div>
                </div>
                <div className="prd-status-item">
                  <span className="prd-status-label">Financial</span>
                  <div><StatusPill status={ret.financial_status || 'pending'} /></div>
                </div>
                {ret.credit_note_number && (
                  <div className="prd-status-item">
                    <span className="prd-status-label">Credit Note</span>
                    <strong style={{ fontSize: '13px', color: 'var(--ocean, #0284c7)' }}>
                      {ret.credit_note_number}
                    </strong>
                  </div>
                )}
              </div>

              {(ret.notes || ret.rejection_reason) && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {ret.notes && <div className="prd-note-banner"><strong>Notes:</strong> {ret.notes}</div>}
                  {ret.rejection_reason && (
                    <div className="prd-note-banner" style={{ color: 'var(--rose-text, #dc2626)' }}>
                      <strong>Rejection Reason:</strong> {ret.rejection_reason}
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* B. Product Details Table */}
            <section className="prd-card" aria-label="Returned products">
              <div className="prd-card-header">
                <h3 className="prd-section-title">Returned Products Summary</h3>
              </div>
              <div className="prd-table-wrap">
                <table className="prd-table" data-testid="prd-products-table">
                  <colgroup>
                    <col style={{ width: '24%' }} />
                    <col style={{ width: '18%' }} />
                    <col style={{ width: '12%' }} />
                    <col style={{ width: '12%' }} />
                    <col style={{ width: '11%' }} />
                    <col style={{ width: '12%' }} />
                    <col style={{ width: '11%' }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th>Original Batch</th>
                      <th className="prd-num">Requested</th>
                      <th className="prd-num">Received</th>
                      <th className="prd-num">Saleable</th>
                      <th className="prd-num">Quarantine</th>
                      <th className="prd-num">Damaged</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ret.lines.map((l) => (
                      <tr key={l.id}>
                        <td data-col="product">
                          <div style={{ fontWeight: 600 }}>{l.product_name || l.product_id}</div>
                          {l.product_code && (
                            <div style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>{l.product_code}</div>
                          )}
                        </td>
                        <td data-col="original-batch" style={{ fontFamily: 'monospace', fontSize: '12.5px' }}>
                          {l.original_batch_number || '—'}
                        </td>
                        <td data-col="requested" className="prd-num">
                          {Number(l.requested_quantity).toFixed(2)} {l.base_unit}
                        </td>
                        <td data-col="received" className="prd-num">
                          {Number(l.received_quantity).toFixed(2)} {l.base_unit}
                        </td>
                        <td data-col="saleable" className="prd-num prd-qty-saleable">{Number(l.saleable_quantity).toFixed(2)}</td>
                        <td data-col="quarantine" className="prd-num prd-qty-quarantine">{Number(l.quarantine_quantity).toFixed(2)}</td>
                        <td data-col="damaged" className="prd-num prd-qty-damaged">{Number(l.damaged_quantity).toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* C. Warehouse Physical Receiving Section (Admin Only) */}
            {isAdmin && ret.financial_status !== 'rejected' && ret.request_status !== 'cancelled' && hasUnreceivedLines && (
              <section className="prd-card" aria-label="Warehouse physical receiving">
                <div className="prd-card-header">
                  <div>
                    <h3 className="prd-section-title">
                      <PackageCheck size={16} /> Warehouse Physical Receiving
                    </h3>
                    <p className="prd-section-subtitle">
                      Receiving places returned goods into warehouse quarantine until quality inspection completes.
                    </p>
                  </div>
                  <div style={{ minWidth: '220px' }}>
                    <label htmlFor="prd-recv-warehouse" className="prd-field-label">
                      Receiving Warehouse
                    </label>
                    <select
                      id="prd-recv-warehouse"
                      value={recvWarehouseId}
                      onChange={(e) => setRecvWarehouseId(e.target.value)}
                      disabled={busy}
                      className="prd-control"
                    >
                      {warehouses.map((w) => (
                        <option key={w.id} value={w.id}>
                          {w.code} · {w.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {ret.lines.map((l) => {
                  const rem = Math.max(0, Number(l.requested_quantity) - Number(l.received_quantity))
                  if (rem <= 0.0001) return null
                  return (
                    <div key={l.id} className="prd-receive-row">
                      <div>
                        <div style={{ fontWeight: 600, fontSize: '13px', color: 'var(--heading-text)' }}>
                          {l.product_name}
                        </div>
                        <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
                          Remaining to receive: <strong>{rem.toFixed(2)} {l.base_unit}</strong>
                        </div>
                      </div>
                      <div>
                        <label className="prd-field-label">Received Qty</label>
                        <input
                          type="number"
                          min="0"
                          max={rem}
                          step="any"
                          placeholder="0.00"
                          disabled={busy}
                          value={recvQtys[l.id] || ''}
                          onChange={(e) => setRecvQtys((p) => ({ ...p, [l.id]: e.target.value }))}
                          className="prd-control prd-control--num"
                        />
                      </div>
                      <div>
                        <label className="prd-field-label">Batch #</label>
                        <input
                          type="text"
                          placeholder={l.original_batch_number || 'Batch #'}
                          disabled={busy}
                          value={recvBatchNums[l.id] || ''}
                          onChange={(e) => setRecvBatchNums((p) => ({ ...p, [l.id]: e.target.value }))}
                          className="prd-control"
                        />
                      </div>
                      <div>
                        <label className="prd-field-label">Expiry Date</label>
                        <input
                          type="date"
                          disabled={busy}
                          value={recvExpiryDates[l.id] || ''}
                          onChange={(e) => setRecvExpiryDates((p) => ({ ...p, [l.id]: e.target.value }))}
                          className="prd-control"
                        />
                      </div>
                    </div>
                  )
                })}

                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <Button type="button" onClick={handleReceive} disabled={busy}>
                    <PackageCheck size={14} />
                    Receive into Quarantine
                  </Button>
                </div>
              </section>
            )}

            {/* D. Quality Inspection & Stock Disposition Section (Admin Only) */}
            {isAdmin && ret.receipts.length > 0 && (
              <section className="prd-card" aria-label="Quality inspection and stock disposition">
                <div className="prd-card-header">
                  <div>
                    <h3 className="prd-section-title">
                      <ShieldAlert size={16} /> Quality Inspection &amp; Stock Disposition
                    </h3>
                    <p className="prd-section-subtitle">
                      Classify each received line across Saleable, Quarantine, and Damaged. The total must equal the received quantity.
                    </p>
                  </div>
                </div>

                {ret.receipts.map((rcpt) =>
                  rcpt.lines.map((rl) => {
                    const split = inspSplits[rl.id] || getInitialDispositionDraft(rl)
                    const check = validateDispositionDraft(split, rl.received_quantity)

                    return (
                      <div key={rl.id} className="prd-insp-card">
                        <div className="prd-insp-top">
                          <div>
                            <div style={{ fontWeight: 700, fontSize: '13.5px', color: 'var(--heading-text)' }}>
                              {rl.product_name} — Received: {Number(rl.received_quantity).toFixed(2)} {rl.base_unit}
                            </div>
                            <div className="prd-insp-meta">
                              <span>Receipt: <strong>{rcpt.receipt_number}</strong></span>
                              <span>·</span>
                              <span>Batch: <strong>{rl.batch_number || '—'}</strong></span>
                              <span>·</span>
                              <StatusPill status={rl.inspection_status} />
                            </div>
                          </div>

                          <div className="prd-preset-group" aria-label="Quick disposition presets">
                            <button
                              type="button"
                              className="prd-preset-btn"
                              disabled={busy}
                              onClick={() =>
                                setInspSplits((p) => ({
                                  ...p,
                                  [rl.id]: applyDispositionPreset(rl.received_quantity, 'saleable', split.notes),
                                }))
                              }
                            >
                              All Saleable
                            </button>
                            <button
                              type="button"
                              className="prd-preset-btn"
                              disabled={busy}
                              onClick={() =>
                                setInspSplits((p) => ({
                                  ...p,
                                  [rl.id]: applyDispositionPreset(rl.received_quantity, 'quarantine', split.notes),
                                }))
                              }
                            >
                              All Quarantine
                            </button>
                            <button
                              type="button"
                              className="prd-preset-btn"
                              disabled={busy}
                              onClick={() =>
                                setInspSplits((p) => ({
                                  ...p,
                                  [rl.id]: applyDispositionPreset(rl.received_quantity, 'damaged', split.notes),
                                }))
                              }
                            >
                              All Damaged
                            </button>
                          </div>
                        </div>

                        <div className="prd-disp-grid">
                          <div>
                            <label
                              htmlFor={`prd-saleable-${rl.id}`}
                              className="prd-field-label"
                              style={{ color: 'var(--green-text, #16a34a)' }}
                            >
                              Saleable Qty
                            </label>
                            <input
                              id={`prd-saleable-${rl.id}`}
                              type="number"
                              min="0"
                              max={Number(rl.received_quantity)}
                              step="any"
                              disabled={busy}
                              aria-label="Saleable quantity"
                              value={split.saleable}
                              onChange={(e) =>
                                setInspSplits((p) => ({ ...p, [rl.id]: { ...split, saleable: e.target.value } }))
                              }
                              className="prd-control prd-control--num"
                            />
                          </div>

                          <div>
                            <label
                              htmlFor={`prd-quarantine-${rl.id}`}
                              className="prd-field-label"
                              style={{ color: 'var(--amber-text, #d97706)' }}
                            >
                              Quarantine Qty
                            </label>
                            <input
                              id={`prd-quarantine-${rl.id}`}
                              type="number"
                              min="0"
                              max={Number(rl.received_quantity)}
                              step="any"
                              disabled={busy}
                              aria-label="Quarantine quantity"
                              value={split.quarantine}
                              onChange={(e) =>
                                setInspSplits((p) => ({ ...p, [rl.id]: { ...split, quarantine: e.target.value } }))
                              }
                              className="prd-control prd-control--num"
                            />
                          </div>

                          <div>
                            <label
                              htmlFor={`prd-damaged-${rl.id}`}
                              className="prd-field-label"
                              style={{ color: 'var(--rose-text, #dc2626)' }}
                            >
                              Damaged Qty
                            </label>
                            <input
                              id={`prd-damaged-${rl.id}`}
                              type="number"
                              min="0"
                              max={Number(rl.received_quantity)}
                              step="any"
                              disabled={busy}
                              aria-label="Damaged quantity"
                              value={split.damaged}
                              onChange={(e) =>
                                setInspSplits((p) => ({ ...p, [rl.id]: { ...split, damaged: e.target.value } }))
                              }
                              className="prd-control prd-control--num"
                            />
                          </div>
                        </div>

                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                          <span className={`prd-total-badge ${check.valid ? 'prd-total-badge--ok' : 'prd-total-badge--err'}`}>
                            Disposition Total: {check.total} / {check.expected} {rl.base_unit}
                          </span>
                          {!check.valid && check.error && (
                            <span role="alert" style={{ fontSize: '12px', color: 'var(--rose-text, #dc2626)', fontWeight: 500 }}>
                              {check.error}
                            </span>
                          )}
                        </div>

                        <div className="prd-disp-footer">
                          <div style={{ flex: '1 1 260px' }}>
                            <label htmlFor={`prd-notes-${rl.id}`} className="prd-field-label">
                              Inspection Notes (Optional)
                            </label>
                            <input
                              id={`prd-notes-${rl.id}`}
                              type="text"
                              disabled={busy}
                              placeholder="Record packaging condition, expiry check, or QA notes"
                              aria-label="Inspection notes"
                              value={split.notes}
                              onChange={(e) =>
                                setInspSplits((p) => ({ ...p, [rl.id]: { ...split, notes: e.target.value } }))
                              }
                              className="prd-control"
                            />
                          </div>
                          <Button
                            type="button"
                            variant="primary"
                            onClick={() => handleInspectLine(rl.id, rl)}
                            disabled={busy || !check.valid}
                          >
                            Apply Disposition
                          </Button>
                        </div>
                      </div>
                    )
                  })
                )}
              </section>
            )}

            {/* E. Admin-Only Financial Credit Note Approval (Separate Workflow) */}
            {isAdmin && !ret.credit_note_id && ret.status !== 'rejected' && ret.status !== 'cancelled' && (
              <section className="prd-card prd-card--financial" aria-label="Financial credit note approval">
                <div>
                  <h3 className="prd-section-title">
                    <CheckCircle2 size={16} /> Financial Credit Note Approval (Separate Workflow)
                  </h3>
                  <p className="prd-section-subtitle">
                    Approving a financial credit note updates invoice receivables without altering warehouse stock classification.
                  </p>
                </div>

                <div className="prd-financial-actions">
                  <div className="prd-reject-group">
                    <div style={{ flex: 1 }}>
                      <label htmlFor="prd-reject-reason" className="prd-field-label">
                        Rejection Reason (Required to Reject)
                      </label>
                      <input
                        id="prd-reject-reason"
                        type="text"
                        disabled={busy}
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        placeholder="Enter reason if rejecting this return request"
                        className="prd-control"
                      />
                    </div>
                    <Button type="button" variant="secondary" onClick={handleReject} disabled={busy}>
                      <XCircle size={14} /> Reject
                    </Button>
                  </div>

                  <Button type="button" variant="primary" onClick={handleApproveCredit} disabled={busy}>
                    <CheckCircle2 size={14} /> Approve Financial Credit Note (Admin)
                  </Button>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </StandardModal>
  )
}
