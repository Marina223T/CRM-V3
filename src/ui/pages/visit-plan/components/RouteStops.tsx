import { useMemo } from 'react'
import { MapPin } from 'lucide-react'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { fetchVisitPlans, getTodayCairoIso } from '@/lib/visit-plans/visit-plans-service'
import type { UserRole } from '@/lib/auth/types'
import { useT } from '@/lib/i18n'

export interface RouteStopsProps {
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
}

export function RouteStops({}: RouteStopsProps = {}) {
  const { lang } = useT()
  const { data: visitPlansData } = useLiveResource(() => fetchVisitPlans(), ['visit-plans'])
  const visitPlans = visitPlansData || []

  const displayedStops = useMemo(() => {
    const todayCairo = getTodayCairoIso()
    const activePlans = visitPlans.filter((p) => p.status === 'approved')
    const list: Array<{
      id: string
      client: string
      address: string
      purpose: string
      time: string
      priority: string
      planName: string
    }> = []

    for (const plan of activePlans) {
      for (const s of plan.items || []) {
        if ((s.planned_date || '').slice(0, 10) !== todayCairo) continue
        list.push({
          id: s.id,
          client: s.hcp_name || s.hco_name || '—',
          address: s.planned_date,
          purpose: s.objective || s.notes || '—',
          time: s.planned_time || '—',
          priority: s.status === 'completed' ? 'Completed' : 'Planned',
          planName: plan.title || 'Visit Plan',
        })
      }
    }
    return list
  }, [visitPlans])

  if (displayedStops.length === 0) {
    return (
      <div style={{ marginTop: '16px' }}>
        <EmptyState
          message={
            lang === 'ar'
              ? 'لا توجد محطات مجدولة لليوم في الخطط المعتمدة'
              : 'No scheduled route stops found in approved visit plans for today'
          }
        />
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: '12px' }}>
      {displayedStops.map((stop) => (
        <div
          key={stop.id}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderRadius: '14px',
            background: 'var(--card-bg)',
            border: '1px solid var(--border-card)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <MapPin size={16} style={{ color: 'var(--ocean)' }} />
            <div>
              <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>{stop.client}</strong>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {stop.planName} · {stop.address} · {stop.time} · {stop.purpose}
              </div>
            </div>
          </div>
          <StatusPill status={stop.priority} />
        </div>
      ))}
    </div>
  )
}
