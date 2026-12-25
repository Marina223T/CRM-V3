'use client'

import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { Toast } from '@/ui/design-system/components/Toast'
import { RecordFormDrawer } from '@/ui/design-system/components/RecordFormDrawer'
import { Header } from '@/ui/layout/Header'
import { Sidebar } from '@/ui/layout/Sidebar'
import { BottomDock } from '@/ui/layout/BottomDock'
import { MenuSheet } from '@/ui/layout/MenuSheet'
import { CommandPalette } from '@/ui/layout/CommandPalette'
import { NotificationsDrawer } from '@/ui/layout/NotificationsDrawer'
import { TabletNavigationDrawer } from '@/ui/layout/TabletNavigationDrawer'
import { runBackHandlers } from '@/lib/useBackHandler'

// Self-contained page imports
import HomePage from '@/ui/pages/home'
import ClientsPage from '@/ui/pages/clients'
import DoctorProfilePage from '@/ui/pages/doctor-profile'
import InvoicesPage from '@/ui/pages/invoices'
import InvoicesSellInPage from '@/ui/pages/invoices-sell-in'
import DistributionOverviewPage from '@/ui/pages/distribution-overview'
import InvoiceReviewPage from '@/ui/pages/invoice-review'
import WarehousesPage from '@/ui/pages/warehouses'
import StockPage from '@/ui/pages/stock'
import { StockDetailSheet } from '@/ui/pages/stock/components/StockDetailSheet'
import SellInPage from '@/ui/pages/sell-in'
import SellOutPage from '@/ui/pages/sell-out'
import ReturnsPage from '@/ui/pages/returns'
import TargetsPage from '@/ui/pages/targets'
import VisitsPage from '@/ui/pages/visits'
import { NewVisitWizard } from '@/ui/pages/visits/components/NewVisitWizard'
import VisitPlanPage from '@/ui/pages/visit-plan'
import DailyReportPage from '@/ui/pages/daily-report'
import BudgetsPage from '@/ui/pages/budgets'
import AdminPage from '@/ui/pages/admin'
import { Logo } from '@/ui/layout/Logo'
import LoginPage from '@/ui/pages/login'
import { LogoutConfirmDialog } from '@/ui/pages/login/components/LogoutConfirmDialog'
import { UploadInvoiceModal } from '@/ui/pages/invoices/components/UploadInvoiceModal'
import MorePage from '@/ui/pages/more'
import PerformanceAnalyticsPage from '@/ui/pages/performance-analytics'
import CashInPage from '@/ui/pages/cash-in'
import ReportsPage from '@/ui/pages/reports'
import ProfilePage from '@/ui/pages/profile'
import { AuthProvider, useAuth, canAccessPage } from '@/lib/auth'
import { notificationApi } from '@/lib/notifications/notification-service'
import { visitService, type VisitRecord as ApiVisitRecord } from '@/lib/visits/visit-service'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { LanguageProvider, useT } from '@/lib/i18n'
import { GlobalToastHost } from './design-system/components/GlobalToastHost'
import { StandardModal } from './design-system/components/Modal'
import { Button } from './design-system/components/Button'
import { installGlobalFetchMutationNotifier } from '@/lib/api/live-client'

installGlobalFetchMutationNotifier()

function AppContent() {
  const { user, role, signOut, isLoading } = useAuth()
  const { t, lang } = useT()
  const [pendingOcrDocId, setPendingOcrDocId] = useState<string | null>(() => {
    if (typeof window === 'undefined') return null
    return new URLSearchParams(window.location.search).get('ocrDocId')
  })
  const [active, setActive] = useState(() => {
    if (typeof window === 'undefined') return 'Home'
    if (new URLSearchParams(window.location.search).get('ocrDocId')) {
      return 'Invoices & Sell-in'
    }
    const hash = window.location.hash
    if (hash.startsWith('#page=')) {
      const fromHash = decodeURIComponent(hash.slice('#page='.length))
      if (fromHash) return fromHash
    }
    try {
      const saved = sessionStorage.getItem('navigen_active_page')
      if (saved) return saved
    } catch {
      // ignore
    }
    return 'Home'
  })

  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      sessionStorage.setItem('navigen_active_page', active)
    } catch {
      // ignore
    }
    const targetHash = `#page=${encodeURIComponent(active)}`
    if (window.location.hash !== targetHash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${targetHash}`)
    }
  }, [active])
  const [range, setRange] = useState('Month')
  const [overlay, setOverlay] = useState<string | null>(null)
  const [selectedCustomerId, setSelectedCustomerId] = useState<string | null>(null)
  const [selectedStockProduct, setSelectedStockProduct] = useState<string>('')
  const [selectedInvoiceName, setSelectedInvoiceName] = useState<string | null>(null)
  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const [dark, setDark] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [tabletMenuOpen, setTabletMenuOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)

  const { data: unreadCountRes, setData: setUnreadCountRes } = useLiveResource(
    async () => {
      if (!user?.id) return { unread_count: 0 }
      return notificationApi.getUnreadCount().catch(() => ({ unread_count: 0 }))
    },
    ['dashboard', 'invoices', 'cash-in', 'visit-plans', 'visits', 'stock', 'sell-out', 'budgets', 'targets', 'daily-reports', 'returns', 'samples', 'notifications'],
    [user?.id],
    { enabled: Boolean(user?.id), silentError: true },
  )
  const unreadNotificationsCount = user?.id ? (unreadCountRes?.unread_count ?? 0) : 0

  const { data: pendingInvitesRes, reload: reloadPendingInvites } = useLiveResource(
    async () => {
      if (!user?.id) return { items: [] as ApiVisitRecord[], total: 0 }
      return visitService.fetchPendingJointInvites().catch(() => ({ items: [] as ApiVisitRecord[], total: 0 }))
    },
    ['visits', 'notifications'],
    [user?.id],
    { enabled: Boolean(user?.id), silentError: true },
  )
  const [dismissedInviteIds, setDismissedInviteIds] = useState<string[]>([])
  const [inviteBusy, setInviteBusy] = useState(false)
  const activeJointInvite = useMemo(() => {
    const items = pendingInvitesRes?.items || []
    return items.find((inv) => !dismissedInviteIds.includes(inv.id)) || null
  }, [pendingInvitesRes, dismissedInviteIds])

  // Poll unread notifications & pending joint-visit invites every 20s while tab is visible
  useEffect(() => {
    if (!user?.id) return
    const timer = setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return
      notificationApi
        .getUnreadCount()
        .then((res) => setUnreadCountRes(res))
        .catch(() => {})
      void reloadPendingInvites()
    }, 20000)
    return () => clearInterval(timer)
  }, [user?.id, setUnreadCountRes, reloadPendingInvites])

  // Tablet Landscape responsiveness: default to collapsed on screens < 1200px
  useEffect(() => {
    if (typeof window === 'undefined') return
    const handleInitialResponsive = () => {
      if (window.innerWidth >= 769 && window.innerWidth < 1200) {
        setSidebarCollapsed(true)
      }
    }
    handleInitialResponsive()
  }, [])

  // Synchronize dark-mode class on document.body for portals and global text inheritance
  useEffect(() => {
    if (typeof document === 'undefined') return
    if (dark) {
      document.body.classList.add('dark-mode')
    } else {
      document.body.classList.remove('dark-mode')
    }
    return () => {
      document.body.classList.remove('dark-mode')
    }
  }, [dark])

  // Purge any leftover demo/mock storage keys on boot
  useEffect(() => {
    if (typeof window === 'undefined') return
    try {
      for (const storage of [window.localStorage, window.sessionStorage]) {
        const toRemove: string[] = []
        for (let i = 0; i < storage.length; i++) {
          const key = storage.key(i)
          if (key && (key.startsWith('navigen_mock_') || key.startsWith('mock_'))) {
            toRemove.push(key)
          }
        }
        toRemove.forEach((k) => storage.removeItem(k))
      }
    } catch {
      // storage unavailable
    }
  }, [])

  // Navigation history stack
  type NavEntry = { page: string; filter: string | null; overlay: string | null }
  const [navStack, setNavStack] = useState<NavEntry[]>([])
  // Ref to overlay so popstate handler can read latest
  const overlayRef = useRef<string | null>(null)
  overlayRef.current = overlay

  // Push a browser history entry when active page changes (preserving search & hash)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const targetHash = `#page=${encodeURIComponent(active)}`
    const nextUrl = `${window.location.pathname}${window.location.search}${targetHash}`
    if (window.location.hash !== targetHash) {
      window.history.pushState({ page: active }, '', nextUrl)
    }
  }, [active])

  // Browser Back / Alt+Left: delegate to goBack
  useEffect(() => {
    const handler = () => {
      goBack()
    }
    window.addEventListener('popstate', handler)
    return () => window.removeEventListener('popstate', handler)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, navStack])

  // Redirect to Home if the current page becomes unauthorized (e.g. after admin permission change)
  useEffect(() => {
    if (!user) return
    const unguardedPages = new Set(['Home', 'Profile', 'More', 'Login', 'Settings'])
    if (unguardedPages.has(active)) return
    if (!canAccessPage(active, role, user)) {
      setNotice(t('app.toastNoPageAccess'))
      window.setTimeout(() => setNotice(''), 2600)
      setActive('Home')
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, user, role])

  const action = (message: string) => {
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2600)
  }

  const open = (name: string) => setOverlay(name)

  // Opens invoice review; without a name it falls back to the first
  // pending invoice in the store (Home hero entry point).
  const openInvoiceDetail = (invoiceName?: string | null, invoiceId?: string | null) => {
    setSelectedInvoiceName(invoiceName ?? null)
    setSelectedInvoiceId(invoiceId ?? null)
    open('invoice detail')
  }

  const save = (msg?: string) => {
    setOverlay(null)
    action(typeof msg === 'string' && msg ? msg : t('app.toastSaved'))
  }

  // Shared navigation state with optional page filter and overlay intent.
  const [pageFilter, setPageFilter] = useState<{ [page: string]: string | null }>({})

  // goBack: a) close overlay; b) run sub-view handler; c) pop stack; d) Home
  const goBack = useCallback(() => {
    if (overlayRef.current) {
      setOverlay(null)
      return
    }
    if (runBackHandlers()) return
    setNavStack((prev) => {
      if (prev.length === 0) {
        setActive('Home')
        setPageFilter((pf) => ({ ...pf, Home: null }))
        return prev
      }
      const entry = prev[prev.length - 1]
      setActive(entry.page)
      setPageFilter((pf) => ({ ...pf, [entry.page]: entry.filter }))
      if (entry.overlay) setOverlay(entry.overlay)
      return prev.slice(0, -1)
    })
  }, [])

  const navigateTo = (page: string, options?: { filter?: string; overlay?: string }) => {
    const unguardedPages = new Set(['Home', 'Profile', 'More', 'Login', 'Settings'])
    if (!unguardedPages.has(page) && !canAccessPage(page, role, user)) {
      action(t('app.toastNoPageAccess'))
      setActive('Home')
      return
    }
    // Push current state onto stack (skip if same page, max 30)
    if (page !== active) {
      setNavStack((prev) => {
        const entry: NavEntry = { page: active, filter: pageFilter[active] ?? null, overlay }
        const next = [...prev, entry]
        return next.length > 30 ? next.slice(-30) : next
      })
    }
    setActive(page)
    setPageFilter((prev) => ({
      ...prev,
      [page]: options?.filter || null,
    }))
    if (options?.overlay) {
      setOverlay(options.overlay)
    } else {
      setOverlay(null)
    }
    setProfileOpen(false)
  }

  const clearPageFilter = (page: string) => {
    setPageFilter((prev) => ({
      ...prev,
      [page]: null,
    }))
  }

  const selectNav = (label: string) => {
    if (label === 'More' || label === 'Menu') {
      setProfileOpen((prev) => !prev)
      return
    }
    // Clicking Dashboard clears the history stack
    if (label === 'Home' || label === 'Dashboard') {
      setNavStack([])
    }
    navigateTo(label)
  }

  if (isLoading) {
    return (
      <main className={`min-h-screen flex items-center justify-center p-6 ${dark ? 'dark-mode' : ''}`}>
        <div className="max-w-md w-full text-center space-y-4">
          <div className="flex justify-center">
            <Logo size={48} showText textColor="var(--heading-text)" />
          </div>
          <h1 className="text-xl font-semibold">
            Navigen — Pharmaceutical Distribution Management System
          </h1>
          <p className="text-sm opacity-80">
            Commercial operations, field teams, inventory control, sell-in tracking, and invoicing for pharmaceutical distribution.
          </p>
          <p className="text-xs opacity-60" role="status" aria-live="polite">
            {lang === 'ar' ? 'جاري التحقق من الجلسة...' : 'Verifying session...'}
          </p>
        </div>
      </main>
    )
  }

  if (!user || active === 'Login') {
    return (
      <div className={`app-shell ${dark ? 'dark-mode' : ''}`}>
        <LoginPage
          onLogin={() => { setActive('Home'); action(t('app.toastSignedIn')); }}
          dark={dark}
          onToggleDark={() => setDark((prev) => !prev)}
        />
        {notice && <Toast message={notice} />}
      </div>
    )
  }

  const currentUserName = user.name
  const currentUserEmail = user.email
  const greetingName = user.name.split(' ')[0]
  const userInitials = user.name.split(' ').map((n) => n[0]).join('').slice(0, 2).toUpperCase()
  const legacyRole: 'admin' | 'rep' = role === 'admin' ? 'admin' : 'rep'

  return (
    <div className={`app-shell ${dark ? 'dark-mode' : ''} ${sidebarCollapsed ? 'sidebar-collapsed' : 'sidebar-expanded'}`}>
      {/* Attached Left Sidebar */}
      <Sidebar
        active={active}
        onSelect={selectNav}
        role={role}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(!sidebarCollapsed)}
        onOpenLogout={() => open('logout')}
        userName={currentUserName}
        userEmail={currentUserEmail}
        user={user}
      />

      {/* Main Content Area */}
      <div className="app-main-viewport">
        {/* Top Header */}
        <Header
          onOpenSearch={() => open('search')}
          onOpenNotifications={() => open('notifications')}
          unreadCount={unreadNotificationsCount}
          onToggleDark={() => setDark(!dark)}
          dark={dark}
          greetingName={greetingName}
          user={user}
          activePage={active}
          onBack={goBack}
          onOpenMenu={() => setTabletMenuOpen(true)}
        />

        {/* Primary Page Views */}
        <div className="page-content-wrapper">
          {active === 'Home' && (
            <HomePage
              onAction={action}
              onOpen={(name) => (name === 'invoice detail' ? openInvoiceDetail() : open(name))}
              range={range}
              setRange={setRange}
              setActive={setActive}
              onNavigateWithFilter={(page, options) => navigateTo(page, options)}
              onSelectRep={(repName) => navigateTo('Visits', { filter: repName })}
            />
          )}
          {active === 'Clients' && canAccessPage('Clients', role, user) && (
            <ClientsPage
              onAdd={() => open('add doctor')}
              onAddPharmacy={() => open('add pharmacy')}
              onItem={(client) => {
                if (client?.id) setSelectedCustomerId(client.id)
                open('doctor profile')
              }}
              filter={pageFilter['Clients']}
              onClearFilter={() => clearPageFilter('Clients')}
              role={role}
              currentUserName={currentUserName}
              currentUserId={user.id}
            />
          )}
          {active === 'Distribution Overview' && canAccessPage('Distribution Overview', role, user) && (
            <DistributionOverviewPage
              onNavigate={navigateTo}
              role={role}
              currentUserName={currentUserName}
            />
          )}
          {(active === 'Invoices & Sell-in' || active === 'Invoices' || active === 'Sell-in') &&
            canAccessPage(active, role, user) && (
              <InvoicesSellInPage
                initialTab={pendingOcrDocId ? 'ocr' : (active === 'Sell-in' ? 'sell-in' : 'invoices')}
                initialOcrDocId={pendingOcrDocId}
                onClearInitialOcrDocId={() => setPendingOcrDocId(null)}
                onAddInvoice={() => open('upload invoice')}
                onItemInvoice={(invoice) => openInvoiceDetail(invoice.name, invoice.id)}
                invoiceFilter={pageFilter['Invoices']}
                onClearInvoiceFilter={() => clearPageFilter('Invoices')}
                role={role}
                currentUserName={currentUserName}
                onAction={action}
              />
            )}
          {active === 'Warehouses' && canAccessPage('Warehouses', role, user) && (
            <WarehousesPage
              role={role}
              currentUserName={currentUserName}
              onAction={action}
            />
          )}
          {active === 'Stock' && canAccessPage('Stock', role, user) && (
            <StockPage
              onAdd={() => open('add product')}
              onItem={() => open('stock detail')}
              onSelectProduct={setSelectedStockProduct}
              onRecordSellOut={() => selectNav('Sell-out')}
              filter={pageFilter['Stock']}
              onClearFilter={() => clearPageFilter('Stock')}
              role={role}
              currentUserName={currentUserName}
            />
          )}
          {active === 'Sell-out' && canAccessPage('Sell-out', role, user) && (
            <SellOutPage
              role={role}
              currentUserName={currentUserName}
              currentUserId={user.id}
              onAction={action}
            />
          )}
          {active === 'Performance Analytics' && canAccessPage('Performance Analytics', role, user) && (
            <PerformanceAnalyticsPage
              role={role}
              currentUserName={currentUserName}
              onAction={action}
            />
          )}
          {active === 'Cash In' && canAccessPage('Cash In', role, user) && (
            <CashInPage
              role={role}
              currentUserName={currentUserName}
              onAction={action}
            />
          )}
          {active === 'Returns' && canAccessPage('Returns', role, user) && <ReturnsPage role={role} onAction={action} />}
          {active === 'Targets' && canAccessPage('Targets', role, user) && (
            <TargetsPage
              role={role}
              currentUserName={user.name}
              currentUserId={user.id}
              onAction={action}
            />
          )}
          {active === 'Visits' && canAccessPage('Visits', role, user) && (
            <VisitsPage
              onNewVisit={() => open('new visit')}
              filterRep={pageFilter['Visits']}
              onClearFilter={() => clearPageFilter('Visits')}
              role={role}
              currentUserName={currentUserName}
              currentUserId={user.id}
            />
          )}
          {active === 'Visit plan' && canAccessPage('Visit plan', role, user) && (
            <VisitPlanPage
              role={role}
              currentUserName={currentUserName}
              currentUserId={user.id}
              filter={pageFilter['Visit plan']}
            />
          )}
          {active === 'Daily Report' && canAccessPage('Daily Report', role, user) && (
            <DailyReportPage
              onNewVisit={() => open('new visit')}
              onAddDoctor={() => open('add doctor')}
            />
          )}
          {active === 'Budgets' && canAccessPage('Budgets', role, user) && (
            <BudgetsPage role={role} currentUserName={currentUserName} />
          )}
          {active === 'Reports' && canAccessPage('Reports', role, user) && (
            <ReportsPage
              role={role}
              currentUserName={currentUserName}
              currentUserId={user.id}
              initialReportId={pageFilter['Reports'] || undefined}
              onClearFilter={() => clearPageFilter('Reports')}
              onAction={action}
            />
          )}
          {active === 'Profile' && (
            <ProfilePage
              userName={currentUserName}
              userEmail={currentUserEmail}
              dark={dark}
              onToggleDark={() => setDark(!dark)}
              onAction={action}
            />
          )}
          {active === 'Admin' && canAccessPage('Admin', role, user) && <AdminPage />}
          {active === 'Organization Management' && canAccessPage('Organization Management', role, user) && (
            <AdminPage initialSubpage="organization" />
          )}
          {active === 'Users' && canAccessPage('Users', role, user) && (
            <AdminPage initialSubpage="users" filter={pageFilter['Users']} />
          )}
          {active === 'Products & Batches' && canAccessPage('Products & Batches', role, user) && <AdminPage initialSubpage="products" role={role} />}
          {active === 'Territories' && canAccessPage('Territories', role, user) && <AdminPage initialSubpage="territories" role={role} />}
          {active === 'Audit log' && canAccessPage('Audit log', role, user) && <AdminPage initialSubpage="audit-log" />}
          {active === 'Settings' && (canAccessPage('Settings', role, user) ? (
            <AdminPage
              initialSubpage="settings"
              currentUserName={currentUserName}
              currentUserEmail={currentUserEmail}
              role={role}
              dark={dark}
              onToggleDark={() => setDark(!dark)}
              onAction={action}
            />
          ) : (
            <ProfilePage
              userName={currentUserName}
              userEmail={currentUserEmail}
              dark={dark}
              onToggleDark={() => setDark(!dark)}
              onAction={action}
            />
          ))}
          {active === 'More' && (
            <MorePage
              onSelectPage={(page) => selectNav(page)}
              onAction={action}
              role={role}
            />
          )}
        </div>
      </div>

      {/* Profile Sheet (Mobile / Action Menu) */}
      {profileOpen && (
        <div
          className="profile-menu-backdrop"
          style={{ position: 'fixed', inset: 0, zIndex: 11 }}
        />
      )}
      <MenuSheet
        isOpen={profileOpen}
        onClose={() => setProfileOpen(false)}
        dark={dark}
        onToggleDark={() => setDark(!dark)}
        onOpenLogout={() => {
          setProfileOpen(false)
          open('logout')
        }}
        userName={currentUserName}
        accountType={
          role === 'admin'
            ? t('app.adminAccount')
            : role === 'business_unit_manager'
              ? 'Business Unit Manager'
              : t('app.repAccount')
        }
      />

      {/* Mobile Bottom Navigation (<768px) */}
      <BottomDock active={profileOpen ? 'More' : active} onSelect={selectNav} user={user} role={role} />

      {/* Tablet Slide-out Full Navigation Drawer */}
      <TabletNavigationDrawer
        isOpen={tabletMenuOpen}
        onClose={() => setTabletMenuOpen(false)}
        active={active}
        onSelect={selectNav}
        user={user}
        role={role}
        dark={dark}
        onToggleDark={() => setDark(!dark)}
        onOpenLogout={() => open('logout')}
      />

      {/* Floating Feedback Toast */}
      {notice && <Toast message={notice} />}

      {/* Command Palette Modal */}
      <CommandPalette
        isOpen={overlay === 'search'}
        onClose={() => setOverlay(null)}
        onAction={action}
        onNavigate={navigateTo}
      />

      {/* Notifications Drawer */}
      <NotificationsDrawer
        isOpen={overlay === 'notifications'}
        onClose={() => setOverlay(null)}
        onAction={action}
        onNavigate={navigateTo}
      />

      {/* Log out Confirmation */}
      <LogoutConfirmDialog
        isOpen={overlay === 'logout'}
        onClose={() => setOverlay(null)}
        onConfirmLogout={() => {
          setOverlay(null)
          setUnreadCountRes({ unread_count: 0 })
          signOut()
          setNavStack([])
          setActive('Login')
          action(t('app.toastLoggedOut'))
        }}
      />

      {/* Record Form Drawers */}
      {['add doctor', 'add product', 'stock count', 'add pharmacy'].includes(overlay || '') && (
        <RecordFormDrawer
          title={
            overlay === 'add doctor'
              ? 'Add doctor'
              : overlay === 'add product'
              ? 'Add product'
              : overlay === 'stock count'
              ? 'Stock count'
              : 'Add pharmacy'
          }
          role={role}
          currentUser={user}
          onClose={() => setOverlay(null)}
          onSave={save}
        />
      )}

      {/* Upload Invoice */}
      <UploadInvoiceModal
        isOpen={overlay === 'upload invoice'}
        onClose={() => setOverlay(null)}
        onSave={() => {
          save(t('app.toastSaved'))
          navigateTo('Invoices')
        }}
        role={role}
        currentUserName={currentUserName}
        currentUserId={user?.id}
      />

      {/* Invoice Review Detail */}
      {overlay === 'invoice detail' && (
        <InvoiceReviewPage
          invoiceId={selectedInvoiceId}
          invoiceName={selectedInvoiceName}
          role={role}
          onClose={() => setOverlay(null)}
          onAction={action}
        />
      )}

      {/* Doctor Profile Detail */}
      {overlay === 'doctor profile' && (
        <DoctorProfilePage
          customerId={selectedCustomerId}
          role={role}
          currentUserName={currentUserName}
          onClose={() => setOverlay(null)}
          onNewVisit={() => open('new visit')}
          onSave={save}
        />
      )}

      {/* Stock Detail */}
      <StockDetailSheet
        isOpen={overlay === 'stock detail'}
        productName={selectedStockProduct}
        role={legacyRole}
        currentUserName={currentUserName}
        onClose={() => setOverlay(null)}
        onOpenStockCount={() => open('stock count')}
      />

      {/* New Visit Wizard */}
      <NewVisitWizard
        isOpen={overlay === 'new visit'}
        initialClientId={selectedCustomerId}
        role={role || legacyRole}
        currentUserName={currentUserName}
        onClose={() => setOverlay(null)}
        onSave={() => action(t('app.toastVisitSaved'))}
        onViewVisit={(_visitId) => {
          setOverlay(null)
          navigateTo('Visits')
        }}
      />

      {/* Immediate Double Visit Invite Prompt on system open / live poll */}
      <StandardModal
        isOpen={Boolean(activeJointInvite)}
        onClose={() => {
          if (activeJointInvite) {
            setDismissedInviteIds((prev) => [...prev, activeJointInvite.id])
          }
        }}
        title={lang === 'ar' ? 'دعوة زيارة مزدوجة جديدة' : 'New Double Visit Invitation'}
      >
        {activeJointInvite && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `تمت دعوتك للمشاركة في زيارة مع ${activeJointInvite.hcp_name}`
                : `You have been invited to join a visit with ${activeJointInvite.hcp_name}`}
            </p>
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '10px',
                background: 'var(--input-bg, #f8fafc)',
                border: '1px solid var(--border-soft)',
                fontSize: '13px',
                lineHeight: 1.6,
              }}
            >
              <div>
                <strong>{lang === 'ar' ? 'الطبيب / العميل: ' : 'Doctor / HCP: '}</strong>
                {lang === 'ar' && activeJointInvite.hcp_name_ar ? activeJointInvite.hcp_name_ar : activeJointInvite.hcp_name}
              </div>
              <div>
                <strong>{lang === 'ar' ? 'من المندوب: ' : 'Invited by: '}</strong>
                {activeJointInvite.rep_name || 'Colleague'}
              </div>
              <div>
                <strong>{lang === 'ar' ? 'التاريخ المجدول: ' : 'Planned Date: '}</strong>
                {new Date(activeJointInvite.planned_date).toLocaleString(lang === 'ar' ? 'ar-EG' : 'en-US')}
              </div>
              {activeJointInvite.purpose && (
                <div>
                  <strong>{lang === 'ar' ? 'الغرض: ' : 'Purpose: '}</strong>
                  {activeJointInvite.purpose}
                </div>
              )}
            </div>

            <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
              <Button
                variant="secondary"
                disabled={inviteBusy}
                onClick={() => setDismissedInviteIds((prev) => [...prev, activeJointInvite.id])}
              >
                {lang === 'ar' ? 'لاحقاً' : 'Later'}
              </Button>
              <Button
                variant="secondary"
                disabled={inviteBusy}
                onClick={async () => {
                  setInviteBusy(true)
                  try {
                    await visitService.respondJointVisit(activeJointInvite.id, 'Rejected')
                    setDismissedInviteIds((prev) => [...prev, activeJointInvite.id])
                    emitDataChanged('visits', 'notifications', 'dashboard')
                    action(lang === 'ar' ? 'تم رفض الزيارة المزدوجة' : 'Double Visit rejected')
                  } catch (err: unknown) {
                    action(err instanceof Error ? err.message : 'Failed to reject invite')
                  } finally {
                    setInviteBusy(false)
                  }
                }}
              >
                {lang === 'ar' ? 'رفض' : 'Reject'}
              </Button>
              <Button
                variant="primary"
                disabled={inviteBusy}
                onClick={async () => {
                  setInviteBusy(true)
                  try {
                    await visitService.respondJointVisit(activeJointInvite.id, 'Accepted')
                    setDismissedInviteIds((prev) => [...prev, activeJointInvite.id])
                    emitDataChanged('visits', 'notifications', 'dashboard')
                    action(lang === 'ar' ? 'تم قبول الزيارة وأضيفت إلى صفحة الزيارات' : 'Double Visit approved and added to your Visits')
                    navigateTo('Visits')
                  } catch (err: unknown) {
                    action(err instanceof Error ? err.message : 'Failed to approve invite')
                  } finally {
                    setInviteBusy(false)
                  }
                }}
              >
                {lang === 'ar' ? 'موافقة وإضافة للزيارات' : 'Approve & Open Visits'}
              </Button>
            </div>
          </div>
        )}
      </StandardModal>
    </div>
  )
}

export default function App() {
  return (
    <LanguageProvider>
      <AuthProvider>
        <AppContent />
        <GlobalToastHost />
      </AuthProvider>
    </LanguageProvider>
  )
}
