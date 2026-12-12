'use client'

import { useMemo } from 'react'
import { AlertCircle, Building, CreditCard } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import type { DistributorARSummary } from '@/lib/cash-in/cash-in-service'

export interface OverdueCollectionsViewProps {
  distributorSummary: DistributorARSummary[]
  loading?: boolean
  onCollect: (distributorId: string) => void
  searchQuery: string
}

export function OverdueCollectionsView({
  distributorSummary,
  loading = false,
  onCollect,
  searchQuery,
}: OverdueCollectionsViewProps) {
  const { lang } = useT()

  const overdueDistributors = useMemo(() => {
    return distributorSummary
      .filter((d) => Number(d.overdue) > 0)
      .filter((d) => {
        if (!searchQuery) return true
        const q = searchQuery.toLowerCase()
        return d.distributor_name.toLowerCase().includes(q)
      })
      .sort((a, b) => Number(b.overdue) - Number(a.overdue))
  }, [distributorSummary, searchQuery])

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '48px', color: 'var(--muted-text)' }}>
        {lang === 'ar' ? 'جاري تحميل المتأخرات...' : 'Loading overdue collections...'}
      </div>
    )
  }

  if (overdueDistributors.length === 0) {
    return (
      <EmptyState
        message={
          lang === 'ar'
            ? 'لا توجد متأخرات تحصيل — جميع الموزعين ضمن فترات السداد النظامية.'
            : 'No overdue collections — all distributors are within standard payment terms.'
        }
      />
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      {overdueDistributors.map((dist) => {
        const overdue = Number(dist.overdue)
        const outstanding = Number(dist.outstanding)

        return (
          <div
            key={dist.distributor_id}
            className="collection-item"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '16px 20px',
              borderRadius: '16px',
              background: 'rgba(225, 29, 72, 0.03)',
              border: '1.5px solid rgba(225, 29, 72, 0.3)',
              flexWrap: 'wrap',
              gap: '14px',
            }}
          >
            {/* Distributor Info */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '14px', flex: '1 1 240px' }}>
              <div
                className="item-icon"
                style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '12px',
                  display: 'grid',
                  placeItems: 'center',
                  background: 'rgba(225, 29, 72, 0.1)',
                  color: 'var(--rose, #e11d48)',
                }}
              >
                <AlertCircle size={20} />
              </div>
              <div>
                <strong style={{ fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                  {dist.distributor_name}
                </strong>
                <span style={{ fontSize: '12px', color: 'var(--rose, #e11d48)', fontWeight: 600, marginTop: '2px', display: 'block' }}>
                  {lang === 'ar' ? 'تجاوز موعد الاستحقاق' : 'Past Due Terms'}
                </span>
              </div>
            </div>

            {/* Financial Overview */}
            <div style={{ flex: '1 1 180px' }}>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? 'إجمالي المستحق:' : 'Total Outstanding:'}{' '}
                <strong style={{ color: 'var(--heading-text)', fontWeight: 700 }}>
                  {formatCurrency(outstanding, 'EGP', lang)}
                </strong>
              </div>
              <div style={{ fontSize: '12px', color: 'var(--green-text, #10b981)', marginTop: '2px', fontWeight: 600 }}>
                {lang === 'ar' ? 'المسدد سابقاً:' : 'Previously Paid:'} {formatCurrency(Number(dist.total_paid), 'EGP', lang)}
              </div>
            </div>

            {/* Overdue Amount */}
            <div style={{ textAlign: 'end', minWidth: '150px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {lang === 'ar' ? 'المبلغ المتأخر' : 'Overdue Amount'}
              </span>
              <strong
                style={{
                  fontSize: '18px',
                  color: 'var(--rose-text, #e11d48)',
                  display: 'block',
                }}
              >
                {formatCurrency(overdue, 'EGP', lang)}
              </strong>
            </div>

            {/* Quick Action */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <Button
                type="button"
                variant="primary"
                onClick={() => onCollect(dist.distributor_id)}
                style={{
                  height: '36px',
                  padding: '0 14px',
                  fontSize: '12.5px',
                  fontWeight: 600,
                  whiteSpace: 'nowrap',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  background: 'var(--rose, #e11d48)',
                }}
              >
                <CreditCard size={14} />
                <span>{lang === 'ar' ? 'تحصيل المتأخرات' : 'Collect Overdue'}</span>
              </Button>
            </div>
          </div>
        )
      })}
    </div>
  )
}
