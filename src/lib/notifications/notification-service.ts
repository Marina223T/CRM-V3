/**
 * Real PostgreSQL-backed Notifications & Notification Preferences API Client.
 */

import { API_BASE } from '@/lib/api/base-url'

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const csrf = getCsrfToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string> | undefined),
  }
  if (csrf) headers['X-CSRF-Token'] = csrf

  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export interface ApiNotification {
  id: string
  user_id: string
  category: string
  priority: 'low' | 'medium' | 'high' | 'critical'
  title: string
  title_ar?: string | null
  message: string
  message_ar?: string | null
  entity_type?: string | null
  entity_id?: string | null
  action_page?: string | null
  is_read: boolean
  read_at?: string | null
  is_dismissed: boolean
  created_at: string
}

export interface ApiNotificationListResponse {
  items: ApiNotification[]
  total: number
  unread_count: number
  page: number
  page_size: number
}

export interface ApiNotificationPreferences {
  notify_invoices: boolean
  notify_collections: boolean
  notify_warehouses: boolean
  notify_sell_out: boolean
  notify_system: boolean
  toast_notifications: boolean
  updated_at?: string | null
}

export const notificationApi = {
  list: (params: { unreadOnly?: boolean; category?: string; page?: number; pageSize?: number } = {}) => {
    const sp = new URLSearchParams()
    if (params.unreadOnly) sp.set('unread_only', 'true')
    if (params.category && params.category !== 'all') sp.set('category', params.category)
    if (params.page) sp.set('page', String(params.page))
    if (params.pageSize) sp.set('page_size', String(params.pageSize))
    const qs = sp.toString()
    return apiFetch<ApiNotificationListResponse>(`/notifications${qs ? `?${qs}` : ''}`)
  },

  getUnreadCount: () => apiFetch<{ unread_count: number }>('/notifications/unread-count'),

  markRead: (id: string) =>
    apiFetch<ApiNotification>(`/notifications/${id}/read`, { method: 'POST' }),

  markAllRead: () =>
    apiFetch<{ marked_read: number }>('/notifications/read-all', { method: 'POST' }),

  dismiss: (id: string) =>
    apiFetch<void>(`/notifications/${id}`, { method: 'DELETE' }),

  getPreferences: () =>
    apiFetch<ApiNotificationPreferences>('/notifications/preferences'),

  updatePreferences: (payload: Partial<Omit<ApiNotificationPreferences, 'updated_at'>>) =>
    apiFetch<ApiNotificationPreferences>('/notifications/preferences', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
}
