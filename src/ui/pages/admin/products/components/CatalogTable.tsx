'use client'

import { useState, useEffect, useCallback } from 'react'
import { Pencil, Check, X, Settings2, Search, RefreshCw, AlertCircle, Package } from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import {
  productService,
  type ProductItem,
  type ProductCategoryItem,
} from '@/lib/products/product-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'

export function CatalogTable() {
  const { t, lang } = useT()
  const { role, user } = useAuth()

  const [products, setProducts] = useState<ProductItem[]>([])
  const [categories, setCategories] = useState<ProductCategoryItem[]>([])
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)

  // Filters
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [selectedCategory, setSelectedCategory] = useState<string>('all')

  // Inline editing state
  const [editingId, setEditingId] = useState<string | null>(null)
  const [inlinePrice, setInlinePrice] = useState<string>('')
  const [inlineError, setInlineError] = useState<string | null>(null)
  const [isSubmittingInline, setIsSubmittingInline] = useState<boolean>(false)

  // Edit product form state
  const [modalProduct, setModalProduct] = useState<ProductItem | null>(null)
  const [modalPrice, setModalPrice] = useState<string>('')
  const [modalError, setModalError] = useState<string | null>(null)
  const [isSubmittingModal, setIsSubmittingModal] = useState<boolean>(false)

  // Toast notification
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  const showToast = (msg: string) => {
    setToastMessage(msg)
    window.setTimeout(() => setToastMessage(null), 3000)
  }

  const isAdmin = role === 'admin'
  const canEditPrices =
    isAdmin ||
    Boolean((user as any)?.can_edit_prices || (user as any)?.permissions?.can_edit_prices)

  // Load products & categories from real backend
  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [prodRes, catList] = await Promise.all([
        productService.fetchProducts({
          search: searchQuery.trim() || undefined,
          categoryId: selectedCategory !== 'all' ? selectedCategory : undefined,
          activeOnly: true,
        }),
        productService.fetchCategories({ activeOnly: true }),
      ])
      setProducts(prodRes.items)
      setCategories(catList)
    } catch (err: any) {
      setError(err.message || 'Failed to load products from database')
    } finally {
      setLoading(false)
    }
  }, [searchQuery, selectedCategory])

  useEffect(() => {
    loadData()
  }, [loadData])

  useLiveRefresh(['products', 'stock'], loadData)

  // --- Inline Edit Handlers ---
  const handleStartInlineEdit = (item: ProductItem) => {
    if (!canEditPrices) return
    setEditingId(item.id)
    setInlinePrice(String(item.current_price ?? ''))
    setInlineError(null)
  }

  const handleCancelInlineEdit = () => {
    setEditingId(null)
    setInlinePrice('')
    setInlineError(null)
  }

  const handleSaveInlineEdit = async (item: ProductItem) => {
    if (!canEditPrices) {
      setInlineError('Not allowed: You do not have permission to change prices')
      return
    }

    const num = Number(inlinePrice)
    if (inlinePrice.trim() === '' || isNaN(num) || num < 0) {
      setInlineError('Price must be a valid number >= 0')
      return
    }

    setIsSubmittingInline(true)
    try {
      const updatedPrice = await productService.updateProductPrice(item.id, {
        price: num,
      })

      setProducts((prev) =>
        prev.map((p) => (p.id === item.id ? { ...p, current_price: updatedPrice.price } : p))
      )
      setEditingId(null)
      setInlineError(null)
      showToast(
        lang === 'ar'
          ? `تم تحديث سعر ${item.name} إلى ${updatedPrice.price} ج.م`
          : `Price updated: ${item.name} -> ${formatCurrency(updatedPrice.price)}`
      )
    } catch (err: any) {
      setInlineError(err.message || 'Failed to update price')
    } finally {
      setIsSubmittingInline(false)
    }
  }

  // --- Edit Product Form Modal Handlers ---
  const handleOpenEditModal = (item: ProductItem) => {
    if (!isAdmin && !canEditPrices) return
    setModalProduct(item)
    setModalPrice(String(item.current_price ?? ''))
    setModalError(null)
  }

  const handleCloseEditModal = () => {
    setModalProduct(null)
    setModalPrice('')
    setModalError(null)
  }

  const handleSaveEditModal = async () => {
    if (!modalProduct) return
    if (!canEditPrices) {
      setModalError('Not allowed: Only authorized users can change prices')
      return
    }

    const num = Number(modalPrice)
    if (modalPrice.trim() === '' || isNaN(num) || num < 0) {
      setModalError('Price is required and must be 0 or greater')
      return
    }

    setIsSubmittingModal(true)
    try {
      const updatedPrice = await productService.updateProductPrice(modalProduct.id, {
        price: num,
      })

      setProducts((prev) =>
        prev.map((p) =>
          p.id === modalProduct.id ? { ...p, current_price: updatedPrice.price } : p
        )
      )
      handleCloseEditModal()
      showToast(
        lang === 'ar'
          ? `تم تحديث سعر ${modalProduct.name} بنجاح`
          : `Price changed for ${modalProduct.name} to ${formatCurrency(updatedPrice.price)}`
      )
    } catch (err: any) {
      setModalError(err.message || 'Failed to update price')
    } finally {
      setIsSubmittingModal(false)
    }
  }

  return (
    <>
      {/* Controls: Search, Category Filter, and Refresh */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '12px',
          marginBottom: '20px',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', gap: '10px', flex: 1, minWidth: '280px' }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '8px 12px',
              borderRadius: '10px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface)',
              flex: 1,
            }}
          >
            <Search style={{ width: '15px', height: '15px', color: 'var(--muted-text)' }} />
            <input
              type="text"
              placeholder={lang === 'ar' ? 'بحث بالاسم، الكود، أو المادة الفعالة...' : 'Search by name, SKU code, or generic name...'}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{
                border: 'none',
                outline: 'none',
                background: 'transparent',
                width: '100%',
                fontSize: '13px',
                color: 'var(--heading-text)',
              }}
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                style={{ border: 'none', background: 'transparent', cursor: 'pointer' }}
              >
                <X style={{ width: '14px', height: '14px', color: 'var(--muted-text)' }} />
              </button>
            )}
          </div>

          <select
            className="input"
            value={selectedCategory}
            onChange={(e) => setSelectedCategory(e.target.value)}
            style={{ maxWidth: '200px', fontSize: '13px' }}
          >
            <option value="all">{lang === 'ar' ? 'كل الفئات' : 'All Categories'}</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {lang === 'ar' && c.name_ar ? c.name_ar : c.name}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Button variant="secondary" onClick={loadData} disabled={loading}>
            <RefreshCw
              style={{
                width: '14px',
                height: '14px',
                marginInlineEnd: '4px',
                animation: loading ? 'spin 1s linear infinite' : 'none',
              }}
            />
            {lang === 'ar' ? 'تحديث' : 'Refresh'}
          </Button>
        </div>
      </div>

      {/* Error state */}
      {error && (
        <div
          style={{
            padding: '16px',
            borderRadius: '10px',
            background: 'var(--rose-soft, rgba(239, 68, 68, 0.1))',
            color: 'var(--rose-text, #ef4444)',
            marginBottom: '20px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertCircle style={{ width: '18px', height: '18px' }} />
            <span>{error}</span>
          </div>
          <Button variant="secondary" onClick={loadData}>
            {lang === 'ar' ? 'إعادة المحاولة' : 'Retry'}
          </Button>
        </div>
      )}

      {/* Loading state */}
      {loading && products.length === 0 && (
        <div style={{ padding: '60px 0', textAlign: 'center', color: 'var(--muted-text)' }}>
          <RefreshCw
            style={{
              width: '24px',
              height: '24px',
              margin: '0 auto 12px',
              display: 'block',
              animation: 'spin 1s linear infinite',
            }}
          />
          <span>{lang === 'ar' ? 'جاري تحميل قائمة المنتجات من قاعدة البيانات...' : 'Loading products from database...'}</span>
        </div>
      )}

      {/* Empty state */}
      {!loading && !error && products.length === 0 && (
        <EmptyState
          icon={Package}
          message={
            searchQuery || selectedCategory !== 'all'
              ? lang === 'ar'
                ? 'لا توجد نتائج تطابق معايير البحث المحددة.'
                : 'No products match the selected filters.'
              : lang === 'ar'
              ? 'لم يتم إضافة أي منتجات إلى الكتالوج حتى الآن.'
              : 'No pharmaceutical products have been registered in the catalog yet.'
          }
        />
      )}

      {/* Product List */}
      {products.length > 0 && (
        <div className="collection-list">
          {products.map((item) => {
            const isInlineEditing = editingId === item.id

            return (
              <div
                key={item.id}
                className="collection-item"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '16px',
                  flexWrap: 'wrap',
                  padding: '14px 18px',
                }}
              >
                {/* Product Info */}
                <div style={{ flex: 1, minWidth: '220px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <strong style={{ fontSize: '15px' }}>
                      {item.code} · {lang === 'ar' && item.name_ar ? item.name_ar : item.name}
                    </strong>
                    <StatusPill status={item.is_active ? 'Active' : 'Archived'} />
                  </div>
                  <div
                    style={{
                      display: 'flex',
                      gap: '12px',
                      marginTop: '2px',
                      fontSize: '12px',
                      color: 'var(--muted-text)',
                      flexWrap: 'wrap',
                    }}
                  >
                    <span>
                      {item.category_name || (lang === 'ar' ? 'غير مصنف' : 'Uncategorized')}
                      {item.standard_pack ? ` · ${item.standard_pack}` : ''}
                    </span>
                    {item.generic_name && (
                      <span style={{ fontStyle: 'italic', opacity: 0.85 }}>({item.generic_name})</span>
                    )}
                    {item.updated_at && (
                      <span style={{ opacity: 0.8 }}>
                        {t('admin.catalog.updatedTime', {
                          time: new Date(item.updated_at).toLocaleTimeString([], {
                            hour: '2-digit',
                            minute: '2-digit',
                          }),
                        })}
                      </span>
                    )}
                  </div>
                </div>

                {/* Price & Actions Area */}
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  {isInlineEditing ? (
                    // Authorized: Active inline edit
                    <div
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'flex-end',
                        gap: '4px',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted-text)' }}>
                          {item.currency || 'EGP'}
                        </span>
                        <input
                          type="number"
                          min="0"
                          step="any"
                          value={inlinePrice}
                          onChange={(e) => setInlinePrice(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') handleSaveInlineEdit(item)
                            if (e.key === 'Escape') handleCancelInlineEdit()
                          }}
                          disabled={isSubmittingInline}
                          style={{
                            width: '90px',
                            padding: '4px 8px',
                            borderRadius: '6px',
                            border: '1px solid var(--border-soft)',
                            background: 'var(--surface)',
                            color: 'var(--heading-text)',
                            fontSize: '13px',
                            fontWeight: 600,
                          }}
                          autoFocus
                        />
                        <button
                          type="button"
                          onClick={() => handleSaveInlineEdit(item)}
                          disabled={isSubmittingInline}
                          title={t('admin.catalog.savePrice')}
                          style={{
                            background: 'var(--ocean)',
                            color: '#fff',
                            border: 'none',
                            borderRadius: '6px',
                            padding: '6px',
                            cursor: 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                          }}
                        >
                          <Check style={{ width: '14px', height: '14px' }} />
                        </button>
                        <button
                          type="button"
                          onClick={handleCancelInlineEdit}
                          disabled={isSubmittingInline}
                          title={t('common.cancel')}
                          style={{
                            background: 'var(--surface-raised)',
                            color: 'var(--muted-text)',
                            border: '1px solid var(--border-soft)',
                            borderRadius: '6px',
                            padding: '6px',
                            cursor: 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                          }}
                        >
                          <X style={{ width: '14px', height: '14px' }} />
                        </button>
                      </div>
                      {inlineError && <FieldError message={inlineError} />}
                    </div>
                  ) : (
                    // Display mode: Authorized (editable) vs Rep (read-only)
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      {canEditPrices ? (
                        <>
                          <div
                            style={{
                              fontWeight: 700,
                              fontSize: '15px',
                              color: 'var(--heading-text)',
                              padding: '4px 8px',
                              borderRadius: '6px',
                              background: 'var(--surface-raised)',
                              border: '1px solid var(--border-soft)',
                            }}
                          >
                            {formatCurrency(item.current_price)}
                          </div>
                          <button
                            type="button"
                            className="icon-button"
                            onClick={() => handleStartInlineEdit(item)}
                            title={t('admin.catalog.inlineEditPrice')}
                            aria-label={t('admin.catalog.inlineEditPrice')}
                            style={{
                              width: '32px',
                              height: '32px',
                              borderRadius: '8px',
                              border: '1px solid var(--border-soft)',
                              background: 'var(--surface)',
                              cursor: 'pointer',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              color: 'var(--muted-text)',
                            }}
                          >
                            <Pencil style={{ width: '14px', height: '14px' }} />
                          </button>
                          <button
                            type="button"
                            className="icon-button"
                            onClick={() => handleOpenEditModal(item)}
                            title={t('admin.catalog.editProductFormulation')}
                            aria-label={t('admin.catalog.editProductFormulation')}
                            style={{
                              width: '32px',
                              height: '32px',
                              borderRadius: '8px',
                              border: '1px solid var(--border-soft)',
                              background: 'var(--surface)',
                              cursor: 'pointer',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              color: 'var(--muted-text)',
                            }}
                          >
                            <Settings2 style={{ width: '14px', height: '14px' }} />
                          </button>
                        </>
                      ) : (
                        // Rep: sees prices read-only
                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                          <input
                            type="text"
                            disabled
                            value={formatCurrency(item.current_price)}
                            title={t('admin.catalog.onlyAdminsChangePrices')}
                            style={{
                              width: '110px',
                              padding: '6px 10px',
                              borderRadius: '8px',
                              border: '1px solid var(--border-soft)',
                              background: 'var(--surface-raised)',
                              color: 'var(--muted-text)',
                              cursor: 'not-allowed',
                              fontSize: '14px',
                              fontWeight: 700,
                              textAlign: 'center',
                            }}
                          />
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Edit Product Modal Form */}
      {modalProduct && canEditPrices && (
        <StandardModal
          isOpen={Boolean(modalProduct)}
          onClose={handleCloseEditModal}
          kicker={t('admin.catalog.editProductEyebrow')}
          title={modalProduct.name}
          size="sm"
          closeDisabled={isSubmittingModal}
          footer={
            <>
              <Button variant="secondary" type="button" onClick={handleCloseEditModal} disabled={isSubmittingModal}>
                {t('common.cancel')}
              </Button>
              <Button variant="primary" type="button" onClick={handleSaveEditModal} disabled={isSubmittingModal}>
                <Check data-icon="inline-start" /> {t('admin.catalog.saveChanges')}
              </Button>
            </>
          }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div>
                <label
                  style={{
                    display: 'block',
                    fontSize: '12px',
                    fontWeight: 600,
                    color: 'var(--muted-text)',
                    marginBottom: '4px',
                  }}
                >
                  {t('admin.catalog.productCodeCategory')}
                </label>
                <input
                  type="text"
                  disabled
                  value={`${modalProduct.code} · ${modalProduct.category_name || 'Uncategorized'}`}
                  style={{
                    width: '100%',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--muted-text)',
                    fontSize: '13px',
                  }}
                />
              </div>

              <div>
                <label
                  style={{
                    display: 'block',
                    fontSize: '12px',
                    fontWeight: 600,
                    color: 'var(--muted-text)',
                    marginBottom: '4px',
                  }}
                >
                  {t('admin.catalog.standardPack')}
                </label>
                <input
                  type="text"
                  disabled
                  value={modalProduct.standard_pack || '—'}
                  style={{
                    width: '100%',
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface-raised)',
                    color: 'var(--muted-text)',
                    fontSize: '13px',
                  }}
                />
              </div>

              <div>
                <label
                  style={{
                    display: 'block',
                    fontSize: '12px',
                    fontWeight: 600,
                    color: 'var(--heading-text)',
                    marginBottom: '4px',
                  }}
                >
                  {t('admin.catalog.priceEgp')}
                </label>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    borderRadius: '8px',
                    border: `1px solid ${modalError ? 'var(--rose-text)' : 'var(--border-soft)'}`,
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
                    {modalProduct.currency || 'EGP'}
                  </span>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={modalPrice}
                    onChange={(e) => setModalPrice(e.target.value)}
                    disabled={isSubmittingModal}
                    style={{
                      border: 'none',
                      outline: 'none',
                      padding: '8px 12px',
                      flex: 1,
                      background: 'transparent',
                      color: 'var(--heading-text)',
                      fontSize: '14px',
                      fontWeight: 600,
                    }}
                    autoFocus
                  />
                </div>
                {modalError && <FieldError message={modalError} />}
              </div>
            </div>
        </StandardModal>
      )}

      {/* Toast Notification */}
      {toastMessage && (
        <div style={{ position: 'fixed', bottom: '24px', right: '24px', zIndex: 100 }}>
          <Toast message={toastMessage} />
        </div>
      )}
    </>
  )
}
