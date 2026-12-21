'use client'

import React, { useState, useEffect, useCallback } from 'react'
import {
  Plus,
  Pencil,
  Check,
  Shield,
  Users as UsersIcon,
  AlertTriangle,
  UserCheck,
  UserX,
  Search,
  RefreshCw,
  GitFork,
  Power,
  ChevronLeft,
  ChevronRight,
  Send,
} from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useAuth, type UserRole, type User, type UserPermissions } from '@/lib/auth'
import {
  ALL_STANDARD_PAGES,
  ALL_OPERATIONAL_PAGES,
  ALL_ADMIN_PAGES,
  getDefaultPermissions,
  sanitizeRolePermissions,
  ROLE_ALLOWED_PAGES,
} from '@/lib/auth/permissions'
import * as adminService from '@/lib/admin/admin-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { useT } from '@/lib/i18n'

export interface UserListTableProps {
  initialTab?: 'all' | 'pending' | 'hierarchy'
}

const ROLE_DISPLAY_NAMES: Record<string, string> = {
  admin: 'Administrator',
  business_unit_manager: 'Business Unit Manager',
  first_line_manager: 'First Line Manager',
  marketing_manager: 'Marketing Manager',
  rep: 'Medical Representative',
}

export function UserListTable({ initialTab = 'all' }: UserListTableProps) {
  const { t } = useT()
  const { user: currentUser } = useAuth()
  const isAdmin = currentUser?.role === 'admin'

  const [activeTab, setActiveTab] = useState<'all' | 'pending' | 'hierarchy'>(initialTab)

  // Data states
  const [users, setUsers] = useState<User[]>([])
  const [totalUsers, setTotalUsers] = useState(0)
  const [currentPage, setCurrentPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [pendingUsers, setPendingUsers] = useState<any[]>([])
  const [hierarchy, setHierarchy] = useState<adminService.HierarchyNode[]>([])
  const [permissionDefs, setPermissionDefs] = useState<adminService.PermissionDefinitionsResult | null>(null)

  // Loading & error states
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [toastMessage, setToastMessage] = useState<string | null>(null)

  // Filters
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')

  // Edit Employee & Permissions Drawer state
  const [editingUser, setEditingUser] = useState<User | null>(null)
  const [editName, setEditName] = useState('')
  const [editPhone, setEditPhone] = useState('')
  const [editRole, setEditRole] = useState<UserRole>('rep')
  const [editRegion, setEditRegion] = useState('')
  const [editManagerId, setEditManagerId] = useState('')
  const [editPermissions, setEditPermissions] = useState<UserPermissions>(getDefaultPermissions('rep'))
  const [editError, setEditError] = useState<string | null>(null)
  const [isSavingEdit, setIsSavingEdit] = useState(false)

  // Add Employee / Send Invitation Drawer state
  const [isAddOpen, setIsAddOpen] = useState(false)
  const [addName, setAddName] = useState('')
  const [addEmail, setAddEmail] = useState('')
  const [addRole, setAddRole] = useState<UserRole>('rep')
  const [addRegion, setAddRegion] = useState('Central region')
  const [addManagerId, setAddManagerId] = useState('')
  const [addPermissions, setAddPermissions] = useState<UserPermissions>(getDefaultPermissions('rep'))
  const [addError, setAddError] = useState<string | null>(null)
  const [isSavingAdd, setIsSavingAdd] = useState(false)

  // Approve pending registration drawer state
  const [approvingUser, setApprovingUser] = useState<any | null>(null)
  const [approveRegion, setApproveRegion] = useState('Central region')
  const [approveManagerId, setApproveManagerId] = useState('')
  const [approveError, setApproveError] = useState<string | null>(null)
  const [isSavingApprove, setIsSavingApprove] = useState(false)

  // Reject pending registration modal state
  const [rejectingUser, setRejectingUser] = useState<any | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectError, setRejectError] = useState<string | null>(null)
  const [isSavingReject, setIsSavingReject] = useState(false)

  const showToast = (msg: string) => {
    setToastMessage(msg)
    setTimeout(() => setToastMessage(null), 5000)
  }

  // Load users list
  const loadUsers = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const activeParam =
        statusFilter === 'active' ? true : statusFilter === 'inactive' ? false : undefined
      const res = await adminService.fetchUsersList({
        search: search.trim() || undefined,
        role: roleFilter !== 'all' ? roleFilter : undefined,
        is_active: activeParam,
        page: currentPage,
        page_size: 20,
      })
      setUsers(res.items)
      setTotalUsers(res.total)
      setTotalPages(res.totalPages)
    } catch (err: any) {
      setError(err.message || 'Failed to fetch users')
    } finally {
      setIsLoading(false)
    }
  }, [search, roleFilter, statusFilter, currentPage])

  // Load pending registrations
  const loadPending = useCallback(async () => {
    try {
      const list = await adminService.fetchPendingRegistrations()
      setPendingUsers(list)
    } catch {
      // Ignored
    }
  }, [])

  // Load hierarchy
  const loadHierarchy = useCallback(async () => {
    try {
      const tree = await adminService.fetchHierarchy()
      setHierarchy(tree)
    } catch {
      // Ignored
    }
  }, [])

  // Load permission definitions
  const loadPermissionDefs = useCallback(async () => {
    try {
      const defs = await adminService.fetchPermissionDefinitions()
      setPermissionDefs(defs)
    } catch {
      // Ignored
    }
  }, [])

  useEffect(() => {
    if (activeTab === 'all') {
      loadUsers()
    } else if (activeTab === 'pending') {
      loadPending()
    } else if (activeTab === 'hierarchy') {
      loadHierarchy()
    }
  }, [activeTab, loadUsers, loadPending, loadHierarchy])

  useEffect(() => {
    loadPending()
    loadPermissionDefs()
  }, [loadPending, loadPermissionDefs])

  useLiveRefresh(['users'], () => {
    void loadUsers()
    void loadPending()
    void loadHierarchy()
  })

  // ─── Edit Employee Handlers ─────────────────────────────────
  const handleOpenEdit = (u: User) => {
    setEditingUser(u)
    setEditName(u.name)
    setEditPhone(u.phone || '')
    setEditRole(u.role)
    setEditRegion(u.region || '')
    setEditManagerId(u.managerId || '')
    const basePerms = u.permissions || getDefaultPermissions(u.role)
    setEditPermissions({
      pages: Array.isArray(basePerms.pages) ? [...basePerms.pages] : [],
      canEditPrices: Boolean(basePerms.canEditPrices),
      canApproveInvoices: Boolean(basePerms.canApproveInvoices),
      canExport: Boolean(basePerms.canExport),
      canDeleteData: Boolean(basePerms.canDeleteData),
      canTransferDoctor: Boolean(basePerms.canTransferDoctor),
    })
    setEditError(null)
  }

  const handleEditRoleChange = (newRole: UserRole) => {
    setEditRole(newRole)
    setEditPermissions((prev) => sanitizeRolePermissions(newRole, prev))
  }

  const handleTogglePage = (pg: string) => {
    setEditPermissions((prev) => {
      const current = prev.pages || []
      const exists = current.includes(pg)
      const next = exists ? current.filter((p) => p !== pg) : [...current, pg]
      return { ...prev, pages: next }
    })
  }

  const handleToggleAction = (actionKey: keyof Omit<UserPermissions, 'pages'>) => {
    setEditPermissions((prev) => ({
      ...prev,
      [actionKey]: !prev[actionKey],
    }))
  }

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editingUser) return
    setIsSavingEdit(true)
    setEditError(null)

    try {
      // 1. Update Profile & Role & Manager
      await adminService.updateEmployee(editingUser.id, {
        full_name: editName.trim(),
        phone: editPhone.trim() || undefined,
        role: editRole,
        manager_id: editManagerId || null,
        region: editRegion.trim() || null,
      })

      // 2. Update Permissions
      await adminService.updateEmployeePermissions(editingUser.id, {
        pages: editPermissions.pages,
        can_edit_prices: editPermissions.canEditPrices,
        can_approve_invoices: editPermissions.canApproveInvoices,
        can_export: editPermissions.canExport,
        can_delete_data: editPermissions.canDeleteData,
        can_transfer_doctor: editPermissions.canTransferDoctor,
      })

      showToast(`Updated employee details and permissions for ${editName.trim()}`)
      setEditingUser(null)
      loadUsers()
    } catch (err: any) {
      setEditError(err.message || 'Failed to save employee changes')
    } finally {
      setIsSavingEdit(false)
    }
  }

  // ─── Activate / Deactivate ──────────────────────────────────
  const handleToggleActive = async (u: User) => {
    try {
      if (u.status === 'active') {
        const confirmDeactivate = window.confirm(
          `Are you sure you want to deactivate ${u.name}? All active sessions will be terminated.`
        )
        if (!confirmDeactivate) return
        await adminService.deactivateEmployee(u.id)
        showToast(`Deactivated ${u.name}`)
      } else {
        await adminService.activateEmployee(u.id)
        showToast(`Activated ${u.name}`)
      }
      loadUsers()
    } catch (err: any) {
      showToast(`Action failed: ${err.message}`)
    }
  }

  // ─── Add Employee & Send Invitation ─────────────────────────
  const handleAddSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsSavingAdd(true)
    setAddError(null)

    try {
      const invRes = await adminService.createEmployeeInvitation({
        email: addEmail.trim().toLowerCase(),
        full_name: addName.trim(),
        role: addRole,
        manager_id: addManagerId || null,
        region: addRegion || null,
        pages: addPermissions.pages,
        can_edit_prices: addPermissions.canEditPrices,
        can_approve_invoices: addPermissions.canApproveInvoices,
        can_export: addPermissions.canExport,
        can_delete_data: addPermissions.canDeleteData,
      })

      if (invRes?.delivery_status === 'delivery_failed') {
        const errDetail = invRes.delivery_error ? ` (${invRes.delivery_error})` : ''
        showToast(`Employee created, but invitation email could not be sent.${errDetail}`)
      } else {
        showToast('Invitation sent successfully. Awaiting employee acceptance.')
      }
      setIsAddOpen(false)
      setAddName('')
      setAddEmail('')
      loadUsers()
    } catch (err: any) {
      setAddError(err.message || 'Failed to create employee invitation')
    } finally {
      setIsSavingAdd(false)
    }
  }

  const [resendingUserId, setResendingUserId] = useState<string | null>(null)

  const handleResendInvitation = async (u: User) => {
    if (resendingUserId) return
    setResendingUserId(u.id)
    try {
      const invRes = await adminService.resendUserInvitation(u.id)
      if (invRes?.delivery_status === 'delivery_failed') {
        const errDetail = invRes.delivery_error ? ` (${invRes.delivery_error})` : ''
        showToast(`Invitation email could not be sent.${errDetail}`)
      } else {
        showToast('Invitation sent successfully. Awaiting employee acceptance.')
      }
      loadUsers()
    } catch (err: any) {
      showToast(`Resend failed: ${err.message || 'Unable to resend invitation'}`)
    } finally {
      setResendingUserId(null)
    }
  }

  // ─── Approve Pending Registration ───────────────────────────
  const handleOpenApprove = (u: any) => {
    setApprovingUser(u)
    setApproveRegion('Central region')
    setApproveManagerId('')
    setApproveError(null)
  }

  const handleConfirmApprove = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!approvingUser) return
    setIsSavingApprove(true)
    setApproveError(null)

    try {
      await adminService.approveRegistration(approvingUser.id, {
        manager_id: approveManagerId || null,
        region: approveRegion || null,
      })
      showToast(`Registration approved for ${approvingUser.full_name}`)
      setApprovingUser(null)
      loadPending()
      loadUsers()
    } catch (err: any) {
      setApproveError(err.message || 'Failed to approve registration')
    } finally {
      setIsSavingApprove(false)
    }
  }

  // ─── Reject Pending Registration ────────────────────────────
  const handleOpenReject = (u: any) => {
    setRejectingUser(u)
    setRejectReason('')
    setRejectError(null)
  }

  const handleConfirmReject = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!rejectingUser) return
    if (!rejectReason.trim()) {
      setRejectError('Please specify a rejection reason.')
      return
    }
    setIsSavingReject(true)
    setRejectError(null)

    try {
      await adminService.rejectRegistration(rejectingUser.id, rejectReason.trim())
      showToast(`Registration rejected for ${rejectingUser.full_name}`)
      setRejectingUser(null)
      loadPending()
    } catch (err: any) {
      setRejectError(err.message || 'Failed to reject registration')
    } finally {
      setIsSavingReject(false)
    }
  }

  // Eligible Managers Filter Helper
  const eligibleManagers = users.filter(
    (u) =>
      u.status === 'active' &&
      (u.role === 'admin' || u.role === 'business_unit_manager' || u.role === 'first_line_manager')
  )

  return (
    <div>
      {/* Navigation Tabs */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: '20px',
          flexWrap: 'wrap',
          gap: '12px',
        }}
      >
        <div
          style={{
            display: 'inline-flex',
            background: 'var(--input-bg)',
            borderRadius: '12px',
            padding: '4px',
          }}
        >
          <button
            type="button"
            onClick={() => setActiveTab('all')}
            style={{
              padding: '8px 18px',
              borderRadius: '10px',
              border: 'none',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              background: activeTab === 'all' ? 'var(--card-bg, #fff)' : 'transparent',
              color: activeTab === 'all' ? 'var(--heading-text)' : 'var(--muted-text)',
              boxShadow: activeTab === 'all' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none',
              transition: 'all 0.15s ease',
            }}
          >
            {t('admin.users.allUsers')} ({totalUsers})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('pending')}
            style={{
              padding: '8px 18px',
              borderRadius: '10px',
              border: 'none',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              background: activeTab === 'pending' ? 'var(--card-bg, #fff)' : 'transparent',
              color: activeTab === 'pending' ? 'var(--heading-text)' : 'var(--muted-text)',
              boxShadow: activeTab === 'pending' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              transition: 'all 0.15s ease',
            }}
          >
            {t('admin.users.pendingRequests')}
            {pendingUsers.length > 0 && (
              <span
                style={{
                  background: 'var(--amber, #f59e0b)',
                  color: '#fff',
                  borderRadius: '999px',
                  padding: '1px 7px',
                  fontSize: '11px',
                  fontWeight: 700,
                }}
              >
                {pendingUsers.length}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('hierarchy')}
            style={{
              padding: '8px 18px',
              borderRadius: '10px',
              border: 'none',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
              background: activeTab === 'hierarchy' ? 'var(--card-bg, #fff)' : 'transparent',
              color: activeTab === 'hierarchy' ? 'var(--heading-text)' : 'var(--muted-text)',
              boxShadow: activeTab === 'hierarchy' ? '0 1px 3px rgba(0,0,0,0.1)' : 'none',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              transition: 'all 0.15s ease',
            }}
          >
            <GitFork size={14} /> Reporting Hierarchy
          </button>
        </div>

        {activeTab === 'all' && (
          <Button variant="primary" onClick={() => setIsAddOpen(true)}>
            <Plus data-icon="inline-start" /> Invite Employee
          </Button>
        )}
      </div>

      {/* ─── TAB 1: ALL USERS ─────────────────────────────────────── */}
      {activeTab === 'all' && (
        <div>
          {/* Filters Bar */}
          <div
            style={{
              display: 'flex',
              gap: '12px',
              marginBottom: '16px',
              flexWrap: 'wrap',
              alignItems: 'center',
            }}
          >
            <div style={{ position: 'relative', flex: '1', minWidth: '220px' }}>
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name, email, or phone..."
                style={{
                  width: '100%',
                  padding: '8px 12px 8px 36px',
                  borderRadius: '8px',
                  border: '1px solid var(--border-soft)',
                  background: 'var(--surface)',
                  fontSize: '13px',
                }}
              />
              <Search
                size={16}
                style={{
                  position: 'absolute',
                  left: '12px',
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: 'var(--muted-text)',
                }}
              />
            </div>

            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              style={{
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface)',
                fontSize: '13px',
              }}
            >
              <option value="all">All Roles</option>
              <option value="admin">Administrator</option>
              <option value="business_unit_manager">Business Unit Manager</option>
              <option value="first_line_manager">First Line Manager</option>
              <option value="marketing_manager">Marketing Manager</option>
              <option value="rep">Medical Representative</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft)',
                background: 'var(--surface)',
                fontSize: '13px',
              }}
            >
              <option value="all">All Statuses</option>
              <option value="active">Active Only</option>
              <option value="inactive">Inactive Only</option>
            </select>

            <Button variant="secondary" onClick={loadUsers} loading={isLoading}>
              <RefreshCw size={14} /> Refresh
            </Button>
          </div>

          {error && (
            <div
              style={{
                padding: '12px',
                borderRadius: '8px',
                background: 'rgba(239, 68, 68, 0.12)',
                color: 'var(--rose-text)',
                marginBottom: '16px',
                fontSize: '13px',
              }}
            >
              {error}
            </div>
          )}

          {users.length === 0 && !isLoading ? (
            <div
              className="panel"
              style={{ padding: '40px 20px', textAlign: 'center', color: 'var(--muted-text)' }}
            >
              <UsersIcon style={{ width: '32px', height: '32px', margin: '0 auto 12px', opacity: 0.5 }} />
              <div style={{ fontWeight: 600, color: 'var(--heading-text)', marginBottom: '4px' }}>
                No employees found
              </div>
              <p style={{ margin: 0, fontSize: '13px' }}>
                Try adjusting your search filters or invite a new employee.
              </p>
            </div>
          ) : (
            <div className="collection-list">
              {users.map((u) => {
                const managerName = users.find((m) => m.id === u.managerId)?.name
                return (
                  <div key={u.id} className="collection-item" style={{ alignItems: 'center' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>{u.name}</strong>
                        <span
                          style={{
                            fontSize: '11px',
                            fontWeight: 600,
                            padding: '2px 8px',
                            borderRadius: '99px',
                            background: 'var(--surface-raised)',
                            border: '1px solid var(--border-soft)',
                          }}
                        >
                          {ROLE_DISPLAY_NAMES[u.role] || u.role}
                        </span>
                        {u.region && (
                          <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                            · {u.region}
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '4px' }}>
                        {u.email} {u.phone ? `· ${u.phone}` : ''}
                        {managerName ? ` · Reports to: ${managerName}` : ''}
                      </div>
                      {u.latestInvitation?.status === 'Delivery Failed' && u.latestInvitation.deliveryError && (
                        <div style={{ fontSize: '11px', color: 'var(--rose, #d9798b)', marginTop: '4px' }}>
                          Delivery failed: {u.latestInvitation.deliveryError}
                        </div>
                      )}
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0, flexWrap: 'wrap' }}>
                      <StatusPill status={u.status === 'active' ? 'Active' : 'Inactive'} />
                      <span
                        style={{
                          fontSize: '11px',
                          fontWeight: 600,
                          padding: '2px 8px',
                          borderRadius: '99px',
                          background: u.emailVerified ? 'rgba(62, 154, 120, 0.12)' : 'rgba(217, 121, 139, 0.12)',
                          color: u.emailVerified ? 'var(--story-em, #3e9a78)' : 'var(--rose, #d9798b)',
                        }}
                      >
                        {u.emailVerified ? 'Verified' : 'Not Verified'}
                      </span>
                      {u.latestInvitation && (
                        <span
                          style={{
                            fontSize: '11px',
                            fontWeight: 600,
                            padding: '2px 8px',
                            borderRadius: '99px',
                            background:
                              u.latestInvitation.status === 'Delivery Failed' || u.latestInvitation.status === 'Expired'
                                ? 'rgba(217, 121, 139, 0.14)'
                                : u.latestInvitation.status === 'Accepted' || u.latestInvitation.status === 'Sent'
                                ? 'rgba(62, 154, 120, 0.14)'
                                : 'var(--surface-raised)',
                            color:
                              u.latestInvitation.status === 'Delivery Failed' || u.latestInvitation.status === 'Expired'
                                ? 'var(--rose, #d9798b)'
                                : u.latestInvitation.status === 'Accepted' || u.latestInvitation.status === 'Sent'
                                ? 'var(--story-em, #3e9a78)'
                                : 'var(--muted-text)',
                            border: '1px solid var(--border-soft)',
                          }}
                        >
                          Invite: {u.latestInvitation.status}
                        </span>
                      )}

                      {!u.emailVerified && (
                        <Button
                          variant="secondary"
                          onClick={() => handleResendInvitation(u)}
                          loading={resendingUserId === u.id}
                          disabled={resendingUserId === u.id}
                          style={{ padding: '6px 12px', fontSize: '12px' }}
                        >
                          <Send size={13} data-icon="inline-start" /> Resend Invitation
                        </Button>
                      )}

                      <button
                        onClick={() => handleToggleActive(u)}
                        title={u.status === 'active' ? 'Deactivate employee' : 'Activate employee'}
                        style={{
                          background: 'none',
                          border: 'none',
                          cursor: 'pointer',
                          color: u.status === 'active' ? 'var(--rose, #d9798b)' : 'var(--story-em, #3e9a78)',
                          padding: '6px',
                          borderRadius: '6px',
                        }}
                      >
                        <Power size={16} />
                      </button>

                      <Button
                        variant="secondary"
                        onClick={() => handleOpenEdit(u)}
                        style={{ padding: '6px 12px', fontSize: '12px' }}
                      >
                        <Pencil size={13} data-icon="inline-start" /> Edit & Permissions
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {/* Pagination */}
          {totalPages > 1 && (
            <div
              style={{
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: '12px',
                marginTop: '20px',
              }}
            >
              <Button
                variant="secondary"
                disabled={currentPage <= 1}
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft size={16} /> Prev
              </Button>
              <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
                Page {currentPage} of {totalPages}
              </span>
              <Button
                variant="secondary"
                disabled={currentPage >= totalPages}
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              >
                Next <ChevronRight size={16} />
              </Button>
            </div>
          )}
        </div>
      )}

      {/* ─── TAB 2: PENDING REGISTRATIONS ─────────────────────────── */}
      {activeTab === 'pending' && (
        <div>
          {pendingUsers.length === 0 ? (
            <div
              className="panel"
              style={{ padding: '40px 20px', textAlign: 'center', color: 'var(--muted-text)' }}
            >
              <UsersIcon style={{ width: '32px', height: '32px', margin: '0 auto 12px', opacity: 0.5 }} />
              <div style={{ fontWeight: 600, color: 'var(--heading-text)', marginBottom: '4px' }}>
                {t('admin.users.noPending')}
              </div>
              <p style={{ margin: 0, fontSize: '13px' }}>
                {t('admin.users.noPendingDesc')}
              </p>
            </div>
          ) : (
            <div className="collection-list">
              {pendingUsers.map((req) => (
                <div key={req.id} className="collection-item" style={{ alignItems: 'center' }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
                        {req.full_name}
                      </strong>
                      {req.is_email_verified ? (
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '4px',
                            color: 'var(--story-em, #3e9a78)',
                            background: 'rgba(62, 154, 120, 0.1)',
                            padding: '2px 8px',
                            borderRadius: '99px',
                            fontSize: '11px',
                            fontWeight: 600,
                          }}
                        >
                          <Check size={12} /> {t('admin.users.emailVerified')}
                        </span>
                      ) : (
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '4px',
                            color: 'var(--amber-text, #d97706)',
                            background: 'rgba(217, 119, 6, 0.1)',
                            padding: '2px 8px',
                            borderRadius: '99px',
                            fontSize: '11px',
                            fontWeight: 600,
                          }}
                        >
                          <AlertTriangle size={12} /> {t('admin.users.unverifiedEmail')}
                        </span>
                      )}
                    </div>
                    <span
                      style={{
                        fontSize: '12px',
                        color: 'var(--muted-text)',
                        display: 'block',
                        marginTop: '4px',
                      }}
                    >
                      {req.email} · {req.phone || t('admin.users.noPhone')} · Registered:{' '}
                      {req.created_at ? req.created_at.slice(0, 10) : 'Recent'}
                    </span>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
                    <Button
                      variant="primary"
                      onClick={() => handleOpenApprove(req)}
                      disabled={!req.is_email_verified}
                      style={{ padding: '6px 14px', fontSize: '13px' }}
                    >
                      <UserCheck data-icon="inline-start" size={14} /> {t('common.approve')}
                    </Button>
                    <Button
                      variant="text"
                      onClick={() => handleOpenReject(req)}
                      style={{
                        padding: '6px 14px',
                        fontSize: '13px',
                        color: 'var(--rose, #d9798b)',
                      }}
                    >
                      <UserX data-icon="inline-start" size={14} /> {t('common.reject')}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ─── TAB 3: REPORTING HIERARCHY ───────────────────────────── */}
      {activeTab === 'hierarchy' && (
        <div className="panel" style={{ padding: '24px' }}>
          <div style={{ marginBottom: '16px' }}>
            <h3 style={{ margin: 0, fontSize: '16px', color: 'var(--heading-text)' }}>
              Organizational Reporting Lines
            </h3>
            <p style={{ margin: '4px 0 0', fontSize: '12px', color: 'var(--muted-text)' }}>
              Enforced Structure: Admin → BUM → FLM → Rep. Marketing Manager reports directly to Admin.
            </p>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            {hierarchy.map((root) => (
              <HierarchyItem key={root.id} node={root} level={0} />
            ))}
          </div>
        </div>
      )}

      {/* ─── MODAL: EDIT EMPLOYEE & PERMISSIONS ───────────────────── */}
      {editingUser && (
        <StandardModal
          title={`Edit: ${editingUser.name}`}
          kicker="USER MANAGEMENT & PERMISSIONS"
          isOpen={Boolean(editingUser)}
          onClose={() => setEditingUser(null)}
          size="md"
          isForm
          onSubmit={handleSaveEdit}
          closeDisabled={isSavingEdit}
          error={editError}
          footer={
            <>
              <Button variant="secondary" type="button" onClick={() => setEditingUser(null)} disabled={isSavingEdit}>
                {t('common.cancel')}
              </Button>
              <Button variant="primary" type="submit" loading={isSavingEdit}>
                <Check data-icon="inline-start" /> {t('admin.users.saveChanges')}
              </Button>
            </>
          }
        >

            <div className="form-grid" style={{ gridTemplateColumns: '1fr', gap: '16px', flex: 1 }}>
              <label>
                Full Name
                <input
                  required
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                />
              </label>

              <label>
                Phone
                <input
                  value={editPhone}
                  onChange={(e) => setEditPhone(e.target.value)}
                  placeholder="+20 100 000 0000"
                />
              </label>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <label>
                  Role
                  <select
                    value={editRole}
                    onChange={(e) => handleEditRoleChange(e.target.value as UserRole)}
                    disabled={currentUser?.id === editingUser.id}
                  >
                    <option value="rep">Medical Representative</option>
                    <option value="first_line_manager">First Line Manager</option>
                    <option value="business_unit_manager">Business Unit Manager</option>
                    <option value="marketing_manager">Marketing Manager</option>
                    <option value="admin">Administrator</option>
                  </select>
                </label>

                <label>
                  Region
                  <input
                    value={editRegion}
                    onChange={(e) => setEditRegion(e.target.value)}
                    placeholder="e.g. Cairo Central"
                  />
                </label>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                <label>
                  Direct Manager
                  <select
                    value={editManagerId}
                    onChange={(e) => setEditManagerId(e.target.value)}
                    disabled={editRole === 'admin'}
                  >
                    <option value="">(None / Direct to Admin)</option>
                    {eligibleManagers
                      .filter((m) => m.id !== editingUser.id)
                      .map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name} ({ROLE_DISPLAY_NAMES[m.role] || m.role})
                        </option>
                      ))}
                  </select>
                </label>
              </div>

              {/* Grouped Checklist: Permissions */}
              <div
                style={{
                  borderTop: '1px solid var(--border-soft)',
                  paddingTop: '16px',
                  marginTop: '8px',
                }}
              >
                <div style={{ marginBottom: '12px' }}>
                  <span className="eyebrow" style={{ margin: 0 }}>
                    CONFIGURABLE PERMISSIONS
                  </span>
                  <p style={{ margin: '4px 0 0', fontSize: '11px', color: 'var(--muted-text)' }}>
                    Permissions respect approved role ceilings. Admin can grant overrides within ceiling.
                  </p>
                </div>

                {/* Page Access Checklist */}
                <div style={{ marginBottom: '16px' }}>
                  <div
                    style={{
                      fontSize: '12px',
                      fontWeight: 700,
                      color: 'var(--heading-text)',
                      marginBottom: '8px',
                    }}
                  >
                    Workspace Page Access
                  </div>
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr',
                      gap: '8px',
                      maxHeight: '240px',
                      overflowY: 'auto',
                      padding: '4px',
                    }}
                  >
                    {(() => {
                      const isSelf = currentUser?.id === editingUser.id
                      const roleDef = permissionDefs?.roles.find((r) => r.role === editRole)
                      const displayPages = Array.from(
                        new Set([
                          ...ALL_OPERATIONAL_PAGES,
                          ...(roleDef?.allowed_pages ?? []),
                        ]).difference(new Set(ALL_ADMIN_PAGES.filter((p) => p !== 'Territories' && p !== 'Products & Batches'))),
                      )
                      return displayPages.map((pg) => {
                        const isChecked = editPermissions.pages?.includes(pg)
                        const isDisabled = isSavingEdit || isSelf
                        return (
                          <label
                            key={pg}
                            style={{
                              display: 'flex',
                              flexDirection: 'row',
                              alignItems: 'center',
                              gap: '8px',
                              padding: '6px 8px',
                              borderRadius: '6px',
                              background: 'var(--surface-raised)',
                              border: '1px solid var(--border-soft)',
                              opacity: isDisabled ? 0.45 : 1,
                              cursor: isDisabled ? 'not-allowed' : 'pointer',
                              fontSize: '12px',
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={Boolean(isChecked)}
                              onChange={() => handleTogglePage(pg)}
                              disabled={isDisabled}
                              style={{ accentColor: 'var(--ocean)' }}
                            />
                            <span>{pg}</span>
                          </label>
                        )
                      })
                    })()}
                  </div>
                </div>

                {/* Action Permissions */}
                <div>
                  <div
                    style={{
                      fontSize: '12px',
                      fontWeight: 700,
                      color: 'var(--heading-text)',
                      marginBottom: '8px',
                    }}
                  >
                    Action Permissions
                  </div>
                  {(() => {
                    const isSelf = currentUser?.id === editingUser.id
                    const isDisabled = isSavingEdit || isSelf
                    const actionItems: Array<{
                      key: keyof Omit<UserPermissions, 'pages'>
                      label: string
                    }> = [
                      { key: 'canApproveInvoices', label: 'Approve & issue invoices' },
                      { key: 'canEditPrices', label: 'Edit product prices' },
                      { key: 'canExport', label: 'Export data' },
                      { key: 'canTransferDoctor', label: 'Transfer doctor' },
                      { key: 'canDeleteData', label: 'Delete draft data' },
                    ]

                    return (
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                        {actionItems.map((item) => (
                          <label
                            key={item.key}
                            style={{
                              display: 'flex',
                              flexDirection: 'row',
                              alignItems: 'center',
                              gap: '8px',
                              padding: '8px',
                              borderRadius: '6px',
                              background: 'var(--surface-raised)',
                              border: '1px solid var(--border-soft)',
                              opacity: isDisabled ? 0.45 : 1,
                              cursor: isDisabled ? 'not-allowed' : 'pointer',
                              fontSize: '12px',
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={Boolean(editPermissions[item.key])}
                              onChange={() => handleToggleAction(item.key)}
                              disabled={isDisabled}
                              style={{ accentColor: 'var(--ocean)' }}
                            />
                            <span>{item.label}</span>
                          </label>
                        ))}
                      </div>
                    )
                  })()}
                </div>
              </div>
            </div>

        </StandardModal>
      )}

      {/* ─── MODAL: INVITE NEW EMPLOYEE ──────────────────────────── */}
      <StandardModal
        title="Invite New Employee"
        kicker="EMPLOYEE ONBOARDING"
        isOpen={isAddOpen}
        onClose={() => setIsAddOpen(false)}
        size="md"
        isForm
        onSubmit={handleAddSubmit}
        closeDisabled={isSavingAdd}
        error={addError}
        footer={
          <>
            <Button variant="secondary" type="button" onClick={() => setIsAddOpen(false)} disabled={isSavingAdd}>
              {t('common.cancel')}
            </Button>
            <Button variant="primary" type="submit" loading={isSavingAdd}>
              <Send data-icon="inline-start" /> Send Invitation
            </Button>
          </>
        }
      >

          <div className="form-grid" style={{ gridTemplateColumns: '1fr', gap: '16px', flex: 1 }}>
            <label>
              Full Name *
              <input
                required
                value={addName}
                onChange={(e) => setAddName(e.target.value)}
                placeholder="e.g. Omar Tarek"
              />
            </label>

            <label>
              Work Email Address *
              <input
                required
                type="email"
                value={addEmail}
                onChange={(e) => setAddEmail(e.target.value)}
                placeholder="omar.tarek@navigen.com"
              />
            </label>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <label>
                Assigned Role *
                <select
                  value={addRole}
                  onChange={(e) => {
                    const r = e.target.value as UserRole
                    setAddRole(r)
                    setAddPermissions(getDefaultPermissions(r))
                  }}
                >
                  <option value="rep">Medical Representative</option>
                  <option value="first_line_manager">First Line Manager</option>
                  <option value="business_unit_manager">Business Unit Manager</option>
                  <option value="marketing_manager">Marketing Manager</option>
                  <option value="admin">Administrator</option>
                </select>
              </label>

              <label>
                Region
                <input
                  value={addRegion}
                  onChange={(e) => setAddRegion(e.target.value)}
                  placeholder="e.g. Delta, Alexandria"
                />
              </label>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
              <label>
                Direct Manager
                <select
                  value={addManagerId}
                  onChange={(e) => setAddManagerId(e.target.value)}
                  disabled={addRole === 'admin'}
                >
                  <option value="">(None / Direct to Admin)</option>
                  {eligibleManagers.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({ROLE_DISPLAY_NAMES[m.role] || m.role})
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>

      </StandardModal>

      {/* ─── MODAL: APPROVE REGISTRATION ─────────────────────────── */}
      {approvingUser && (
        <StandardModal
          title={`Approve: ${approvingUser.full_name}`}
          kicker="ACCOUNT APPROVAL"
          isOpen={Boolean(approvingUser)}
          onClose={() => setApprovingUser(null)}
          size="sm"
          isForm
          onSubmit={handleConfirmApprove}
          closeDisabled={isSavingApprove}
          error={approveError}
          footer={
            <>
              <Button variant="secondary" type="button" onClick={() => setApprovingUser(null)} disabled={isSavingApprove}>
                {t('common.cancel')}
              </Button>
              <Button variant="primary" type="submit" loading={isSavingApprove}>
                <Check data-icon="inline-start" /> Approve Account
              </Button>
            </>
          }
        >

            <div className="form-grid" style={{ gridTemplateColumns: '1fr', gap: '16px', flex: 1 }}>
              <label>
                Region Assignment
                <input
                  value={approveRegion}
                  onChange={(e) => setApproveRegion(e.target.value)}
                  placeholder="e.g. Cairo Central"
                />
              </label>

              <label>
                Direct Manager
                <select
                  value={approveManagerId}
                  onChange={(e) => setApproveManagerId(e.target.value)}
                >
                  <option value="">(None / Direct to Admin)</option>
                  {eligibleManagers.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({ROLE_DISPLAY_NAMES[m.role] || m.role})
                    </option>
                  ))}
                </select>
              </label>
            </div>

        </StandardModal>
      )}

      {/* ─── MODAL: REJECT REGISTRATION ──────────────────────────── */}
      {rejectingUser && (
        <StandardModal
          title={`Reject: ${rejectingUser.full_name}`}
          kicker="REJECT REGISTRATION"
          isOpen={Boolean(rejectingUser)}
          onClose={() => setRejectingUser(null)}
          size="sm"
          isForm
          onSubmit={handleConfirmReject}
          closeDisabled={isSavingReject}
          error={rejectError}
          footer={
            <>
              <Button variant="secondary" type="button" onClick={() => setRejectingUser(null)} disabled={isSavingReject}>
                {t('common.cancel')}
              </Button>
              <Button
                variant="primary"
                type="submit"
                loading={isSavingReject}
                style={{ background: 'var(--rose, #d9798b)', borderColor: 'var(--rose, #d9798b)' }}
              >
                Reject Registration
              </Button>
            </>
          }
        >

            <div className="form-grid" style={{ gridTemplateColumns: '1fr', gap: '16px' }}>
              <label>
                Rejection Reason *
                <textarea
                  required
                  rows={4}
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="State the reason for rejecting this registration (will be recorded in audit log)..."
                  style={{
                    padding: '8px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--input-bg)',
                    fontSize: '13px',
                  }}
                />
              </label>
            </div>
        </StandardModal>
      )}

      {/* Toast */}
      {toastMessage && (
        <div
          style={{
            position: 'fixed',
            bottom: '24px',
            right: '24px',
            background: 'var(--navy)',
            color: 'var(--text-on-dark)',
            padding: '12px 18px',
            borderRadius: '12px',
            boxShadow: 'var(--shadow)',
            fontSize: '13px',
            zIndex: 9999,
          }}
        >
          {toastMessage}
        </div>
      )}
    </div>
  )
}

function HierarchyItem({ node, level }: { node: adminService.HierarchyNode; level: number }) {
  return (
    <div style={{ marginInlineStart: `${level * 24}px` }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          padding: '8px 12px',
          borderRadius: '8px',
          background: 'var(--surface-raised)',
          border: '1px solid var(--border-soft)',
        }}
      >
        <span
          style={{
            fontSize: '10px',
            fontWeight: 700,
            padding: '2px 6px',
            borderRadius: '4px',
            background:
              node.role === 'admin'
                ? 'var(--ocean-bg)'
                : node.role === 'business_unit_manager'
                ? 'rgba(16, 185, 129, 0.1)'
                : node.role === 'first_line_manager'
                ? 'rgba(245, 158, 11, 0.1)'
                : 'rgba(99, 102, 241, 0.1)',
            color:
              node.role === 'admin'
                ? 'var(--ocean)'
                : node.role === 'business_unit_manager'
                ? '#10b981'
                : node.role === 'first_line_manager'
                ? '#f59e0b'
                : '#6366f1',
          }}
        >
          {ROLE_DISPLAY_NAMES[node.role] || node.role}
        </span>
        <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>{node.full_name}</strong>
        <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>({node.email})</span>
      </div>

      {node.subordinates && node.subordinates.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '8px' }}>
          {node.subordinates.map((sub) => (
            <HierarchyItem key={sub.id} node={sub} level={level + 1} />
          ))}
        </div>
      )}
    </div>
  )
}
