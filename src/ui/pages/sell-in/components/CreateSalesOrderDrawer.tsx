import { useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import { sellOutApi, type DistributorRecord, type DistributorWarehouseRecord } from '@/lib/sell-out/sell-out-service'
import { inventoryClient, warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { API_BASE } from '@/lib/api/base-url'
import { sellInApi } from '@/lib/sell-in/sell-in-service'

interface HcoCustomerItem {
  id: string
  name: string
  name_ar?: string | null
  hco_type?: string
}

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

  const [sourceWarehouses, setSourceWarehouses] = useState<WarehouseItem[]>([])
  const [sourceWarehouseId, setSourceWarehouseId] = useState('')
  const [availableByProduct, setAvailableByProduct] = useState<Record<string, number>>({})
  const [distributors, setDistributors] = useState<DistributorRecord[]>([])
  const [hcos, setHcos] = useState<HcoCustomerItem[]>([])
  const [selectedCustomer, setSelectedCustomer] = useState('') // 'dist:<id>' or 'hco:<id>'
  const [distributorId, setDistributorId] = useState('')
  const [hcoId, setHcoId] = useState('')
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
  const [loadingStock, setLoadingStock] = useState(false)
  const [stockError, setStockError] = useState('')

  useEffect(() => {
    let mounted = true
    async function loadData() {
      try {
        const [whFirstPage, distRes, hcoRes, prodRes] = await Promise.all([
          warehouseClient.list({ activeOnly: true, page: 1, pageSize: 100 }),
          sellOutApi.listDistributors({ is_active: true, page_size: 100 }),
          fetch(`${API_BASE}/crm/hcos?status=active&limit=100`, { credentials: 'include' }).then(async (r) => {
            if (!r.ok) throw new Error(`Failed to load HCO customers (${r.status})`)
            return r.json()
          }),
          fetch(`${API_BASE}/products?is_active=true&page_size=100`, { credentials: 'include' }).then(async (r) => {
            if (!r.ok) throw new Error(`Failed to load products (${r.status})`)
            return r.json()
          }),
        ])
        let allWarehouses = whFirstPage?.items || []
        if ((whFirstPage?.total_pages || 1) > 1) {
          const restPages = await Promise.all(
            Array.from({ length: whFirstPage.total_pages - 1 }, (_, i) =>
              warehouseClient.list({ activeOnly: true, page: i + 2, pageSize: 100 }),
            ),
          )
          for (const p of restPages) {
            allWarehouses = allWarehouses.concat(p?.items || [])
          }
        }
        if (!mounted) return
        const internalWhs = allWarehouses.filter(
          (w) => w.warehouse_type !== 'external_distributor_hub' && w.is_active !== false,
        )
        setSourceWarehouses(internalWhs)
        if (internalWhs.length > 0) setSourceWarehouseId(internalWhs[0].id)
        setDistributors(Array.isArray(distRes) ? distRes : (distRes as any)?.items || [])
        setHcos(Array.isArray(hcoRes) ? hcoRes : hcoRes?.items || [])
        setProducts(Array.isArray(prodRes) ? prodRes : prodRes?.items || [])
      } catch (err: any) {
        if (!mounted) return
        setErrors((prev) => ({
          ...prev,
          general: err?.message || 'Failed to load warehouses, customers, or products from server.',
        }))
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
    if (!sourceWarehouseId) {
      setAvailableByProduct({})
      setStockError('')
      setLoadingStock(false)
      return
    }
    let mounted = true
    setLoadingStock(true)
    setStockError('')
    async function loadBalances() {
      try {
        const firstPage = await inventoryClient.listBalances({
          warehouseId: sourceWarehouseId,
          page: 1,
          pageSize: 100,
        })
        let allItems = firstPage?.items || []
        if ((firstPage?.total_pages || 1) > 1) {
          const restPages = await Promise.all(
            Array.from({ length: firstPage.total_pages - 1 }, (_, i) =>
              inventoryClient.listBalances({
                warehouseId: sourceWarehouseId,
                page: i + 2,
                pageSize: 100,
              }),
            ),
          )
          for (const p of restPages) {
            allItems = allItems.concat(p?.items || [])
          }
        }
        if (!mounted) return
        const map: Record<string, number> = {}
        for (const item of allItems) {
          if (item.batch_id) {
            const avail = Math.max(0, Number(item.quantity || 0) - Number(item.reserved_quantity || 0))
            map[item.product_id] = (map[item.product_id] || 0) + avail
          }
        }
        setAvailableByProduct(map)
      } catch (err: any) {
        if (!mounted) return
        setAvailableByProduct({})
        setStockError(err?.message || 'Failed to load stock availability for the selected warehouse.')
      } finally {
        if (mounted) setLoadingStock(false)
      }
    }
    loadBalances()
    return () => {
      mounted = false
    }
  }, [sourceWarehouseId])

  useEffect(() => {
    if (!distributorId) {
      setWarehouses([])
      setWarehouseId('')
      return
    }
    let mounted = true
    sellOutApi
      .listDistributorWarehouses(distributorId, { is_active: true })
      .then((whs: any) => {
        if (!mounted) return
        const list = whs?.items || (Array.isArray(whs) ? whs : [])
        setWarehouses(list)
        if (list.length > 0) setWarehouseId(list[0].id)
        else setWarehouseId('')
      })
      .catch((err: any) => {
        if (!mounted) return
        setWarehouses([])
        setWarehouseId('')
        setErrors((prev) => ({
          ...prev,
          warehouse: err?.message || 'Failed to load distributor warehouses.',
        }))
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

  const handleCustomerChange = (val: string) => {
    setSelectedCustomer(val)
    if (val.startsWith('dist:')) {
      setDistributorId(val.slice(5))
      setHcoId('')
    } else if (val.startsWith('hco:')) {
      setHcoId(val.slice(4))
      setDistributorId('')
      setWarehouses([])
      setWarehouseId('')
    } else {
      setDistributorId('')
      setHcoId('')
      setWarehouses([])
      setWarehouseId('')
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const errs: Record<string, string> = {}

    if (!sourceWarehouseId) errs.sourceWarehouse = 'Navigen source warehouse is required.'
    else if (loadingStock) errs.sourceWarehouse = 'Stock availability is still loading. Please wait.'
    else if (stockError) errs.sourceWarehouse = stockError
    if (!distributorId && !hcoId) errs.customer = 'Customer / account is required.'

    lines.forEach((line, idx) => {
      if (!line.productId) errs[`line_${idx}_product`] = 'Product is required.'
      const qtyNum = Number(line.quantity)
      if (!line.quantity || qtyNum <= 0) {
        errs[`line_${idx}_qty`] = 'Valid positive quantity required.'
      } else if (sourceWarehouseId && line.productId) {
        const avail = availableByProduct[line.productId] ?? 0
        if (qtyNum > avail) {
          errs[`line_${idx}_qty`] = `Insufficient stock in selected warehouse (available: ${avail}).`
        }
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
        source_warehouse_id: sourceWarehouseId,
        distributor_id: distributorId || undefined,
        distributor_warehouse_id: distributorId && warehouseId ? warehouseId : undefined,
        hco_id: hcoId || undefined,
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
          {/* Navigen Source Warehouse */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
              {lang === 'ar' ? 'مخزن الصرف (شركة نافيجين) *' : 'Source Warehouse (Navigen Inventory) *'}
            </label>
            <select
              aria-label="Source Warehouse (Navigen Inventory)"
              value={sourceWarehouseId}
              onChange={(e) => setSourceWarehouseId(e.target.value)}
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
              <option value="">
                {loadingInitial
                  ? 'Loading source warehouses...'
                  : sourceWarehouses.length === 0
                  ? 'No active Navigen warehouses found'
                  : 'Select Navigen source warehouse...'}
              </option>
              {sourceWarehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.code})
                </option>
              ))}
            </select>
            {(errors.sourceWarehouse || stockError) && (
              <FieldError message={errors.sourceWarehouse || stockError} />
            )}
            {loadingStock && !stockError && (
              <p style={{ marginTop: '4px', fontSize: '12px', color: 'var(--muted-text)' }}>
                Loading stock availability...
              </p>
            )}
          </div>

          {/* Customer / Account (Distributors & HCOs) */}
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
              {lang === 'ar' ? 'العميل / الحساب *' : 'Customer / Account *'}
            </label>
            <select
              aria-label="Customer / Account"
              value={selectedCustomer}
              onChange={(e) => handleCustomerChange(e.target.value)}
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
              <option value="">
                {loadingInitial
                  ? 'Loading customers...'
                  : distributors.length === 0 && hcos.length === 0
                  ? 'No active customers found'
                  : 'Select customer / account...'}
              </option>
              {distributors.length > 0 && (
                <optgroup label={lang === 'ar' ? 'الموزعون' : 'Distributors'}>
                  {distributors.map((d) => (
                    <option key={`dist:${d.id}`} value={`dist:${d.id}`}>
                      {d.name} {d.name_ar ? `(${d.name_ar})` : ''} - {d.code}
                    </option>
                  ))}
                </optgroup>
              )}
              {hcos.length > 0 && (
                <optgroup label={lang === 'ar' ? 'الصيدليات والمستشفيات (HCO)' : 'Pharmacies & Hospitals (HCO)'}>
                  {hcos.map((h) => (
                    <option key={`hco:${h.id}`} value={`hco:${h.id}`}>
                      {h.name} {h.name_ar ? `(${h.name_ar})` : ''} ({h.hco_type || 'hco'})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            {errors.customer && <FieldError message={errors.customer} />}
          </div>

          {/* Optional External Receiving Warehouse (shown only for Distributor orders) */}
          {distributorId && (
            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, marginBottom: '6px' }}>
                {lang === 'ar' ? 'مخزن الاستلام الخارجي (اختياري)' : 'External Receiving Warehouse (Optional)'}
              </label>
              <select
                value={warehouseId}
                onChange={(e) => setWarehouseId(e.target.value)}
                disabled={warehouses.length === 0}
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
                  {warehouses.length === 0 ? 'No external receiving warehouses' : 'Select receiving warehouse...'}
                </option>
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} {w.code ? `(${w.code})` : ''} - {w.governorate || ''}
                  </option>
                ))}
              </select>
              {errors.warehouse && <FieldError message={errors.warehouse} />}
            </div>
          )}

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
                        {products.map((p) => {
                          const avail = sourceWarehouseId ? (availableByProduct[p.id] ?? 0) : null
                          return (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.code}){avail !== null ? ` — Avail: ${avail}` : ''}
                            </option>
                          )
                        })}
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
