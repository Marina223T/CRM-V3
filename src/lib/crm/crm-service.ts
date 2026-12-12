/**
 * Navigen Distribution Suite — CRM Master Data Service
 * Connects frontend directly to /api/v1/crm/... PostgreSQL endpoints.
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

export interface TerritoryItem {
  id: string
  name: string
  name_ar?: string | null
  region?: string | null
  target: number
  target_currency: string
  is_active: boolean
  lead_rep?: string | null
  assigned_reps_count: number
  accounts_count: number
  created_at: string
  updated_at: string
}

export interface SpecialtyItem {
  id: string
  name: string
  name_ar?: string | null
  description?: string | null
  is_active: boolean
  hcp_count: number
}

export interface ClientUnifiedItem {
  id: string
  name: string
  name_ar?: string | null
  client_category: 'hcp' | 'hco'
  entity_type: string
  meta: string
  status: string
  active: boolean
  specialty: string
  classification: string
  region: string
  rep_id?: string | null
  rep_name?: string | null
  phone?: string | null
  email?: string | null
  address?: string | null
  notes?: string | null
  relationship_status?: string | null
  associated_hco_ids: string[]
  associated_hco_names: string[]
  associated_hcp_ids: string[]
  associated_hcp_names: string[]
  created_at: string
  updated_at: string
}

export interface AffiliationItem {
  id: string
  hcp_id: string
  hcp_name: string
  hco_id: string
  hco_name: string
  position?: string | null
  department?: string | null
  is_primary: boolean
  is_active: boolean
  start_date?: string | null
  end_date?: string | null
  notes?: string | null
  created_at: string
}

export interface ClientFilterOptions {
  category?: 'all' | 'hcp' | 'hco'
  specialty?: string
  classification?: string
  region?: string
  assigned_rep_id?: string
  status?: string
  search?: string
  limit?: number
  offset?: number
}

export const crmService = {
  // ─── Unified Clients ──────────────────────────────────────────────────────
  async fetchUnifiedClients(params?: ClientFilterOptions): Promise<{ items: ClientUnifiedItem[]; total: number }> {
    const sp = new URLSearchParams()
    if (params?.category && params.category !== 'all') sp.set('category', params.category)
    if (params?.specialty && params.specialty !== 'All specialties') sp.set('specialty', params.specialty)
    if (params?.classification && params.classification !== 'All classes') sp.set('classification', params.classification)
    if (params?.region && params.region !== 'All regions') sp.set('region', params.region)
    if (params?.assigned_rep_id) sp.set('assigned_rep_id', params.assigned_rep_id)
    if (params?.status) sp.set('status', params.status)
    if (params?.search) sp.set('search', params.search)
    if (params?.limit) sp.set('limit', String(params.limit))
    if (params?.offset) sp.set('offset', String(params.offset))

    const url = `${API_BASE}/crm/clients?${sp.toString()}`
    const res = await fetch(url, { credentials: 'include' })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to fetch clients' }))
      throw new Error(err.detail || 'Failed to fetch clients')
    }
    return res.json()
  },

  // ─── Territories ──────────────────────────────────────────────────────────
  async fetchTerritories(activeOnly = false): Promise<TerritoryItem[]> {
    const url = `${API_BASE}/crm/territories?active_only=${activeOnly}`
    const res = await fetch(url, { credentials: 'include' })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to fetch territories' }))
      throw new Error(err.detail || 'Failed to fetch territories')
    }
    const data = await res.json()
    return data.items || []
  },

  async createTerritory(data: {
    name: string
    name_ar?: string
    region?: string
    target: number
    target_currency?: string
  }): Promise<TerritoryItem> {
    const res = await fetch(`${API_BASE}/crm/territories`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create territory' }))
      throw new Error(err.detail || 'Failed to create territory')
    }
    return res.json()
  },

  async updateTerritory(
    id: string,
    data: {
      name?: string
      name_ar?: string
      region?: string
      target?: number
      target_currency?: string
      is_active?: boolean
    }
  ): Promise<TerritoryItem> {
    const res = await fetch(`${API_BASE}/crm/territories/${id}`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to update territory' }))
      throw new Error(err.detail || 'Failed to update territory')
    }
    return res.json()
  },

  async archiveTerritory(id: string): Promise<TerritoryItem> {
    const res = await fetch(`${API_BASE}/crm/territories/${id}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...csrfHeaders() },
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to archive territory' }))
      throw new Error(err.detail || 'Failed to archive territory')
    }
    return res.json()
  },

  async assignTerritory(
    territoryId: string,
    data: { user_id: string; role_in_territory?: string }
  ): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/territories/${territoryId}/assign`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to assign territory' }))
      throw new Error(err.detail || 'Failed to assign territory')
    }
    return res.json()
  },

  // ─── Specialties ──────────────────────────────────────────────────────────
  async fetchSpecialties(activeOnly = true): Promise<SpecialtyItem[]> {
    const res = await fetch(`${API_BASE}/crm/specialties?active_only=${activeOnly}`, {
      credentials: 'include',
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to fetch specialties' }))
      throw new Error(err.detail || 'Failed to fetch specialties')
    }
    const data = await res.json()
    return data.items || []
  },

  async createSpecialty(data: { name: string; name_ar?: string; description?: string }): Promise<SpecialtyItem> {
    const res = await fetch(`${API_BASE}/crm/specialties`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create specialty' }))
      throw new Error(err.detail || 'Failed to create specialty')
    }
    return res.json()
  },

  // ─── HCOs ─────────────────────────────────────────────────────────────────
  async createHco(data: {
    name: string
    name_ar?: string
    hco_type: string
    classification?: string
    territory_id?: string
    region?: string
    city?: string
    governorate?: string
    address?: string
    phone?: string
    email?: string
    assigned_rep_id?: string
    notes?: string
  }): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcos`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create Healthcare Organization' }))
      throw new Error(err.detail || 'Failed to create Healthcare Organization')
    }
    return res.json()
  },

  async updateHco(id: string, data: Record<string, any>): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcos/${id}`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to update Healthcare Organization' }))
      throw new Error(err.detail || 'Failed to update Healthcare Organization')
    }
    return res.json()
  },

  async archiveHco(id: string): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcos/${id}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...csrfHeaders() },
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to archive Healthcare Organization' }))
      throw new Error(err.detail || 'Failed to archive Healthcare Organization')
    }
    return res.json()
  },

  async fetchHcoAffiliations(hcoId: string): Promise<AffiliationItem[]> {
    const res = await fetch(`${API_BASE}/crm/hcos/${hcoId}/affiliations`, { credentials: 'include' })
    if (!res.ok) return []
    return res.json()
  },

  // ─── HCPs ─────────────────────────────────────────────────────────────────
  async createHcp(data: {
    full_name: string
    full_name_ar?: string
    professional_title?: string
    hcp_type?: string
    specialty_id?: string
    sub_specialty?: string
    classification?: string
    territory_id?: string
    region?: string
    city?: string
    governorate?: string
    address?: string
    phone?: string
    email?: string
    license_number?: string
    assigned_rep_id?: string
    relationship_status?: string
    notes?: string
  }): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcps`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create Healthcare Professional' }))
      throw new Error(err.detail || 'Failed to create Healthcare Professional')
    }
    return res.json()
  },

  async updateHcp(id: string, data: Record<string, any>): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcps/${id}`, {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to update Healthcare Professional' }))
      throw new Error(err.detail || 'Failed to update Healthcare Professional')
    }
    return res.json()
  },

  async archiveHcp(id: string): Promise<any> {
    const res = await fetch(`${API_BASE}/crm/hcps/${id}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...csrfHeaders() },
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to archive Healthcare Professional' }))
      throw new Error(err.detail || 'Failed to archive Healthcare Professional')
    }
    return res.json()
  },

  async fetchHcpAffiliations(hcpId: string): Promise<AffiliationItem[]> {
    const res = await fetch(`${API_BASE}/crm/hcps/${hcpId}/affiliations`, { credentials: 'include' })
    if (!res.ok) return []
    return res.json()
  },

  // ─── Affiliations ─────────────────────────────────────────────────────────
  async createAffiliation(data: {
    hcp_id: string
    hco_id: string
    position?: string
    department?: string
    is_primary?: boolean
    notes?: string
  }): Promise<AffiliationItem> {
    const res = await fetch(`${API_BASE}/crm/affiliations`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...csrfHeaders() },
      body: JSON.stringify(data),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to create affiliation' }))
      throw new Error(err.detail || 'Failed to create affiliation')
    }
    return res.json()
  },

  async terminateAffiliation(affiliationId: string): Promise<AffiliationItem> {
    const res = await fetch(`${API_BASE}/crm/affiliations/${affiliationId}/terminate`, {
      method: 'POST',
      credentials: 'include',
      headers: { ...csrfHeaders() },
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to terminate affiliation' }))
      throw new Error(err.detail || 'Failed to terminate affiliation')
    }
    return res.json()
  },
}
