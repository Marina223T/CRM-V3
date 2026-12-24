import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { fetchEligibleUsers, type EligibleUserOption } from '@/lib/crm/eligible-users'
import {
  inventoryClient,
  warehouseClient,
  type StockBalanceItem,
  type WarehouseItem,
} from '@/lib/inventory/inventory-service'
import { productService, type ProductItem } from '@/lib/products/product-service'
import { createSubmissionKey, emitDataChanged, showErrorToast } from '@/lib/feedback/mutation-feedback'
import {
  filterEligibleRepRecipients,
  filterHealthyWarehouseBatches,
  validateRepAllocationDraft,
} from './rep-allocation-helpers'

export interface RepAllocationModalProps {
  isOpen: boolean
  role?: string
  onClose: () => void
  onSuccess: (message: string) => void
}

export function RepAllocationModal({
  isOpen,
  role = 'admin',
  onClose,
  onSuccess,
}: RepAllocationModalProps) {
  const [reps, setReps] = useState<EligibleUserOption[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [products, setProducts] = useState<ProductItem[]>([])
  const [batches, setBatches] = useState<StockBalanceItem[]>([])

  const [refsLoading, setRefsLoading] = useState(false)
  const [refsError, setRefsError] = useState<string | null>(null)
  const [batchesLoading, setBatchesLoading] = useState(false)
  const [batchesError, setBatchesError] = useState<string | null>(null)

  const [repId, setRepId] = useState('')
  const [warehouseId, setWarehouseId] = useState('')
  const [productId, setProductId] = useState('')
  const [batchId, setBatchId] = useState('') // '' = Automatic FEFO
  const [quantityInput, setQuantityInput] = useState('1')
  const [reason, setReason] = useState('Field rep sample & territory allocation')
  const [notes, setNotes] = useState('')

  const [saving, setSaving] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => createSubmissionKey())

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setIdempotencyKey(createSubmissionKey())
      setRefsLoading(true)
      setRefsError(null)
      setSubmitError(null)
      try {
        const [users, whRes, prodRes] = await Promise.all([
          fetchEligibleUsers(role),
          warehouseClient.list({ activeOnly: true, pageSize: 100 }),
          productService.fetchProducts({ activeOnly: true, pageSize: 100 }),
        ])
        if (cancelled) return
        const repList = filterEligibleRepRecipients(users)
        setReps(repList)
        setWarehouses(whRes.items || [])
        setProducts(prodRes.items || [])
        setRepId('')
        setWarehouseId((whRes.items || [])[0]?.id || '')
        setProductId((prodRes.items || [])[0]?.id || '')
        setBatchId('')
      } catch (err) {
        if (!cancelled) {
          setRefsError(err instanceof Error ? err.message : 'Failed to load allocation references.')
        }
      } finally {
        if (!cancelled) setRefsLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, role])

  useEffect(() => {
    if (!isOpen || !warehouseId || !productId) {
      return
    }
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setBatchesLoading(true)
      setBatchesError(null)
      try {
        const res = await inventoryClient.listBalances({
          warehouseId,
          productId,
          pageSize: 100,
        })
        if (cancelled) return
        setBatches(filterHealthyWarehouseBatches(res.items || [], productId, warehouseId))
      } catch (err) {
        if (!cancelled) {
          setBatchesError(err instanceof Error ? err.message : 'Failed to load warehouse batches.')
          setBatches([])
        }
      } finally {
        if (!cancelled) setBatchesLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, warehouseId, productId])

  const totalFefoAvailable = useMemo(
    () => batches.reduce((sum, b) => sum + Number(b.available_quantity ?? 0), 0),
    [batches],
  )

  const selectedBatchAvailable = useMemo(() => {
    if (!batchId) return totalFefoAvailable
    const b = batches.find((item) => item.batch_id === batchId)
    return b ? Number(b.available_quantity ?? 0) : 0
  }, [batchId, batches, totalFefoAvailable])

  if (!isOpen) return null

  const handleSubmit = async () => {
    if (saving) return
    const check = validateRepAllocationDraft({
      repId,
      warehouseId,
      productId,
      quantityInput,
      reason,
      availableLimit: selectedBatchAvailable,
    })
    if (!check.valid) {
      setSubmitError(check.error || 'Invalid allocation details.')
      return
    }

    setSaving(true)
    setSubmitError(null)
    try {
      const res = await inventoryClient.allocateToRep({
        repId,
        sourceWarehouseId: warehouseId,
        productId,
        batchId: batchId || null,
        quantity: check.quantity,
        reason: reason.trim(),
        notes: notes.trim() || undefined,
        idempotencyKey,
      })
      setIdempotencyKey(createSubmissionKey())
      emitDataChanged('stock', 'warehouses', 'products', 'dashboard')
      const repName = reps.find((r) => r.id === repId)?.name || 'Rep'
      onSuccess(`Allocated ${res.total_quantity} units to ${repName}`)
      onClose()
    } catch (err) {
      const msg = showErrorToast(err, 'Failed to allocate stock to representative')
      setSubmitError(msg)
    } finally {
      setSaving(false)
    }
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      closeDisabled={saving}
      kicker="REP STOCK ALLOCATION"
      title="Allocate Stock to Representative"
      size="md"
      error={submitError || refsError}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            variant="primary"
            type="button"
            onClick={() => void handleSubmit()}
            loading={saving}
            disabled={saving || refsLoading || reps.length === 0 || batchesLoading}
            data-testid="submit-rep-allocation-btn"
          >
            Allocate Stock
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <label className="full">
          Recipient Representative *
          <select
            data-testid="rep-allocation-rep-select"
            value={repId}
            disabled={refsLoading}
            onChange={(e) => {
              setRepId(e.target.value)
              setSubmitError(null)
            }}
          >
            <option value="">
              {refsLoading
                ? 'Loading eligible reps...'
                : reps.length === 0
                  ? 'No eligible reps found in your scope'
                  : 'Select representative...'}
            </option>
            {reps.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}{r.region ? ` (${r.region})` : ''}
              </option>
            ))}
          </select>
        </label>

        <label>
          Source Warehouse *
          <select
            data-testid="rep-allocation-warehouse-select"
            value={warehouseId}
            disabled={refsLoading}
            onChange={(e) => {
              setWarehouseId(e.target.value)
              setBatchId('')
              setSubmitError(null)
            }}
          >
            <option value="">
              {refsLoading ? 'Loading warehouses...' : 'Select warehouse...'}
            </option>
            {warehouses.map((w) => (
              <option key={w.id} value={w.id}>
                {w.code} — {w.name}
              </option>
            ))}
          </select>
        </label>

        <label>
          Product *
          <select
            data-testid="rep-allocation-product-select"
            value={productId}
            disabled={refsLoading}
            onChange={(e) => {
              setProductId(e.target.value)
              setBatchId('')
              setSubmitError(null)
            }}
          >
            <option value="">
              {refsLoading ? 'Loading products...' : 'Select product...'}
            </option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} — {p.name}
              </option>
            ))}
          </select>
        </label>

        <label className="full">
          Batch (FEFO Automatic or Specific) *
          <select
            data-testid="rep-allocation-batch-select"
            value={batchId}
            disabled={!warehouseId || !productId || batchesLoading}
            onChange={(e) => {
              setBatchId(e.target.value)
              setSubmitError(null)
            }}
          >
            {batchesLoading ? (
              <option value="">Loading eligible batches...</option>
            ) : batches.length === 0 ? (
              <option value="">No healthy non-expired stock in selected warehouse</option>
            ) : (
              <>
                <option value="">
                  Automatic (FEFO — Earliest Expiry First · Total Avail: {totalFefoAvailable} units)
                </option>
                {batches.map((b) => (
                  <option key={b.batch_id} value={b.batch_id || ''}>
                    {b.batch_number} (Exp: {b.expiry_date || '—'} · Avail: {b.available_quantity} {b.base_unit})
                  </option>
                ))}
              </>
            )}
          </select>
          {batchesError && <FieldError message={batchesError} />}
        </label>

        <label>
          Quantity (Whole Units) *
          <input
            type="number"
            min="1"
            step="1"
            data-testid="rep-allocation-qty-input"
            value={quantityInput}
            onChange={(e) => {
              setQuantityInput(e.target.value)
              setSubmitError(null)
            }}
          />
          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            Available: {selectedBatchAvailable.toLocaleString()} units
          </span>
        </label>

        <label>
          Reason *
          <input
            type="text"
            data-testid="rep-allocation-reason-input"
            value={reason}
            onChange={(e) => {
              setReason(e.target.value)
              setSubmitError(null)
            }}
          />
        </label>

        <label className="full">
          Notes
          <textarea
            rows={2}
            value={notes}
            onChange={(e) => {
              setNotes(e.target.value)
              setSubmitError(null)
            }}
            placeholder="Optional notes for audit trail..."
          />
        </label>
      </div>
    </StandardModal>
  )
}
