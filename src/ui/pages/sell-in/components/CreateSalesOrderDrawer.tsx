import { useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { sellOutApi, type DistributorRecord, type DistributorWarehouseRecord } from '@/lib/sell-out/sell-out-service'
import { sellInApi } from '@/lib/sell-in/sell-in-service'

interface ProductItem {
  id: string
  code: string
  name: string
  name_ar?: string
  price?: string
  packagings?: Array<{
    id: string
    package_type: string
    conversion_factor: string
  }>
}

interface OrderLine {
  key: number
  productId: string
  packagingId: string
  quantity: string
  unitPrice: string
}

let lineCounter = 0
const newLine = (): OrderLine => ({
  key: ++lineCounter,
  productId: '',
  packagingId: '',
  quantity: '',
  unitPrice: '',
})

export function CreateSalesOrderDrawer({
  isOpen = true,
  onClose,
  onSaved,
}: {
  isOpen?: boolean
  onClose: () => void
  onSaved: () => void
}) {
  const { t, lang } = useT()
  const { user } = useAuth()

  const [distributors, setDistributors] = useState<DistributorRecord[]>([])
  const [distributorId, setDistributorId] = useState('')
  const [warehouses, setWarehouses] = useState<DistributorWarehouseRecord[]>([])
  const [warehouseId, setWarehouseId] = useState('')
  const [products, setProducts] = useState<ProductItem[]>([])

  const [lines, setLines] = useState<OrderLine[]>([newLine()])
  const [discountType, setDiscountType] = useState<'none' | 'percentage' | 'fixed'>('none')
  const [discountValue, setDiscountValue] = useState('')
  const [notes, setNotes] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [loadingInitial, setLoadingInitial] = useState(true)

  useEffect(() => {
    let mounted = true
    async function loadData() {
      try {
        const [distRes, prodRes] = await Promise.all([
          sellOutApi.listDistributors({ is_active: true, page_size: 100 }),
          fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'}/products?page_size=100`, { credentials: 'include' }).then((r) => r.json()),
        ])
        if (!mounted) return
        setDistributors(Array.isArray(distRes) ? distRes : (distRes as any)?.items || [])
        setProducts(prodRes?.items || [])
      } catch (err) {
        console.error('Failed to load distributors/products', err)
      } finally {
        if (mounted) setLoadingInitial(false)
      }
    }
    loadData()
    return () => {
      mounted = false
    }
  }, [])

  useEffect(() => {
    if (!distributorId) {
      setWarehouses([])
      setWarehouseId('')
      return
    }
    let mounted = true
    sellOutApi.listDistributorWarehouses(distributorId, { is_active: true }).then((whs: any) => {
      if (!mounted) return
      const list = whs?.items || (Array.isArray(whs) ? whs : [])
      setWarehouses(list)
      if (list.length > 0) setWarehouseId(list[0].id)
      else setWarehouseId('')
    })
    return () => {
      mounted = false
    }
  }, [distributorId])

  const handleProductChange = (key: number, prodId: string) => {
    const prod = products.find((p) => p.id === prodId)
    const defaultPkgId = prod?.packagings?.[0]?.id || ''
    const defaultPrice = prod?.price || ''

    setLines((prev) =>
      prev.map((l) =>
        l.key === key
          ? {
              ...l,
              productId: prodId,
              packagingId: defaultPkgId,
              unitPrice: defaultPrice,
            }
          : l,
      ),
    )
  }

  const handleLineChange = (key: number, field: keyof OrderLine, val: string) => {
    setLines((prev) => prev.map((l) => (l.key === key ? { ...l, [field]: val } : l)))
  }

  const handleRemoveLine = (key: number) => {
    setLines((prev) => (prev.length > 1 ? prev.filter((l) => l.key !== key) : prev))
  }

  const subtotal = lines.reduce((sum, line) => {
    const qty = Number(line.quantity) || 0
    const price = Number(line.unitPrice) || 0
    return sum + qty * price
  }, 0)

  const discountAmount = (() => {
    const val = Number(discountValue) || 0
    if (discountType === 'percentage') {
      return (subtotal * Math.min(100, Math.max(0, val))) / 100
    }
    if (discountType === 'fixed') {
      return Math.min(subtotal, Math.max(0, val))
    }
    return 0
  })()

  const total = Math.max(0, subtotal - discountAmount)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const errs: Record<string, string> = {}

    if (!distributorId) errs.distributor = 'Distributor is required.'
    if (!warehouseId) errs.warehouse = 'Distributor delivery warehouse is required.'

    lines.forEach((line, idx) => {
      if (!line.productId) errs[`line_${idx}_product`] = 'Product is required.'
      if (!line.quantity || Number(line.quantity) <= 0) {
        errs[`line_${idx}_qty`] = 'Valid positive quantity required.'
      }
    })

    if (Object.keys(errs).length > 0) {
      setErrors(errs)
      return
    }

    setSubmitting(true)
    setErrors({})
    try {
      await sellInApi.createOrder({
        distributor_id: distributorId,
        distributor_warehouse_id: warehouseId,
        discount_type: discountType,
        discount_value: discountValue ? Number(discountValue) : undefined,
        notes: notes || undefined,
        lines: lines.map((l) => ({
          product_id: l.productId,
          packaging_id: l.packagingId || undefined,
          ordered_package_quantity: Number(l.quantity),
          unit_price: l.unitPrice ? Number(l.unitPrice) : undefined,
        })),
      })
      onSaved()
    } catch (err: any) {
      setErrors({ general: err.message || 'Failed to create sales order.' })
    } finally {
      setSubmitting(false)
    }
  }

  if (!isOpen) return null

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={t('salesOrders.createTitle')}
      size="lg"
      isForm
      onSubmit={handleSubmit}
      closeDisabled={submitting}
      error={errors.general}
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" loading={submitting}>
            Create Order
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {/* Distributor */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
              Distributor *
            </label>
            <select
              value={distributorId}
              onChange={(e) => setDistributorId(e.target.value)}
              disabled={loadingInitial}
              style={{
                width: '100%',
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface-raised)',
                color: 'var(--heading-text)',
              }}
            >
              <option value="">Select commercial distributor...</option>
              {distributors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} {d.name_ar ? `(${d.name_ar})` : ''} - {d.code}
                </option>
              ))}
            </select>
            {errors.distributor && <FieldError message={errors.distributor} />}
          </div>

          {/* Destination Warehouse */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
              Destination Warehouse Depot *
            </label>
            <select
              value={warehouseId}
              onChange={(e) => setWarehouseId(e.target.value)}
              disabled={!distributorId || warehouses.length === 0}
              style={{
                width: '100%',
                padding: '10px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface-raised)',
                color: 'var(--heading-text)',
              }}
            >
              <option value="">
                {!distributorId ? 'Select distributor first' : warehouses.length === 0 ? 'No active warehouses' : 'Select warehouse depot...'}
              </option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} {w.code ? `(${w.code})` : ''} - {w.governorate || ''}
                </option>
              ))}
            </select>
            {errors.warehouse && <FieldError message={errors.warehouse} />}
          </div>

          {/* Order Lines */}
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <label style={{ fontSize: '13px', fontWeight: 600 }}>Products & Quantities *</label>
              <Button type="button" variant="secondary" onClick={() => setLines((p) => [...p, newLine()])}>
                <Plus size={14} data-icon="inline-start" /> Add Product
              </Button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {lines.map((line, idx) => {
                const prod = products.find((p) => p.id === line.productId)
                const packagings = prod?.packagings || []

                return (
                  <div
                    key={line.key}
                    style={{
                      padding: '12px',
                      borderRadius: '8px',
                      border: '1px solid var(--border-soft)',
                      background: 'var(--surface-raised)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '8px',
                    }}
                  >
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <select
                        value={line.productId}
                        onChange={(e) => handleProductChange(line.key, e.target.value)}
                        style={{
                          flex: 1,
                          padding: '8px 10px',
                          borderRadius: '6px',
                          border: '1px solid var(--border-soft)',
                          background: 'var(--surface-base)',
                          color: 'var(--heading-text)',
                        }}
                      >
                        <option value="">Select product...</option>
                        {products.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.code})
                          </option>
                        ))}
                      </select>
                      {lines.length > 1 && (
                        <button
                          type="button"
                          onClick={() => handleRemoveLine(line.key)}
                          style={{
                            background: 'none',
                            border: 'none',
                            color: 'var(--rose-text)',
                            cursor: 'pointer',
                            padding: '6px',
                          }}
                        >
                          <Trash2 size={16} />
                        </button>
                      )}
                    </div>

                    <div style={{ display: 'flex', gap: '8px' }}>
                      {packagings.length > 0 && (
                        <select
                          value={line.packagingId}
                          onChange={(e) => handleLineChange(line.key, 'packagingId', e.target.value)}
                          style={{
                            flex: 1,
                            padding: '8px 10px',
                            borderRadius: '6px',
                            border: '1px solid var(--border-soft)',
                            background: 'var(--surface-base)',
                            color: 'var(--heading-text)',
                          }}
                        >
                          {packagings.map((pkg) => (
                            <option key={pkg.id} value={pkg.id}>
                              {pkg.package_type} (×{pkg.conversion_factor})
                            </option>
                          ))}
                        </select>
                      )}
                      <input
                        type="number"
                        min="1"
                        placeholder="Quantity"
                        value={line.quantity}
                        onChange={(e) => handleLineChange(line.key, 'quantity', e.target.value)}
                        style={{
                          width: '100px',
                          padding: '8px 10px',
                          borderRadius: '6px',
                          border: '1px solid var(--border-soft)',
                          background: 'var(--surface-base)',
                          color: 'var(--heading-text)',
                        }}
                      />
                      <input
                        type="number"
                        step="0.01"
                        placeholder="Unit Price"
                        value={line.unitPrice}
                        onChange={(e) => handleLineChange(line.key, 'unitPrice', e.target.value)}
                        style={{
                          width: '110px',
                          padding: '8px 10px',
                          borderRadius: '6px',
                          border: '1px solid var(--border-soft)',
                          background: 'var(--surface-base)',
                          color: 'var(--heading-text)',
                        }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Discount */}
          <div style={{ display: 'flex', gap: '12px' }}>
            <div style={{ flex: 1 }}>
              <label style={{ display: 'block', fontSize: '13px', marginBottom: '4px' }}>Discount Type</label>
              <select
                value={discountType}
                onChange={(e) => setDiscountType(e.target.value as any)}
                style={{
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface-raised)',
                  color: 'var(--heading-text)',
                }}
              >
                <option value="none">No Discount</option>
                <option value="percentage">Percentage (%)</option>
                <option value="fixed">Fixed Amount (EGP)</option>
              </select>
            </div>
            {discountType !== 'none' && (
              <div style={{ width: '130px' }}>
                <label style={{ display: 'block', fontSize: '13px', marginBottom: '4px' }}>
                  {discountType === 'percentage' ? 'Percent' : 'Amount'}
                </label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={discountValue}
                  onChange={(e) => setDiscountValue(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '8px 10px',
                    borderRadius: '6px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--heading-text)',
                    boxSizing: 'border-box',
                  }}
                />
              </div>
            )}
          </div>

          {/* Notes */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', marginBottom: '4px' }}>Notes</label>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Commercial instructions or reference..."
              style={{
                width: '100%',
                padding: '8px 10px',
                borderRadius: '6px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface-raised)',
                color: 'var(--heading-text)',
                boxSizing: 'border-box',
              }}
            />
          </div>

          {/* Financial Summary */}
          <div
            style={{
              padding: '16px',
              borderRadius: '8px',
              backgroundColor: 'var(--surface-raised)',
              border: '1px solid var(--border-soft)',
              fontSize: '13px',
              display: 'flex',
              flexDirection: 'column',
              gap: '6px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: 'var(--muted-text)' }}>Subtotal:</span>
              <strong>{formatCurrency(subtotal, 'EGP', lang)}</strong>
            </div>
            {discountAmount > 0 && (
              <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--green-text, #16a34a)' }}>
                <span>Discount:</span>
                <span>−{formatCurrency(discountAmount, 'EGP', lang)}</span>
              </div>
            )}
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '15px', fontWeight: 600, borderTop: '1px solid var(--border-soft)', paddingTop: '8px' }}>
              <span>Total:</span>
              <span>{formatCurrency(total, 'EGP', lang)}</span>
            </div>
          </div>
      </div>
    </StandardModal>
  )
}
