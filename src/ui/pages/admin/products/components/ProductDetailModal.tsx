'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import {
  Package,
  Edit3,
  Archive,
  Check,
  AlertCircle,
  RefreshCw,
  Layers,
  Search,
  Plus,
  ChevronDown,
} from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency, formatDate } from '@/lib/format'
import {
  productService,
  type ProductCategoryItem,
  type ProductDetailItem,
} from '@/lib/products/product-service'
import {
  inventoryClient,
  type StockBalanceItem,
} from '@/lib/inventory/inventory-service'
import {
  productToFormValues,
  validateProductForm,
  buildCreateProductPayload,
  buildUpdateProductPayload,
  type ProductFormValues,
} from '../product-catalog-helpers'

export interface ProductDetailModalProps {
  isOpen: boolean
  mode: 'view' | 'edit' | 'create'
  productId: string | null
  categories: ProductCategoryItem[]
  isAdmin: boolean
  canEditPrices: boolean
  onClose: () => void
  onSaved: (message: string) => void
}

const EMPTY_FORM: ProductFormValues = {
  code: '',
  name: '',
  name_ar: '',
  category_id: '',
  dosage_form: '',
  strength: '',
  standard_pack: '',
  price: '0',
  is_active: true,
}

export function ProductDetailModal({
  isOpen,
  mode: initialMode,
  productId,
  categories,
  isAdmin,
  canEditPrices,
  onClose,
  onSaved,
}: ProductDetailModalProps) {
  const { lang } = useT()
  const [mode, setMode] = useState<'view' | 'edit' | 'create'>(initialMode)
  const [detail, setDetail] = useState<ProductDetailItem | null>(null)
  const [addedCategories, setAddedCategories] = useState<ProductCategoryItem[]>([])
  const [categoryOpen, setCategoryOpen] = useState(false)
  const [categorySearch, setCategorySearch] = useState('')
  const [creatingCategory, setCreatingCategory] = useState(false)
  const categoryBoxRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!categoryOpen) return
    const handlePointerDown = (e: MouseEvent) => {
      if (categoryBoxRef.current && !categoryBoxRef.current.contains(e.target as Node)) {
        setCategoryOpen(false)
      }
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setCategoryOpen(false)
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [categoryOpen])

  const localCategories = [
    ...categories,
    ...addedCategories.filter((a) => !categories.some((c) => c.id === a.id)),
  ]
  const [balances, setBalances] = useState<StockBalanceItem[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [form, setForm] = useState<ProductFormValues>(EMPTY_FORM)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [pkgName, setPkgName] = useState('')
  const [pkgFactor, setPkgFactor] = useState('1')
  const [pkgBaseUnit, setPkgBaseUnit] = useState('unit')
  const [pkgAdding, setPkgAdding] = useState(false)
  const [pkgError, setPkgError] = useState<string | null>(null)
  const [confirmArchive, setConfirmArchive] = useState(false)

  const loadDetails = useCallback(async (id: string) => {
    setLoading(true)
    setLoadError(null)
    try {
      const [prodDetail, balRes] = await Promise.all([
        productService.fetchProduct(id),
        inventoryClient.listBalances({ productId: id, pageSize: 100 }),
      ])
      setDetail(prodDetail)
      setBalances(balRes.items || [])
      setForm(productToFormValues(prodDetail))
    } catch (err: any) {
      setLoadError(err?.message || 'Failed to load product details')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    void (async () => {
      await Promise.resolve()
      if (cancelled) return
      setMode(initialMode)
      setFieldErrors({})
      setSubmitError(null)
      setConfirmArchive(false)
      setCategoryOpen(false)
      setCategorySearch('')
      if (initialMode === 'create') {
        setDetail(null)
        setBalances([])
        setForm(EMPTY_FORM)
        setLoadError(null)
      } else if (productId) {
        await loadDetails(productId)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, initialMode, productId, loadDetails])

  if (!isOpen) return null

  const handleSave = async () => {
    const errs = validateProductForm(form, mode === 'create' ? 'create' : 'edit')
    setFieldErrors(errs)
    setSubmitError(null)
    if (Object.keys(errs).length > 0) return

    setSubmitting(true)
    try {
      if (mode === 'create') {
        const created = await productService.createProduct(buildCreateProductPayload(form))
        onSaved(
          lang === 'ar'
            ? `تمت إضافة المنتج ${created.name_ar || created.name} بنجاح`
            : `Product ${created.name} created successfully`
        )
        onClose()
        return
      }

      if (!detail) return
      const { metadataUpdates, priceChanged, nextPrice } = buildUpdateProductPayload(detail, form)
      if (isAdmin && Object.keys(metadataUpdates).length > 0) {
        await productService.updateProduct(detail.id, metadataUpdates)
      }
      if (canEditPrices && priceChanged) {
        await productService.updateProductPrice(detail.id, { price: nextPrice })
      }

      onSaved(
        lang === 'ar'
          ? `تم تحديث بيانات ${form.name_ar || form.name} بنجاح`
          : `Product ${form.name} updated successfully`
      )
      onClose()
    } catch (err: any) {
      setSubmitError(err?.message || 'Failed to save product')
    } finally {
      setSubmitting(false)
    }
  }

  const handleArchive = async () => {
    if (!detail || !isAdmin) return
    setSubmitting(true)
    setSubmitError(null)
    try {
      await productService.archiveProduct(detail.id)
      onSaved(
        lang === 'ar'
          ? `تمت أرشفة المنتج ${detail.name_ar || detail.name}`
          : `Product ${detail.name} archived`
      )
      onClose()
    } catch (err: any) {
      setSubmitError(err?.message || 'Failed to archive product')
    } finally {
      setSubmitting(false)
    }
  }

  const inputStyle: React.CSSProperties = {
    width: '100%',
    padding: '8px 12px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft)',
    background: 'var(--surface)',
    color: 'var(--heading-text)',
    fontSize: '13px',
  }

  const labelStyle: React.CSSProperties = {
    display: 'block',
    fontSize: '12px',
    fontWeight: 600,
    color: 'var(--muted-text)',
    marginBottom: '4px',
  }

  const title =
    mode === 'create'
      ? lang === 'ar'
        ? 'إضافة منتج جديد'
        : 'Add Product'
      : detail
      ? `${detail.code} · ${lang === 'ar' && detail.name_ar ? detail.name_ar : detail.name}`
      : lang === 'ar'
      ? 'تفاصيل المنتج'
      : 'Product Details'

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      kicker={lang === 'ar' ? 'كتالوج المنتجات' : 'Product Catalog'}
      title={title}
      size="lg"
      closeDisabled={submitting}
      error={submitError || loadError}
      footer={
        <>
          {mode === 'view' ? (
            <>
              {isAdmin && detail?.is_active && !confirmArchive && (
                <Button
                  variant="secondary"
                  type="button"
                  onClick={() => setConfirmArchive(true)}
                  disabled={submitting || loading}
                >
                  <Archive size={14} data-icon="inline-start" />
                  {lang === 'ar' ? 'أرشفة / تعطيل' : 'Archive / Deactivate'}
                </Button>
              )}
              {(isAdmin || canEditPrices) && detail && (
                <Button
                  variant="primary"
                  type="button"
                  onClick={() => setMode('edit')}
                  disabled={loading}
                >
                  <Edit3 size={14} data-icon="inline-start" />
                  {lang === 'ar' ? 'تعديل المنتج' : 'Edit Product'}
                </Button>
              )}
              <Button variant="secondary" type="button" onClick={onClose}>
                {lang === 'ar' ? 'إغلاق' : 'Close'}
              </Button>
            </>
          ) : (
            <>
              <Button
                variant="secondary"
                type="button"
                onClick={() => {
                  if (mode === 'edit' && detail) {
                    setForm(productToFormValues(detail))
                    setFieldErrors({})
                    setSubmitError(null)
                    setMode('view')
                  } else {
                    onClose()
                  }
                }}
                disabled={submitting}
              >
                {lang === 'ar' ? 'إلغاء' : 'Cancel'}
              </Button>
              <Button variant="primary" type="button" onClick={handleSave} disabled={submitting}>
                <Check size={14} data-icon="inline-start" />
                {mode === 'create'
                  ? lang === 'ar'
                    ? 'إنشاء المنتج'
                    : 'Create Product'
                  : lang === 'ar'
                  ? 'حفظ التعديلات'
                  : 'Save Changes'}
              </Button>
            </>
          )}
        </>
      }
    >
      {loading ? (
        <div style={{ padding: '36px 0', textAlign: 'center', color: 'var(--muted-text)' }}>
          <RefreshCw size={22} style={{ margin: '0 auto 10px', animation: 'spin 1s linear infinite' }} />
          <span>{lang === 'ar' ? 'جاري تحميل بيانات المنتج...' : 'Loading product details...'}</span>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {confirmArchive && detail && (
            <div
              role="alert"
              style={{
                padding: '12px 14px',
                borderRadius: '10px',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                background: 'rgba(239, 68, 68, 0.08)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '10px',
                flexWrap: 'wrap',
              }}
            >
              <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--rose-text, #ef4444)' }}>
                {lang === 'ar'
                  ? `تأكيد أرشفة المنتج "${detail.name_ar || detail.name}"؟ لن يتم حذفه من السجلات التاريخية.`
                  : `Archive "${detail.name}"? Historical invoices, batches, and movements remain preserved.`}
              </span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <Button variant="secondary" type="button" onClick={() => setConfirmArchive(false)} disabled={submitting}>
                  {lang === 'ar' ? 'تراجع' : 'Cancel'}
                </Button>
                <Button variant="primary" type="button" onClick={handleArchive} disabled={submitting}>
                  {lang === 'ar' ? 'تأكيد الأرشفة' : 'Confirm Archive'}
                </Button>
              </div>
            </div>
          )}

          {mode === 'view' && detail ? (
            <>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '12px 14px',
                  borderRadius: '10px',
                  background: 'var(--surface-raised)',
                  border: '1px solid var(--border-soft)',
                  flexWrap: 'wrap',
                  gap: '10px',
                }}
              >
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Package size={16} />
                    <strong style={{ fontSize: '16px', color: 'var(--heading-text)' }}>{detail.name}</strong>
                    <StatusPill status={detail.is_active ? 'Active' : 'Archived'} />
                  </div>
                  {detail.name_ar && (
                    <div dir="rtl" style={{ fontSize: '13px', color: 'var(--muted-text)', marginTop: '2px' }}>
                      {detail.name_ar}
                    </div>
                  )}
                </div>
                <strong style={{ fontSize: '16px', color: 'var(--heading-text)' }}>
                  {formatCurrency(detail.current_price)}
                </strong>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '10px' }}>
                <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}>
                  <span style={labelStyle}>{lang === 'ar' ? 'الكود (SKU)' : 'SKU / Code'}</span>
                  <strong style={{ fontSize: '13px' }}>{detail.code}</strong>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}>
                  <span style={labelStyle}>{lang === 'ar' ? 'الفئة' : 'Category'}</span>
                  <strong style={{ fontSize: '13px' }}>{detail.category_name || '—'}</strong>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}>
                  <span style={labelStyle}>{lang === 'ar' ? 'الشكل الصيدلاني' : 'Dosage Form'}</span>
                  <strong style={{ fontSize: '13px' }}>{detail.dosage_form || '—'}</strong>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}>
                  <span style={labelStyle}>{lang === 'ar' ? 'التركيز' : 'Strength'}</span>
                  <strong style={{ fontSize: '13px' }}>{detail.strength || '—'}</strong>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--border-soft)' }}>
                  <span style={labelStyle}>{lang === 'ar' ? 'العبوة القياسية' : 'Standard Pack'}</span>
                  <strong style={{ fontSize: '13px' }}>{detail.standard_pack || '—'}</strong>
                </div>
              </div>
            </>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
              {mode === 'create' && (
                <div>
                  <label style={labelStyle}>{lang === 'ar' ? 'كود المنتج (SKU) *' : 'SKU / Code *'}</label>
                  <input
                    type="text"
                    value={form.code}
                    onChange={(e) => setForm({ ...form, code: e.target.value })}
                    placeholder="e.g. PRD-1001"
                    disabled={submitting}
                    style={inputStyle}
                  />
                  {fieldErrors.code && <FieldError message={fieldErrors.code} />}
                </div>
              )}

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'الاسم بالإنجليزية *' : 'English Name *'}</label>
                <input
                  type="text"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  style={inputStyle}
                />
                {fieldErrors.name && <FieldError message={fieldErrors.name} />}
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'الاسم بالعربية *' : 'Arabic Name *'}</label>
                <input
                  type="text"
                  dir="rtl"
                  value={form.name_ar}
                  onChange={(e) => setForm({ ...form, name_ar: e.target.value })}
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  style={inputStyle}
                />
                {fieldErrors.name_ar && <FieldError message={fieldErrors.name_ar} />}
              </div>

              <div ref={categoryBoxRef} style={{ position: 'relative' }}>
                <label style={labelStyle}>{lang === 'ar' ? 'الفئة' : 'Category'}</label>
                <button
                  type="button"
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  onClick={() => {
                    setCategoryOpen((prev) => !prev)
                    setCategorySearch('')
                  }}
                  style={{
                    ...inputStyle,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    textAlign: 'left',
                    cursor: submitting || (mode === 'edit' && !isAdmin) ? 'not-allowed' : 'pointer',
                  }}
                >
                  <span style={{ color: form.category_id ? 'var(--heading-text)' : 'var(--muted-text)' }}>
                    {(() => {
                      const sel = localCategories.find((c) => c.id === form.category_id)
                      if (!sel) return lang === 'ar' ? '— بدون فئة —' : '— Select or add category —'
                      return lang === 'ar' && sel.name_ar ? sel.name_ar : sel.name
                    })()}
                  </span>
                  <ChevronDown size={14} style={{ color: 'var(--muted-text)', flexShrink: 0 }} />
                </button>

                {categoryOpen && !(submitting || (mode === 'edit' && !isAdmin)) && (
                  <div
                    style={{
                      position: 'absolute',
                      top: '100%',
                      left: 0,
                      right: 0,
                      marginTop: '6px',
                      background: 'var(--surface, #ffffff)',
                      border: '1px solid var(--border-soft, #cbd5e1)',
                      borderRadius: '12px',
                      boxShadow: '0 10px 25px rgba(15, 23, 42, 0.12)',
                      padding: '8px',
                      zIndex: 50,
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '6px',
                    }}
                  >
                    <div ref={categoryBoxRef} style={{ position: 'relative' }}>
                      <Search
                        size={14}
                        style={{
                          position: 'absolute',
                          top: '50%',
                          insetInlineStart: '10px',
                          transform: 'translateY(-50%)',
                          color: 'var(--muted-text, #94a3b8)',
                        }}
                      />
                      <input
                        type="text"
                        autoFocus
                        value={categorySearch}
                        onChange={(e) => setCategorySearch(e.target.value)}
                        placeholder={lang === 'ar' ? 'ابحث أو أضف فئة...' : 'Search or add category...'}
                        style={{
                          ...inputStyle,
                          paddingInlineStart: '32px',
                          height: '36px',
                          fontSize: '13px',
                        }}
                      />
                    </div>

                    <div style={{ maxHeight: '160px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px' }}>
                      <button
                        type="button"
                        onClick={() => {
                          setForm({ ...form, category_id: '' })
                          setCategoryOpen(false)
                        }}
                        style={{
                          textAlign: 'left',
                          padding: '7px 10px',
                          borderRadius: '8px',
                          border: 'none',
                          background: !form.category_id ? 'rgba(37, 99, 235, 0.08)' : 'transparent',
                          color: 'var(--muted-text)',
                          fontSize: '12.5px',
                          cursor: 'pointer',
                        }}
                      >
                        {lang === 'ar' ? '— بدون فئة —' : '— Uncategorized —'}
                      </button>

                      {localCategories
                        .filter((c) => {
                          const q = categorySearch.trim().toLowerCase()
                          if (!q) return true
                          return c.name.toLowerCase().includes(q) || (c.name_ar || '').toLowerCase().includes(q)
                        })
                        .map((c) => (
                          <button
                            key={c.id}
                            type="button"
                            onClick={() => {
                              setForm({ ...form, category_id: c.id })
                              setCategoryOpen(false)
                            }}
                            style={{
                              textAlign: 'left',
                              padding: '7px 10px',
                              borderRadius: '8px',
                              border: 'none',
                              background: form.category_id === c.id ? 'rgba(37, 99, 235, 0.1)' : 'transparent',
                              color: 'var(--heading-text)',
                              fontWeight: form.category_id === c.id ? 600 : 400,
                              fontSize: '13px',
                              cursor: 'pointer',
                            }}
                          >
                            {lang === 'ar' && c.name_ar ? c.name_ar : c.name}
                          </button>
                        ))}
                    </div>

                    {isAdmin &&
                      categorySearch.trim().length > 0 &&
                      !localCategories.some(
                        (c) => c.name.trim().toLowerCase() === categorySearch.trim().toLowerCase(),
                      ) && (
                        <button
                          type="button"
                          disabled={creatingCategory}
                          onClick={async () => {
                            const newName = categorySearch.trim()
                            if (!newName || creatingCategory) return
                            setCreatingCategory(true)
                            try {
                              const created = await productService.createCategory({ name: newName })
                              setAddedCategories((prev) => [...prev, created])
                              setForm({ ...form, category_id: created.id })
                              setCategoryOpen(false)
                              setCategorySearch('')
                            } catch (err: any) {
                              setSubmitError(err?.message || 'Failed to create category')
                            } finally {
                              setCreatingCategory(false)
                            }
                          }}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '6px',
                            width: '100%',
                            padding: '8px 10px',
                            borderRadius: '8px',
                            border: '1.5px dashed #3b82f6',
                            background: 'rgba(59, 130, 246, 0.04)',
                            color: '#2563eb',
                            fontWeight: 600,
                            fontSize: '13px',
                            cursor: creatingCategory ? 'wait' : 'pointer',
                          }}
                        >
                          <Plus size={14} />
                          <span>
                            {creatingCategory
                              ? (lang === 'ar' ? 'جاري الإضافة...' : 'Adding...')
                              : `+ Add "${categorySearch.trim()}"`}
                          </span>
                        </button>
                      )}
                  </div>
                )}
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'الشكل الصيدلاني' : 'Dosage Form'}</label>
                <input
                  type="text"
                  value={form.dosage_form}
                  onChange={(e) => setForm({ ...form, dosage_form: e.target.value })}
                  placeholder="tablet, capsule, syrup..."
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'التركيز' : 'Strength'}</label>
                <input
                  type="text"
                  value={form.strength}
                  onChange={(e) => setForm({ ...form, strength: e.target.value })}
                  placeholder="e.g. 500mg"
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'العبوة القياسية' : 'Standard Pack'}</label>
                <input
                  type="text"
                  value={form.standard_pack}
                  onChange={(e) => setForm({ ...form, standard_pack: e.target.value })}
                  placeholder="e.g. 30 tablets / box"
                  disabled={submitting || (mode === 'edit' && !isAdmin)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label style={labelStyle}>{lang === 'ar' ? 'السعر الحالي (EGP) *' : 'Current Price (EGP) *'}</label>
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={form.price}
                  onChange={(e) => setForm({ ...form, price: e.target.value })}
                  disabled={submitting || (mode === 'edit' && !canEditPrices)}
                  style={inputStyle}
                />
                {fieldErrors.price && <FieldError message={fieldErrors.price} />}
              </div>

              {mode === 'edit' && isAdmin && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', paddingTop: '18px' }}>
                  <input
                    id="product-is-active-checkbox"
                    type="checkbox"
                    checked={form.is_active}
                    onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
                    disabled={submitting}
                  />
                  <label htmlFor="product-is-active-checkbox" style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
                    {lang === 'ar' ? 'نشط في الكتالوج' : 'Active in Catalog'}
                  </label>
                </div>
              )}
            </div>
          )}

          {/* Packaging Configurations */}
          {mode !== 'create' && detail && (
            <div style={{ border: '1px solid var(--border-soft)', borderRadius: '10px', overflow: 'hidden' }}>
              <div
                style={{
                  padding: '10px 14px',
                  background: 'var(--surface-raised)',
                  borderBottom: '1px solid var(--border-soft)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  fontWeight: 700,
                  fontSize: '13px',
                  color: 'var(--heading-text)',
                }}
              >
                <span>{lang === 'ar' ? 'وحدات التعبئة' : 'Packaging Configurations'}</span>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                  {(detail.packagings || []).length}
                </span>
              </div>
              <div style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {(detail.packagings || []).length === 0 ? (
                  <span style={{ fontSize: '12.5px', color: 'var(--muted-text)' }}>
                    {lang === 'ar' ? 'لا توجد وحدات تعبئة مضافة بعد.' : 'No packaging configurations defined yet.'}
                  </span>
                ) : (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {detail.packagings.map((pk) => (
                      <div
                        key={pk.id}
                        style={{
                          padding: '6px 10px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-soft)',
                          background: 'var(--surface-raised)',
                          fontSize: '12px',
                        }}
                      >
                        <strong>{pk.package_type}</strong> · 1 = {pk.conversion_factor} {pk.base_unit} ({pk.units_per_pack} {pk.base_unit}/pack)
                        {pk.is_default ? ' (Default)' : ''}
                      </div>
                    ))}
                  </div>
                )}

                {isAdmin && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1.3fr 90px 100px auto', gap: '8px', marginTop: '6px', alignItems: 'center' }}>
                    <input
                      type="text"
                      placeholder="Package name (e.g. Box of 30)"
                      value={pkgName}
                      onChange={(e) => setPkgName(e.target.value)}
                      style={inputStyle}
                    />
                    <input
                      type="number"
                      min="0.0001"
                      step="any"
                      placeholder="Factor"
                      value={pkgFactor}
                      onChange={(e) => setPkgFactor(e.target.value)}
                      style={inputStyle}
                    />
                    <input
                      type="text"
                      placeholder="Base unit"
                      value={pkgBaseUnit}
                      onChange={(e) => setPkgBaseUnit(e.target.value)}
                      style={inputStyle}
                    />
                    <Button
                      variant="secondary"
                      type="button"
                      disabled={pkgAdding || !pkgName.trim()}
                      onClick={async () => {
                        if (!detail) return
                        setPkgAdding(true)
                        setPkgError(null)
                        try {
                          const created = await productService.addPackaging(detail.id, {
                            package_type: pkgName.trim(),
                            base_unit: pkgBaseUnit.trim() || 'unit',
                            units_per_pack: Math.max(1, Math.round(Number(pkgFactor) || 1)),
                            conversion_factor: Number(pkgFactor) || 1,
                            is_default: (detail.packagings || []).length === 0,
                          })
                          setDetail({ ...detail, packagings: [...(detail.packagings || []), created] })
                          setPkgName('')
                          setPkgFactor('1')
                        } catch (err: any) {
                          setPkgError(err?.message || 'Failed to add packaging')
                        } finally {
                          setPkgAdding(false)
                        }
                      }}
                    >
                      {pkgAdding ? 'Adding...' : 'Add'}
                    </Button>
                  </div>
                )}
                {pkgError && <FieldError message={pkgError} />}
              </div>
            </div>
          )}

          {/* Batches & Stock Summary */}
          {mode !== 'create' && (
            <div style={{ border: '1px solid var(--border-soft)', borderRadius: '10px', overflow: 'hidden' }}>
              <div
                style={{
                  padding: '10px 14px',
                  background: 'var(--surface-raised)',
                  borderBottom: '1px solid var(--border-soft)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  fontWeight: 700,
                  fontSize: '13px',
                  color: 'var(--heading-text)',
                }}
              >
                <Layers size={15} />
                {lang === 'ar' ? 'ملخص التشغيلات والمخزون' : 'Batches & Stock Summary'}
              </div>
              {balances.length === 0 ? (
                <div style={{ padding: '16px' }}>
                  <EmptyState
                    icon={AlertCircle}
                    message={
                      lang === 'ar'
                        ? 'لا توجد تشغيلات أو أرصدة مخزون مسجلة لهذا المنتج حتى الآن.'
                        : 'No batches or stock balances recorded for this product yet.'
                    }
                  />
                </div>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px' }}>
                    <thead>
                      <tr style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border-soft)', textAlign: 'start' }}>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'التشغيلة' : 'Batch'}</th>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'الصلاحية' : 'Expiry'}</th>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'المخزن' : 'Warehouse'}</th>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'الكمية' : 'Qty'}</th>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'المحجوز' : 'Reserved'}</th>
                        <th style={{ padding: '8px 10px' }}>{lang === 'ar' ? 'المتاح' : 'Available'}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {balances.map((b) => (
                        <tr key={b.id} style={{ borderBottom: '1px solid var(--border-soft)' }}>
                          <td style={{ padding: '8px 10px', fontFamily: 'monospace' }}>{b.batch_number || '—'}</td>
                          <td style={{ padding: '8px 10px', fontFamily: 'monospace' }}>
                            {b.expiry_date ? formatDate(b.expiry_date) : '—'}
                          </td>
                          <td style={{ padding: '8px 10px' }}>{b.warehouse_name || '—'}</td>
                          <td style={{ padding: '8px 10px', fontFamily: 'monospace' }}>{b.quantity}</td>
                          <td style={{ padding: '8px 10px', fontFamily: 'monospace' }}>{b.reserved_quantity}</td>
                          <td style={{ padding: '8px 10px', fontFamily: 'monospace', fontWeight: 700 }}>{b.available_quantity}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </StandardModal>
  )
}
