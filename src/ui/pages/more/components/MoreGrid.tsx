import { ChevronRight } from 'lucide-react'
import { useT } from '@/lib/i18n'
import { canAccessPage, useAuth } from '@/lib/auth'
import { moreLinksMockData } from '../mock-data'

export interface MoreGridProps {
  onSelectPage: (page: string) => void
  onAction: (actionText: string) => void
  role?: import('@/lib/auth/types').UserRole | string
}

export function MoreGrid({ onSelectPage, onAction, role }: MoreGridProps) {
  const { t, lang } = useT()
  const { user, role: authRole } = useAuth()
  const effectiveRole = (role || authRole) as import('@/lib/auth/types').UserRole
  const visibleLinks = moreLinksMockData.filter((item) => {
    if (item.targetPage) {
      return canAccessPage(item.targetPage, effectiveRole, user)
    }
    return !(item.adminOnly && effectiveRole === 'rep')
  })

  return (
    <div className="more-grid">
      {visibleLinks.map((item) => {
        const Icon = item.icon
        const displayName = lang === 'ar' && item.name_ar ? item.name_ar : item.name
        return (
          <button
            key={item.name}
            onClick={() => {
              if (item.targetPage) {
                onSelectPage(item.targetPage)
              } else {
                onAction(t('more.itemOpened', { name: displayName }))
              }
            }}
          >
            <div>
              <Icon />
            </div>
            <strong>{displayName}</strong>
            <ChevronRight />
          </button>
        )
      })}
    </div>
  )
}
