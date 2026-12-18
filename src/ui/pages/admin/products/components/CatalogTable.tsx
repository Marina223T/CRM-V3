'use client'

import { useState, useEffect, useCallback, useMemo } from 'react'
import { Pencil, Check, X, Settings2, Search, RefreshCw, AlertCircle, Package, Plus, Eye } from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Button } from '@/ui/design-system/components/Button'
import { Toast } from '@/ui/design-system/components/Toast'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useAuth } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import {
  productService,
  type ProductItem,
  type ProductCategoryItem,
} from '@/lib/products/product-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { ProductDetailModal } from './ProductDetailModal'
import { filterProductsByStatus, type ProductStatusFilter } from '../product-catalog-helpers'

export function CatalogTable() {
  const { t, lang } = useT()
  const { role, user } = useAuth()

  const [products, setProducts] = useState<ProductItem[]>([])
  const [categories, setCategories] = useState<ProductCategoryItem[]>([])
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)

  // Filters & Pagination
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [selectedCategory, setSelectedCategory] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<ProductStatusFilter>('active')
  const [page, setPage] = useState<number>(1)
  const pageSize = 25
  const [totalProducts, setTotalProducts] = useState<number>(0)

  // Inline editing state
  const [editingId, setEditingId] = useState<string | null>(null)
  const [inlinePrice, setInlinePrice] = useState<string>('')
  const [inlineError, setInlineError] = useState<string | null>(null)
  const [isSubmittingInline, setIsSubmittingInline] = useState<boolean>(false)

  // Product Detail / Create / Edit Modal state
  const [detailOpen, setDetailOpen] = useState(false)
  const [detailMode, setDetailMode] = useState<'view' | 'edit' | 'create'>('view')
  const [detailProductId, setDetailProductId] = useState<string | null>(null)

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
          activeOnly: statusFilter === 'active',
          page,
          pageSize,
        }),
        productService.fetchCategories({ activeOnly: true }),
      ])
      setProducts(prodRes.items)
      setTotalProducts(prodRes.total)
      setCategories(catList)
    } catch (err: any) {
      setError(err.message || 'Failed to load products from database')
    } finally {
      setLoading(false)
    }
  }, [searchQuery, selectedCategory, statusFilter, page])

  const visibleProducts = useMemo(
    () => filterProductsByStatus(products, statusFilter),
    [products, statusFilter]
  )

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

  // --- Product Detail / Create / Edit Modal Handlers ---
  const handleOpenViewModal = (item: ProductItem) => {
    setDetailProductId(item.id)
    setDetailMode('view')
    setDetailOpen(true)
  }

  const handleOpenEditModal = (item: ProductItem) => {
    if (!isAdmin && !canEditPrices) return
    setDetailProductId(item.id)
    setDetailMode('edit')
    setDetailOpen(true)
  }

  const handleOpenCreateModal = () => {
    if (!isAdmin) return
    setDetailProductId(null)
    setDetailMode('create')
    setDetailOpen(true)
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

          <select
            className="input"
            aria-label={lang === 'ar' ? 'تصفية حسب الحالة' : 'Filter by status'}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as ProductStatusFilter)}
            style={{ maxWidth: '160px', fontSize: '13px' }}
          >
            <option value="active">{lang === 'ar' ? 'النشطة فقط' : 'Active only'}</option>
            <option value="inactive">{lang === 'ar' ? 'المؤرشفة / غير النشطة' : 'Inactive / Archived'}</option>
            <option value="all">{lang === 'ar' ? 'كل المنتجات' : 'All products'}</option>
          </select>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {isAdmin && (
            <Button variant="primary" onClick={handleOpenCreateModal}>
              <Plus style={{ width: '14px', height: '14px', marginInlineEnd: '4px' }} />
              {lang === 'ar' ? 'إضافة منتج' : 'Add Product'}
            </Button>
          )}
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
      {!loading && !error && visibleProducts.length === 0 && (
        <EmptyState
          icon={Package}
          message={
            searchQuery || selectedCategory !== 'all' || statusFilter !== 'active'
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
      {visibleProducts.length > 0 && (
        <div className="collection-list">
          {visibleProducts.map((item) => {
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
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => handleOpenViewModal(item)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      handleOpenViewModal(item)
                    }
                  }}
                  style={{ flex: 1, minWidth: '220px', cursor: 'pointer' }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: '15px' }}>
                      {item.code} · {item.name}
                    </strong>
                    {item.name_ar && (
                      <span dir="rtl" style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
                        ({item.name_ar})
                      </span>
                    )}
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
                      {item.dosage_form ? ` · ${item.dosage_form}` : ''}
                      {item.strength ? ` · ${item.strength}` : ''}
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
                            onClick={() => handleOpenViewModal(item)}
                            title={lang === 'ar' ? 'تفاصيل المنتج' : 'Product details'}
                            aria-label={lang === 'ar' ? 'تفاصيل المنتج' : 'Product details'}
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
                            <Eye style={{ width: '14px', height: '14px' }} />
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

      {/* Pagination */}
      {totalProducts > pageSize && (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '14px', fontSize: '13px', color: 'var(--muted-text)' }}>
          <span>
            Page {page} of {Math.max(1, Math.ceil(totalProducts / pageSize))} ({totalProducts} total)
          </span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <Button variant="secondary" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1 || loading}>
              Previous
            </Button>
            <Button
              variant="secondary"
              onClick={() => setPage((p) => p + 1)}
              disabled={page >= Math.ceil(totalProducts / pageSize) || loading}
            >
              Next
            </Button>
          </div>
        </div>
      )}

      {/* Product Detail / Create / Edit Modal */}
      <ProductDetailModal
        isOpen={detailOpen}
        mode={detailMode}
        productId={detailProductId}
        categories={categories}
        isAdmin={isAdmin}
        canEditPrices={canEditPrices}
        onClose={() => setDetailOpen(false)}
        onSaved={(msg) => {
          showToast(msg)
          void loadData()
        }}
      />

      {/* Toast Notification */}
      {toastMessage && (
        <div style={{ position: 'fixed', bottom: '24px', right: '24px', zIndex: 100 }}>
          <Toast message={toastMessage} />
        </div>
      )}
    </>
  )
}
