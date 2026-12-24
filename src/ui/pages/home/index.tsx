import { useAuth } from '@/lib/auth'

import { AdminDashboard } from './components/AdminDashboard'
import { BUMDashboard } from './components/BUMDashboard'
import { RepDashboard } from './components/RepDashboard'

export interface HomePageProps {
  onAction: (s: string) => void
  onOpen: (s: string) => void
  range: string
  setRange: (s: string) => void
  setActive: (s: string) => void
  onNavigateWithFilter?: (page: string, options?: { filter?: string; overlay?: string }) => void
  onSelectRep?: (repName: string) => void
}

export default function HomePage({
  onAction,
  onOpen,
  range,
  setRange,
  setActive,
  onNavigateWithFilter,
  onSelectRep,
}: HomePageProps) {
  const { user, role } = useAuth()

  // ── Role-Specific Personalized Dashboards ──────────────────────────────────
  if (role === 'business_unit_manager') {
    return (
      <section className="content" style={{ paddingBottom: '60px' }}>
        <BUMDashboard
          user={user}
          onAction={onAction}
          onOpen={onOpen}
          onNavigateWithFilter={onNavigateWithFilter}
          setActive={setActive}
        />
      </section>
    )
  }

  if (role === 'rep') {
    return (
      <section className="content" style={{ paddingBottom: '60px' }}>
        <RepDashboard
          user={user}
          onAction={onAction}
          onOpen={onOpen}
          onNavigateWithFilter={onNavigateWithFilter}
          setActive={setActive}
        />
      </section>
    )
  }

  if (role === 'admin') {
    return (
      <section className="content" style={{ paddingBottom: '60px' }}>
        <AdminDashboard
          user={user}
          onAction={onAction}
          onOpen={onOpen}
          onNavigateWithFilter={onNavigateWithFilter}
          setActive={setActive}
        />
      </section>
    )
  }

  // Fallback for default / unassigned sessions
  return (
    <section className="content" style={{ paddingBottom: '60px' }}>
      <AdminDashboard
        user={user}
        onAction={onAction}
        onOpen={onOpen}
        onNavigateWithFilter={onNavigateWithFilter}
        setActive={setActive}
      />
    </section>
  )
}
