import type { User, AuthSession, UserStatus, UserRole } from './types'
import { getDefaultPermissions } from './permissions'

import { API_BASE } from '@/lib/api/base-url'

/**
 * Session user cache key — stores ONLY non-sensitive user profile data for
 * fast UI hydration. The actual session token is in an HttpOnly cookie and
 * is NEVER stored here or exposed to JavaScript.
 */
const SESSION_USER_CACHE_KEY = 'navigen_user_cache'

// Helper to convert backend user response to frontend User model
export function mapBackendUserToFrontend(backendUser: any): User {
  let status: UserStatus = 'active'
  if (backendUser.approval_status === 'pending') {
    status = 'pending'
  } else if (backendUser.approval_status === 'rejected') {
    status = 'rejected'
  } else if (!backendUser.is_active) {
    status = 'disabled'
  }

  const role = (backendUser.role || 'rep') as UserRole
  const defaultPerms = getDefaultPermissions(role)

  const perms = backendUser.permissions
    ? {
        pages: backendUser.permissions.pages || defaultPerms.pages,
        canEditPrices: backendUser.permissions.can_edit_prices ?? defaultPerms.canEditPrices,
        canApproveInvoices: backendUser.permissions.can_approve_invoices ?? defaultPerms.canApproveInvoices,
        canExport: backendUser.permissions.can_export ?? defaultPerms.canExport,
        canDeleteData: backendUser.permissions.can_delete_data ?? defaultPerms.canDeleteData,
        canTransferDoctor: backendUser.permissions.can_transfer_doctor ?? defaultPerms.canTransferDoctor,
      }
    : defaultPerms

  return {
    id: backendUser.id,
    name: backendUser.full_name,
    email: backendUser.email,
    phone: backendUser.phone || undefined,
    role,
    region: backendUser.region || undefined,
    status,
    emailVerified: Boolean(backendUser.is_email_verified),
    permissions: perms,
    managerId: backendUser.manager_id || undefined,
    requestedDate: backendUser.created_at ? backendUser.created_at.slice(0, 10) : undefined,
    latestInvitation: backendUser.latest_invitation
      ? {
          id: backendUser.latest_invitation.id,
          status: backendUser.latest_invitation.status,
          deliveryStatus: backendUser.latest_invitation.delivery_status,
          deliveryError: backendUser.latest_invitation.delivery_error ?? null,
          lastDeliveryAttemptAt: backendUser.latest_invitation.last_delivery_attempt_at ?? null,
          expiresAt: backendUser.latest_invitation.expires_at,
          acceptedAt: backendUser.latest_invitation.accepted_at ?? null,
          createdAt: backendUser.latest_invitation.created_at,
        }
      : undefined,
  }
}

/**
 * Read the CSRF token from the cookie set by the backend on login.
 * This cookie is intentionally NOT HttpOnly so JS can read it for the
 * double-submit CSRF pattern.
 */
function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

/**
 * Build fetch headers including the CSRF token for state-changing requests.
 */
function csrfHeaders(): Record<string, string> {
  const csrf = getCsrfToken()
  return csrf ? { 'X-CSRF-Token': csrf } : {}
}

// ─── Sign In ─────────────────────────────────────────────
export async function signIn(email: string, password: string): Promise<User> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ email: email.trim().toLowerCase(), password }),
  })

  const data = await res.json().catch(() => ({}))

  if (!res.ok) {
    const rawDetail = data.detail
    const detail =
      typeof rawDetail === 'string'
        ? rawDetail
        : Array.isArray(rawDetail)
          ? rawDetail.map((d: any) => d?.msg || String(d)).join(', ')
          : rawDetail && typeof rawDetail === 'object'
            ? String((rawDetail as any).message || (rawDetail as any).detail || 'Sign in failed')
            : 'Sign in failed'
    if (detail.includes('VERIFY_EMAIL')) {
      throw new Error('VERIFY_EMAIL')
    }
    if (detail.includes('PENDING_APPROVAL')) {
      throw new Error('PENDING_APPROVAL')
    }
    if (detail.includes('REJECTED')) {
      throw new Error(detail)
    }
    if (detail.includes('DISABLED')) {
      throw new Error('DISABLED')
    }
    throw new Error(detail)
  }

  const user = mapBackendUserToFrontend(data.user)
  // Cache only user profile data — NOT the session token
  _cacheUser(user)
  return user
}

// ─── Sign Up (Self-Registration) ─────────────────────────
export interface SignUpData {
  name: string
  email: string
  phone?: string
  password: string
}

export async function signUp(data: SignUpData): Promise<{ email: string; message: string }> {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      email: data.email.trim().toLowerCase(),
      full_name: data.name.trim(),
      password: data.password,
      phone: data.phone?.trim() || undefined,
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = resData.detail
    if (Array.isArray(detail)) {
      throw new Error(detail[0]?.msg || 'Registration failed')
    }
    throw new Error(detail || 'Registration failed')
  }

  return resData
}

// ─── Email Verification ──────────────────────────────────
export async function verifyEmail(email: string, code: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/verify-email`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      email: email.trim().toLowerCase(),
      code: code.trim(),
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(resData.detail || 'Verification failed')
  }
}

export async function resendCode(email: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/resend-verification`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      email: email.trim().toLowerCase(),
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(resData.detail || 'Failed to resend code')
  }
}

// ─── Password Reset ──────────────────────────────────────
export async function requestPasswordReset(email: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/forgot-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      email: email.trim().toLowerCase(),
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(resData.detail || 'Failed to request password reset')
  }
}

export async function resetPasswordWithToken(token: string, newPassword: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      token: token.trim(),
      new_password: newPassword,
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(resData.detail || 'Password reset failed')
  }
}

// ─── Invitation Acceptance ───────────────────────────────
export interface ValidateInvitationResult {
  valid: boolean
  status: 'valid' | 'invalid' | 'revoked' | 'expired' | 'accepted'
  message: string
  full_name?: string | null
  email_masked?: string | null
  role?: string | null
  expires_at?: string | null
}

export async function validateInvitation(token: string): Promise<ValidateInvitationResult> {
  const trimmed = token.trim()
  if (!trimmed || trimmed.length < 16) {
    return {
      valid: false,
      status: 'invalid',
      message: 'Invalid or missing invitation link.',
    }
  }

  const res = await fetch(`${API_BASE}/auth/validate-invitation`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ token: trimmed }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = typeof resData?.detail === 'string' ? resData.detail : 'Unable to validate invitation.'
    throw new Error(detail)
  }

  return resData as ValidateInvitationResult
}

export async function acceptInvitation(
  token: string,
  password: string,
  fullName?: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/accept-invitation`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({
      token: token.trim(),
      password,
      full_name: fullName?.trim() || undefined,
    }),
  })

  const resData = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(resData.detail || 'Failed to accept invitation')
  }
}

// ─── Fetch Current Authenticated User (/auth/me) ─────────
export async function fetchCurrentUser(): Promise<User | null> {
  try {
    const res = await fetch(`${API_BASE}/auth/me`, {
      method: 'GET',
      credentials: 'include',
    })
    if (!res.ok) return null
    const data = await res.json()
    const user = mapBackendUserToFrontend(data)
    _cacheUser(user)
    return user
  } catch {
    return null
  }
}

export async function updateOwnProfile(payload: {
  full_name?: string
  phone?: string | null
}): Promise<User> {
  const res = await fetch(`${API_BASE}/auth/me`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      ...csrfHeaders(),
    },
    credentials: 'include',
    body: JSON.stringify(payload),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${res.status})`)
  }
  const user = mapBackendUserToFrontend(data)
  _cacheUser(user)
  return user
}

// ─── Sign Out ────────────────────────────────────────────
export async function signOut(): Promise<void> {
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...csrfHeaders(),
      },
      credentials: 'include',
    })
  } catch {
    // Ignore network failure on sign out
  } finally {
    _clearUserCache()
  }
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<string> {
  const res = await fetch(`${API_BASE}/auth/change-password`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...csrfHeaders(),
    },
    credentials: 'include',
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${res.status})`)
  }
  return data?.message || 'Password changed successfully.'
}

// ─── Local User Profile Cache (non-sensitive, no tokens) ─────────────────
/**
 * Stores only the user profile object for fast UI hydration.
 * Never stores session tokens or CSRF tokens.
 */
function _cacheUser(user: User): void {
  if (typeof window === 'undefined') return
  try {
    localStorage.setItem(SESSION_USER_CACHE_KEY, JSON.stringify(user))
  } catch {
    // Ignore quota errors
  }
}

function _clearUserCache(): void {
  if (typeof window === 'undefined') return
  localStorage.removeItem(SESSION_USER_CACHE_KEY)
}

export function getCachedUser(): User | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = localStorage.getItem(SESSION_USER_CACHE_KEY)
    if (!raw) return null
    return JSON.parse(raw) as User
  } catch {
    return null
  }
}

// ─── Legacy compatibility shims (kept to avoid breaking AuthProvider) ────
/** @deprecated Use getCachedUser() */
export function getSession(): { user: User; token: string } | null {
  const user = getCachedUser()
  if (!user) return null
  // token placeholder — the real session is in the HttpOnly cookie
  return { user, token: '' }
}

/** @deprecated User profile is now updated via fetchCurrentUser() */
export function setSessionUser(user: User): void {
  _cacheUser(user)
}

/** @deprecated Use fetchCurrentUser() to sync state */
export function updateMockUser(updatedUser: Partial<User> & { id?: string; email?: string }): void {
  const cached = getCachedUser()
  if (cached && (cached.id === updatedUser.id || cached.email === updatedUser.email)) {
    const newUser = { ...cached, ...updatedUser } as User
    _cacheUser(newUser)
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('navigen_user_updated', { detail: newUser }))
    }
  }
}

/** @deprecated Legacy mock — does not perform any real authentication */
export async function signInWithEmailLink(email: string): Promise<User> {
  const cleanEmail = email.trim().toLowerCase()
  const user: User = {
    id: 'link-user',
    name: cleanEmail.split('@')[0],
    email: cleanEmail,
    role: 'rep',
    status: 'active',
    emailVerified: true,
    permissions: getDefaultPermissions('rep'),
  }
  _cacheUser(user)
  return user
}
