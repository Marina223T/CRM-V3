import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import type { ProductItem } from '@/lib/products/product-service'
import {
  productToFormValues,
  validateProductForm,
  buildCreateProductPayload,
  buildUpdateProductPayload,
  filterProductsByStatus,
} from '@/ui/pages/admin/products/product-catalog-helpers'

const SAMPLE_PRODUCT: ProductItem = {
  id: 'prod-1',
  code: 'PRD-7022',
  name: 'bevato',
  name_ar: 'بيفاتو 30 قرص',
  category_id: 'cat-1',
  category_name: 'Supplements',
  dosage_form: 'tablet',
  strength: '500mg',
  standard_pack: '30 tablets / box',
  current_price: 250,
  currency: 'EGP',
  is_active: true,
  created_at: '2026-12-15T21:53:27Z',
  updated_at: '2026-12-15T21:53:27Z',
}

describe('Product Catalog Management Helpers & UI Contracts', () => {
  it('1. validates and builds create payload with required fields and numeric price', () => {
    const emptyErrs = validateProductForm(
      {
        code: '',
        name: '',
        name_ar: '',
        category_id: '',
        dosage_form: '',
        strength: '',
        standard_pack: '',
        price: '-5',
        is_active: true,
      },
      'create'
    )
    assert.ok(emptyErrs.code)
    assert.ok(emptyErrs.name)
    assert.ok(emptyErrs.name_ar)
    assert.ok(emptyErrs.price)

    const payload = buildCreateProductPayload({
      code: ' prd-9001 ',
      name: ' New Drug ',
      name_ar: ' دواء جديد ',
      category_id: '',
      dosage_form: 'tablet',
      strength: '100mg',
      standard_pack: '20 tablets / box',
      price: '125.5',
      is_active: true,
    })
    assert.equal(payload.code, 'PRD-9001')
    assert.equal(payload.name, 'New Drug')
    assert.equal(payload.name_ar, 'دواء جديد')
    assert.equal(payload.price, 125.5)
    assert.equal(payload.category_id, undefined)
  })

  it('2. hydrates details into edit form and preserves unrelated fields when editing', () => {
    const form = productToFormValues(SAMPLE_PRODUCT)
    assert.equal(form.name, 'bevato')
    assert.equal(form.name_ar, 'بيفاتو 30 قرص')
    assert.equal(form.dosage_form, 'tablet')
    assert.equal(form.strength, '500mg')
    assert.equal(form.standard_pack, '30 tablets / box')
    assert.equal(form.price, '250')

    const { metadataUpdates, priceChanged, nextPrice } = buildUpdateProductPayload(SAMPLE_PRODUCT, {
      ...form,
      strength: '1000mg',
    })
    assert.deepEqual(metadataUpdates, { strength: '1000mg' })
    assert.equal(priceChanged, false)
    assert.equal(nextPrice, 250)
  })

  it('3. filters active, inactive/archived, and all products without hiding inactive ones', () => {
    const archived: ProductItem = { ...SAMPLE_PRODUCT, id: 'prod-2', code: 'PRD-OLD', is_active: false }
    const all = [SAMPLE_PRODUCT, archived]
    assert.equal(filterProductsByStatus(all, 'active').length, 1)
    assert.equal(filterProductsByStatus(all, 'inactive').length, 1)
    assert.equal(filterProductsByStatus(all, 'inactive')[0].id, 'prod-2')
    assert.equal(filterProductsByStatus(all, 'all').length, 2)
  })

  it('4. ProductDetailModal & CatalogTable use real productService & inventoryClient APIs with archive confirmation and empty batch state', () => {
    const modalSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/admin/products/components/ProductDetailModal.tsx'),
      'utf-8'
    )
    const tableSrc = fs.readFileSync(
      path.resolve(process.cwd(), 'src/ui/pages/admin/products/components/CatalogTable.tsx'),
      'utf-8'
    )
    assert.ok(modalSrc.includes('productService.fetchProduct('))
    assert.ok(modalSrc.includes('inventoryClient.listBalances('))
    assert.ok(modalSrc.includes('productService.updateProduct('))
    assert.ok(modalSrc.includes('productService.archiveProduct('))
    assert.ok(modalSrc.includes('productService.createProduct('))
    assert.ok(modalSrc.includes('No batches or stock balances recorded for this product yet.'))
    assert.ok(modalSrc.includes('confirmArchive'))
    assert.ok(tableSrc.includes('Add Product'))
    assert.ok(tableSrc.includes('statusFilter'))
  })
})
