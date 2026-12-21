export type UserRole =
  | 'admin'
  | 'rep'
  | 'first_line_manager'
  | 'business_unit_manager'
  | 'marketing_manager'

export type UserStatus = 'pending' | 'active' | 'rejected' | 'disabled'

export interface UserPermissions {
  pages: string[]
  canEditPrices: boolean
  canApproveInvoices: boolean
  canExport: boolean
  canDeleteData: boolean
  canTransferDoctor?: boolean
}

export interface LatestInvitationSummary {
  id: string
  status: 'Pending' | 'Sent' | 'Delivery Failed' | 'Accepted' | 'Expired' | string
  deliveryStatus: 'pending' | 'sent' | 'delivery_failed' | string
  deliveryError?: string | null
  lastDeliveryAttemptAt?: string | null
  expiresAt: string
  acceptedAt?: string | null
  createdAt: string
}

export interface User {
  id: string
  name: string
  name_ar?: string
  email: string
  phone?: string
  requestedDate?: string
  role: UserRole
  region?: string
  status?: UserStatus
  emailVerified?: boolean
  permissions?: UserPermissions
  managerId?: string
  isTestUser?: boolean
  latestInvitation?: LatestInvitationSummary
}

export interface AuthSession {
  user: User
  token: string
}
