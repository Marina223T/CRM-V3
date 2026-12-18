'use client'

import { useEffect, useState } from 'react'
import { AlertCircle, RotateCcw } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { formatCurrency } from '@/lib/format'
import { invoiceApi, type InvoiceRecord } from '@/lib/invoices/invoice-service'
import { warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { returnApi, type ReturnRequestRecord } from '@/lib/returns/return-service'
import {
  estimateLineCreditTotal,
  getLineRemainingPackageQuantity,
  isInvoiceEligibleForCreditNote,
  isInvoiceLineCreditable,
} from '../returns-helpers'

function makeReturnIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `ret-${crypto.randomUUID()}`
  }
  return `ret-${Math.random().toString(36).slice(2, 12)}`
}

interface CreatePhysicalReturnModalProps {
  isOpen: boolean
  role?: string
  onClose: () => void
  onCreated: (ret: ReturnRequestRecord) => void
}

export function CreatePhysicalReturnModal({
  isOpen,
  role = 'admin',
  onClose,
  onCreated,
}: CreatePhysicalReturnModalProps) {
  const isAdmin = role === 'admin'
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [invoiceId, setInvoiceId] = useState('')
  const [warehouseId, setWarehouseId] = useState('')
  const [reason, setReason] = useState('')
  const [notes, setNotes] = useState('')
  const [lineQtys, setLineQtys] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setLoading(true)
      setLoadError(null)
      setFormError(null)
      try {
        const [invRes, whRes] = await Promise.all([
          invoiceApi.getInvoices({ page_size: 100 }),
          isAdmin
            ? warehouseClient.list({ activeOnly: true, pageSize: 100 })
            : Promise.resolve({ items: [] as WarehouseItem[] }),
        ])
        if (cancelled) return
        const eligible = (invRes.items || []).filter(isInvoiceEligibleForCreditNote)
        setInvoices(eligible)
        setInvoiceId(eligible[0]?.id || '')
        setWarehouses(whRes.items || [])
        setWarehouseId(isAdmin ? whRes.items?.[0]?.id || '' : '')
      } catch (err: any) {
        if (!cancelled) setLoadError(err?.message || 'Failed to load invoices or warehouses.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()

    return () => {
      cancelled = true
    }
  }, [isOpen, isAdmin])

  const selectedInvoice = invoices.find((i) => i.id === invoiceId) || null

  const estimatedTotal = (selectedInvoice?.lines || []).reduce((sum, line) => {
    const qty = Number(lineQtys[line.id] || 0)
    return sum + estimateLineCreditTotal(line, qty)
  }, 0)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedInvoice) {
      setFormError('Select an eligible invoice.')
      return
    }
    if (reason.trim().length < 2) {
      setFormError('Enter a return reason (at least 2 characters).')
      return
    }

    const lines: Array<{ invoice_line_id: string; requested_package_quantity: number }> = []
    for (const line of selectedInvoice.lines || []) {
      const raw = (lineQtys[line.id] || '').trim()
      if (!raw) continue
      const qty = Number(raw)
      const maxPkg = getLineRemainingPackageQuantity(line)
      if (!Number.isFinite(qty) || qty <= 0) {
        setFormError(`Invalid quantity for ${line.product_name || 'line item'}.`)
        return
      }
      if (qty > maxPkg + 1e-4) {
        setFormError(`Quantity (${qty}) exceeds remaining returnable quantity (${maxPkg}).`)
        return
      }
      lines.push({ invoice_line_id: line.id, requested_package_quantity: qty })
    }

    if (lines.length === 0) {
      setFormError('Enter a return quantity > 0 for at least one line.')
      return
    }

    setSubmitting(true)
    setFormError(null)
    try {
      const created = await returnApi.createReturn({
        invoice_id: selectedInvoice.id,
        receiving_warehouse_id: isAdmin && warehouseId ? warehouseId : undefined,
        reason: reason.trim(),
        notes: notes.trim() || undefined,
        idempotency_key: makeReturnIdempotencyKey(),
        lines,
      })
      showSuccessToast(`Return request ${created.return_number} submitted (Pending)`)
      setReason('')
      setNotes('')
      setLineQtys({})
      onCreated(created)
      onClose()
    } catch (err: any) {
      const msg = err?.message || 'Failed to submit return request.'
      setFormError(msg)
      showErrorToast(msg)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <StandardModal isOpen={isOpen} onClose={onClose} title="New Physical Return Request" size="xl">
      <div style={{ padding: '20px' }}>
        {loading ? (
          <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted)' }}>
            Loading eligible invoices and warehouses...
          </div>
        ) : loadError ? (
          <div style={{ color: '#ef4444', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertCircle size={16} />
            <span>{loadError}</span>
          </div>
        ) : invoices.length === 0 ? (
          <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted)' }}>
            No issued invoices with returnable quantities were found.
          </div>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: '12px' }}>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '0.82rem', fontWeight: 600 }}>
                Original Invoice *
                <select
                  value={invoiceId}
                  onChange={(e) => {
                    setInvoiceId(e.target.value)
                    setLineQtys({})
                  }}
                  style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface)' }}
                >
                  {invoices.map((inv) => (
                    <option key={inv.id} value={inv.id}>
                      {inv.invoice_number} — {inv.customer_name || inv.distributor_name || 'Customer'}
                    </option>
                  ))}
                </select>
              </label>

              {isAdmin && (
                <label style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '0.82rem', fontWeight: 600 }}>
                  Target Receiving Warehouse (Admin)
                  <select
                    value={warehouseId}
                    onChange={(e) => setWarehouseId(e.target.value)}
                    style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface)' }}
                  >
                    <option value="">Select later during receiving</option>
                    {warehouses.map((wh) => (
                      <option key={wh.id} value={wh.id}>
                        {wh.code} · {wh.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>

            {selectedInvoice && (
              <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '10px' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.83rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                      <th style={{ padding: '10px 12px' }}>Product</th>
                      <th style={{ padding: '10px 12px' }}>Orig. Batch</th>
                      <th style={{ padding: '10px 12px' }}>Returnable (Pkg)</th>
                      <th style={{ padding: '10px 12px', width: '130px' }}>Return Qty (Pkg)</th>
                      <th style={{ padding: '10px 12px', textAlign: 'right' }}>Est. Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(selectedInvoice.lines || []).map((line) => {
                      const creditable = isInvoiceLineCreditable(line)
                      const maxPkg = getLineRemainingPackageQuantity(line)
                      const qtyStr = lineQtys[line.id] || ''
                      const est = estimateLineCreditTotal(line, Number(qtyStr || 0))
                      return (
                        <tr key={line.id} style={{ borderBottom: '1px solid var(--border)' }}>
                          <td style={{ padding: '10px 12px', fontWeight: 600 }}>
                            {line.product_name || 'Unlinked Product'}
                          </td>
                          <td style={{ padding: '10px 12px' }}>{line.batch_number || '—'}</td>
                          <td style={{ padding: '10px 12px' }}>{maxPkg.toFixed(2)} pkg</td>
                          <td style={{ padding: '10px 12px' }}>
                            <input
                              type="number"
                              min="0"
                              max={maxPkg}
                              step="any"
                              disabled={!creditable || submitting}
                              value={qtyStr}
                              onChange={(e) =>
                                setLineQtys((prev) => ({ ...prev, [line.id]: e.target.value }))
                              }
                              placeholder="0"
                              style={{ width: '100%', padding: '6px 8px', borderRadius: '6px', border: '1px solid var(--border)' }}
                            />
                          </td>
                          <td style={{ padding: '10px 12px', textAlign: 'right', fontWeight: 600 }}>
                            {est > 0 ? formatCurrency(est) : '—'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <input
                type="text"
                required
                minLength={2}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Return reason *"
                style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border)' }}
              />
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Notes (optional)"
                style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border)' }}
              />
            </div>

            {formError && (
              <div style={{ color: '#ef4444', fontSize: '0.84rem' }}>{formError}</div>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '8px' }}>
              <div style={{ fontSize: '0.9rem' }}>
                <span style={{ color: 'var(--muted)' }}>Estimated Return Value: </span>
                <strong>{formatCurrency(estimatedTotal)}</strong>
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
                  Cancel
                </Button>
                <Button type="submit" disabled={submitting}>
                  <RotateCcw size={14} />
                  {submitting ? 'Submitting...' : 'Submit Return Request'}
                </Button>
              </div>
            </div>
          </form>
        )}
      </div>
    </StandardModal>
  )
}
