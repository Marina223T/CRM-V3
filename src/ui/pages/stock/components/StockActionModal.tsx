import { useState, useMemo, useEffect } from 'react'
import { RefreshCw } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useT } from '@/lib/i18n'
import { inventoryClient, warehouseClient, type StockBalanceItem, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { productService, type ProductItem } from '@/lib/products/product-service'
import {
  resolveDefaultTransferWarehouses,
  validateTransferWarehouses,
} from './stock-action-helpers'

export type StockActionType = 'receive' | 'adjustment' | 'transfer'

export interface StockActionModalProps {
  actionType: StockActionType | null
  onClose: () => void
  onSuccess: (message: string) => void
  role?: string
  currentUserName?: string
}

export function StockActionModal({
  actionType,
  onClose,
  onSuccess,
  role = 'admin',
  currentUserName = 'Alex Morgan',
}: StockActionModalProps) {
  const { t } = useT()

  const [products, setProducts] = useState<ProductItem[]>([])
  const [warehouses, setWarehouses] = useState<WarehouseItem[]>([])
  const [selectedProductId, setSelectedProductId] = useState<string>('')
  const [selectedWarehouseId, setSelectedWarehouseId] = useState<string>('')
  const [destinationWarehouseId, setDestinationWarehouseId] = useState<string>('')

  const [batchNo, setBatchNo] = useState('')
  const [expiryDate, setExpiryDate] = useState('')
  const [availableBatches, setAvailableBatches] = useState<StockBalanceItem[]>([])
  const [selectedBatchId, setSelectedBatchId] = useState<string>('')
  const [qtyInput, setQtyInput] = useState<string>('100')
  const [reason, setReason] = useState('')
  const [notes, setNotes] = useState('')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  // Load products and warehouses from real PostgreSQL backend
  useEffect(() => {
    let isMounted = true
    async function loadData() {
      try {
        const [prodRes, whRes] = await Promise.all([
          productService.fetchProducts({ activeOnly: true, pageSize: 100 }),
          warehouseClient.list({ activeOnly: true, pageSize: 100 }),
        ])
        if (isMounted) {
          setProducts(prodRes.items)
          setWarehouses(whRes.items)
          setSelectedProductId(prodRes.items[0]?.id || '')
          const defaults = resolveDefaultTransferWarehouses(whRes.items)
          setSelectedWarehouseId(defaults.sourceWarehouseId)
          setDestinationWarehouseId(defaults.destinationWarehouseId)
          setQtyInput(actionType === 'adjustment' ? '0' : '100')
          setReason('')
          setNotes('')
          setErrorMsg(null)
        }
      } catch (err: any) {
        console.error('Failed to load products/warehouses', err)
      }
    }
    if (actionType) {
      loadData()
    }
    return () => {
      isMounted = false
    }
  }, [actionType])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      if (!actionType || actionType === 'receive' || !selectedProductId || !selectedWarehouseId) {
        setAvailableBatches([])
        setSelectedBatchId('')
        return
      }
      try {
        const res = await inventoryClient.listBalances({
          productId: selectedProductId,
          warehouseId: selectedWarehouseId,
          pageSize: 100,
        })
        if (cancelled) return
        const batches = (res.items || [])
          .filter((b) => Boolean(b.batch_id))
          .sort((a, b) => {
            if (!a.expiry_date && !b.expiry_date) return 0
            if (!a.expiry_date) return 1
            if (!b.expiry_date) return -1
            return a.expiry_date.localeCompare(b.expiry_date)
          })
        setAvailableBatches(batches)
        setSelectedBatchId((prev) =>
          prev && batches.some((b) => b.batch_id === prev) ? prev : batches[0]?.batch_id || ''
        )
      } catch {
        if (!cancelled) setAvailableBatches([])
      }
    })()
    return () => {
      cancelled = true
    }
  }, [actionType, selectedProductId, selectedWarehouseId])

  if (!actionType) return null

  const selectedProduct = products.find((p) => p.id === selectedProductId)

  const handleExecute = async () => {
    if (saving) return
    setSaving(true)
    setErrorMsg(null)

    try {
      const trimmedQty = qtyInput.trim()
      const qty = trimmedQty === '' ? NaN : Number(trimmedQty)
      if (!Number.isFinite(qty) || qty < 0) {
        setErrorMsg('Please enter a valid non-negative quantity')
        setSaving(false)
        return
      }
      if (qty <= 0 && actionType !== 'adjustment') {
        setErrorMsg('Quantity must be greater than zero')
        setSaving(false)
        return
      }

      if (!selectedProductId) {
        setErrorMsg('Please select a valid product')
        setSaving(false)
        return
      }

      // 1. RECEIVE STOCK
      if (actionType === 'receive') {
        if (!selectedWarehouseId) {
          setErrorMsg('Please select a destination warehouse')
          setSaving(false)
          return
        }
        if (!batchNo.trim()) {
          setErrorMsg('Batch number is required')
          setSaving(false)
          return
        }
        if (!expiryDate) {
          setErrorMsg('Expiry date is required')
          setSaving(false)
          return
        }

        await inventoryClient.receiveStock({
          productId: selectedProductId,
          destinationWarehouseId: selectedWarehouseId,
          quantity: qty,
          batchNumber: batchNo.trim().toUpperCase(),
          expiryDate: expiryDate,
          reason: reason.trim() || 'Warehouse stock receipt',
          notes: notes.trim() || undefined,
        })

        onSuccess(`Successfully received ${qty} units of ${selectedProduct?.name || 'product'}`)
        onClose()
        return
      }

      // 2. ADJUSTMENT (Admin only)
      if (actionType === 'adjustment') {
        if (role !== 'admin') {
          setErrorMsg('Only administrators can adjust inventory')
          setSaving(false)
          return
        }
        if (!selectedWarehouseId) {
          setErrorMsg('Please select a warehouse')
          setSaving(false)
          return
        }
        if (reason.trim().length < 2) {
          setErrorMsg('Reason must be at least 2 characters for inventory adjustment')
          setSaving(false)
          return
        }

        await inventoryClient.adjustStock({
          productId: selectedProductId,
          warehouseId: selectedWarehouseId,
          batchId: selectedBatchId || undefined,
          newQuantity: qty,
          reason: reason.trim(),
          notes: notes.trim() || undefined,
        })

        onSuccess(`Successfully adjusted stock for ${selectedProduct?.name || 'product'} to ${qty} units`)
        onClose()
        return
      }

      // 3. WAREHOUSE TRANSFER
      if (actionType === 'transfer') {
        const transferCheck = validateTransferWarehouses(
          selectedWarehouseId,
          destinationWarehouseId,
        )
        if (!transferCheck.valid) {
          setErrorMsg(transferCheck.error || 'Invalid warehouse selection')
          setSaving(false)
          return
        }

        await inventoryClient.createTransfer({
          sourceWarehouseId: selectedWarehouseId,
          destinationWarehouseId: destinationWarehouseId,
          productId: selectedProductId,
          batchId: selectedBatchId || undefined,
          quantity: qty,
          reason: reason.trim() || 'Warehouse transfer',
          notes: notes.trim() || undefined,
        })

        onSuccess(`Successfully initiated transfer of ${qty} units of ${selectedProduct?.name || 'product'}`)
        onClose()
        return
      }
    } catch (err: any) {
      setErrorMsg(err.message || 'Operation failed')
    } finally {
      setSaving(false)
    }
  }

  const title =
    actionType === 'receive'
      ? 'Receive Stock'
      : actionType === 'adjustment'
      ? 'Adjust Stock'
      : 'Warehouse Transfer'

  const subtitle =
    actionType === 'receive'
      ? 'Record physical inventory arrival into warehouse'
      : actionType === 'adjustment'
      ? 'Reconcile ledger with counted physical quantity'
      : 'Transfer stock between fulfillment hubs'

  return (
    <StandardModal
      isOpen={Boolean(actionType)}
      onClose={onClose}
      title={title}
      description={subtitle}
      size="md"
      closeDisabled={saving}
      error={errorMsg}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="button" onClick={handleExecute} disabled={saving}>
            {saving ? (
              <>
                <RefreshCw size={14} className="animate-spin" /> Processing...
              </>
            ) : (
              title
            )}
          </Button>
        </>
      }
    >
          {/* Product selector */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label style={{ fontSize: '13px', fontWeight: 600 }}>Product</label>
            <select
              value={selectedProductId}
              onChange={(e) => {
                setSelectedProductId(e.target.value)
                setErrorMsg(null)
              }}
              disabled={saving}
              className="input-select"
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                backgroundColor: 'var(--surface)',
                color: 'var(--body-text)',
              }}
            >
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.code})
                </option>
              ))}
            </select>
          </div>

          {/* Warehouse selector */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label style={{ fontSize: '13px', fontWeight: 600 }}>
              {actionType === 'receive'
                ? 'Destination Warehouse'
                : actionType === 'transfer'
                ? 'Source Warehouse'
                : 'Warehouse'}
            </label>
            <select
              value={selectedWarehouseId}
              onChange={(e) => {
                setSelectedWarehouseId(e.target.value)
                setErrorMsg(null)
              }}
              disabled={saving}
              className="input-select"
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                backgroundColor: 'var(--surface)',
                color: 'var(--body-text)',
              }}
            >
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.code})
                </option>
              ))}
            </select>
          </div>

          {/* Transfer Destination Warehouse */}
          {actionType === 'transfer' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label style={{ fontSize: '13px', fontWeight: 600 }}>Destination Warehouse</label>
              <select
                value={destinationWarehouseId}
                onChange={(e) => {
                  setDestinationWarehouseId(e.target.value)
                  setErrorMsg(null)
                }}
                disabled={saving}
                className="input-select"
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  backgroundColor: 'var(--surface)',
                  color: 'var(--body-text)',
                }}
              >
                {!destinationWarehouseId && (
                  <option value="">Select destination warehouse...</option>
                )}
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.code})
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* FEFO Batch Selector for Adjustment & Transfer */}
          {(actionType === 'adjustment' || actionType === 'transfer') && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label style={{ fontSize: '13px', fontWeight: 600 }}>
                Batch (FEFO Order)
              </label>
              <select
                value={selectedBatchId}
                onChange={(e) => {
                  setSelectedBatchId(e.target.value)
                  setErrorMsg(null)
                }}
                disabled={saving}
                className="input-select"
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  backgroundColor: 'var(--surface)',
                  color: 'var(--body-text)',
                }}
              >
                <option value="">All / Unbatched Aggregate</option>
                {availableBatches.map((b) => (
                  <option key={b.id} value={b.batch_id || ''}>
                    {b.batch_number} · Exp {b.expiry_date || 'N/A'} · Avail {Number(b.available_quantity).toLocaleString()} {b.base_unit}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Batch & Expiry for receipts */}
          {actionType === 'receive' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <label style={{ fontSize: '13px', fontWeight: 600 }}>Batch Number</label>
                <input
                  type="text"
                  placeholder="e.g. BV-2026-01"
                  value={batchNo}
                  onChange={(e) => {
                    setBatchNo(e.target.value)
                    setErrorMsg(null)
                  }}
                  disabled={saving}
                  style={{
                    padding: '10px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    backgroundColor: 'var(--surface)',
                    color: 'var(--body-text)',
                  }}
                />
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <label style={{ fontSize: '13px', fontWeight: 600 }}>Expiry Date</label>
                <input
                  type="date"
                  value={expiryDate}
                  onChange={(e) => {
                    setExpiryDate(e.target.value)
                    setErrorMsg(null)
                  }}
                  disabled={saving}
                  style={{
                    padding: '10px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    backgroundColor: 'var(--surface)',
                    color: 'var(--body-text)',
                  }}
                />
              </div>
            </div>
          )}

          {/* Quantity */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label style={{ fontSize: '13px', fontWeight: 600 }}>
              {actionType === 'adjustment' ? 'New Target Balance Quantity' : 'Quantity'}
            </label>
            <input
              type="number"
              min={actionType === 'adjustment' ? '0' : '0.01'}
              step="any"
              placeholder={actionType === 'adjustment' ? '0' : 'Enter quantity'}
              value={qtyInput}
              onChange={(e) => {
                setQtyInput(e.target.value)
                setErrorMsg(null)
              }}
              disabled={saving}
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                backgroundColor: 'var(--surface)',
                color: 'var(--body-text)',
              }}
            />
          </div>

          {/* Reason */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label style={{ fontSize: '13px', fontWeight: 600 }}>
              Reason {actionType === 'adjustment' && <span style={{ color: 'var(--rose)' }}>*</span>}
            </label>
            <input
              type="text"
              placeholder={
                actionType === 'adjustment'
                  ? 'e.g. Annual inventory reconciliation count'
                  : 'Optional note or reference'
              }
              value={reason}
              onChange={(e) => {
                setReason(e.target.value)
                setErrorMsg(null)
              }}
              disabled={saving}
              style={{
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                backgroundColor: 'var(--input-bg)',
                color: 'var(--body-text)',
              }}
            />
          </div>
    </StandardModal>
  )
}
