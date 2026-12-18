'use client'

import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, FileText, XCircle } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { formatCurrency, formatDate } from '@/lib/format'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'
import { invoiceApi, type CreditNoteRecord } from '@/lib/invoices/invoice-service'

interface CreditNoteDetailModalProps {
  creditNoteId: string | null
  initialRecord?: CreditNoteRecord | null
  role?: string
  onClose: () => void
  onUpdated?: () => void
}

export function CreditNoteDetailModal({
  creditNoteId,
  initialRecord,
  role = 'admin',
  onClose,
  onUpdated,
}: CreditNoteDetailModalProps) {
  const [record, setRecord] = useState<CreditNoteRecord | null>(initialRecord || null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [rejectReason, setRejectReason] = useState('')

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      if (!creditNoteId) {
        setRecord(null)
        setError(null)
        return
      }
      setRecord(initialRecord || null)
      setLoading(true)
      setError(null)
      try {
        const res = await invoiceApi.getCreditNote(creditNoteId)
        if (!cancelled) setRecord(res)
      } catch (err: any) {
        if (!cancelled) setError(err?.message || 'Failed to load credit note details.')
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()

    return () => {
      cancelled = true
    }
  }, [creditNoteId, initialRecord])

  return (
    <StandardModal
      isOpen={Boolean(creditNoteId)}
      onClose={onClose}
      title={record?.credit_note_number || 'Credit Note Details'}
      size="lg"
    >
      <div style={{ padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <FileText size={20} style={{ color: 'var(--accent)' }} />
            <div>
              <h2 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 700 }}>
                {record?.credit_note_number || 'Credit Note Details'}
              </h2>
              <p style={{ margin: '2px 0 0', fontSize: '0.83rem', color: 'var(--muted)' }}>
                Original Invoice: {record?.invoice_number || record?.invoice_id || '—'}
              </p>
            </div>
          </div>
          {record && <StatusPill status={record.status} />}
        </div>

        {loading && !record && (
          <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted)' }}>
            Loading credit note details…
          </div>
        )}

        {error && (
          <div
            style={{
              padding: '10px 12px',
              marginBottom: '12px',
              borderRadius: '8px',
              background: 'rgba(239, 68, 68, 0.08)',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              color: '#ef4444',
              fontSize: '0.85rem',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        {record && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                gap: '12px',
                padding: '12px 14px',
                borderRadius: '10px',
                border: '1px solid var(--border)',
                background: 'var(--surface-2, rgba(255,255,255,0.02))',
                fontSize: '0.83rem',
              }}
            >
              <div>
                <div style={{ color: 'var(--muted)' }}>Customer / Distributor</div>
                <div style={{ fontWeight: 600 }}>{record.distributor_name || '—'}</div>
              </div>
              <div>
                <div style={{ color: 'var(--muted)' }}>Issue Date</div>
                <div style={{ fontWeight: 600 }}>{formatDate(record.issue_date)}</div>
              </div>
              <div>
                <div style={{ color: 'var(--muted)' }}>Created By</div>
                <div style={{ fontWeight: 600 }}>{record.created_by_name || '—'}</div>
              </div>
              <div>
                <div style={{ color: 'var(--muted)' }}>Approved By</div>
                <div style={{ fontWeight: 600 }}>{record.approved_by_name || '—'}</div>
              </div>
              <div>
                <div style={{ color: 'var(--muted)' }}>Approved At</div>
                <div style={{ fontWeight: 600 }}>
                  {record.approved_at ? formatDate(record.approved_at) : '—'}
                </div>
              </div>
              <div>
                <div style={{ color: 'var(--muted)' }}>Total Credit</div>
                <div style={{ fontWeight: 700, color: 'var(--accent)' }}>
                  {formatCurrency(Number(record.total_amount || 0))}
                </div>
              </div>
            </div>

            <div style={{ fontSize: '0.85rem' }}>
              <div>
                <span style={{ color: 'var(--muted)' }}>Reason: </span>
                <strong>{record.reason}</strong>
              </div>
              {record.notes && (
                <div style={{ marginTop: '4px', color: 'var(--muted)' }}>Notes: {record.notes}</div>
              )}
              {record.rejection_reason && (
                <div style={{ marginTop: '4px', color: '#ef4444' }}>
                  Rejection Reason: {record.rejection_reason}
                </div>
              )}
            </div>

            <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '10px' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.83rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left', color: 'var(--muted)' }}>
                    <th style={{ padding: '10px 12px' }}>Product</th>
                    <th style={{ padding: '10px 12px' }}>Credited Qty</th>
                    <th style={{ padding: '10px 12px' }}>Unit Price</th>
                    <th style={{ padding: '10px 12px' }}>Subtotal</th>
                    <th style={{ padding: '10px 12px' }}>Tax</th>
                    <th style={{ padding: '10px 12px', textAlign: 'right' }}>Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {(record.lines || []).map((line) => (
                    <tr key={line.id} style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={{ padding: '10px 12px' }}>
                        <div style={{ fontWeight: 600 }}>{line.product_name || 'Product'}</div>
                        {line.product_code && (
                          <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>{line.product_code}</div>
                        )}
                        {line.reason && (
                          <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>
                            Reason: {line.reason}
                          </div>
                        )}
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        {Number(line.credited_package_quantity).toFixed(2)} pkg
                        <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>
                          ({Number(line.credited_quantity).toFixed(2)} {line.base_unit})
                        </div>
                      </td>
                      <td style={{ padding: '10px 12px' }}>{formatCurrency(Number(line.unit_price || 0))}</td>
                      <td style={{ padding: '10px 12px' }}>{formatCurrency(Number(line.line_subtotal || 0))}</td>
                      <td style={{ padding: '10px 12px' }}>{formatCurrency(Number(line.tax_amount || 0))}</td>
                      <td style={{ padding: '10px 12px', textAlign: 'right', fontWeight: 600 }}>
                        {formatCurrency(Number(line.line_total || 0))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {role === 'admin' && record.status === 'pending' && (
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap', padding: '10px', borderRadius: '8px', border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flex: 1 }}>
                  <input
                    type="text"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                    placeholder="Rejection reason (if rejecting)"
                    style={{ flex: 1, minWidth: '180px', padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)' }}
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy}
                    onClick={async () => {
                      if (rejectReason.trim().length < 2) {
                        setError('Enter a rejection reason (at least 2 characters).')
                        return
                      }
                      setBusy(true)
                      setError(null)
                      try {
                        const updated = await invoiceApi.rejectCreditNote(record.id, rejectReason.trim())
                        setRecord(updated)
                        showSuccessToast('Credit note rejected')
                        onUpdated?.()
                      } catch (err: any) {
                        setError(err?.message || 'Failed to reject credit note.')
                        showErrorToast(err?.message || 'Failed to reject credit note.')
                      } finally {
                        setBusy(false)
                      }
                    }}
                  >
                    <XCircle size={14} /> Reject
                  </Button>
                </div>
                <Button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true)
                    setError(null)
                    try {
                      const updated = await invoiceApi.approveCreditNote(record.id)
                      setRecord(updated)
                      showSuccessToast(`Credit note ${updated.credit_note_number} approved`)
                      onUpdated?.()
                    } catch (err: any) {
                      setError(err?.message || 'Failed to approve credit note.')
                      showErrorToast(err?.message || 'Failed to approve credit note.')
                    } finally {
                      setBusy(false)
                    }
                  }}
                >
                  <CheckCircle2 size={14} /> Approve Credit Note (Admin)
                </Button>
              </div>
            )}

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                paddingTop: '12px',
                borderTop: '1px solid var(--border)',
                fontSize: '0.85rem',
              }}
            >
              <div style={{ color: 'var(--muted)' }}>
                Subtotal: {formatCurrency(Number(record.subtotal || 0))} · Tax:{' '}
                {formatCurrency(Number(record.tax_amount || 0))} · Total:{' '}
                <strong style={{ color: 'var(--text)' }}>
                  {formatCurrency(Number(record.total_amount || 0))}
                </strong>
              </div>
              <Button type="button" variant="secondary" onClick={onClose}>
                Close
              </Button>
            </div>
          </div>
        )}
      </div>
    </StandardModal>
  )
}
