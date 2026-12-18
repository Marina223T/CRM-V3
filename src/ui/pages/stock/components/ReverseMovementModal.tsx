import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, ArrowRight } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { inventoryClient, type StockMovementItem } from '@/lib/inventory/inventory-service'
import {
  formatMovementRoute,
  formatMovementTypeMeta,
  validateReversalReason,
} from './stock-movement-helpers'

export interface ReverseMovementModalProps {
  movement: StockMovementItem | null
  onClose: () => void
  onSuccess: () => void
}

export function ReverseMovementModal({
  movement,
  onClose,
  onSuccess,
}: ReverseMovementModalProps) {
  if (!movement) return null
  return (
    <ReverseMovementModalInner
      key={movement.id}
      movement={movement}
      onClose={onClose}
      onSuccess={onSuccess}
    />
  )
}

function ReverseMovementModalInner({
  movement,
  onClose,
  onSuccess,
}: {
  movement: StockMovementItem
  onClose: () => void
  onSuccess: () => void
}) {
  const [reason, setReason] = useState('')
  const [validationError, setValidationError] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      textareaRef.current?.focus()
    }, 30)
    return () => window.clearTimeout(timer)
  }, [])

  const typeMeta = formatMovementTypeMeta(movement.movement_type)
  const route = formatMovementRoute(
    movement.source_warehouse_name,
    movement.destination_warehouse_name
  )
  const quantityDisplay = `${Number(movement.quantity).toLocaleString()} ${movement.base_unit || ''}`.trim()

  const handleReasonChange = (nextValue: string) => {
    setReason(nextValue)
    if (validationError) {
      setValidationError(validateReversalReason(nextValue))
    }
    if (submitError) {
      setSubmitError(null)
    }
  }

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (submitting) return

    const err = validateReversalReason(reason)
    if (err) {
      setValidationError(err)
      textareaRef.current?.focus()
      return
    }

    setSubmitting(true)
    setSubmitError(null)
    try {
      await inventoryClient.reverseMovement(movement.id, reason.trim())
      onSuccess()
    } catch (apiErr: unknown) {
      const msg =
        apiErr instanceof Error && apiErr.message
          ? apiErr.message
          : 'Failed to reverse stock movement.'
      setSubmitError(msg)
    } finally {
      setSubmitting(false)
    }
  }

  const footer = (
    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', width: '100%' }}>
      <Button
        type="button"
        variant="secondary"
        onClick={onClose}
        disabled={submitting}
      >
        Cancel
      </Button>
      <Button
        type="submit"
        variant="primary"
        loading={submitting}
        disabled={submitting}
        style={{
          background: '#dc2626',
          borderColor: '#dc2626',
          color: '#ffffff',
        }}
      >
        {submitting ? 'Reversing...' : 'Confirm Reversal'}
      </Button>
    </div>
  )

  return (
    <StandardModal
      isOpen
      onClose={onClose}
      kicker="Immutable Ledger Action"
      title="Reverse Stock Movement"
      description="Create an offsetting reversal entry in the stock ledger. Original movement records remain immutable."
      size="md"
      isForm
      onSubmit={handleSubmit}
      closeDisabled={submitting}
      isDirty={reason.trim().length > 0}
      error={submitError}
      footer={footer}
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            gap: '10px',
            padding: '10px 12px',
            borderRadius: '10px',
            background: 'rgba(245, 158, 11, 0.12)',
            border: '1px solid rgba(245, 158, 11, 0.35)',
            color: 'var(--heading-text)',
            fontSize: '12.5px',
            lineHeight: 1.45,
          }}
        >
          <AlertTriangle size={16} style={{ color: '#d97706', flexShrink: 0, marginTop: '2px' }} />
          <span>
            Reversing this movement will post a compensating ledger entry and restore affected stock balances.
          </span>
        </div>

        <div
          aria-label="Original movement details"
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: '12px',
            padding: '14px',
            borderRadius: '12px',
            background: 'var(--surface-raised)',
            border: '1px solid var(--border-soft)',
          }}
        >
          <div>
            <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--muted-text)' }}>
              Movement Type
            </div>
            <div style={{ marginTop: '4px', fontSize: '13.5px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {typeMeta.label}
            </div>
          </div>

          <div>
            <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--muted-text)' }}>
              Quantity
            </div>
            <div style={{ marginTop: '4px', fontSize: '13.5px', fontWeight: 700, fontVariantNumeric: 'tabular-nums', color: 'var(--heading-text)' }}>
              {quantityDisplay}
            </div>
          </div>

          <div>
            <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--muted-text)' }}>
              Product
            </div>
            <div style={{ marginTop: '4px', fontSize: '13.5px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {movement.product_name || movement.product_id}
            </div>
            {movement.product_code && (
              <div style={{ fontSize: '11.5px', color: 'var(--muted-text)' }}>
                {movement.product_code}
              </div>
            )}
          </div>

          <div>
            <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--muted-text)' }}>
              Batch
            </div>
            <div style={{ marginTop: '4px', fontSize: '13.5px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {movement.batch_number || '—'}
            </div>
          </div>

          <div style={{ gridColumn: '1 / -1' }}>
            <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--muted-text)' }}>
              Source → Destination Warehouse
            </div>
            <div
              style={{
                marginTop: '4px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                flexWrap: 'wrap',
                fontSize: '13.5px',
                fontWeight: 600,
                color: 'var(--heading-text)',
              }}
            >
              <span>{route.source}</span>
              <ArrowRight size={14} style={{ color: 'var(--muted-text)', flexShrink: 0 }} />
              <span>{route.destination}</span>
            </div>
          </div>
        </div>

        <div>
          <label
            htmlFor="reverse-movement-reason"
            style={{
              display: 'block',
              fontSize: '13px',
              fontWeight: 600,
              color: 'var(--heading-text)',
              marginBottom: '6px',
            }}
          >
            Reversal Reason <span style={{ color: '#dc2626' }} aria-hidden="true">*</span>
          </label>
          <textarea
            ref={textareaRef}
            id="reverse-movement-reason"
            name="reversalReason"
            rows={3}
            value={reason}
            onChange={(e) => handleReasonChange(e.target.value)}
            disabled={submitting}
            required
            aria-required="true"
            aria-invalid={Boolean(validationError)}
            aria-describedby={validationError ? 'reverse-movement-reason-error' : undefined}
            placeholder="Explain why this stock movement is being reversed (e.g., wrong warehouse selected, duplicate receipt)..."
            style={{
              width: '100%',
              padding: '10px 12px',
              borderRadius: '10px',
              border: `1px solid ${validationError ? '#dc2626' : 'var(--border-input)'}`,
              background: 'var(--surface)',
              color: 'var(--heading-text)',
              fontSize: '13.5px',
              lineHeight: 1.5,
              resize: 'vertical',
              minHeight: '84px',
            }}
          />
          {validationError && (
            <div id="reverse-movement-reason-error">
              <FieldError message={validationError} />
            </div>
          )}
        </div>
      </div>
    </StandardModal>
  )
}
