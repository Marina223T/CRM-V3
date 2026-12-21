'use client'

import { useEffect, useMemo, useState } from 'react'
import { AlertCircle } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatCurrency, formatDate } from '@/lib/format'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import {
  invoiceApi,
  type CreditNoteRecord,
  type InvoiceRecord,
} from '@/lib/invoices/invoice-service'
import {
  buildCreditNotePayload,
  estimateLineCreditTotal,
  getLineRemainingPackageQuantity,
  isInvoiceEligibleForCreditNote,
  isInvoiceLineCreditable,
  validateCreditNoteDraft,
} from '../returns-helpers'

interface CreateCreditNoteModalProps {
  isOpen: boolean
  onClose: () => void
  onCreated: (cn: CreditNoteRecord) => void
}

function makeIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `cn-${crypto.randomUUID()}`
  }
  return `cn-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

export function CreateCreditNoteModal({
  isOpen,
  onClose,
  onCreated,
}: CreateCreditNoteModalProps) {
  const [invoices, setInvoices] = useState<InvoiceRecord[]>([])
  const [invoiceSearch, setInvoiceSearch] = useState('')
  const [loadingInvoices, setLoadingInvoices] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string>('')
  const [issueDate, setIssueDate] = useState<string>(() => new Date().toISOString().slice(0, 10))
  const [reason, setReason] = useState('')
  const [notes, setNotes] = useState('')
  const [lineInputs, setLineInputs] = useState<Record<string, { quantity: string; reason: string }>>({})
  const [idempotencyKey, setIdempotencyKey] = useState<string>(makeIdempotencyKey)

  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    const timer = setTimeout(() => {
      void (async () => {
        if (cancelled) return
        setLoadingInvoices(true)
        setLoadError(null)
        setFormError(null)
        setIdempotencyKey(makeIdempotencyKey())
        try {
          const res = await invoiceApi.getInvoices({
            page_size: 50,
            search: invoiceSearch.trim() || undefined,
          })
          if (cancelled) return
          const eligible = (res.items || []).filter(isInvoiceEligibleForCreditNote)
          setInvoices(eligible)
          setSelectedInvoiceId((prev) => {
            if (prev && eligible.some((inv) => inv.id === prev)) return prev
            return eligible[0]?.id || ''
          })
        } catch (err: any) {
          if (!cancelled) setLoadError(err?.message || 'Failed to load eligible invoices.')
        } finally {
          if (!cancelled) setLoadingInvoices(false)
        }
      })()
    }, invoiceSearch.trim() ? 220 : 0)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [isOpen, invoiceSearch])

  const selectedInvoice = useMemo(
    () => invoices.find((inv) => inv.id === selectedInvoiceId) || null,
    [invoices, selectedInvoiceId]
  )

  useEffect(() => {
    let cancelled = false
    void Promise.resolve().then(() => {
      if (cancelled) return
      setLineInputs({})
      setFormError(null)
      setIdempotencyKey(makeIdempotencyKey())
    })
    return () => {
      cancelled = true
    }
  }, [selectedInvoiceId])

  const estimatedTotal = useMemo(() => {
    if (!selectedInvoice) return 0
    return (selectedInvoice.lines || []).reduce((sum, line) => {
      const qty = Number(lineInputs[line.id]?.quantity || 0)
      return sum + estimateLineCreditTotal(line, qty)
    }, 0)
  }, [selectedInvoice, lineInputs])

  const handleQtyChange = (lineId: string, quantity: string) => {
    setLineInputs((prev) => ({
      ...prev,
      [lineId]: { quantity, reason: prev[lineId]?.reason || '' },
    }))
    setFormError(null)
  }

  const handleLineReasonChange = (lineId: string, lineReason: string) => {
    setLineInputs((prev) => ({
      ...prev,
      [lineId]: { quantity: prev[lineId]?.quantity || '', reason: lineReason },
    }))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const validation = validateCreditNoteDraft({
      invoice: selectedInvoice,
      reason,
      selectedLines: lineInputs,
    })
    if (!validation.valid || !selectedInvoice) {
      setFormError(validation.error || 'Please check the return form.')
      return
    }

    setSubmitting(true)
    setFormError(null)
    try {
      const payload = buildCreditNotePayload({
        invoiceId: selectedInvoice.id,
        issueDate: issueDate || undefined,
        reason,
        notes,
        idempotencyKey,
        lines: validation.lines,
      })
      const created = await invoiceApi.createCreditNote(payload)
      showSuccessToast(`Credit note ${created.credit_note_number} created (Pending Admin Approval)`)
      setReason('')
      setNotes('')
      setInvoiceSearch('')
      setLineInputs({})
      onCreated(created)
      onClose()
    } catch (err: any) {
      const msg = err?.message || 'Failed to create credit note.'
      setFormError(msg)
      showErrorToast(msg)
    } finally {
      setSubmitting(false)
    }
  }

  const modalFooter = (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: '12px',
        width: '100%',
        flexWrap: 'wrap',
      }}
    >
      <div style={{ fontSize: '0.9rem' }}>
        <span style={{ color: 'var(--muted)' }}>Estimated Total Credit: </span>
        <strong>{formatCurrency(estimatedTotal)}</strong>
      </div>
      <div style={{ display: 'flex', gap: '10px' }}>
        <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
          Cancel
        </Button>
        <Button type="submit" disabled={submitting || !selectedInvoice}>
          {submitting ? 'Submitting…' : 'Create Credit Note'}
        </Button>
      </div>
    </div>
  )

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title="New Return / Credit Note"
      description="Create a pending credit note against an issued invoice. Requires Admin approval before reducing invoice receivable; does not alter warehouse stock."
      size="xl"
      isForm
      onSubmit={handleSubmit}
      error={formError}
      closeDisabled={submitting}
      footer={modalFooter}
      isDirty={Boolean(reason.trim() || notes.trim() || Object.keys(lineInputs).length > 0)}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
          <div>
            <label htmlFor="cn-invoice-search" style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '6px' }}>
              Search Invoices / Customers
            </label>
            <input
              id="cn-invoice-search"
              type="search"
              value={invoiceSearch}
              disabled={submitting}
              onChange={(e) => setInvoiceSearch(e.target.value)}
              placeholder="Search by invoice # or customer name..."
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border)',
                background: 'var(--surface-2, var(--surface))',
                color: 'var(--text)',
                boxSizing: 'border-box',
              }}
            />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '6px' }}>
              Issue Date
            </label>
            <input
              type="date"
              value={issueDate}
              disabled={submitting}
              onChange={(e) => setIssueDate(e.target.value)}
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border)',
                background: 'var(--surface-2, var(--surface))',
                color: 'var(--text)',
                boxSizing: 'border-box',
              }}
            />
          </div>
        </div>

        {loadingInvoices ? (
          <div style={{ padding: '24px 16px', textAlign: 'center', color: 'var(--muted)' }}>
            Loading eligible invoices…
          </div>
        ) : loadError ? (
          <div
            style={{
              padding: '14px',
              borderRadius: '10px',
              background: 'rgba(239, 68, 68, 0.08)',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              color: '#ef4444',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <AlertCircle size={16} />
            <span>{loadError}</span>
          </div>
        ) : invoices.length === 0 ? (
          <div style={{ padding: '24px 16px', textAlign: 'center', color: 'var(--muted)' }}>
            {invoiceSearch.trim()
              ? 'No eligible issued invoices match your search.'
              : 'No issued invoices with remaining creditable quantities were found.'}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '6px' }}>
                Original Invoice *
              </label>
              <select
                value={selectedInvoiceId}
                onChange={(e) => setSelectedInvoiceId(e.target.value)}
                disabled={submitting}
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border)',
                  background: 'var(--surface-2, var(--surface))',
                  color: 'var(--text)',
                }}
              >
                {invoices.map((inv) => (
                  <option key={inv.id} value={inv.id}>
                    {inv.invoice_number} — {inv.customer_name || inv.distributor_name || 'Customer'} (Remaining:{' '}
                    {formatCurrency(Number(inv.remaining_receivable || 0))})
                  </option>
                ))}
              </select>
            </div>

            {selectedInvoice && (
              <div
                style={{
                  padding: '12px 14px',
                  borderRadius: '10px',
                  border: '1px solid var(--border)',
                  background: 'var(--surface-2, rgba(255,255,255,0.02))',
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
                  gap: '12px',
                  fontSize: '0.82rem',
                }}
              >
                <div>
                  <div style={{ color: 'var(--muted)' }}>Customer / Distributor</div>
                  <div style={{ fontWeight: 600 }}>
                    {selectedInvoice.customer_name || selectedInvoice.distributor_name || '—'}
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--muted)' }}>Invoice Date</div>
                  <div style={{ fontWeight: 600 }}>{formatDate(selectedInvoice.issue_date)}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--muted)' }}>Status</div>
                  <div style={{ marginTop: '2px' }}>
                    <StatusPill status={selectedInvoice.status} />
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--muted)' }}>Remaining Receivable</div>
                  <div style={{ fontWeight: 700, color: 'var(--accent)' }}>
                    {formatCurrency(Number(selectedInvoice.remaining_receivable || 0))}
                  </div>
                </div>
              </div>
            )}

            {selectedInvoice && (
              <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '10px' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.83rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                      <th style={{ padding: '10px 12px' }}>Product</th>
                      <th style={{ padding: '10px 12px' }}>Invoiced</th>
                      <th style={{ padding: '10px 12px' }}>Remaining Creditable</th>
                      <th style={{ padding: '10px 12px' }}>Unit Price</th>
                      <th style={{ padding: '10px 12px', width: '130px' }}>Return Qty (Pkg)</th>
                      <th style={{ padding: '10px 12px' }}>Line Reason</th>
                      <th style={{ padding: '10px 12px', textAlign: 'right' }}>Est. Credit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(selectedInvoice.lines || []).map((line) => {
                      const creditable = isInvoiceLineCreditable(line)
                      const maxPkg = getLineRemainingPackageQuantity(line)
                      const currentQty = lineInputs[line.id]?.quantity || ''
                      const est = estimateLineCreditTotal(line, Number(currentQty || 0))
                      return (
                        <tr key={line.id} style={{ borderBottom: '1px solid var(--border)' }}>
                          <td style={{ padding: '10px 12px' }}>
                            <div style={{ fontWeight: 600 }}>{line.product_name || 'Unlinked Product'}</div>
                            {line.product_code && (
                              <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>{line.product_code}</div>
                            )}
                            {!line.product_id && (
                              <div style={{ fontSize: '0.75rem', color: '#ef4444' }}>
                                Missing catalog product link
                              </div>
                            )}
                          </td>
                          <td style={{ padding: '10px 12px' }}>
                            {Number(line.invoiced_package_quantity).toFixed(2)} pkg
                            <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>
                              ({Number(line.invoiced_quantity).toFixed(2)} {line.base_unit})
                            </div>
                          </td>
                          <td style={{ padding: '10px 12px' }}>
                            {maxPkg.toFixed(2)} pkg
                            <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>
                              ({Number(line.remaining_creditable_quantity || 0).toFixed(2)} {line.base_unit})
                            </div>
                          </td>
                          <td style={{ padding: '10px 12px' }}>
                            {formatCurrency(Number(line.unit_price || 0))}
                          </td>
                          <td style={{ padding: '10px 12px' }}>
                            <input
                              type="number"
                              min="0"
                              max={maxPkg}
                              step="any"
                              disabled={!creditable || submitting}
                              value={currentQty}
                              onChange={(e) => handleQtyChange(line.id, e.target.value)}
                              placeholder="0"
                              style={{
                                width: '100%',
                                padding: '6px 8px',
                                borderRadius: '6px',
                                border: '1px solid var(--border)',
                                background: creditable ? 'var(--surface-2, var(--surface))' : 'rgba(128,128,128,0.1)',
                                color: 'var(--text)',
                              }}
                            />
                          </td>
                          <td style={{ padding: '10px 12px' }}>
                            <input
                              type="text"
                              disabled={!creditable || submitting}
                              value={lineInputs[line.id]?.reason || ''}
                              onChange={(e) => handleLineReasonChange(line.id, e.target.value)}
                              placeholder="Optional line note"
                              style={{
                                width: '100%',
                                padding: '6px 8px',
                                borderRadius: '6px',
                                border: '1px solid var(--border)',
                                background: creditable ? 'var(--surface-2, var(--surface))' : 'rgba(128,128,128,0.1)',
                                color: 'var(--text)',
                              }}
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

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '6px' }}>
                  Return Reason *
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={1000}
                  value={reason}
                  onChange={(e) => {
                    setReason(e.target.value)
                    setFormError(null)
                  }}
                  placeholder="e.g. Near expiry, damaged packaging, customer return"
                  style={{
                    width: '100%',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border)',
                    background: 'var(--surface-2, var(--surface))',
                    color: 'var(--text)',
                  }}
                />
              </div>
              <div>
                <label style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: '6px' }}>
                  Notes (Optional)
                </label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Additional context for audit log"
                  style={{
                    width: '100%',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border)',
                    background: 'var(--surface-2, var(--surface))',
                    color: 'var(--text)',
                  }}
                />
              </div>
            </div>

          </div>
        )}
      </div>
    </StandardModal>
  )
}
