import type { ProductItem } from '@/lib/products/product-service'

export type ProductStatusFilter = 'active' | 'inactive' | 'all'

export interface ProductFormValues {
  code: string
  name: string
  name_ar: string
  category_id: string
  dosage_form: string
  strength: string
  standard_pack: string
  price: string
  is_active: boolean
}

export function productToFormValues(product: ProductItem): ProductFormValues {
  return {
    code: product.code || '',
    name: product.name || '',
    name_ar: product.name_ar || '',
    category_id: product.category_id || '',
    dosage_form: product.dosage_form || '',
    strength: product.strength || '',
    standard_pack: product.standard_pack || '',
    price: product.current_price != null ? String(product.current_price) : '0',
    is_active: Boolean(product.is_active),
  }
}

export function validateProductForm(
  values: ProductFormValues,
  mode: 'create' | 'edit'
): Record<string, string> {
  const errors: Record<string, string> = {}
  if (mode === 'create' && !values.code.trim()) {
    errors.code = 'Product SKU / code is required.'
  }
  if (!values.name.trim()) {
    errors.name = 'English product name is required.'
  }
  if (!values.name_ar.trim()) {
    errors.name_ar = 'Arabic product name is required.'
  }
  const priceTrimmed = values.price.trim()
  const numPrice = Number(priceTrimmed)
  if (priceTrimmed === '' || Number.isNaN(numPrice) || numPrice < 0) {
    errors.price = 'Price must be a valid number (0 or greater).'
  }
  return errors
}

export function buildCreateProductPayload(values: ProductFormValues) {
  return {
    code: values.code.trim().toUpperCase(),
    name: values.name.trim(),
    name_ar: values.name_ar.trim(),
    category_id: values.category_id.trim() || undefined,
    dosage_form: values.dosage_form.trim() || undefined,
    strength: values.strength.trim() || undefined,
    standard_pack: values.standard_pack.trim() || undefined,
    price: Number(values.price),
    currency: 'EGP',
  }
}

export function buildUpdateProductPayload(
  original: ProductItem,
  values: ProductFormValues
): { metadataUpdates: Record<string, any>; priceChanged: boolean; nextPrice: number } {
  const metadataUpdates: Record<string, any> = {}

  if (values.name.trim() !== (original.name || '')) {
    metadataUpdates.name = values.name.trim()
  }
  if (values.name_ar.trim() !== (original.name_ar || '')) {
    metadataUpdates.name_ar = values.name_ar.trim()
  }
  const nextCat = values.category_id.trim()
  if (nextCat && nextCat !== (original.category_id || '')) {
    metadataUpdates.category_id = nextCat
  }
  if (values.dosage_form.trim() !== (original.dosage_form || '')) {
    metadataUpdates.dosage_form = values.dosage_form.trim()
  }
  if (values.strength.trim() !== (original.strength || '')) {
    metadataUpdates.strength = values.strength.trim()
  }
  if (values.standard_pack.trim() !== (original.standard_pack || '')) {
    metadataUpdates.standard_pack = values.standard_pack.trim()
  }
  if (values.is_active !== Boolean(original.is_active)) {
    metadataUpdates.is_active = values.is_active
  }

  const nextPrice = Number(values.price)
  const origPrice = Number(original.current_price ?? 0)
  const priceChanged = Number.isFinite(nextPrice) && nextPrice !== origPrice

  return { metadataUpdates, priceChanged, nextPrice }
}

export function filterProductsByStatus(
  items: ProductItem[],
  statusFilter: ProductStatusFilter
): ProductItem[] {
  if (statusFilter === 'active') return items.filter((p) => p.is_active)
  if (statusFilter === 'inactive') return items.filter((p) => !p.is_active)
  return items
}
