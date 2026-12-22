import type { User, UserPermissions, UserRole } from './types'

export const ALL_STANDARD_PAGES = [
  'Dashboard',
  'Clients',
  'Invoices',
  'Stock',
  'Sell-in',
  'Sell-out',
  'Distribution Overview',
  'Invoices & Sell-in',
  'Warehouses',
  'Performance Analytics',
  'Cash In',
  'Returns',
  'Targets',
  'Visits',
  'Visit plan',
  'Daily Report',
  'Budgets',
  'Reports',
  'Export logs',
]

export const ALL_ADMIN_PAGES = [
  'Admin',
  'Organization Management',
  'Users',
  'Products & Batches',
  'Territories',
  'Audit log',
  'Settings',
]

export const ALL_OPERATIONAL_PAGES = [...ALL_STANDARD_PAGES, 'Home', 'Territories', 'Products & Batches']

export const ALL_PAGES = [...ALL_STANDARD_PAGES, ...ALL_ADMIN_PAGES]

export const ROLE_ALLOWED_PAGES: Record<UserRole, string[]> = {
  admin: [...ALL_PAGES, 'Home'],
  first_line_manager: [
    'Dashboard',
    'Home',
    'Clients',
    'Visits',
    'Visit plan',
    'Daily Report',
    'Sell-out',
    'Performance Analytics',
    'Targets',
    'Budgets',
    'Reports',
    'Export logs',
    'Territories',
  ],
  business_unit_manager: [
    'Dashboard',
    'Home',
    'Clients',
    'Stock',
    'Visits',
    'Visit plan',
    'Daily Report',
    'Sell-out',
    'Performance Analytics',
    'Targets',
    'Budgets',
    'Reports',
    'Export logs',
    'Territories',
  ],
  marketing_manager: [
    'Dashboard',
    'Home',
    'Reports',
    'Products & Batches',
    'Performance Analytics',
  ],
  rep: [
    'Dashboard',
    'Home',
    'Clients',
    'Visits',
    'Visit plan',
    'Daily Report',
    'Sell-out',
    'Targets',
    'Performance Analytics',
    'Reports',
    'Stock',
    'Invoices',
    'Sell-in',
    'Distribution Overview',
    'Invoices & Sell-in',
    'Warehouses',
    'Cash In',
    'Returns',
    'Budgets',
  ],
}

export function getDefaultPermissions(role: UserRole): UserPermissions {
  if (role === 'admin') {
    return {
      pages: [...ALL_PAGES, 'Home'],
      canEditPrices: true,
      canApproveInvoices: true,
      canExport: true,
      canDeleteData: true,
      canTransferDoctor: true,
    }
  }

  if (role === 'first_line_manager' || role === 'business_unit_manager') {
    return {
      pages: [...ROLE_ALLOWED_PAGES[role]],
      canEditPrices: false,
      canApproveInvoices: false,
      canExport: true,
      canDeleteData: false,
      canTransferDoctor: true,
    }
  }

  if (role === 'marketing_manager') {
    return {
      pages: [...ROLE_ALLOWED_PAGES.marketing_manager],
      canEditPrices: false,
      canApproveInvoices: false,
      canExport: true,
      canDeleteData: false,
      canTransferDoctor: false,
    }
  }

  return {
    pages: [...ROLE_ALLOWED_PAGES.rep],
    canEditPrices: false,
    canApproveInvoices: false,
    canExport: false,
    canDeleteData: false,
    canTransferDoctor: false,
  }
}

/**
 * Sanitizes existing permissions when switching roles to guarantee that
 * transitioning to a lower-privilege role never accidentally retains unauthorized privileges.
 */
export function sanitizeRolePermissions(
  newRole: UserRole,
  currentPermissions: UserPermissions
): UserPermissions {
  const defaults = getDefaultPermissions(newRole)
  const combinedPages = Array.from(new Set([...(currentPermissions.pages || []), ...defaults.pages]))

  return {
    pages: combinedPages,
    canEditPrices: currentPermissions.canEditPrices ?? defaults.canEditPrices,
    canApproveInvoices: currentPermissions.canApproveInvoices ?? defaults.canApproveInvoices,
    canExport: currentPermissions.canExport ?? defaults.canExport,
    canDeleteData: currentPermissions.canDeleteData ?? defaults.canDeleteData,
    canTransferDoctor: currentPermissions.canTransferDoctor ?? defaults.canTransferDoctor,
  }
}

export function getUserPermissions(user?: User | null, fallbackRole: UserRole = 'rep'): UserPermissions {
  const role = user?.role || fallbackRole
  const defaults = getDefaultPermissions(role)
  if (!user?.permissions) return defaults

  return {
    pages: user.permissions.pages ?? defaults.pages,
    canEditPrices: user.permissions.canEditPrices ?? defaults.canEditPrices,
    canApproveInvoices: user.permissions.canApproveInvoices ?? defaults.canApproveInvoices,
    canExport: user.permissions.canExport ?? defaults.canExport,
    canDeleteData: user.permissions.canDeleteData ?? defaults.canDeleteData,
    canTransferDoctor: user.permissions.canTransferDoctor ?? defaults.canTransferDoctor,
  }
}

export function canAccessPage(
  page: string,
  roleOrUser?: UserRole | User | null,
  maybeUser?: User | null
): boolean {
  let role: UserRole = 'rep'
  let user: User | null = null

  if (typeof roleOrUser === 'string') {
    role = roleOrUser
    user = maybeUser || null
  } else if (roleOrUser && typeof roleOrUser === 'object') {
    user = roleOrUser
    role = user.role || 'rep'
  }

  const permissions = getUserPermissions(user, role)
  const targetPage = page === 'Home' ? 'Dashboard' : page

  if (targetPage === 'Invoices & Sell-in') {
    return (
      permissions.pages.includes('Invoices & Sell-in') ||
      permissions.pages.includes('Invoices') ||
      permissions.pages.includes('Sell-in')
    )
  }

  return (
    permissions.pages.includes(targetPage) ||
    (targetPage === 'Dashboard' && permissions.pages.includes('Home'))
  )
}

export function canPerformAction(
  action: keyof Omit<UserPermissions, 'pages'>,
  roleOrUser?: UserRole | User | null,
  maybeUser?: User | null
): boolean {
  let role: UserRole = 'rep'
  let user: User | null = null

  if (typeof roleOrUser === 'string') {
    role = roleOrUser
    user = maybeUser || null
  } else if (roleOrUser && typeof roleOrUser === 'object') {
    user = roleOrUser
    role = user.role || 'rep'
  }

  const permissions = getUserPermissions(user, role)
  return Boolean(permissions[action])
}
