'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowRightLeft,
  Building2,
  CheckCircle2,
  GitBranch,
  RefreshCw,
  UserCheck,
  UserMinus,
  Users,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import {
  activateEmployee,
  deactivateEmployee,
  fetchHierarchy,
  fetchUsersList,
  reassignManager,
  type HierarchyNode,
} from '@/lib/admin/admin-service'
import type { User } from '@/lib/auth/types'
import { useT } from '@/lib/i18n'

function countSubordinates(node: HierarchyNode): number {
  let count = node.subordinates.length
  for (const child of node.subordinates) {
    count += countSubordinates(child)
  }
  return count
}

function roleBadgeStyle(role: string) {
  switch (role) {
    case 'admin':
      return { bg: 'rgba(192, 132, 252, 0.14)', fg: 'var(--purple-text)', label: 'Admin' }
    case 'business_unit_manager':
      return { bg: 'rgba(128, 170, 211, 0.16)', fg: 'var(--link-text)', label: 'BUM' }
    case 'first_line_manager':
      return { bg: 'var(--green-bg)', fg: 'var(--green-text)', label: 'FLM' }
    case 'marketing_manager':
      return { bg: 'var(--amber-bg)', fg: 'var(--amber-text)', label: 'Marketing' }
    default:
      return { bg: 'var(--input-bg)', fg: 'var(--text-secondary)', label: 'Rep' }
  }
}

export default function AdminOrganizationPage() {
  const { lang } = useT()
  const isAr = lang === 'ar'

  const [hierarchy, setHierarchy] = useState<HierarchyNode[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hierarchyFailed, setHierarchyFailed] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const [reassignTarget, setReassignTarget] = useState<User | null>(null)
  const [selectedManagerId, setSelectedManagerId] = useState<string>('')
  const [savingReassign, setSavingReassign] = useState(false)

  const [statusTarget, setStatusTarget] = useState<User | null>(null)
  const [savingStatus, setSavingStatus] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    setHierarchyFailed(false)
    const errors: string[] = []

    const [hierarchyResult, firstUsersResult] = await Promise.allSettled([
      fetchHierarchy(),
      fetchUsersList({ page: 1, page_size: 100 }),
    ])

    if (hierarchyResult.status === 'fulfilled') {
      setHierarchy(hierarchyResult.value)
    } else {
      setHierarchyFailed(true)
      const msg = hierarchyResult.reason instanceof Error ? hierarchyResult.reason.message : 'Failed to load hierarchy'
      errors.push(`Hierarchy: ${msg}`)
    }

    if (firstUsersResult.status === 'fulfilled') {
      const firstPage = firstUsersResult.value
      const deduped = new Map<string, User>()
      for (const u of firstPage.items) {
        deduped.set(u.id, u)
      }

      if (firstPage.totalPages > 1) {
        const remainingPages = Array.from({ length: firstPage.totalPages - 1 }, (_, i) => i + 2)
        const pageResults = await Promise.allSettled(
          remainingPages.map((p) => fetchUsersList({ page: p, page_size: 100 })),
        )
        for (const r of pageResults) {
          if (r.status === 'fulfilled') {
            for (const u of r.value.items) {
              deduped.set(u.id, u)
            }
          } else {
            const msg = r.reason instanceof Error ? r.reason.message : 'Failed to load additional users page'
            errors.push(`Users: ${msg}`)
          }
        }
      }
      setUsers(Array.from(deduped.values()))
    } else {
      const msg = firstUsersResult.reason instanceof Error ? firstUsersResult.reason.message : 'Failed to load users list'
      errors.push(`Users: ${msg}`)
    }

    if (errors.length > 0) {
      setError(errors.join(' | '))
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    void Promise.resolve().then(() => loadData())
  }, [loadData])

  const userById = useMemo(() => {
    const map = new Map<string, User>()
    for (const u of users) map.set(u.id, u)
    return map
  }, [users])

  const directSubCountMap = useMemo(() => {
    const map = new Map<string, number>()
    for (const u of users) {
      if (u.managerId) {
        map.set(u.managerId, (map.get(u.managerId) || 0) + 1)
      }
    }
    return map
  }, [users])

  const eligibleManagers = useMemo(() => {
    if (!reassignTarget) return []
    return users.filter((u) => {
      if (u.id === reassignTarget.id || u.status !== 'active') return false
      if (reassignTarget.role === 'first_line_manager') {
        return u.role === 'business_unit_manager' || u.role === 'admin'
      }
      if (reassignTarget.role === 'rep') {
        return u.role === 'first_line_manager' || u.role === 'business_unit_manager' || u.role === 'admin'
      }
      if (reassignTarget.role === 'business_unit_manager') {
        return u.role === 'admin'
      }
      return false
    })
  }, [reassignTarget, users])

  const handleOpenReassign = (u: User) => {
    setReassignTarget(u)
    setSelectedManagerId(u.managerId || '')
  }

  const handleConfirmReassign = async () => {
    if (!reassignTarget) return
    setSavingReassign(true)
    setError(null)
    setNotice(null)
    try {
      await reassignManager(reassignTarget.id, selectedManagerId || null)
      setNotice(
        isAr
          ? `تم تحديث الهيكل الإداري للموظف ${reassignTarget.name}`
          : `Updated manager assignment for ${reassignTarget.name}`,
      )
      setReassignTarget(null)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reassign manager')
    } finally {
      setSavingReassign(false)
    }
  }

  const handleConfirmToggleStatus = async () => {
    if (!statusTarget) return
    setSavingStatus(true)
    setError(null)
    setNotice(null)
    try {
      if (statusTarget.status === 'active') {
        await deactivateEmployee(statusTarget.id)
        setNotice(isAr ? `تم تعطيل حساب ${statusTarget.name}` : `Deactivated ${statusTarget.name}`)
      } else {
        await activateEmployee(statusTarget.id)
        setNotice(isAr ? `تم إعادة تفعيل حساب ${statusTarget.name}` : `Reactivated ${statusTarget.name}`)
      }
      setStatusTarget(null)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update user status')
    } finally {
      setSavingStatus(false)
    }
  }

  const renderNode = (node: HierarchyNode, depth = 0) => {
    const u = userById.get(node.id)
    const badge = roleBadgeStyle(node.role)
    const totalSubs = countSubordinates(node)
    const canReassign = node.role === 'first_line_manager' || node.role === 'rep' || node.role === 'business_unit_manager'

    return (
      <div key={node.id} style={{ marginLeft: depth > 0 ? '24px' : 0, marginTop: '10px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            padding: '12px 16px',
            borderRadius: '10px',
            border: '1px solid var(--border-subtle)',
            background: node.is_active ? 'var(--card-bg)' : 'var(--input-bg)',
            opacity: node.is_active ? 1 : 0.72,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
            <span
              style={{
                padding: '3px 10px',
                borderRadius: '999px',
                fontSize: '12px',
                fontWeight: 600,
                background: badge.bg,
                color: badge.fg,
              }}
            >
              {badge.label}
            </span>
            <div>
              <div style={{ fontWeight: 600, fontSize: '14px' }}>{node.full_name}</div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>
                {node.email}
                {totalSubs > 0 ? ` · ${totalSubs} ${isAr ? 'تابع' : 'subordinates'}` : ''}
                {!node.is_active ? ` · ${isAr ? 'معطل' : 'Inactive'}` : ''}
              </div>
            </div>
          </div>

          {u && node.role !== 'admin' && (
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {canReassign && (
                <Button variant="secondary" onClick={() => handleOpenReassign(u)}>
                  <ArrowRightLeft style={{ width: '14px', height: '14px' }} />
                  {isAr ? 'تغيير المدير' : 'Assign / Move'}
                </Button>
              )}
              <Button
                variant={u.status === 'active' ? 'secondary' : 'primary'}
                onClick={() => setStatusTarget(u)}
              >
                {u.status === 'active' ? (
                  <>
                    <UserMinus style={{ width: '14px', height: '14px' }} />
                    {isAr ? 'تعطيل' : 'Deactivate'}
                  </>
                ) : (
                  <>
                    <UserCheck style={{ width: '14px', height: '14px' }} />
                    {isAr ? 'تفعيل' : 'Reactivate'}
                  </>
                )}
              </Button>
            </div>
          )}
        </div>

        {node.subordinates.length > 0 && (
          <div style={{ borderLeft: '2px dashed var(--border-subtle, #cbd5e1)', paddingLeft: '6px' }}>
            {node.subordinates.map((child) => renderNode(child, depth + 1))}
          </div>
        )}
      </div>
    )
  }

  const inactiveUsers = useMemo(
    () => users.filter((u) => u.status === 'disabled'),
    [users],
  )

  return (
    <section className="content">
      <div className="page-intro" style={{ marginBottom: '24px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '16px', flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 320px', minWidth: 0 }}>
          <span className="eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', marginBottom: '10px' }}>
            <GitBranch style={{ width: '13px', height: '13px' }} />
            {isAr ? 'إدارة الهيكل التنظيمي' : 'ORGANIZATION MANAGEMENT'}
          </span>
          <h1 style={{ margin: '0 0 10px', lineHeight: 1.25 }}>
            {isAr ? 'الهيكل التنظيمي والتبعية الإدارية' : 'Organizational Hierarchy & Assignments'}
          </h1>
          <p className="story" style={{ color: 'var(--text-muted, #64748b)', margin: 0, lineHeight: 1.6, maxWidth: '680px' }}>
            {isAr
              ? 'إدارة تبعية مديري الخط الأول والمندوبين وتفعيل أو تعطيل الحسابات دون التأثير على السجلات التاريخية.'
              : 'Assign FLMs to BUMs, assign Reps directly to BUMs or FLMs, and manage user activation while preserving historical records.'}
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', flexShrink: 0 }}>
          <Button variant="secondary" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw style={{ width: '14px', height: '14px' }} />
            {isAr ? 'تحديث' : 'Refresh'}
          </Button>
        </div>
      </div>

      {error && (
        <div
          style={{
            marginBottom: '16px',
            padding: '12px 16px',
            borderRadius: '10px',
            background: 'rgba(220, 38, 38, 0.08)',
            border: '1px solid rgba(220, 38, 38, 0.25)',
            color: '#b91c1c',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <AlertTriangle style={{ width: '16px', height: '16px', flexShrink: 0 }} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div
          style={{
            marginBottom: '16px',
            padding: '12px 16px',
            borderRadius: '10px',
            background: 'rgba(22, 163, 74, 0.08)',
            border: '1px solid rgba(22, 163, 74, 0.25)',
            color: '#15803d',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <CheckCircle2 style={{ width: '16px', height: '16px', flexShrink: 0 }} />
          <span>{notice}</span>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '12px', marginBottom: '20px' }}>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border-subtle)', background: 'var(--card-bg)', color: 'var(--card-text)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'مديرو الوحدات (BUM)' : 'Business Unit Managers'}</div>
          <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>
            {users.filter((u) => u.role === 'business_unit_manager' && u.status === 'active').length}
          </div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border-subtle)', background: 'var(--card-bg)', color: 'var(--card-text)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'مديرو الخط الأول (FLM)' : 'First Line Managers'}</div>
          <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>
            {users.filter((u) => u.role === 'first_line_manager' && u.status === 'active').length}
          </div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border-subtle)', background: 'var(--card-bg)', color: 'var(--card-text)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'المندوبون النشطون' : 'Active Reps'}</div>
          <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>
            {users.filter((u) => u.role === 'rep' && u.status === 'active').length}
          </div>
        </div>
        <div style={{ padding: '14px 16px', borderRadius: '10px', border: '1px solid var(--border-subtle)', background: 'var(--card-bg)', color: 'var(--card-text)' }}>
          <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{isAr ? 'حسابات معطلة' : 'Deactivated Users'}</div>
          <div style={{ fontSize: '22px', fontWeight: 700, marginTop: '4px' }}>{inactiveUsers.length}</div>
        </div>
      </div>

      {loading ? (
        <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted, #64748b)' }}>
          {isAr ? 'جاري تحميل الهيكل التنظيمي...' : 'Loading organizational hierarchy...'}
        </div>
      ) : hierarchyFailed ? (
        <div style={{ padding: '40px', textAlign: 'center', border: '1px dashed var(--rose)', borderRadius: '12px', color: 'var(--rose-text)' }}>
          <AlertTriangle style={{ width: '28px', height: '28px', margin: '0 auto 8px', opacity: 0.8 }} />
          <div>{isAr ? 'تعذر تحميل الهيكل التنظيمي.' : 'Unable to load organizational hierarchy.'}</div>
        </div>
      ) : hierarchy.length === 0 ? (
        <div style={{ padding: '40px', textAlign: 'center', border: '1px dashed var(--border-subtle, #cbd5e1)', borderRadius: '12px' }}>
          <Building2 style={{ width: '28px', height: '28px', margin: '0 auto 8px', opacity: 0.6 }} />
          <div>{isAr ? 'لا توجد بيانات هيكل تنظيمي بعد.' : 'No organizational hierarchy nodes found.'}</div>
        </div>
      ) : (
        <div>{hierarchy.map((node) => renderNode(node, 0))}</div>
      )}

      {inactiveUsers.length > 0 && (
        <div style={{ marginTop: '28px' }}>
          <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '12px', fontSize: '15px' }}>
            <Users style={{ width: '16px', height: '16px' }} />
            {isAr ? 'الحسابات المعطلة' : 'Deactivated Accounts'}
          </h3>
          <div style={{ display: 'grid', gap: '8px' }}>
            {inactiveUsers.map((u) => {
              const badge = roleBadgeStyle(u.role)
              return (
                <div
                  key={u.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '10px 14px',
                    borderRadius: '10px',
                    border: '1px solid var(--border-subtle)',
                    background: 'var(--input-bg)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <span style={{ padding: '2px 8px', borderRadius: '999px', fontSize: '12px', background: badge.bg, color: badge.fg }}>
                      {badge.label}
                    </span>
                    <span style={{ fontWeight: 600 }}>{u.name}</span>
                    <span style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>{u.email}</span>
                  </div>
                  <Button variant="primary" onClick={() => setStatusTarget(u)}>
                    <UserCheck style={{ width: '14px', height: '14px' }} />
                    {isAr ? 'إعادة تفعيل' : 'Reactivate'}
                  </Button>
                </div>
              )
            })}
          </div>
        </div>
      )}

      <StandardModal
        isOpen={Boolean(reassignTarget)}
        onClose={() => setReassignTarget(null)}
        title={isAr ? 'تغيير المدير المباشر' : 'Assign / Move Manager'}
      >
        {reassignTarget && (
          <div style={{ display: 'grid', gap: '14px' }}>
            <p style={{ margin: 0, fontSize: '14px', color: 'var(--text-muted, #64748b)' }}>
              {isAr
                ? `تحديد المدير المباشر للموظف ${reassignTarget.name} (${reassignTarget.role}). تغيير التبعية يحدث صلاحيات الوصول الحالية دون تعديل السجلات التاريخية.`
                : `Select the direct manager for ${reassignTarget.name} (${reassignTarget.role}). Reassignment updates current access scope without altering historical transaction ownership.`}
            </p>
            <label style={{ display: 'grid', gap: '6px', fontSize: '13px', fontWeight: 600 }}>
              {isAr ? 'المدير الجديد' : 'New Manager'}
              <select
                value={selectedManagerId}
                onChange={(e) => setSelectedManagerId(e.target.value)}
                style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--border-input)', background: 'var(--input-bg)', color: 'var(--input-text)' }}
              >
                <option value="">{isAr ? '— بدون مدير —' : '— No direct manager —'}</option>
                {eligibleManagers.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.role})
                  </option>
                ))}
              </select>
            </label>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <Button variant="secondary" onClick={() => setReassignTarget(null)} disabled={savingReassign}>
                {isAr ? 'إلغاء' : 'Cancel'}
              </Button>
              <Button variant="primary" onClick={() => void handleConfirmReassign()} disabled={savingReassign}>
                {savingReassign ? (isAr ? 'جاري الحفظ...' : 'Saving...') : isAr ? 'حفظ التعيين' : 'Save Assignment'}
              </Button>
            </div>
          </div>
        )}
      </StandardModal>

      <StandardModal
        isOpen={Boolean(statusTarget)}
        onClose={() => setStatusTarget(null)}
        title={
          statusTarget?.status === 'active'
            ? isAr ? 'تأكيد تعطيل الحساب' : 'Confirm User Deactivation'
            : isAr ? 'تأكيد إعادة التفعيل' : 'Confirm User Reactivation'
        }
      >
        {statusTarget && (
          <div style={{ display: 'grid', gap: '14px' }}>
            <p style={{ margin: 0, fontSize: '14px' }}>
              {statusTarget.status === 'active'
                ? isAr
                  ? `سيتم تعطيل حساب ${statusTarget.name} وإلغاء جلساته النشطة فوراً. عدد التابعين المباشرين: ${directSubCountMap.get(statusTarget.id) || 0}.`
                  : `Deactivating ${statusTarget.name} will revoke active sessions immediately while preserving historical records. Direct subordinates: ${directSubCountMap.get(statusTarget.id) || 0}.`
                : isAr
                  ? `سيتم إعادة تفعيل حساب ${statusTarget.name} واستعادة صلاحياته الحالية.`
                  : `Reactivating ${statusTarget.name} will allow sign-in with their current organizational scope.`}
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <Button variant="secondary" onClick={() => setStatusTarget(null)} disabled={savingStatus}>
                {isAr ? 'إلغاء' : 'Cancel'}
              </Button>
              <Button variant="primary" onClick={() => void handleConfirmToggleStatus()} disabled={savingStatus}>
                {savingStatus ? (isAr ? 'جاري التنفيذ...' : 'Processing...') : isAr ? 'تأكيد' : 'Confirm'}
              </Button>
            </div>
          </div>
        )}
      </StandardModal>
    </section>
  )
}
