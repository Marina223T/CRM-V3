import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { fetchEligibleUsers, type EligibleUserOption } from '@/lib/crm/eligible-users'
import {
  inventoryClient,
  warehouseClient,
  type BumStockBalanceItem,
  type StockBalanceItem,
  type WarehouseItem,
} from '@/lib/inventory/inventory-service'
import { productService, type ProductItem, type ProductPackagingItem } from '@/lib/products/product-service'
import { createSubmissionKey, emitDataChanged, showErrorToast } from '@/lib/feedback/mutation-feedback'
import {
  formatPackagingConversion,
  pluralizeUnit,
  validateStockReleaseDraft,
} from './stock-release-helpers'

export const UNBATCHED_BATCH_VALUE = '__UNBATCHED__'

export type StockReleaseMode = 'warehouse_to_bum' | 'bum_to_rep'

export interface StockReleaseModalProps {
  isOpen: boolean
  mode: StockReleaseMode
  role?: string
  onClose: () => void
  onSuccess: (message: string) => void
}

function currentMonthYYYYMM(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  return `${y}-${m}`
}

export function StockReleaseModal({
  isOpen,
  mode,
  role = 'admin',
  onClose,
  onSuccess,
}: StockReleaseModalProps) {
  const [targets, setTargets] = useState<EligibleUserOption[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [products, setProducts] = useState<ProductItem[]>([])
  const [packagings, setPackagings] = useState<ProductPackagingItem[]>([])
  const [whBatches, setWhBatches] = useState<StockBalanceItem[]>([])
  const [bumBatches, setBumBatches] = useState<BumStockBalanceItem[]>([])

  const [targetUserId, setTargetUserId] = useState('')
  const [warehouseId, setWarehouseId] = useState('')
  const [productId, setProductId] = useState('')
  const [batchId, setBatchId] = useState('')
  const [packagingId, setPackagingId] = useState('')
  const [quantityInput, setQuantityInput] = useState('1')
  const [month, setMonth] = useState(currentMonthYYYYMM)
  const [reason, setReason] = useState(
    mode === 'warehouse_to_bum' ? 'Monthly BUM stock release' : 'Monthly BUM to rep stock release',
  )
  const [notes, setNotes] = useState('')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => createSubmissionKey())

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setIdempotencyKey(createSubmissionKey())
      setLoading(true)
      setErrorMsg(null)
      try {
        const [users, prodRes, whRes, bumBalRes] = await Promise.all([
          fetchEligibleUsers(role),
          productService.fetchProducts({ activeOnly: true, pageSize: 100 }),
          mode === 'warehouse_to_bum'
            ? warehouseClient.list({ activeOnly: true, pageSize: 100 })
            : Promise.resolve({ items: [] as WarehouseItem[] }),
          mode === 'bum_to_rep'
            ? inventoryClient.listBumBalances({ pageSize: 100 })
            : Promise.resolve({ items: [] as BumStockBalanceItem[] }),
        ])
        if (cancelled) return
        const filteredUsers = users.filter((u) =>
          mode === 'warehouse_to_bum' ? u.role === 'business_unit_manager' : u.role === 'rep',
        )
        setTargets(filteredUsers)
        setTargetUserId(filteredUsers[0]?.id || '')
        const bumItems = bumBalRes.items || []
        const prodItems = prodRes.items || []
        setProducts(prodItems)
        setProductId(
          mode === 'bum_to_rep' && bumItems.length > 0
            ? bumItems[0].product_id
            : prodItems[0]?.id || '',
        )
        setWarehouses(whRes.items || [])
        setWarehouseId((whRes.items || [])[0]?.id || '')
        setBumBatches(bumItems)
        setBatchId('')
        setPackagingId('')
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : 'Failed to load release options.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, mode, role])

  useEffect(() => {
    if (!isOpen || !productId) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      try {
        const detail = await productService.fetchProduct(productId)
        if (cancelled) return
        let pkgs = detail.packagings || []
        if (pkgs.length === 0) {
          try {
            pkgs = await productService.fetchPackagings(productId)
          } catch {
            pkgs = []
          }
        }
        if (cancelled) return
        setPackagings(pkgs)
        const def = pkgs.find((p) => p.is_default) || pkgs[0]
        setPackagingId(def?.id || '')
      } catch {
        if (!cancelled) {
          setPackagings([])
          setPackagingId('')
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, productId])

  useEffect(() => {
    if (!isOpen || mode !== 'warehouse_to_bum' || !warehouseId || !productId) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setWhBatches([])
      try {
        const res = await inventoryClient.listBalances({
          warehouseId,
          productId,
          pageSize: 100,
        })
        if (cancelled) return
        const healthy = (res.items || []).filter(
          (b) => Number(b.available_quantity) > 0 && (!b.batch_id || b.stock_status !== 'expired'),
        )
        setWhBatches(healthy)
        setBatchId((prev) => {
          const valid = prev && healthy.some((b) => (b.batch_id || UNBATCHED_BATCH_VALUE) === prev)
          if (valid) return prev
          const first = healthy[0]
          return first ? (first.batch_id || UNBATCHED_BATCH_VALUE) : ''
        })
      } catch (err) {
        if (!cancelled) {
          setWhBatches([])
          setErrorMsg(err instanceof Error ? err.message : 'Failed to load warehouse batches.')
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, mode, warehouseId, productId])

  const batchOptions = useMemo(() => {
    if (mode === 'warehouse_to_bum') {
      return whBatches.map((b) => ({
        batch_id: b.batch_id || UNBATCHED_BATCH_VALUE,
        isUnbatched: !b.batch_id,
        batch_number: b.batch_number || 'Unbatched Stock',
        expiry_date: b.expiry_date || 'N/A',
        available_quantity: Number(b.available_quantity || 0),
        base_unit: b.base_unit || 'unit',
      }))
    }
    return bumBatches
      .filter((b) => b.product_id === productId && Number(b.available_quantity) > 0)
      .map((b) => ({
        batch_id: b.batch_id || UNBATCHED_BATCH_VALUE,
        isUnbatched: !b.batch_id,
        batch_number: b.batch_number || 'Unbatched Stock',
        expiry_date: b.expiry_date || 'N/A',
        available_quantity: Number(b.available_quantity || 0),
        base_unit: b.base_unit || 'unit',
      }))
  }, [mode, whBatches, bumBatches, productId])

  const effectiveBatchId = useMemo(() => {
    if (batchId && batchOptions.some((b) => b.batch_id === batchId)) return batchId
    return batchOptions[0]?.batch_id || ''
  }, [batchId, batchOptions])

  const selectedBatch = batchOptions.find((b) => b.batch_id === effectiveBatchId)
  const selectedPkg = packagings.find((p) => p.id === packagingId)
  const enteredUnit = selectedPkg?.package_type || selectedBatch?.base_unit || 'unit'
  const conversionFactor = selectedPkg ? Number(selectedPkg.conversion_factor || 1) : 1
  const baseUnit = selectedPkg?.base_unit || selectedBatch?.base_unit || 'unit'
  const enteredQtyNum = Number(quantityInput)
  const conversionPreview = formatPackagingConversion(
    Number.isFinite(enteredQtyNum) ? enteredQtyNum : 0,
    enteredUnit,
    conversionFactor,
    baseUnit,
  )

  if (!isOpen) return null

  const handleSubmit = async () => {
    if (saving) return
    const check = validateStockReleaseDraft({
      mode,
      targetUserId,
      sourceWarehouseId: warehouseId,
      productId,
      batchId: effectiveBatchId,
      quantityInput,
      enteredUnit,
      conversionFactor,
      baseUnit,
      availableBaseQuantity: selectedBatch?.available_quantity || 0,
      month,
      reason,
    })
    if (!check.valid) {
      setErrorMsg(check.error || 'Invalid release details')
      return
    }

    setSaving(true)
    setErrorMsg(null)
    const submitBatchId = effectiveBatchId === UNBATCHED_BATCH_VALUE ? null : effectiveBatchId
    try {
      if (mode === 'warehouse_to_bum') {
        await inventoryClient.releaseToBum({
          bumId: targetUserId,
          sourceWarehouseId: warehouseId,
          productId,
          batchId: submitBatchId,
          packagingId: packagingId || null,
          quantity: check.enteredQuantity,
          month: month.trim(),
          reason: reason.trim(),
          notes: notes.trim() || undefined,
          idempotencyKey,
        })
      } else {
        await inventoryClient.releaseBumToRep({
          repId: targetUserId,
          productId,
          batchId: submitBatchId,
          packagingId: packagingId || null,
          quantity: check.enteredQuantity,
          month: month.trim(),
          reason: reason.trim(),
          notes: notes.trim() || undefined,
          idempotencyKey,
        })
      }
      setIdempotencyKey(createSubmissionKey())
      emitDataChanged('stock', 'warehouses', 'products', 'dashboard')
      const targetName = targets.find((u) => u.id === targetUserId)?.name || 'recipient'
      onSuccess(`Released ${check.enteredQuantity} ${pluralizeUnit(enteredUnit, check.enteredQuantity)} (${check.baseQuantity} ${pluralizeUnit(baseUnit, check.baseQuantity)}) to ${targetName}`)
      onClose()
    } catch (err) {
      const msg = showErrorToast(err, 'Failed to release stock')
      setErrorMsg(msg)
    } finally {
      setSaving(false)
    }
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      closeDisabled={saving}
      kicker={mode === 'warehouse_to_bum' ? 'THREE-LEVEL STOCK · ADMIN TO BUM' : 'THREE-LEVEL STOCK · BUM TO REP'}
      title={mode === 'warehouse_to_bum' ? 'Release Stock to BUM' : 'Release Stock to Rep'}
      size="md"
      error={errorMsg}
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
            disabled={saving || loading}
            data-testid="submit-stock-release-btn"
          >
            {mode === 'warehouse_to_bum' ? 'Release to BUM' : 'Release to Rep'}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        {mode === 'warehouse_to_bum' && (
          <label className="full">
            Source Warehouse *
            <select
              value={warehouseId}
              disabled={loading || saving}
              onChange={(e) => {
                setWarehouseId(e.target.value)
                setBatchId('')
                setErrorMsg(null)
              }}
            >
              <option value="">Select warehouse...</option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="full">
          {mode === 'warehouse_to_bum' ? 'Business Unit Manager *' : 'Recipient Representative *'}
          <select
            value={targetUserId}
            disabled={loading || saving}
            onChange={(e) => {
              setTargetUserId(e.target.value)
              setErrorMsg(null)
            }}
          >
            <option value="">
              {targets.length === 0 ? 'No eligible recipients found' : 'Select recipient...'}
            </option>
            {targets.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}{u.region ? ` (${u.region})` : ''}
              </option>
            ))}
          </select>
        </label>

        <label>
          Product *
          <select
            value={productId}
            disabled={loading || saving}
            onChange={(e) => {
              setProductId(e.target.value)
              setBatchId('')
              setErrorMsg(null)
            }}
          >
            <option value="">Select product...</option>
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} — {p.name}
              </option>
            ))}
          </select>
        </label>

        <label>
          Batch *
          <select
            value={effectiveBatchId}
            disabled={loading || saving}
            onChange={(e) => {
              setBatchId(e.target.value)
              setErrorMsg(null)
            }}
          >
            {batchOptions.length === 0 ? (
              <option value="">
                {mode === 'warehouse_to_bum'
                  ? `No healthy non-expired stock in ${warehouses.find((w) => w.id === warehouseId)?.name || 'selected warehouse'}`
                  : 'No healthy non-expired stock in your BUM balance'}
              </option>
            ) : (
              batchOptions.map((b) => (
                <option key={b.batch_id} value={b.batch_id}>
                  {b.isUnbatched
                    ? `Unbatched Stock · Avail ${b.available_quantity / conversionFactor} ${pluralizeUnit(enteredUnit, b.available_quantity / conversionFactor)}`
                    : `${b.batch_number} · Exp ${b.expiry_date} · Avail ${b.available_quantity / conversionFactor} ${pluralizeUnit(enteredUnit, b.available_quantity / conversionFactor)}`}
                </option>
              ))
            )}
          </select>
        </label>

        <label>
          Unit / Packaging
          <select
            value={packagingId}
            disabled={loading || saving || packagings.length === 0}
            onChange={(e) => {
              setPackagingId(e.target.value)
              setErrorMsg(null)
            }}
          >
            {packagings.length === 0 ? (
              <option value="">{baseUnit} (1:1)</option>
            ) : (
              packagings.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.package_type} ({p.conversion_factor} {p.base_unit})
                </option>
              ))
            )}
          </select>
        </label>

        <label>
          Quantity ({pluralizeUnit(enteredUnit, 2)}) *
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <input
              type="number"
              min="1"
              step="1"
              value={quantityInput}
              disabled={saving}
              onChange={(e) => {
                setQuantityInput(e.target.value)
                setErrorMsg(null)
              }}
              style={{ flex: 1 }}
            />
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)', whiteSpace: 'nowrap' }}>
              {pluralizeUnit(enteredUnit, Number(quantityInput) || 0)}
            </span>
          </div>
          <span data-testid="release-conversion-preview" style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
            {conversionPreview}
            {Number.isFinite(enteredQtyNum) && enteredQtyNum > 0
              ? ` · Deducts ${enteredQtyNum * conversionFactor} ${pluralizeUnit(baseUnit, enteredQtyNum * conversionFactor)} (1:${conversionFactor})`
              : ` · Ratio 1:${conversionFactor}`}
          </span>
        </label>

        <label>
          Month (YYYY-MM) *
          <input
            type="month"
            value={month}
            disabled={saving}
            onChange={(e) => {
              setMonth(e.target.value)
              setErrorMsg(null)
            }}
          />
        </label>

        <label>
          Reason *
          <input
            type="text"
            value={reason}
            disabled={saving}
            onChange={(e) => {
              setReason(e.target.value)
              setErrorMsg(null)
            }}
          />
        </label>

        <label className="full">
          Notes
          <textarea
            rows={2}
            value={notes}
            disabled={saving}
            onChange={(e) => {
              setNotes(e.target.value)
              setErrorMsg(null)
            }}
            placeholder="Optional notes..."
          />
        </label>
      </div>
    </StandardModal>
  )
}
