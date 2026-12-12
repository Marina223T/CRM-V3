'use client'

import { useMemo } from 'react'
import { FileText, Building, CreditCard, ChevronRight } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { useT } from '@/lib/i18n'
import { formatCurrency } from '@/lib/format'
import type { DistributorARSummary } from '@/lib/cash-in/cash-in-service'

export interface OutstandingInvoicesViewProps {
  distributorSummary: DistributorARSummary[]
  loading?: boolean
  onCollect: (distributorId: string) => void
  searchQuery: string
}

export function OutstandingInvoicesView({
  distributorSummary,
  loading = false,
  onCollect,
  searchQuery,
}: OutstandingInvoicesViewProps) {
  const { t, lang } = useT()

  const filteredDistributors = useMemo(() => {
    return distributorSummary
      .filter((d) => Number(d.outstanding) > 0)
      .filter((d) => {
        if (!searchQuery) return true
        const q = searchQuery.toLowerCase()
        return d.distributor_name.toLowerCase().includes(q)
      })
      .sort((a, b) => Number(b.outstanding) - Number(a.outstanding))
  }, [distributorSummary, searchQuery])

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '48px', color: 'var(--muted-text)' }}>
        {lang === 'ar' ? 'جاري تحميل البيانات المستحقة...' : 'Loading outstanding balances...'}
      </div>
    )
  }

  if (filteredDistributors.length === 0) {
    return (
      <EmptyState
        message={
          lang === 'ar'
            ? 'لا توجد مبالغ مستحقة — جميع الذمم مسددة بالكامل.'
            : 'No outstanding receivables — all balances are fully settled.'
        }
      />
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      {filteredDistributors.map((dist) => {
        const outstanding = Number(dist.outstanding)
        const overdue = Number(dist.overdue)
        const isOverdue = overdue > 0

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
              background: 'var(--card-bg, #ffffff)',
              border: isOverdue
                ? '1px solid rgba(225, 29, 72, 0.3)'
                : '1px solid var(--border-card, #e2e8f0)',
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
                  background: isOverdue ? 'rgba(225, 29, 72, 0.1)' : 'rgba(2, 132, 199, 0.08)',
                  color: isOverdue ? 'var(--rose, #e11d48)' : 'var(--sky, #0284c7)',
                }}
              >
                <Building size={20} />
              </div>
              <div>
                <strong style={{ fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
                  {dist.distributor_name}
                </strong>
                <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px', display: 'block' }}>
                  {dist.receipt_count} {lang === 'ar' ? 'إيصالات سابقة' : 'previous receipts'}
                </span>
              </div>
            </div>

            {/* Financial Totals */}
            <div style={{ flex: '1 1 200px' }}>
              <div style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? 'إجمالي المفوتر:' : 'Total Invoiced:'}{' '}
                <strong style={{ color: 'var(--heading-text)', fontWeight: 700 }}>
                  {formatCurrency(Number(dist.total_invoiced), 'EGP', lang)}
                </strong>
              </div>
              <div style={{ fontSize: '12px', color: 'var(--green-text, #10b981)', marginTop: '2px', fontWeight: 600 }}>
                {lang === 'ar' ? 'المسدد:' : 'Paid:'} {formatCurrency(Number(dist.total_paid), 'EGP', lang)}
              </div>
            </div>

            {/* Balances */}
            <div style={{ textAlign: 'end', minWidth: '150px' }}>
              <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
                {lang === 'ar' ? 'الرصيد المستحق' : 'Outstanding Balance'}
              </span>
              <strong
                style={{
                  fontSize: '16px',
                  fontWeight: 800,
                  color: isOverdue ? 'var(--rose-text, #e11d48)' : 'var(--heading-text)',
                  display: 'block',
                }}
              >
                {formatCurrency(outstanding, 'EGP', lang)}
              </strong>
              {isOverdue && (
                <span style={{ fontSize: '11px', color: 'var(--rose-text, #e11d48)', fontWeight: 600 }}>
                  {lang === 'ar' ? 'متأخرات:' : 'Overdue:'} {formatCurrency(overdue, 'EGP', lang)}
                </span>
              )}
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
                }}
              >
                <CreditCard size={14} />
                <span>{lang === 'ar' ? 'تحصيل نقد' : 'Collect Cash'}</span>
              </Button>
            </div>
          </div>
        )
      })}
    </div>
  )
}
