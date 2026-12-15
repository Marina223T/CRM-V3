import { useSyncExternalStore } from 'react'

export interface UserPreferences {
  displayName: string
  organizationName: string
  timezone: string
  currency: string
  dateFormat: string
  tableDensity: 'comfortable' | 'compact'
  notifyInvoices: boolean
  notifyCollections: boolean
  notifyWarehouses: boolean
  notifySellOut: boolean
  notifySystem: boolean
  toastNotifications: boolean
}

export const DEFAULT_PREFERENCES: UserPreferences = {
  displayName: '',
  organizationName: 'Navigen Pharma',
  timezone: 'Africa/Cairo (UTC+2)',
  currency: 'EGP',
  dateFormat: 'YYYY-MM-DD',
  tableDensity: 'comfortable',
  notifyInvoices: true,
  notifyCollections: true,
  notifyWarehouses: true,
  notifySellOut: true,
  notifySystem: true,
  toastNotifications: true,
}

let currentPreferences: UserPreferences = { ...DEFAULT_PREFERENCES }
const listeners = new Set<() => void>()

export const settingsStore = {
  get: (): UserPreferences => currentPreferences,
  subscribe: (listener: () => void) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  },
}

export function useUserPreferences(): UserPreferences {
  return useSyncExternalStore(settingsStore.subscribe, settingsStore.get, settingsStore.get)
}

export function updatePreferences(patch: Partial<UserPreferences>) {
  currentPreferences = { ...currentPreferences, ...patch }
  listeners.forEach((l) => l())
}
