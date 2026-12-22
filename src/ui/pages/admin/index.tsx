import { useState, useEffect } from 'react'
import { ArrowLeft, Settings2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { AdminNavCards } from './components/AdminNavCards'
import AdminUsersPage from './users'
import AdminOrganizationPage from './organization'
import AdminProductsPage from './products'
import AdminTerritoriesPage from './territories'
import AdminAuditLogPage from './audit-log'
import AdminExportLogsPage from './export-logs'
import AdminSettingsPage from './settings'

import { canAccessPage, useAuth } from '@/lib/auth'
import type { UserRole } from '@/lib/auth/types'

export interface AdminPageProps {
  initialSubpage?: string
  filter?: string | null
  currentUserName?: string
  currentUserEmail?: string
  role?: UserRole | string
  dark?: boolean
  onToggleDark?: () => void
  onAction?: (msg: string) => void
}

export default function AdminPage({
  initialSubpage,
  filter,
  currentUserName = 'Alex Morgan',
  currentUserEmail = 'alex.morgan@navigen.eg',
  role = 'admin',
  dark = false,
  onToggleDark,
  onAction,
}: AdminPageProps) {
  const { t } = useT()
  const { user, role: authRole } = useAuth()
  const effectiveRole = (user?.role || role || authRole) as UserRole
  const canViewAdminHub = canAccessPage('Admin', effectiveRole, user)
  const [selected, setSelected] = useState<string | null>(initialSubpage || null)

  useEffect(() => {
    if (initialSubpage) setSelected(initialSubpage)
  }, [initialSubpage])

  const backToAdminButton = canViewAdminHub ? (
    <div style={{ padding: '24px 32px 0' }}>
      <Button variant="text" onClick={() => setSelected(null)}>
        <ArrowLeft /> {t('admin.backToAdmin')}
      </Button>
    </div>
  ) : null

  if (selected === 'users' && canAccessPage('Users', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminUsersPage initialTab={filter === 'pending' ? 'pending' : 'all'} />
      </div>
    )
  }

  if (selected === 'organization' && canAccessPage('Organization Management', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminOrganizationPage />
      </div>
    )
  }

  if (selected === 'products' && canAccessPage('Products & Batches', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminProductsPage />
      </div>
    )
  }

  if (selected === 'territories' && canAccessPage('Territories', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminTerritoriesPage />
      </div>
    )
  }

  if (selected === 'audit-log' && canAccessPage('Audit log', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminAuditLogPage />
      </div>
    )
  }

  if (selected === 'export-logs' && canAccessPage('Export logs', effectiveRole, user)) {
    return (
      <div>
        {backToAdminButton}
        <AdminExportLogsPage />
      </div>
    )
  }

  if (selected === 'settings' && canAccessPage('Settings', effectiveRole, user)) {
  return (
      <div>
        {backToAdminButton}
        <AdminSettingsPage
          currentUserName={currentUserName}
          currentUserEmail={currentUserEmail}
          role={role === 'admin' ? 'admin' : 'rep'}
          dark={dark}
          onToggleDark={onToggleDark}
          onAction={onAction}
        />
      </div>
    )
  }

  if (!canViewAdminHub) {
    return null
  }

  return (
    <section className="content">
      <div className="page-intro" style={{ marginBottom: '20px' }}>
        <div>
          <span className="eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <Settings2 style={{ width: '13px', height: '13px' }} /> {t('admin.eyebrow')}
          </span>
          <h1 style={{ fontSize: '36px', margin: '6px 0 4px', lineHeight: 1.1 }}>{t('admin.title')}</h1>
          <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text)', lineHeight: 1.4 }}>
            {t('admin.story')}
          </p>
        </div>
      </div>

      <AdminNavCards onSelect={setSelected} />
    </section>
  )
}
