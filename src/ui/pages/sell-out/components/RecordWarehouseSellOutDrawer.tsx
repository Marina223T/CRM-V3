import { useState, useEffect } from 'react'
import { Plus, Trash2, Warehouse as WarehouseIcon, Package } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import { getSystemCurrentYearMonth, getRecentMonthOptions } from '@/lib/dateUtils'
import { fetchEligibleUsers, type EligibleUserOption } from '@/lib/crm/eligible-users'
import { sellOutApi, type DistributorWarehouseRecord } from '@/lib/sell-out/sell-out-service'
import { productService } from '@/lib/products/product-service'
import type { WarehouseSellOutReport, SellOutReportItem } from '@/types/domain'

export interface RecordWarehouseSellOutDrawerProps {
  isOpen: boolean
  onClose: () => void
  onSave: (report: {
    id?: string
    reportingMonth: string
    warehouseId: string
    distributorId?: string
    warehouseCode: string
    warehouseName: string
    warehouseName_ar?: string
    area: string
    area_ar?: string
    governorate: string
    governorate_ar?: string
    repId: string
    repName: string
    repName_ar?: string
    items: (SellOutReportItem & { productId?: string; totalValueEgp?: number })[]
    notes?: string
  }) => Promise<void> | void
  existingReport?: WarehouseSellOutReport | null
  currentUserName?: string
  role?: 'admin' | 'rep' | string
  availableWarehouses?: DistributorWarehouseRecord[]
  availableProducts?: Array<{ id: string; name: string; name_ar?: string }>
  availableReps?: EligibleUserOption[]
}

interface ProductLineItem {
  productId?: string
  productName: string
  quantity: string
  totalValueEgp: string
}

export function RecordWarehouseSellOutDrawer({
  isOpen,
  onClose,
  onSave,
  existingReport,
  currentUserName = 'Alex Morgan',
  role = 'admin',
  availableWarehouses: propsWarehouses,
  availableProducts: propsProducts,
  availableReps: propsReps,
}: RecordWarehouseSellOutDrawerProps) {
  const { t, lang } = useT()
  const [warehouses, setWarehouses] = useState<DistributorWarehouseRecord[]>(propsWarehouses || [])
  const [catalogProducts, setCatalogProducts] = useState<Array<{ id: string; name: string; name_ar?: string }>>(
    propsProducts || []
  )
  const [eligibleReps, setEligibleReps] = useState<EligibleUserOption[]>(propsReps || [])
  const [repsError, setRepsError] = useState<string | null>(null)
  const [isLoadingMeta, setIsLoadingMeta] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  const isEditing = Boolean(existingReport)

  const [reportingMonth, setReportingMonth] = useState(() => getSystemCurrentYearMonth())
  const [warehouseId, setWarehouseId] = useState('')
  const [repId, setRepId] = useState('')
  const [notes, setNotes] = useState('')
  const [items, setItems] = useState<ProductLineItem[]>([
    { productName: '', quantity: '', totalValueEgp: '' },
  ])
  const [errors, setErrors] = useState<Record<string, string>>({})

  // Fetch real warehouses and products if not passed in props
  useEffect(() => {
    if (!isOpen) return

    async function loadMeta() {
      setIsLoadingMeta(true)
      try {
        if (!propsWarehouses || propsWarehouses.length === 0) {
          const whs = await sellOutApi.listDistributorWarehouses()
          setWarehouses(whs)
          if (!warehouseId && whs.length > 0) {
            setWarehouseId(whs[0].id)
          }
        } else {
          setWarehouses(propsWarehouses)
          if (!warehouseId && propsWarehouses.length > 0) {
            setWarehouseId(propsWarehouses[0].id)
          }
        }

        if (!propsProducts || propsProducts.length === 0) {
          const data = await productService.fetchProducts({ pageSize: 200 })
          const prods = (data.items || []).map((p: any) => ({
            id: p.id,
            name: p.name,
            name_ar: p.name_ar,
          }))
          setCatalogProducts(prods)
        } else {
          setCatalogProducts(propsProducts)
        }
        if (!propsReps || propsReps.length === 0) {
          if (role !== 'rep') {
            try {
              const users = await fetchEligibleUsers(role)
              setEligibleReps(users)
              setRepsError(null)
            } catch (err: any) {
              setRepsError(err?.message || 'Failed to load representatives.')
            }
          }
        } else {
          setEligibleReps(propsReps)
        }
      } catch (err) {
        console.error('Failed to load sell-out form metadata:', err)
      } finally {
        setIsLoadingMeta(false)
      }
    }

    loadMeta()
  }, [isOpen, propsWarehouses, propsProducts, propsReps, role])

  // Prefill or reset on open
  useEffect(() => {
    if (existingReport) {
      setReportingMonth(existingReport.reportingMonth)
      setWarehouseId(existingReport.warehouseId)
      setRepId(existingReport.repId)
      setNotes(existingReport.notes || '')
      setItems(
        existingReport.items.map((it: any) => ({
          productId: it.productId,
          productName: it.productName,
          quantity: String(it.quantity),
          totalValueEgp: it.totalValueEgp !== undefined && it.totalValueEgp !== null ? String(it.totalValueEgp) : '',
        }))
      )
    } else {
      setReportingMonth(getSystemCurrentYearMonth())
      if (warehouses.length > 0) {
        setWarehouseId(warehouses[0].id)
      }
      setRepId('')
      setNotes('')
      const firstProd = catalogProducts[0]
      setItems([
        {
          productId: firstProd?.id,
          productName: firstProd?.name || '',
          quantity: '',
          totalValueEgp: '',
        },
      ])
    }
    setErrors({})
    setSubmitError(null)
  }, [existingReport, isOpen, warehouses, catalogProducts])

  // When warehouse changes
  const handleWarehouseChange = (whId: string) => {
    setWarehouseId(whId)
  }

  // Add a product line
  const handleAddLine = () => {
    const used = new Set(items.map((i) => i.productName))
    const available = catalogProducts.find((p) => !used.has(p.name))
    const targetProd = available || catalogProducts[0]
    setItems((prev) => [
      ...prev,
      {
        productId: targetProd?.id,
        productName: targetProd?.name || '',
        quantity: '',
        totalValueEgp: '',
      },
    ])
  }

  // Remove a product line
  const handleRemoveLine = (index: number) => {
    if (items.length <= 1) return
    setItems((prev) => prev.filter((_, idx) => idx !== index))
  }

  // Update item field
  const handleItemChange = (index: number, field: keyof ProductLineItem, value: string) => {
    setItems((prev) =>
      prev.map((item, idx) => {
        if (idx !== index) return item
        if (field === 'productName') {
          const matched = catalogProducts.find((p) => p.name === value)
          return {
            ...item,
            productName: value,
            productId: matched?.id || item.productId,
          }
        }
        return { ...item, [field]: value }
      })
    )
  }

  const validate = (): boolean => {
    const nextErrors: Record<string, string> = {}
    if (!reportingMonth.trim()) nextErrors.month = t('sellOut.validation.monthRequired')
    if (!warehouseId) nextErrors.warehouse = t('sellOut.validation.warehouseRequired')

    if (items.length === 0) {
      nextErrors.items = t('sellOut.validation.atLeastOneProduct')
    } else {
      const selectedProducts = new Set<string>()
      for (let i = 0; i < items.length; i++) {
        const it = items[i]
        if (!it.productName.trim()) {
          nextErrors[`item_${i}`] = t('sellOut.validation.atLeastOneProduct')
        }
        if (selectedProducts.has(it.productName)) {
          nextErrors[`item_${i}`] = t('sellOut.validation.duplicateProduct')
        }
        selectedProducts.add(it.productName)

        const qty = parseFloat(it.quantity)
        if (isNaN(qty) || qty <= 0) {
          nextErrors[`qty_${i}`] = t('sellOut.validation.positiveQty')
        }
      }
    }

    setErrors(nextErrors)
    return Object.keys(nextErrors).length === 0
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!validate()) return

    setSubmitError(null)
    setIsSubmitting(true)

    try {
      const selectedWh = warehouses.find((w) => w.id === warehouseId)
      const selectedRep = eligibleReps.find((r) => r.id === repId)

      const cleanItems = items.map((it) => {
        const prod = catalogProducts.find((p) => p.name === it.productName || p.id === it.productId)
        return {
          productId: prod?.id || it.productId,
          productName: it.productName,
          productName_ar: prod?.name_ar,
          quantity: parseFloat(it.quantity) || 0,
          totalValueEgp: it.totalValueEgp.trim() ? parseFloat(it.totalValueEgp) : undefined,
        }
      })

      await onSave({
        id: existingReport?.id,
        reportingMonth,
        warehouseId,
        distributorId: selectedWh?.distributor_id,
        warehouseCode: selectedWh?.code || 'WH-01',
        warehouseName: selectedWh?.name || 'Warehouse',
        warehouseName_ar: selectedWh?.name_ar || undefined,
        area: selectedWh?.governorate || 'Area',
        area_ar: selectedWh?.governorate_ar || undefined,
        governorate: selectedWh?.governorate || 'Governorate',
        governorate_ar: selectedWh?.governorate_ar || undefined,
        repId: repId || 'self',
        repName: selectedRep?.name || currentUserName,
        repName_ar: selectedRep?.name,
        items: cleanItems,
        notes: notes.trim() || undefined,
      })
    } catch (err: any) {
      setSubmitError(err?.message || 'Failed to save sell-out report. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const inputStyle = {
    padding: '9px 12px',
    borderRadius: '8px',
    border: '1px solid var(--border-input)',
    background: 'var(--input-bg)',
    color: 'var(--input-text)',
    fontSize: '13.5px',
    width: '100%',
    boxSizing: 'border-box' as const,
  }

  const labelStyle = {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '5px',
    fontSize: '12px',
    fontWeight: 600,
    color: 'var(--muted-text)',
  }

  return (
    <StandardModal
      title={isEditing ? t('sellOut.drawer.editTitle') : t('sellOut.drawer.addTitle')}
      kicker={t('sellOut.drawer.eyebrow')}
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      isForm
      onSubmit={handleSubmit}
      closeDisabled={isSubmitting}
      error={submitError}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={isSubmitting}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Saving...' : t('common.save')}
          </Button>
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>

        {/* Reporting Month & Warehouse */}
        <div style={{ display: 'grid', gridTemplateColumns: role !== 'rep' ? '1fr 1fr 1fr' : '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {t('sellOut.drawer.monthSelect')} *
            <select
              value={reportingMonth}
              onChange={(e) => setReportingMonth(e.target.value)}
              style={inputStyle}
            >
              {getRecentMonthOptions(6).map((opt) => (
                <option key={opt.key} value={opt.key}>
                  {lang === 'ar' ? opt.labelAr : opt.labelEn} ({opt.key})
                </option>
              ))}
            </select>
            {errors.month && <FieldError message={errors.month} />}
          </label>

          <label style={labelStyle}>
            {t('sellOut.drawer.warehouseSelect')} *
            <select
              value={warehouseId}
              onChange={(e) => handleWarehouseChange(e.target.value)}
              style={inputStyle}
              disabled={isLoadingMeta || warehouses.length === 0}
            >
              {warehouses.length === 0 ? (
                <option value="">
                  {lang === 'ar'
                    ? 'لا توجد مراكز توزيع خارجية مسجلة'
                    : 'No external distributor hubs registered'}
                </option>
              ) : (
                warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} · {lang === 'ar' && w.name_ar ? w.name_ar : w.name} ({w.distributor_name || 'Distributor'})
                  </option>
                ))
              )}
            </select>
            {errors.warehouse && <FieldError message={errors.warehouse} />}
          </label>

          {role !== 'rep' && (
            <label style={labelStyle}>
              Representative
              <select
                value={repId}
                onChange={(e) => setRepId(e.target.value)}
                style={inputStyle}
                disabled={isLoadingMeta}
              >
                <option value="">{isLoadingMeta ? 'Loading...' : `Self (${currentUserName})`}</option>
                {existingReport?.repId && !eligibleReps.some((r) => r.id === existingReport.repId) && (
                  <option value={existingReport.repId}>
                    {existingReport.repName || existingReport.repId} (Current)
                  </option>
                )}
                {eligibleReps.map((rep) => (
                  <option key={rep.id} value={rep.id}>
                    {rep.name} — {rep.roleLabel}
                  </option>
                ))}
              </select>
              {repsError && <FieldError message={repsError} />}
            </label>
          )}
        </div>

        {/* Multi-Product Entry Section */}
        <div
          style={{
            padding: '16px',
            borderRadius: '14px',
            background: 'var(--surface)',
            border: '1px solid var(--border-soft)',
            display: 'flex',
            flexDirection: 'column',
            gap: '12px',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Package size={17} style={{ color: 'var(--navy, #1B3554)' }} />
              <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                {t('sellOut.drawer.productsSection')}
              </strong>
            </div>

            <Button
              variant="secondary"
              type="button"
              onClick={handleAddLine}
              style={{ padding: '6px 12px', fontSize: '12px' }}
            >
              <Plus data-icon="inline-start" size={14} /> {t('sellOut.drawer.addProductRow')}
            </Button>
          </div>

          {errors.items && <FieldError message={errors.items} />}

          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {items.map((line, idx) => (
              <div
                key={idx}
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: '10px',
                  padding: '10px',
                  borderRadius: '10px',
                  background: 'var(--surface-raised)',
                  border: '1px solid var(--border-soft)',
                }}
              >
                {/* Product Select */}
                <div style={{ flex: 1.5 }}>
                  <select
                    value={line.productName}
                    onChange={(e) => handleItemChange(idx, 'productName', e.target.value)}
                    style={inputStyle}
                  >
                    <option value="">Select a product...</option>
                    {catalogProducts.map((p) => (
                      <option key={p.id} value={p.name}>
                        {lang === 'ar' && p.name_ar ? p.name_ar : p.name}
                      </option>
                    ))}
                  </select>
                  {errors[`item_${idx}`] && <FieldError message={errors[`item_${idx}`]} />}
                </div>

                {/* Quantity Input */}
                <div style={{ flex: 1 }}>
                  <input
                    type="number"
                    min="1"
                    placeholder="Quantity"
                    value={line.quantity}
                    onChange={(e) => handleItemChange(idx, 'quantity', e.target.value)}
                    style={inputStyle}
                  />
                  {errors[`qty_${idx}`] && <FieldError message={errors[`qty_${idx}`]} />}
                </div>

                {/* Value EGP (Optional) */}
                <div style={{ flex: 1 }}>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    placeholder="EGP (Optional)"
                    value={line.totalValueEgp}
                    onChange={(e) => handleItemChange(idx, 'totalValueEgp', e.target.value)}
                    style={inputStyle}
                  />
                </div>

                {/* Remove Line Button */}
                {items.length > 1 && (
                  <button
                    type="button"
                    onClick={() => handleRemoveLine(idx)}
                    style={{
                      padding: '9px',
                      borderRadius: '8px',
                      border: 'none',
                      background: 'rgba(239, 68, 68, 0.1)',
                      color: '#ef4444',
                      cursor: 'pointer',
                      display: 'grid',
                      placeItems: 'center',
                    }}
                    title={t('common.delete')}
                  >
                    <Trash2 size={16} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Optional Notes */}
        <label style={labelStyle}>
          {t('sellOut.drawer.notes')}
          <textarea
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={t('sellOut.drawer.notesPlaceholder')}
            style={{ ...inputStyle, resize: 'vertical' }}
          />
        </label>
      </div>
    </StandardModal>
  )
}
