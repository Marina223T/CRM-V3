import type { VisitRecord } from './types'

export function canManageVisitLifecycle(
  visit: Pick<VisitRecord, 'repId'>,
  role?: string,
  currentUserId?: string,
): boolean {
  if (!role || role === 'marketing_manager') return false
  if (role === 'rep') {
    if (!currentUserId || !visit.repId) return false
    return visit.repId === currentUserId
  }
  return role === 'admin' || role === 'first_line_manager' || role === 'business_unit_manager'
}

export function canMarkNotVisited(
  visit: Pick<VisitRecord, 'repId' | 'isUnplanned' | 'rawStatus' | 'status'>,
  role?: string,
  currentUserId?: string,
): boolean {
  if (!canManageVisitLifecycle(visit, role, currentUserId)) return false
  if (visit.isUnplanned) return false
  const st = (visit.rawStatus || visit.status || '').toLowerCase().replace(/\s+/g, '_')
  return st === 'scheduled'
}

export function canRescheduleVisit(
  visit: Pick<VisitRecord, 'repId' | 'isUnplanned' | 'rawStatus' | 'status'>,
  role?: string,
  currentUserId?: string,
): boolean {
  if (!canManageVisitLifecycle(visit, role, currentUserId)) return false
  if (visit.isUnplanned) return false
  const st = (visit.rawStatus || visit.status || '').toLowerCase().replace(/\s+/g, '_')
  return st === 'scheduled' || st === 'not_visited'
}

export function isDoctorCapExceededError(errorMsg: string | null | undefined): boolean {
  if (!errorMsg) return false
  return /visit cap exceeded/i.test(errorMsg)
}

export function canOfferCapOverride(role?: string, errorMsg?: string | null): boolean {
  return role === 'admin' && isDoctorCapExceededError(errorMsg)
}

export function isValidCapOverrideReason(reason: string | null | undefined): boolean {
  return Boolean(reason && reason.trim().length > 0)
}
