/**
 * Navigen Distribution Suite — Product Catalog Service
 * Connects frontend directly to /api/v1/products/... PostgreSQL endpoints.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

function csrfHeaders(): Record<string, string> {
  const csrf = getCsrfToken()
  return csrf ? { 'X-CSRF-Token': csrf } : {}
}

export interface ProductCategoryItem {
  id: string
  name: string
  name_ar?: string | null
  code?: string | null
  description?: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ProductPackagingItem {
  id: string
  product_id: string
  package_type: string
  base_unit: string
  units_per_pack: number
  conversion_factor: number
  barcode?: string | null
  is_default: boolean
  created_at: string
}

export interface ProductPriceItem {
  id: string
  product_id: string
  price: number
  currency: string
  effective_from: string
  effective_to?: string | null
  is_active: boolean
  created_by_id?: string | null
  created_at: string
  notes?: string | null
}

export interface ProductItem {
  id: string
  code: string
  name: string
  name_ar?: string | null
  category_id?: string | null
  category_name?: string | null
  generic_name?: string | null
  dosage_form?: string | null
  strength?: string | null
  route_of_administration?: string | null
  manufacturer?: string | null
  description?: string | null
  barcode?: string | null
  current_price: number
  currency: string
  standard_pack?: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ProductDetailItem extends ProductItem {
  packagings: ProductPackagingItem[]
  recent_prices: ProductPriceItem[]
}

export interface ProductListParams {
  search?: string
  categoryId?: string
  activeOnly?: boolean
  page?: number
  pageSize?: number
}

class ProductClient {
  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      ...options,
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...csrfHeaders(),
        ...options.headers,
      },
    })

    if (!res.ok) {
      let detail = `API error: ${res.status}`
      try {
        const data = await res.json()
        detail = data.detail || detail
      } catch {}
      throw new Error(detail)
    }

    return res.json()
  }

  // ─── Categories ─────────────────────────────────────────────────────────

  async fetchCategories(params: { activeOnly?: boolean; search?: string } = {}): Promise<ProductCategoryItem[]> {
    const query = new URLSearchParams()
    if (params.activeOnly !== undefined) query.set('active_only', String(params.activeOnly))
    if (params.search) query.set('search', params.search)
    const data = await this.request<{ items: ProductCategoryItem[]; total: number }>(`/products/categories?${query.toString()}`)
    return data.items
  }

  async createCategory(payload: {
    name: string
    name_ar?: string
    code?: string
    description?: string
  }): Promise<ProductCategoryItem> {
    return this.request<ProductCategoryItem>('/products/categories', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  }

  async updateCategory(
    id: string,
    payload: {
      name?: string
      name_ar?: string
      code?: string
      description?: string
      is_active?: boolean
    }
  ): Promise<ProductCategoryItem> {
    return this.request<ProductCategoryItem>(`/products/categories/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  }

  async archiveCategory(id: string): Promise<ProductCategoryItem> {
    return this.request<ProductCategoryItem>(`/products/categories/${id}/archive`, {
      method: 'POST',
    })
  }

  // ─── Products ───────────────────────────────────────────────────────────

  async fetchProducts(params: ProductListParams = {}): Promise<{ items: ProductItem[]; total: number; page: number; pageSize: number }> {
    const query = new URLSearchParams()
    if (params.search) query.set('search', params.search)
    if (params.categoryId) query.set('category_id', params.categoryId)
    if (params.activeOnly !== undefined) query.set('active_only', String(params.activeOnly))
    if (params.page) query.set('page', String(params.page))
    if (params.pageSize) query.set('page_size', String(params.pageSize))

    return this.request<{ items: ProductItem[]; total: number; page: number; page_size: number }>(`/products?${query.toString()}`)
      .then((res) => ({
        items: res.items,
        total: res.total,
        page: res.page,
        pageSize: res.page_size,
      }))
  }

  async fetchProduct(id: string): Promise<ProductDetailItem> {
    return this.request<ProductDetailItem>(`/products/${id}`)
  }

  async createProduct(payload: {
    code: string
    name: string
    name_ar?: string
    category_id?: string
    generic_name?: string
    dosage_form?: string
    strength?: string
    route_of_administration?: string
    manufacturer?: string
    description?: string
    barcode?: string
    price?: number
    currency?: string
    standard_pack?: string
    package_type?: string
    base_unit?: string
    units_per_pack?: number
  }): Promise<ProductItem> {
    return this.request<ProductItem>('/products', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  }

  async updateProduct(
    id: string,
    payload: {
      code?: string
      name?: string
      name_ar?: string
      category_id?: string
      generic_name?: string
      dosage_form?: string
      strength?: string
      route_of_administration?: string
      manufacturer?: string
      description?: string
      barcode?: string
      standard_pack?: string
      is_active?: boolean
    }
  ): Promise<ProductItem> {
    return this.request<ProductItem>(`/products/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  }

  async archiveProduct(id: string): Promise<ProductItem> {
    return this.request<ProductItem>(`/products/${id}/archive`, {
      method: 'POST',
    })
  }

  // ─── Pricing ────────────────────────────────────────────────────────────

  async updateProductPrice(
    productId: string,
    payload: {
      price: number
      currency?: string
      notes?: string
    }
  ): Promise<ProductPriceItem> {
    return this.request<ProductPriceItem>(`/products/${productId}/price`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  }

  async fetchProductPrices(productId: string): Promise<ProductPriceItem[]> {
    const data = await this.request<{ items: ProductPriceItem[]; total: number }>(`/products/${productId}/prices`)
    return data.items
  }

  // ─── Packaging ──────────────────────────────────────────────────────────

  async fetchPackagings(productId: string): Promise<ProductPackagingItem[]> {
    return this.request<ProductPackagingItem[]>(`/products/${productId}/packagings`)
  }

  async addPackaging(
    productId: string,
    payload: {
      package_type: string
      base_unit: string
      units_per_pack: number
      conversion_factor?: number
      barcode?: string
      is_default?: boolean
    }
  ): Promise<ProductPackagingItem> {
    return this.request<ProductPackagingItem>(`/products/${productId}/packagings`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  }
}

export const productService = new ProductClient()
