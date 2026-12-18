import { useState, useMemo, useEffect, useRef } from 'react'
import { Check, Search, ChevronDown, Building2, Package, ClipboardCheck, AlertTriangle } from 'lucide-react'
import { Button } from './Button'
import { Avatar } from './Avatar'
import { FieldError } from './FieldError'
import { CreatableRegionCombobox } from './CreatableRegionCombobox'
import { StandardModal } from './Modal'
import { emitDataChanged, showErrorToast } from '@/lib/feedback/mutation-feedback'
import { crmService } from '@/lib/crm/crm-service'
import { productService, type ProductCategoryItem, type ProductItem } from '@/lib/products/product-service'
import { inventoryClient, warehouseClient, type WarehouseItem } from '@/lib/inventory/inventory-service'
import { useT } from '@/lib/i18n'
import { EGYPT_REGIONS } from '@/data/regions'
import {
  computeStockVariance,
  extractStockCountBatches,
  resolveSystemBookQuantity,
  type StockCountBatchOption,
} from './stock-count-helpers'

import {
  getSafeInitials,
  resolveInitialRep,
  getRepSelectorState,
  type RepOption,
} from './record-form-rep'

export type { RepOption }
export { getSafeInitials, resolveInitialRep }

export interface RecordFormDrawerProps {
  title: string
  isOpen?: boolean
  onClose: () => void
  onSave: (message?: string) => void
  role?: import('@/lib/auth/types').UserRole | string
  currentUser?: { id: string; name: string; role?: string } | null
  reps?: RepOption[]
  repsLoading?: boolean
  mode?: 'create' | 'edit'
  initialRepId?: string | null
}

export const ALL_MOCK_REPS: RepOption[] = []

export function RecordFormDrawer({
  title,
  isOpen = true,
  onClose,
  onSave,
  role = 'admin',
  currentUser,
  reps,
  repsLoading = false,
  mode = 'create',
  initialRepId = null,
}: RecordFormDrawerProps) {
  const { t, lang } = useT()
  // Common states
  const isDoctor = title === 'Add doctor'
  const isProduct = title === 'Add product'
  const isPharmacy = title === 'Add pharmacy'
  const isStockCount = title === 'Stock count'

  // Pharmacy Form State
  const [pharmacyName, setPharmacyName] = useState('')
  const [pharmacyNameAr, setPharmacyNameAr] = useState('')
  const [pharmacyType, setPharmacyType] = useState('Community Pharmacy')
  const [pharmacyRegion, setPharmacyRegion] = useState(EGYPT_REGIONS[0]?.name_en || 'North region')
  const [pharmacyAddress, setPharmacyAddress] = useState('')
  const [pharmacyPhone, setPharmacyPhone] = useState('')

  // Stock Count Form State
  const [availableProducts, setAvailableProducts] = useState<ProductItem[]>([])
  const [availableWarehouses, setAvailableWarehouses] = useState<WarehouseItem[]>([])
  const [scRefsLoading, setScRefsLoading] = useState(false)
  const [scRefsError, setScRefsError] = useState<string | null>(null)
  const [scProduct, setScProduct] = useState('')
  const [scWarehouse, setScWarehouse] = useState('')

  const [derivedBatches, setDerivedBatches] = useState<StockCountBatchOption[]>([])
  const [scBatchesLoading, setScBatchesLoading] = useState(false)
  const [scBatchesError, setScBatchesError] = useState<string | null>(null)
  const [scBatch, setScBatch] = useState('')
  const scSystemQty = useMemo(
    () => resolveSystemBookQuantity(derivedBatches, scBatch),
    [derivedBatches, scBatch],
  )
  const [scCountedQty, setScCountedQty] = useState<string>('0')
  const scVarianceState = useMemo(
    () => computeStockVariance(scCountedQty, scSystemQty),
    [scCountedQty, scSystemQty],
  )

  const [scReason, setScReason] = useState('Routine Cycle Count')
  const [scNotes, setScNotes] = useState('')

  // Reps list setup
  const repsList = useMemo(() => {
    const list = [...(reps ?? ALL_MOCK_REPS)]
    if (
      currentUser &&
      role === 'rep' &&
      !list.some((r) => r.id === currentUser.id || r.name.toLowerCase() === currentUser.name.toLowerCase())
    ) {
      list.unshift({ id: currentUser.id, name: currentUser.name, region: 'Assigned region' })
    }
    return list
  }, [reps, currentUser, role])

  // Doctor Form State
  const initialRep = useMemo(
    () => resolveInitialRep({ repsList, role, currentUser, mode, initialRepId }),
    [repsList, role, currentUser, mode, initialRepId]
  )

  const [docName, setDocName] = useState('')
  const [docSpecialty, setDocSpecialty] = useState('Cardiology')
  const [docRegion, setDocRegion] = useState('North region')
  const [docPhone, setDocPhone] = useState('')
  const [docClassification, setDocClassification] = useState('Class A')
  const [selectedRep, setSelectedRep] = useState<RepOption | null>(initialRep)
  const [repDropdownOpen, setRepDropdownOpen] = useState(false)
  const [repSearchQuery, setRepSearchQuery] = useState('')
  const repDropdownRef = useRef<HTMLDivElement>(null)

  // Product Form State
  const [prodName, setProdName] = useState('')
  const [prodNameAr, setProdNameAr] = useState('')
  const [prodCategory, setProdCategory] = useState('Cardiovascular')
  const [prodStandardPack, setProdStandardPack] = useState('30 tablets / box')
  const [prodPrice, setProdPrice] = useState('')
  const [priceTouched, setPriceTouched] = useState(false)
  const [priceError, setPriceError] = useState<string | null>(null)
  const [genericError, setGenericError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [dbCategories, setDbCategories] = useState<ProductCategoryItem[]>([])

  useEffect(() => {
    if (isProduct) {
      productService.fetchCategories({ activeOnly: true })
        .then((cats) => {
          setDbCategories(cats)
          if (cats.length > 0 && prodCategory === 'Cardiovascular' && !cats.some((c) => c.name === 'Cardiovascular')) {
            setProdCategory(cats[0].name)
          }
        })
        .catch((e) => console.warn('Could not load categories:', e))
    }
  }, [isProduct])

  // Load real products and authorized warehouses for Stock Count
  useEffect(() => {
    if (!isOpen || !isStockCount) return
    let active = true
    setScRefsLoading(true)
    setScRefsError(null)
    Promise.all([
      productService.fetchProducts({ activeOnly: true, pageSize: 100 }),
      warehouseClient.list({ activeOnly: true, pageSize: 100 }),
    ])
      .then(([prodRes, whRes]) => {
        if (!active) return
        setAvailableProducts(prodRes.items || [])
        setAvailableWarehouses(whRes.items || [])
      })
      .catch((err) => {
        if (!active) return
        const msg = err instanceof Error ? err.message : 'Failed to load products or warehouses'
        setScRefsError(msg)
        setAvailableProducts([])
        setAvailableWarehouses([])
      })
      .finally(() => {
        if (active) setScRefsLoading(false)
      })
    return () => {
      active = false
    }
  }, [isOpen, isStockCount])

  // Load batches and system book quantities for the selected product + warehouse
  useEffect(() => {
    if (!isOpen || !isStockCount || !scProduct || !scWarehouse) {
      setDerivedBatches([])
      setScBatchesError(null)
      setScBatchesLoading(false)
      return
    }
    let active = true
    setScBatchesLoading(true)
    setScBatchesError(null)
    inventoryClient
      .listBalances({ productId: scProduct, warehouseId: scWarehouse, pageSize: 100 })
      .then((res) => {
        if (!active) return
        setDerivedBatches(extractStockCountBatches(res.items || [], scProduct, scWarehouse))
      })
      .catch((err) => {
        if (!active) return
        const msg = err instanceof Error ? err.message : 'Failed to load batches'
        setScBatchesError(msg)
        setDerivedBatches([])
      })
      .finally(() => {
        if (active) setScBatchesLoading(false)
      })
    return () => {
      active = false
    }
  }, [isOpen, isStockCount, scProduct, scWarehouse])

  useEffect(() => {
    if (role === 'rep') {
      setSelectedRep(initialRep)
      return
    }
    if (mode === 'edit') {
      setSelectedRep(initialRep)
      return
    }
    setSelectedRep((prev) => {
      if (!prev) return null
      return repsList.find((r) => r.id === prev.id) ?? null
    })
  }, [role, mode, initialRep, repsList])

  // Close rep dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (repDropdownRef.current && !repDropdownRef.current.contains(e.target as Node)) {
        setRepDropdownOpen(false)
      }
    }
    if (repDropdownOpen) {
      document.addEventListener('mousedown', handleClickOutside)
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [repDropdownOpen])

  if (!isOpen) return null

  const filteredReps = repsList.filter((r) =>
    r.name.toLowerCase().includes(repSearchQuery.toLowerCase()) ||
    (r.region && r.region.toLowerCase().includes(repSearchQuery.toLowerCase()))
  )

  const getInitials = (name?: string | null) => getSafeInitials(name)

  const renderRepSelector = (autoAssignTitle: string) => {
    if (role === 'rep') {
      if (!selectedRep) {
        return (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              padding: '8px 12px',
              borderRadius: '8px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface-raised)',
              fontSize: '13px',
              color: 'var(--muted-text)',
            }}
          >
            {lang === 'ar' ? 'لا يوجد مندوب معيّن' : 'No rep assigned'}
          </div>
        )
      }
      return (
        <div
          title={autoAssignTitle}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-soft)',
            background: 'var(--surface-raised)',
            opacity: 0.85,
            cursor: 'not-allowed',
          }}
        >
          <Avatar initials={getInitials(selectedRep?.name)} size="sm" />
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {selectedRep.name}
            </span>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
              {t('salesOrders.autoAssignedYou')}
            </span>
          </div>
        </div>
      )
    }

    const repState = getRepSelectorState({
      selectedRep,
      repsList,
      repsLoading,
      mode,
      initialRepId,
      lang: lang === 'ar' ? 'ar' : 'en',
    })

    return (
      <div>
        <button
          type="button"
          disabled={repState.disabled}
          onClick={() => setRepDropdownOpen((prev) => !prev)}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            width: '100%',
            padding: '8px 12px',
            borderRadius: '8px',
            border: '1px solid var(--border-soft)',
            background: 'var(--surface)',
            cursor: repState.disabled ? 'not-allowed' : 'pointer',
            opacity: repState.disabled ? 0.7 : 1,
            textAlign: 'start',
          }}
        >
          {selectedRep ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Avatar initials={repState.initials} size="sm" />
              <div>
                <span style={{ display: 'block', fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
                  {selectedRep.name}
                </span>
                {selectedRep.region && (
                  <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                    {selectedRep.region}
                  </span>
                )}
              </div>
            </div>
          ) : (
            <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
              {repState.displayLabel}
            </span>
          )}
          <ChevronDown style={{ width: '16px', height: '16px', color: 'var(--muted-text)' }} />
        </button>

        {repDropdownOpen && !repsLoading && repsList.length > 0 && (
          <div
            className="panel"
            style={{
              position: 'absolute',
              top: 'calc(100% + 4px)',
              left: 0,
              right: 0,
              zIndex: 40,
              padding: '8px',
              boxShadow: 'var(--shadow-raised)',
              borderRadius: '12px',
              maxHeight: '260px',
              display: 'flex',
              flexDirection: 'column',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                padding: '6px 8px',
                borderBottom: '1px solid var(--border-soft)',
                marginBottom: '6px',
              }}
            >
              <Search style={{ width: '14px', height: '14px', color: 'var(--muted-text)' }} />
              <input
                type="text"
                placeholder="Search reps by name..."
                value={repSearchQuery}
                onChange={(e) => setRepSearchQuery(e.target.value)}
                style={{
                  border: 'none',
                  outline: 'none',
                  width: '100%',
                  fontSize: '13px',
                  background: 'transparent',
                  color: 'var(--heading-text)',
                }}
                autoFocus
              />
            </div>
            <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px' }}>
              {selectedRep && (
                <button
                  type="button"
                  onClick={() => {
                    setSelectedRep(null)
                    setRepDropdownOpen(false)
                    setRepSearchQuery('')
                  }}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    padding: '6px 10px',
                    borderRadius: '8px',
                    border: 'none',
                    background: 'transparent',
                    cursor: 'pointer',
                    textAlign: 'start',
                    fontSize: '12px',
                    color: 'var(--muted-text)',
                  }}
                >
                  {lang === 'ar' ? 'بدون مندوب' : 'Clear selection (no rep)'}
                </button>
              )}
              {filteredReps.length > 0 ? (
                filteredReps.map((r) => {
                  const isSelected = selectedRep?.id === r.id
                  return (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => {
                        setSelectedRep(r)
                        setRepDropdownOpen(false)
                        setRepSearchQuery('')
                      }}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '10px',
                        padding: '8px 10px',
                        borderRadius: '8px',
                        border: 'none',
                        background: isSelected ? 'var(--surface-raised)' : 'transparent',
                        cursor: 'pointer',
                        textAlign: 'start',
                        width: '100%',
                      }}
                    >
                      <Avatar initials={getInitials(r.name)} size="sm" />
                      <div style={{ flex: 1 }}>
                        <span style={{ display: 'block', fontSize: '13px', fontWeight: isSelected ? 600 : 400, color: 'var(--heading-text)' }}>
                          {r.name}
                        </span>
                        {r.region && (
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                            {r.region}
                          </span>
                        )}
                      </div>
                      {isSelected && <Check style={{ width: '14px', height: '14px', color: 'var(--ocean)' }} />}
                    </button>
                  )
                })
              ) : (
                <div style={{ padding: '8px', fontSize: '12px', color: 'var(--muted-text)', textAlign: 'center' }}>
                  No matching reps found
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    )
  }

  const validatePrice = (val: string): boolean => {
    if (val.trim() === '') {
      setPriceError('Price is required')
      return false
    }
    const num = Number(val)
    if (isNaN(num) || num < 0) {
      setPriceError('Price must be a valid number (0 or greater)')
      return false
    }
    setPriceError(null)
    return true
  }

  const handleSave = async () => {
    if (saving) return
    setGenericError(null)
    setSaving(true)
    try {
      await handleSaveInner()
    } finally {
      setSaving(false)
    }
  }

  const handleSaveInner = async () => {

    if (isDoctor) {
      if (!docName.trim()) {
        setGenericError('Doctor name is required')
        return
      }

      if (!docClassification || !docClassification.trim()) {
        setGenericError('Classification is required')
        return
      }

      const repToSave = role === 'rep' && currentUser ? initialRep : selectedRep
      const newCustomer = {
        id: `c-${Date.now()}`,
        name: docName.trim(),
        meta: `${docSpecialty} · ${docRegion} · ${docClassification}`,
        status: 'Active',
        specialty: docSpecialty,
        classification: docClassification,
        region: docRegion,
        repName: repToSave?.name,
        rep_id: repToSave?.id,
        phone: docPhone.trim() || undefined,
        clientCategory: 'hcp' as const,
        hcpType: docSpecialty === 'Pharmacy' ? ('pharmacist' as const) : ('doctor' as const),
        relationshipStatus: 'Regular',
      }

      try {
        await crmService.createHcp({
          full_name: docName.trim(),
          classification: docClassification as any,
          region: docRegion,
          phone: docPhone.trim() || undefined,
        })
      } catch (err) {
        const msg = showErrorToast(err, 'Failed to add doctor')
        setGenericError(msg)
        return
      }

      emitDataChanged('clients', 'dashboard')
      onSave(`Doctor ${newCustomer.name} added successfully`)
      return
    }

    if (isProduct) {
      if (!prodName.trim()) {
        setGenericError('Product name is required')
        return
      }

      setPriceTouched(true)
      if (!validatePrice(prodPrice)) {
        return
      }

      try {
        const autoCode = `PRD-${Date.now().toString().slice(-4)}`
        const matchedCategory = dbCategories.find(
          (c) => c.name.toLowerCase() === prodCategory.toLowerCase() || c.id === prodCategory
        )
        const resolvedNameAr = prodNameAr.trim() || prodName.trim()
        await productService.createProduct({
          code: autoCode,
          name: prodName.trim(),
          name_ar: resolvedNameAr,
          category_id: matchedCategory?.id,
          standard_pack: prodStandardPack.trim() || 'Standard pack',
          price: Number(prodPrice),
        })

        onSave(`Product ${prodName.trim()} added successfully`)
      } catch (err: any) {
        setGenericError(err?.message || 'Failed to add product')
      }
      return
    }

    if (isPharmacy) {
      if (!pharmacyName.trim()) {
        setGenericError(lang === 'ar' ? 'اسم الصيدلية / المؤسسة مطلوب' : 'Pharmacy name is required')
        return
      }

      const repToSave = role === 'rep' && currentUser ? initialRep : selectedRep
      const newPharmacy = {
        id: `c-${Date.now()}`,
        name: pharmacyName.trim(),
        name_ar: pharmacyNameAr.trim() || undefined,
        meta: `${pharmacyType} · ${pharmacyRegion}`,
        status: 'Active',
        clientCategory: 'hco' as const,
        hcoType: 'pharmacy' as const,
        type: 'pharmacy' as const,
        specialty: 'Pharmacy',
        region: pharmacyRegion,
        address: pharmacyAddress.trim() || undefined,
        phone: pharmacyPhone.trim() || undefined,
        repName: repToSave?.name,
        rep_id: repToSave?.id,
        relationshipStatus: 'Regular',
      }

      try {
        await crmService.createHco({
          name: pharmacyName.trim(),
          name_ar: pharmacyNameAr.trim() || undefined,
          hco_type: 'pharmacy',
          region: pharmacyRegion,
          address: pharmacyAddress.trim() || undefined,
          phone: pharmacyPhone.trim() || undefined,
        })
      } catch (err) {
        const msg = showErrorToast(err, 'Failed to add pharmacy')
        setGenericError(msg)
        return
      }

      emitDataChanged('clients', 'dashboard')
      onSave(`Pharmacy ${newPharmacy.name} added successfully`)
      return
    }

    if (isStockCount) {
      if (!scProduct) {
        setGenericError(lang === 'ar' ? 'يرجى اختيار المنتج' : 'Please select a product.')
        return
      }
      if (!scWarehouse) {
        setGenericError(lang === 'ar' ? 'يرجى اختيار المخزن' : 'Please select a warehouse.')
        return
      }
      if (!scBatch) {
        setGenericError(lang === 'ar' ? 'يرجى اختيار التشغيلة' : 'Please select a batch.')
        return
      }
      if (!scVarianceState.valid) {
        setGenericError(lang === 'ar' ? 'يرجى إدخال كمية جرد صحيحة (0 أو أكثر)' : 'Please enter a valid physical counted quantity (0 or greater).')
        return
      }
      try {
        await inventoryClient.adjustStock({
          productId: scProduct,
          warehouseId: scWarehouse,
          batchId: scBatch,
          newQuantity: scVarianceState.countedQty,
          reason: scReason,
          notes: scNotes.trim() || undefined,
        })
        emitDataChanged('stock', 'warehouses', 'products', 'dashboard')
        onSave(lang === 'ar' ? 'تم تسجيل تسوية الجرد بنجاح' : 'Stock count adjustment recorded successfully')
      } catch (err) {
        const msg = showErrorToast(err, 'Failed to record stock count')
        setGenericError(msg)
      }
      return
    }

    // Default save for other forms
    onSave('Record saved successfully')
  }

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      closeDisabled={saving}
      kicker="NEW RECORD"
      title={title}
      size="md"
      error={genericError}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="button" onClick={handleSave} loading={saving} disabled={saving}>
            <Check data-icon="inline-start" /> Save record
          </Button>
        </>
      }
    >
        {/* 1. Add Doctor Form */}
        {isDoctor && (
          <div className="form-grid">
            <label>
              Doctor name *
              <input
                placeholder="Dr. Full Name"
                value={docName}
                onChange={(e) => setDocName(e.target.value)}
                autoFocus
              />
            </label>
            <label>
              Specialty
              <select value={docSpecialty} onChange={(e) => setDocSpecialty(e.target.value)}>
                <option>Cardiology</option>
                <option>Pediatrics</option>
                <option>General Medicine</option>
                <option>Gastroenterology</option>
                <option>Neurology</option>
                <option>Pharmacy</option>
              </select>
            </label>
            <label>
              Region
              <CreatableRegionCombobox
                value={docRegion}
                onChange={setDocRegion}
                testId="add-doctor-region-combobox"
              />
            </label>
            <label>
              Classification *
              <select value={docClassification} onChange={(e) => setDocClassification(e.target.value)}>
                <option>Class A</option>
                <option>Class B</option>
                <option>Class C</option>
              </select>
            </label>
            <label>
              Phone
              <input
                placeholder="+20 100 000 0000"
                value={docPhone}
                onChange={(e) => setDocPhone(e.target.value)}
              />
            </label>

            {/* Searchable Select for Assign Rep */}
            <div style={{ position: 'relative' }} ref={repDropdownRef}>
              <label style={{ display: 'block', marginBottom: '6px' }}>
                Assign rep (optional)
              </label>
              {renderRepSelector('A rep creating a doctor gets auto-assigned')}
            </div>

            <label className="full">
              Clinical notes
              <textarea placeholder="Specialties, target prescription volume, preferences..." />
            </label>
          </div>
        )}

        {/* 2. Add Product Form */}
        {isProduct && (
          <div className="form-grid">
            <label className="full">
              Product name *
              <input
                placeholder="e.g. Bevato"
                value={prodName}
                onChange={(e) => setProdName(e.target.value)}
                autoFocus
              />
            </label>
            <label className="full">
              Arabic name (optional)
              <input
                placeholder="مثال: بيفاتو (defaults to English name if empty)"
                value={prodNameAr}
                onChange={(e) => setProdNameAr(e.target.value)}
                dir="rtl"
              />
            </label>
            <label>
              Category
              <select value={prodCategory} onChange={(e) => setProdCategory(e.target.value)}>
                {dbCategories.length > 0 ? (
                  dbCategories.map((c) => (
                    <option key={c.id} value={c.name}>
                      {lang === 'ar' && c.name_ar ? c.name_ar : c.name}
                    </option>
                  ))
                ) : (
                  <>
                    <option>Cardiovascular</option>
                    <option>Neurology</option>
                    <option>Pediatrics</option>
                    <option>Gastroenterology</option>
                    <option>Pulmonology</option>
                    <option>Antibiotics</option>
                  </>
                )}
              </select>
            </label>
            <label>
              Standard pack
              <input
                placeholder="e.g. 30 tablets / box"
                value={prodStandardPack}
                onChange={(e) => setProdStandardPack(e.target.value)}
              />
            </label>

            {/* Required Price Field with EGP Prefix and Validation Message */}
            <div className="full">
              <label style={{ display: 'block', marginBottom: '6px' }}>
                Price (EGP) *
              </label>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  borderRadius: '8px',
                  border: `1px solid ${priceError ? 'var(--rose-text)' : 'var(--border-soft)'}`,
                  background: 'var(--surface)',
                  overflow: 'hidden',
                }}
              >
                <span
                  style={{
                    padding: '8px 12px',
                    background: 'var(--surface-raised)',
                    borderRight: '1px solid var(--border-soft)',
                    color: 'var(--muted-text)',
                    fontSize: '13px',
                    fontWeight: 700,
                  }}
                >
                  EGP
                </span>
                <input
                  type="number"
                  min="0"
                  step="any"
                  placeholder="0.00"
                  value={prodPrice}
                  onChange={(e) => {
                    setProdPrice(e.target.value)
                    if (priceTouched) validatePrice(e.target.value)
                  }}
                  onBlur={() => {
                    setPriceTouched(true)
                    validatePrice(prodPrice)
                  }}
                  style={{
                    border: 'none',
                    outline: 'none',
                    padding: '8px 12px',
                    flex: 1,
                    background: 'transparent',
                    color: 'var(--heading-text)',
                    fontSize: '14px',
                  }}
                />
              </div>
              {priceError && <FieldError message={priceError} />}
            </div>

            <label className="full">
              Formulation & dosage description
              <textarea placeholder="Clinical specs, active ingredient strength, storage instructions..." />
            </label>
          </div>
        )}

        {/* 3. Add Pharmacy (HCO) Form */}
        {isPharmacy && (
          <div className="form-grid">
            <label className="full">
              Pharmacy / Organization name (EN) *
              <input
                placeholder="e.g. Green Cross Pharmacy"
                value={pharmacyName}
                onChange={(e) => setPharmacyName(e.target.value)}
                autoFocus
              />
            </label>

            <label className="full">
              Pharmacy name (Arabic)
              <input
                placeholder="مثال: صيدلية جرين كروس"
                value={pharmacyNameAr}
                onChange={(e) => setPharmacyNameAr(e.target.value)}
                dir="rtl"
              />
            </label>

            <label>
              Organization Type
              <select value={pharmacyType} onChange={(e) => setPharmacyType(e.target.value)}>
                <option>Community Pharmacy</option>
                <option>Chain Pharmacy</option>
                <option>Hospital Pharmacy</option>
                <option>Poly-Clinic Pharmacy</option>
                <option>Medical Center</option>
              </select>
            </label>

            <label>
              Region
              <CreatableRegionCombobox
                value={pharmacyRegion}
                onChange={setPharmacyRegion}
                testId="add-pharmacy-region-combobox"
              />
            </label>

            <label>
              Phone
              <input
                placeholder="+20 100 000 0000"
                value={pharmacyPhone}
                onChange={(e) => setPharmacyPhone(e.target.value)}
              />
            </label>

            <label className="full">
              Commercial Address
              <input
                placeholder="Street address, building number, landmark..."
                value={pharmacyAddress}
                onChange={(e) => setPharmacyAddress(e.target.value)}
              />
            </label>

            {/* Rep selector for Pharmacy */}
            <div className="full" style={{ position: 'relative' }} ref={repDropdownRef}>
              <label style={{ display: 'block', marginBottom: '6px' }}>
                Account Representative (optional)
              </label>
              {renderRepSelector('Auto-assigned to your account')}
            </div>
          </div>
        )}

        {/* 4. Stock Count Audit Form */}
        {isStockCount && (
          <div className="form-grid">
            {scRefsError && (
              <div className="full">
                <FieldError message={scRefsError} />
              </div>
            )}
            <label>
              Product *
              <select
                data-testid="stock-count-product-select"
                value={scProduct}
                disabled={scRefsLoading}
                onChange={(e) => {
                  setScProduct(e.target.value)
                  setScBatch('')
                }}
              >
                <option value="">
                  {scRefsLoading
                    ? (lang === 'ar' ? 'جاري تحميل المنتجات...' : 'Loading products...')
                    : availableProducts.length === 0
                      ? (lang === 'ar' ? 'لا توجد منتجات نشطة' : 'No active products found')
                      : (lang === 'ar' ? 'اختر المنتج...' : 'Select product...')}
                </option>
                {availableProducts.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.code ? `${p.code} — ${p.name}` : p.name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Warehouse / Hub *
              <select
                data-testid="stock-count-warehouse-select"
                value={scWarehouse}
                disabled={scRefsLoading}
                onChange={(e) => {
                  setScWarehouse(e.target.value)
                  setScBatch('')
                }}
              >
                <option value="">
                  {scRefsLoading
                    ? (lang === 'ar' ? 'جاري تحميل المخازن...' : 'Loading warehouses...')
                    : availableWarehouses.length === 0
                      ? (lang === 'ar' ? 'لا توجد مخازن متاحة' : 'No authorized warehouses found')
                      : (lang === 'ar' ? 'اختر المخزن...' : 'Select warehouse...')}
                </option>
                {availableWarehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code ? `${w.code} — ${w.name}` : w.name}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Batch Number *
              <select
                data-testid="stock-count-batch-select"
                value={scBatch}
                disabled={!scProduct || !scWarehouse || scBatchesLoading}
                onChange={(e) => setScBatch(e.target.value)}
              >
                {!scProduct || !scWarehouse ? (
                  <option value="">{lang === 'ar' ? 'اختر المنتج والمخزن أولاً...' : 'Select product and warehouse first...'}</option>
                ) : scBatchesLoading ? (
                  <option value="">{lang === 'ar' ? 'جاري تحميل التشغيلات...' : 'Loading batches...'}</option>
                ) : scBatchesError ? (
                  <option value="">{scBatchesError}</option>
                ) : derivedBatches.length > 0 ? (
                  <>
                    <option value="">{lang === 'ar' ? 'اختر التشغيلة...' : 'Select batch...'}</option>
                    {derivedBatches.map((b) => (
                      <option key={b.batchId} value={b.batchId}>
                        {b.batchNumber} (Exp: {b.expiryDate || '—'} · Current: {b.quantity} units)
                      </option>
                    ))}
                  </>
                ) : (
                  <option value="">No active batches found</option>
                )}
              </select>
            </label>

            <label>
              Audit Reason
              <select value={scReason} onChange={(e) => setScReason(e.target.value)}>
                <option>Routine Cycle Count</option>
                <option>Monthly Inventory Audit</option>
                <option>Discrepancy Investigation</option>
                <option>Damaged Goods Write-off</option>
              </select>
            </label>

            {/* System Quantity vs Counted Quantity */}
            <div style={{ display: 'flex', gap: '12px', gridColumn: 'span 2' }}>
              <div style={{ flex: 1, padding: '12px 14px', borderRadius: '10px', background: 'var(--surface-raised)', border: '1px solid var(--border-soft)' }}>
                <span style={{ fontSize: '11px', textTransform: 'uppercase', color: 'var(--muted-text)', fontWeight: 700, display: 'block' }}>
                  System Book Quantity
                </span>
                <span style={{ fontSize: '20px', fontWeight: 800, color: 'var(--heading-text)' }}>
                  {scSystemQty.toLocaleString()} <span style={{ fontSize: '12px', fontWeight: 500 }}>units</span>
                </span>
              </div>

              <div style={{ flex: 1 }}>
                <label style={{ display: 'block', marginBottom: '4px', fontSize: '12px', fontWeight: 600 }}>
                  Physical Counted Quantity *
                </label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={scCountedQty}
                  onChange={(e) => setScCountedQty(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '10px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface)',
                    fontSize: '16px',
                    fontWeight: 700,
                    color: 'var(--heading-text)',
                  }}
                />
              </div>
            </div>

            {/* Live Variance Calculation Badge */}
            <div className="full" style={{ padding: '10px 14px', borderRadius: '8px', background: scVarianceState.variance === 0 ? 'var(--green-bg, rgba(16, 185, 129, 0.1))' : 'var(--amber-bg, rgba(245, 158, 11, 0.1))', border: `1px solid ${scVarianceState.variance === 0 ? 'var(--green, rgba(16, 185, 129, 0.25))' : 'var(--amber, rgba(245, 158, 11, 0.25))'}`, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: scVarianceState.variance === 0 ? 'var(--green-text, #059669)' : 'var(--amber-text, #d97706)' }}>
                {!scVarianceState.valid
                  ? 'Enter a valid physical quantity (0 or greater)'
                  : scVarianceState.variance === 0
                    ? 'Counts Match: No variance adjustment needed'
                    : `Discrepancy: ${scVarianceState.variance > 0 ? '+' : ''}${scVarianceState.variance} units adjustment will be applied`}
              </span>
              <span style={{ fontSize: '13px', fontWeight: 800, color: scVarianceState.variance === 0 ? 'var(--green-text, #059669)' : 'var(--amber-text, #d97706)' }}>
                Variance: {scVarianceState.variance > 0 ? '+' : ''}{scVarianceState.variance}
              </span>
            </div>

            <label className="full">
              Audit Notes & Findings
              <textarea
                placeholder="Document cause of any discrepancy, package condition, inspector notes..."
                value={scNotes}
                onChange={(e) => setScNotes(e.target.value)}
                rows={2}
              />
            </label>
          </div>
        )}

        {/* 5. Fallback for any other drawer types */}
        {!isDoctor && !isProduct && !isPharmacy && !isStockCount && (
          <div className="form-grid">
            <label>
              Name
              <input placeholder="Enter a name" />
            </label>
            <label>
              Region
              <select defaultValue="North">
                <option>North</option>
                <option>West</option>
                <option>Central</option>
              </select>
            </label>
            <label>
              Phone
              <input placeholder="+20 100 000 0000" />
            </label>
            <label className="full">
              Notes
              <textarea placeholder="Add context for your team..." />
            </label>
          </div>
        )}
    </StandardModal>
  )
}
