'use client'

import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'

interface ReturnsListProps {
  onSelect: (id: string) => void
}

export function ReturnsList({}: ReturnsListProps) {
  const { t } = useT()
  return <EmptyState message={t('returns.emptyState')} />
}
