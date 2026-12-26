'use client'

import { useEffect, useMemo, useState } from 'react'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import {
  TrendingUp,
  Award,
  CalendarCheck,
  Package,
  UserCheck,
  FileCheck,
  DollarSign,
  Building2,
  Activity,
  Layers,
  ArrowRight,
  Search,
  Filter,
  ArrowUpDown,
  Clock,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { formatCurrencyCompact } from '@/lib/format'
import type { User } from '@/lib/auth/types'
import {
  fetchAdminDashboardData,
  type AdminDashboardData,
  type AdminDashboardDoctorFrequency,
  type AdminDashboardProductPerformance,
} from '@/lib/admin/admin-service'

import {
  MetricCard,
  DarkHeroCard,
  AreaTrendChartCard,
  DashboardHeader,
  ActionCenter,
  RecentActivityFeed,
  type ActionCenterItem,
  type ActivityFeedItem,
} from './DashboardShared'

export interface AdminDashboardProps {
  user: User | null
  onAction: (s: string) => void
  onOpen: (s: string) => void
  onNavigateWithFilter?: (page: string, options?: { filter?: string; overlay?: string }) => void
  setActive: (s: string) => void
}

// ─────────────────────────────────────────────────────────────────────────────
// Doctor Visit Frequency Component (Replaces Doctor Class Coverage)
// ─────────────────────────────────────────────────────────────────────────────

function DoctorVisitFrequencyWidget({
  frequency,
  lang,
  onNavigate,
}: {
  frequency?: AdminDashboardDoctorFrequency
  lang: string
  onNavigate?: () => void
}) {
  const isAr = lang === 'ar'
  const distinctHCPs = frequency?.distinct_doctors_visited ?? 0
  const avgVisits = frequency?.average_visits_per_doctor ?? 0
  const totalVisits = frequency?.total_completed_doctor_visits ?? 0
  const buckets = frequency?.buckets ?? []

  return (
    <div
      className="dashboard-card-section"
      style={{
        background: 'var(--surface, #FFFFFF)',
        borderRadius: '20px',
        border: '1.5px solid var(--border-soft, #E2E8F0)',
        padding: '24px',
        boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        height: '100%',
        boxSizing: 'border-box',
      }}
    >
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '14px', flexWrap: 'wrap', gap: '8px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Activity style={{ width: '18px', height: '18px', color: 'var(--ocean, #2563EB)' }} />
              <h3 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                {isAr ? 'تكرار زيارات الأطباء' : 'Doctor Visit Frequency'}
              </h3>
            </div>
            <p style={{ margin: '3px 0 0 0', fontSize: '0.8rem', color: 'var(--muted-text, #64748B)' }}>
              {isAr ? 'معدل وتوزيع تردد الزيارات الميدانية المنفذة على الأطباء' : 'Field visit frequency and distribution across targeted physicians'}
            </p>
          </div>
          <span
            style={{
              padding: '4px 10px',
              borderRadius: '999px',
              background: 'var(--ocean-bg, rgba(59, 130, 246, 0.15))',
              color: 'var(--link-text, #1D4ED8)',
              fontSize: '0.74rem',
              fontWeight: 700,
            }}
          >
            {isAr ? 'الزيارات المكتملة فقط' : 'Completed Calls Only'}
          </span>
        </div>

        {/* Primary Metric Banner: Average Visits per Visited Doctor */}
        <div
          style={{
            display: 'flex',
            alignItems: 'baseline',
            gap: '12px',
            background: 'var(--surface-raised, #F8FAFC)',
            padding: '14px 16px',
            borderRadius: '14px',
            border: '1px solid var(--border-soft, #DBEAFE)',
            marginBottom: '16px',
          }}
        >
          <div>
            <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--muted-text, #64748B)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              {isAr ? 'متوسط الزيارات لكل طبيب' : 'Average Visits / Visited Doctor'}
            </div>
            <div style={{ fontSize: '1.85rem', fontWeight: 900, color: 'var(--heading-text, #1E3A8A)', lineHeight: 1.15, marginTop: '2px' }}>
              {avgVisits.toFixed(1)}{' '}
              <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--muted-text, #64748B)' }}>
                {isAr ? 'زيارة / طبيب' : 'visits / HCP'}
              </span>
            </div>
          </div>
          <div style={{ marginInlineStart: 'auto', textAlign: isAr ? 'left' : 'right' }}>
            <div style={{ fontSize: '0.75rem', color: 'var(--muted-text, #64748B)' }}>
              {isAr ? 'إجمالي الزيارات' : 'Completed Calls'}: <strong style={{ color: 'var(--heading-text, #0F172A)' }}>{totalVisits}</strong>
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--muted-text, #64748B)' }}>
              {isAr ? 'الأطباء المزارون' : 'HCPs Visited'}: <strong style={{ color: 'var(--heading-text, #0F172A)' }}>{distinctHCPs}</strong>
            </div>
          </div>
        </div>

        {/* Frequency Buckets Distribution */}
        {distinctHCPs === 0 ? (
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '24px 16px',
              textAlign: 'center',
              color: 'var(--muted-text, #64748B)',
              fontSize: '0.85rem',
            }}
          >
            <Clock style={{ width: '28px', height: '28px', color: '#94A3B8', marginBottom: '8px' }} />
            <div style={{ fontWeight: 600, color: 'var(--text-secondary, #334155)' }}>
              {isAr ? 'لا توجد زيارات طبية مكتملة مسجلة في هذا النطاق الزمني' : 'No completed doctor visits recorded in this period'}
            </div>
            <div style={{ fontSize: '0.76rem', color: '#94A3B8', marginTop: '4px' }}>
              {isAr ? 'سيظهر التوزيع بمجرد اعتماد وإتمام زيارات ميدانية من قبل المندوبين' : 'Frequency distribution will populate as field representatives log completed visits'}
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {buckets.map((b, idx) => {
              const colors = ['#2563EB', '#3B82F6', '#60A5FA', '#93C5FD']
              const color = colors[idx % colors.length]
              return (
                <div key={b.bucket_label} style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', fontWeight: 600 }}>
                    <span style={{ color: 'var(--text-secondary, #334155)' }}>{isAr ? b.bucket_label_ar : b.bucket_label}</span>
                    <span style={{ color: 'var(--muted-text, #64748B)' }}>
                      <strong style={{ color: 'var(--heading-text, #0F172A)' }}>{b.doctor_count}</strong> {isAr ? 'طبيب' : 'doctors'} ({b.percentage}%)
                    </span>
                  </div>
                  <div style={{ width: '100%', height: '7px', background: 'var(--border-subtle, #F1F5F9)', borderRadius: '4px', overflow: 'hidden' }}>
                    <div
                      style={{
                        width: `${Math.min(100, b.percentage)}%`,
                        height: '100%',
                        background: color,
                        borderRadius: '4px',
                        transition: 'width 0.4s ease',
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {onNavigate && (
        <div style={{ marginTop: '16px', paddingTop: '12px', borderTop: '1px solid #F1F5F9', textAlign: isAr ? 'left' : 'right' }}>
          <button
            onClick={onNavigate}
            style={{
              background: 'none',
              border: 'none',
              color: '#2563EB',
              fontSize: '0.8rem',
              fontWeight: 700,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
            }}
          >
            <span>{isAr ? 'عرض تقارير الزيارات الميدانية' : 'View Detailed Visits Report'}</span>
            <ArrowRight style={{ width: '14px', height: '14px', transform: isAr ? 'scaleX(-1)' : 'none' }} />
          </button>
        </div>
      )}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// Product Commercial Performance Matrix (Replaces Business Unit Matrix)
// ─────────────────────────────────────────────────────────────────────────────

export function ProductCommercialPerformanceMatrix({
  products,
  lang,
  onNavigateReports,
}: {
  products: AdminDashboardProductPerformance[]
  lang: string
  onNavigateReports?: () => void
}) {
  const { t } = useT()
  const isAr = lang === 'ar'
  const locale: 'ar' | 'en' = isAr ? 'ar' : 'en'
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedBU, setSelectedBU] = useState('ALL')
  const [sortBy, setSortBy] = useState<'name' | 'bu' | 'sellIn' | 'sellOut' | 'netRevenue' | 'achievement'>('netRevenue')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')

  // Extract unique business units for filter
  const businessUnits = useMemo(() => {
    const bus = new Set<string>()
    products.forEach((p) => {
      if (p.business_unit) bus.add(p.business_unit)
    })
    return Array.from(bus).sort()
  }, [products])

  // Filter and sort products
  const filteredProducts = useMemo(() => {
    return products
      .filter((p) => {
        const matchesBU = selectedBU === 'ALL' || p.business_unit === selectedBU
        const q = searchTerm.toLowerCase()
        const matchesSearch =
          !searchTerm ||
          p.product_name.toLowerCase().includes(q) ||
          (p.product_name_ar && p.product_name_ar.toLowerCase().includes(q)) ||
          p.product_code.toLowerCase().includes(q)
        return matchesBU && matchesSearch
      })
      .sort((a, b) => {
        let diff = 0
        if (sortBy === 'name') {
          diff = a.product_name.localeCompare(b.product_name)
        } else if (sortBy === 'bu') {
          diff = a.business_unit.localeCompare(b.business_unit)
        } else if (sortBy === 'sellIn') {
          diff = a.sell_in_value_egp - b.sell_in_value_egp
        } else if (sortBy === 'sellOut') {
          diff = a.sell_out_value_egp - b.sell_out_value_egp
        } else if (sortBy === 'netRevenue') {
          diff = a.net_invoice_revenue_egp - b.net_invoice_revenue_egp
        } else if (sortBy === 'achievement') {
          const achA = a.achievement_pct ?? -1
          const achB = b.achievement_pct ?? -1
          diff = achA - achB
        }
        return sortDir === 'desc' ? -diff : diff
      })
  }, [products, searchTerm, selectedBU, sortBy, sortDir])

  const handleSort = (col: typeof sortBy) => {
    if (sortBy === col) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(col)
      setSortDir('desc')
    }
  }

  return (
    <div
      className="dashboard-card-section"
      style={{
        background: 'var(--surface, #FFFFFF)',
        borderRadius: '20px',
        border: '1.5px solid var(--border-soft, #E2E8F0)',
        padding: '24px',
        boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
      }}
    >
      {/* Header and Controls */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '14px' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Layers style={{ width: '18px', height: '18px', color: 'var(--ocean, #2563EB)' }} />
            <h3 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
              {isAr ? 'مصفوفة الأداء التجاري للأصناف والمنتجات' : 'Product Commercial Performance Matrix'}
            </h3>
          </div>
          <p style={{ margin: '3px 0 0 0', fontSize: '0.8rem', color: 'var(--muted-text, #64748B)' }}>
            {isAr
              ? 'متابعة تفصيلية لمبيعات الأصناف (Sell-in و Sell-out) وصافي إيرادات الفواتير والأهداف المحققة موزعة حسب وحدات الأعمال'
              : 'Product-level commercial intelligence across Sell-in, Sell-out, Net Invoiced Revenue, and Quotas by Business Unit.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          {/* BU Filter */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <Filter style={{ width: '14px', height: '14px', color: 'var(--muted-text, #64748B)' }} />
            <select
              value={selectedBU}
              onChange={(e) => setSelectedBU(e.target.value)}
              style={{
                fontSize: '0.82rem',
                padding: '6px 10px',
                borderRadius: '8px',
                border: '1px solid var(--border-soft, #CBD5E1)',
                background: 'var(--input-bg, #F8FAFC)',
                color: 'var(--body-text, #334155)',
                fontWeight: 600,
                outline: 'none',
              }}
            >
              <option value="ALL">{isAr ? 'جميع وحدات الأعمال' : 'All Business Units'}</option>
              {businessUnits.map((bu) => (
                <option key={bu} value={bu}>
                  {bu}
                </option>
              ))}
            </select>
          </div>

          {/* Search Input */}
          <div style={{ position: 'relative', minWidth: '180px' }}>
            <Search
              style={{
                position: 'absolute',
                top: '50%',
                transform: 'translateY(-50%)',
                insetInlineStart: '10px',
                width: '14px',
                height: '14px',
                color: 'var(--muted-text, #94A3B8)',
              }}
            />
            <input
              type="text"
              placeholder={isAr ? 'بحث بالاسم أو الكود...' : 'Search product or SKU...'}
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              style={{
                width: '100%',
                boxSizing: 'border-box',
                padding: '6px 12px',
                paddingInlineStart: '32px',
                fontSize: '0.82rem',
                borderRadius: '8px',
                border: '1px solid var(--border-soft, #CBD5E1)',
                background: 'var(--input-bg, #FFFFFF)',
                color: 'var(--heading-text, #0F172A)',
                outline: 'none',
              }}
            />
          </div>

          {onNavigateReports && (
            <Button
              variant="secondary"
              onClick={onNavigateReports}
              style={{ fontSize: '0.82rem', borderRadius: '10px', padding: '6px 14px' }}
            >
              {isAr ? 'تقارير المبيعات' : 'Sales Reports'}
            </Button>
          )}
        </div>
      </div>

      {/* Table */}
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: isAr ? 'right' : 'left' }}>
          <thead>
            <tr
              style={{
                borderBottom: '1.5px solid var(--border-soft, #E2E8F0)',
                color: 'var(--muted-text, #64748B)',
                fontSize: '0.76rem',
                textTransform: 'uppercase',
                letterSpacing: '0.04em',
              }}
            >
              <th
                onClick={() => handleSort('name')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'الصنف / الدواء' : 'Product / Drug'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
              <th
                onClick={() => handleSort('bu')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'وحدة الأعمال' : 'Business Unit'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
              <th
                onClick={() => handleSort('sellIn')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'مبيعات التوزيع (Sell-in)' : 'Sell-in (Delivered)'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
              <th
                onClick={() => handleSort('sellOut')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'المبيعات الميدانية (Sell-out)' : 'Sell-out (Secondary)'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
              <th
                onClick={() => handleSort('netRevenue')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'صافي إيرادات الفواتير' : 'Net Invoice Revenue'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
              <th
                onClick={() => handleSort('achievement')}
                style={{ padding: '12px 14px', cursor: 'pointer', userSelect: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span>{isAr ? 'الهدف مقابل الفعلي' : 'Target vs Actual'}</span>
                  <ArrowUpDown style={{ width: '12px', height: '12px' }} />
                </div>
              </th>
            </tr>
          </thead>
          <tbody>
            {filteredProducts.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ padding: '36px 14px', textAlign: 'center', color: 'var(--muted-text, #64748B)' }}>
                  <Package style={{ width: '32px', height: '32px', color: '#CBD5E1', margin: '0 auto 8px auto' }} />
                  <div style={{ fontWeight: 600 }}>
                    {isAr ? 'لا توجد أصناف تطابق معايير البحث المحددة' : 'No products found matching the criteria'}
                  </div>
                  <div style={{ fontSize: '0.78rem', color: '#94A3B8', marginTop: '2px' }}>
                    {isAr ? 'تأكد من تنشيط الأصناف في دليل الأدوية' : 'Ensure active products are configured in the pharmaceutical catalog'}
                  </div>
                </td>
              </tr>
            ) : (
              filteredProducts.map((p) => {
                const hasTarget = p.target_value != null && p.achievement_pct != null
                const achievePct = p.achievement_pct ?? 0

                return (
                  <tr
                    key={p.product_id}
                    style={{ borderBottom: '1px solid var(--border-soft, #F1F5F9)', fontSize: '0.88rem' }}
                  >
                    {/* Product Name & SKU */}
                    <td style={{ padding: '14px 14px', fontWeight: 700, color: 'var(--heading-text, #0F172A)' }}>
                      <div style={{ display: 'flex', flexDirection: 'column' }}>
                        <span>{isAr && p.product_name_ar ? p.product_name_ar : p.product_name}</span>
                        <span style={{ fontSize: '0.74rem', color: 'var(--muted-text, #64748B)', fontWeight: 500 }}>
                          SKU: {p.product_code}
                          {p.strength ? ` • ${p.strength}` : ''}
                          {p.dosage_form ? ` • ${p.dosage_form}` : ''}
                        </span>
                      </div>
                    </td>

                    {/* Business Unit */}
                    <td style={{ padding: '14px 14px', color: 'var(--text-secondary, #334155)', fontWeight: 600 }}>
                      <span
                        style={{
                          display: 'inline-block',
                          padding: '3px 8px',
                          borderRadius: '6px',
                          background: 'var(--input-bg, #F1F5F9)',
                          fontSize: '0.78rem',
                          color: 'var(--text-secondary, #475569)',
                        }}
                      >
                        {isAr && p.business_unit_ar ? p.business_unit_ar : p.business_unit}
                      </span>
                    </td>

                    {/* Sell-In (Delivered Value & Quantity) */}
                    <td style={{ padding: '14px 14px' }}>
                      <div style={{ fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                        {formatCurrencyCompact(p.sell_in_value_egp, 'EGP', locale)}
                      </div>
                      <div style={{ fontSize: '0.74rem', color: 'var(--muted-text, #64748B)' }}>
                        {p.sell_in_quantity.toLocaleString()} {isAr ? 'وحدة مسلمة' : 'units'}
                      </div>
                    </td>

                    {/* Sell-Out (Secondary Sales Value & Quantity Net of Returns) */}
                    <td style={{ padding: '14px 14px' }}>
                      {p.sell_out_value_egp === 0 && p.sell_out_quantity === 0 ? (
                        <div style={{ fontSize: '0.78rem', color: 'var(--muted-text, #64748B)' }}>
                          {isAr ? 'لا توجد حركات Sell-out مسجلة' : 'No Sell-out transactions recorded.'}
                        </div>
                      ) : (
                        <>
                          <div style={{ fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                            {formatCurrencyCompact(p.sell_out_value_egp, 'EGP', locale)}
                          </div>
                          <div style={{ fontSize: '0.74rem', color: 'var(--muted-text, #64748B)' }}>
                            {p.sell_out_quantity.toLocaleString()} {isAr ? 'وحدة (صافي)' : 'units net'}
                          </div>
                        </>
                      )}
                    </td>

                    {/* Invoiced Net Revenue Attributable */}
                    <td style={{ padding: '14px 14px' }}>
                      <div style={{ fontWeight: 900, color: 'var(--ocean, #1E40AF)' }}>
                        {formatCurrencyCompact(p.net_invoice_revenue_egp, 'EGP', locale)}
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--link-text, #2563EB)', fontWeight: 600 }}>
                        {isAr ? 'صافي فواتير معتمدة' : 'Attributable Invoiced'}
                      </div>
                    </td>

                    {/* Target vs Actual */}
                    <td style={{ padding: '14px 14px' }}>
                      {hasTarget ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.78rem' }}>
                            <span style={{ fontWeight: 800, color: achievePct >= 100 ? '#059669' : achievePct >= 80 ? '#2563EB' : '#D97706' }}>
                              {achievePct.toFixed(1)}%
                            </span>
                            <span style={{ color: 'var(--muted-text, #64748B)', fontSize: '0.72rem' }}>
                              {isAr ? 'الهدف' : 'Target'}:{' '}
                              {p.target_type === 'sales_quantity' ||
                              p.target_type === 'sellout_quantity' ||
                              p.target_type === 'sample_quantity' ||
                              p.target_type === 'units_sold'
                                ? `${p.target_value?.toLocaleString()} ${isAr ? 'وحدة' : 'units'}`
                                : formatCurrencyCompact(p.target_value ?? 0, 'EGP', locale)}
                            </span>
                          </div>
                          <div style={{ width: '90px', height: '6px', background: 'var(--border-subtle, #E2E8F0)', borderRadius: '4px', overflow: 'hidden' }}>
                            <div
                              style={{
                                width: `${Math.min(100, achievePct)}%`,
                                height: '100%',
                                background: achievePct >= 100 ? '#10B981' : achievePct >= 80 ? '#2563EB' : '#F59E0B',
                                borderRadius: '4px',
                              }}
                            />
                          </div>
                        </div>
                      ) : (
                        <span style={{ fontSize: '0.8rem', color: '#94A3B8', fontWeight: 500 }}>
                          {isAr ? 'لا يوجد هدف محدد' : 'No target set'}
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// Main Admin Dashboard
// ─────────────────────────────────────────────────────────────────────────────

export function AdminDashboard({
  user,
  onAction,
  onOpen,
  onNavigateWithFilter,
  setActive,
}: AdminDashboardProps) {
  const { t, lang } = useT()
  const isAr = lang === 'ar'
  const [dateRange, setDateRange] = useState('month')
  const [dashboardData, setDashboardData] = useState<AdminDashboardData | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // Fetch real authoritative data from backend API
  const loadData = async (range: string) => {
    setIsLoading(true)
    setErrorMsg(null)
    try {
      const data = await fetchAdminDashboardData(range)
      setDashboardData(data)
    } catch (err: any) {
      const msg = err?.message || 'Failed to load authoritative metrics'
      if (!msg.toLowerCase().includes('authentication required')) {
        console.error('Failed to load admin dashboard data:', err)
      }
      setErrorMsg(msg)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    loadData(dateRange)
  }, [dateRange])

  useLiveRefresh(['dashboard', 'visit-plans', 'budgets', 'invoices', 'sell-in', 'sell-out', 'cash-in', 'targets', 'visits', 'stock', 'clients', 'products', 'users', 'warehouses'], () => {
    void loadData(dateRange)
  })

  // Area Trend Chart data points from backend pacing trend
  const revenueTrendPoints = useMemo(() => {
    if (!dashboardData?.pacing_trend?.length) {
      return [0, 0, 0, 0, 0, 0]
    }
    return dashboardData.pacing_trend.map((p) => p.revenue_egp)
  }, [dashboardData])

  const trendLabels = useMemo(() => {
    if (!dashboardData?.pacing_trend?.length) {
      return ['M-5', 'M-4', 'M-3', 'M-2', 'M-1', 'Current']
    }
    return dashboardData.pacing_trend.map((p) => p.label)
  }, [dashboardData])

  // Action Center Items backed by authoritative counts
  const actionItems: ActionCenterItem[] = useMemo(() => {
    const ac = dashboardData?.action_center
    const pendingUsers = ac?.pending_users_count ?? 0
    const pendingPlans = ac?.pending_plans_count ?? 0
    const expiringBatches = ac?.expiring_batches_count ?? 0

    return [
      {
        id: 'pending-users',
        title: isAr ? 'طلبات تسجيل حسابات مستخدمين' : 'Pending User Signups',
        count: pendingUsers,
        description: isAr
          ? 'حسابات ميدانية تنتظر التفعيل والصلاحيات وتحديد المنطقة'
          : 'Accounts awaiting executive authorization & territory assignment',
        severity: pendingUsers > 0 ? 'warning' : 'success',
        icon: UserCheck,
        actionLabel: isAr ? 'مراجعة الحسابات' : 'Review Accounts',
        onClick: () =>
          onNavigateWithFilter ? onNavigateWithFilter('Users', { filter: 'pending' }) : setActive('Users'),
      },
      {
        id: 'pending-plans',
        title: isAr ? 'خطط زيارات معلقة للاعتماد' : 'Visit Plans Awaiting Approval',
        count: pendingPlans,
        description: isAr
          ? 'خطط شهرية مرفوعة من مندوبي الوحدات تنتظر المراجعة'
          : 'Monthly itineraries submitted by field reps across all BUs',
        severity: pendingPlans > 0 ? 'info' : 'success',
        icon: FileCheck,
        actionLabel: isAr ? 'طابور الاعتماد' : 'Approval Queue',
        onClick: () => setActive('Visit plan'),
      },
      {
        id: 'expiring-batches',
        title: isAr ? 'تشغيلات تقترب من الصلاحية' : 'Warehouse Batches Near Expiry',
        count: expiringBatches,
        description: isAr
          ? 'تشغيلات مخزنية نشطة تتطلب تصريفاً خلال نافذة 90 يوماً'
          : 'Active warehouse batches requiring rapid commercial liquidation (90 days)',
        severity: expiringBatches > 0 ? 'critical' : 'success',
        icon: Package,
        actionLabel: isAr ? 'فحص المخزون' : 'Inspect Batches',
        onClick: () =>
          onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'stock-expiry' }) : setActive('Reports'),
      },
    ]
  }, [dashboardData, isAr, onNavigateWithFilter, setActive])

  // Chronological Activity Feed from backend
  const recentActivities: ActivityFeedItem[] = useMemo(() => {
    if (!dashboardData?.recent_activities?.length) {
      return []
    }
    return dashboardData.recent_activities.map((a) => ({
      id: a.id,
      title: isAr ? a.title_ar : a.title,
      timestamp: a.timestamp,
      actor: a.actor,
      badgeText: a.badge_text,
      badgeVariant: a.badge_variant as any,
      icon: a.activity_type === 'invoice' ? DollarSign : CalendarCheck,
      detail: a.detail || undefined,
      onClick: () => {
        if (a.activity_type === 'invoice') {
          const invoiceId = a.entity_id || a.id.replace(/^inv-/, '')
          if (onNavigateWithFilter) {
            onNavigateWithFilter('Invoices & Sell-in', { filter: invoiceId })
          } else {
            setActive('Invoices & Sell-in')
          }
          return
        }
        setActive('Visits')
      },
    }))
  }, [dashboardData, isAr, onNavigateWithFilter, setActive])

  const revKpi = dashboardData?.revenue
  const sellOutKpi = dashboardData?.sell_out
  const cashKpi = dashboardData?.cash_collection
  const quota = dashboardData?.enterprise_quota

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* ── Section A: Header ──────────────────────────────────────── */}
      <DashboardHeader
        badgeLabel={isAr ? 'الإدارة التنفيذية العامة' : 'Executive Headquarters'}
        badgeIcon={Building2}
        badgeTone="blue"
        contextLabel={isAr ? 'بيانات المؤسسة الموحدة' : 'Unified Enterprise Data'}
        welcomeName={user?.name || (isAr ? 'المدير العام' : 'Executive Admin')}
        description={
          isAr
            ? 'متابعة شاملة للإيرادات المعتمدة والمبيعات الميدانية (Sell-out) ومعدلات تردد الزيارات وأداء الأصناف'
            : 'Enterprise-wide invoice revenue, distributor sell-out velocity, physician call frequency, and product portfolio attainment.'
        }
        dateRange={dateRange}
        onDateRangeChange={setDateRange}
        lang={lang}
        actions={
          <div style={{ display: 'flex', gap: '10px' }}>
            <Button
              variant="secondary"
              onClick={() =>
                onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'sales-performance' }) : setActive('Reports')
              }
              style={{ fontSize: '0.84rem', fontWeight: 600, borderRadius: '12px' }}
            >
              {isAr ? 'كافة التقارير' : 'All Reports'}
            </Button>
            <Button
              variant="primary"
              onClick={() => (onNavigateWithFilter ? onNavigateWithFilter('Users') : setActive('Users'))}
              style={{ fontSize: '0.84rem', fontWeight: 600, borderRadius: '12px' }}
            >
              {isAr ? 'إدارة المستخدمين' : 'Manage Users'}
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <div
          style={{
            padding: '14px 18px',
            borderRadius: '12px',
            background: '#FEF2F2',
            border: '1px solid #FECACA',
            color: '#B91C1C',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <AlertTriangle style={{ width: '18px', height: '18px' }} />
            <span style={{ fontSize: '0.86rem', fontWeight: 600 }}>{errorMsg}</span>
          </div>
          <Button variant="secondary" onClick={() => loadData(dateRange)} style={{ fontSize: '0.78rem', padding: '4px 10px' }}>
            <RotateCcw style={{ width: '12px', height: '12px', marginInlineEnd: '4px' }} />
            {isAr ? 'إعادة المحاولة' : 'Retry'}
          </Button>
        </div>
      )}

      {/* ── Section B: Authoritative KPI Cards Grid (5 Cards) ────────── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
          gap: '16px',
        }}
      >
        {/* KPI 1: Total Revenue (Net) — Blue */}
        <MetricCard
          title={isAr ? 'صافي الإيرادات (المبيعات)' : 'Total Revenue (Net)'}
          value={formatCurrencyCompact(revKpi?.net_revenue_egp ?? 0, 'EGP', lang)}
          subtext={
            isAr
              ? 'الفواتير المعتمدة بعد خصم المرتجعات والإشعارات الدائنة'
              : 'Issued invoices net of approved credits/returns'
          }
          trend={
            revKpi?.growth_pct != null
              ? `${revKpi.growth_pct >= 0 ? '+' : ''}${revKpi.growth_pct}%`
              : undefined
          }
          isPositive={(revKpi?.growth_pct ?? 0) >= 0}
          variant="blue"
          icon={TrendingUp}
          sparkline={
            revenueTrendPoints.length > 1 && revenueTrendPoints.some((v) => v > 0)
              ? revenueTrendPoints
              : undefined
          }
          onClick={() => setActive('Invoices & Sell-in')}
        />

        {/* KPI 2: Sell-out Dashboard Card — Purple */}
        <MetricCard
          title={isAr ? 'المبيعات الميدانية (Sell-out)' : 'Sell-out (Secondary Sales)'}
          value={formatCurrencyCompact(sellOutKpi?.net_sell_out_egp ?? 0, 'EGP', lang)}
          subtext={
            isAr
              ? `${(sellOutKpi?.net_sold_quantity ?? 0).toLocaleString()} وحدة مباعة (صافي المرتجعات)`
              : `${(sellOutKpi?.net_sold_quantity ?? 0).toLocaleString()} units sold (net of returns)`
          }
          trend={
            sellOutKpi?.growth_pct != null
              ? `${sellOutKpi.growth_pct >= 0 ? '+' : ''}${sellOutKpi.growth_pct}%`
              : undefined
          }
          isPositive={(sellOutKpi?.growth_pct ?? 0) >= 0}
          variant="purple"
          icon={Package}
          onClick={() => setActive('Sell-out')}
        />

        {/* KPI 3: Cash Collected — Green */}
        <MetricCard
          title={isAr ? 'التحصيلات النقدية' : 'Cash Collected'}
          value={formatCurrencyCompact(cashKpi?.total_collected_egp ?? 0, 'EGP', lang)}
          subtext={
            isAr
              ? `المتأخرات: ${formatCurrencyCompact(cashKpi?.total_overdue_egp ?? 0, 'EGP', lang)}`
              : `Overdue: ${formatCurrencyCompact(cashKpi?.total_overdue_egp ?? 0, 'EGP', lang)}`
          }
          trend={
            cashKpi?.growth_pct != null
              ? `${cashKpi.growth_pct >= 0 ? '+' : ''}${cashKpi.growth_pct}%`
              : undefined
          }
          isPositive={(cashKpi?.growth_pct ?? 0) >= 0}
          variant="green"
          icon={DollarSign}
          onClick={() => setActive('Cash In')}
        />

        {/* KPI 4: Doctor Call Frequency — Teal */}
        <MetricCard
          title={isAr ? 'تردد زيارات الأطباء' : 'Doctor Call Frequency'}
          value={
            (dashboardData?.doctor_frequency?.distinct_doctors_visited ?? 0) > 0
              ? `${dashboardData?.doctor_frequency?.average_visits_per_doctor ?? 0} ${isAr ? 'زيارة/طبيب' : 'avg/HCP'}`
              : isAr
              ? 'لا توجد زيارات'
              : 'No HCP calls'
          }
          subtext={
            (dashboardData?.doctor_frequency?.distinct_doctors_visited ?? 0) > 0
              ? isAr
                ? `${dashboardData?.doctor_frequency?.total_completed_doctor_visits ?? 0} زيارة لـ ${dashboardData?.doctor_frequency?.distinct_doctors_visited ?? 0} طبيب`
                : `${dashboardData?.doctor_frequency?.total_completed_doctor_visits ?? 0} calls to ${dashboardData?.doctor_frequency?.distinct_doctors_visited ?? 0} HCPs`
              : isAr
              ? 'لا توجد زيارات أطباء مكتملة في هذه الفترة'
              : 'No completed HCP visits in this period'
          }
          variant="teal"
          icon={CalendarCheck}
          onClick={() => setActive('Visits')}
        />

        {/* KPI 5: Strategic Quota Attainment Hero Card — Navy */}
        <DarkHeroCard
          badge={isAr ? 'نسبة الهدف' : 'Quota Attainment'}
          title={isAr ? 'تحقيق الأهداف الكلية' : 'Enterprise Quota'}
          amount={
            quota?.achievement_pct != null
              ? `${quota.achievement_pct}%`
              : isAr
              ? 'لا يوجد هدف للشركة'
              : 'No company target set'
          }
          subtitle={
            quota?.target_amount_egp != null
              ? `${formatCurrencyCompact(quota.achieved_amount_egp ?? revKpi?.net_revenue_egp ?? 0, 'EGP', lang)} / ${formatCurrencyCompact(quota.target_amount_egp, 'EGP', lang)}`
              : isAr
              ? `${quota?.active_reps_count ?? 0} مندوب ميداني نشط عبر الجمهورية`
              : `${quota?.active_reps_count ?? 0} active field reps across all BUs`
          }
          progressPct={quota?.achievement_pct ?? 0}
          footerLeft={isAr ? 'حالة الأداء' : 'Enterprise Pace'}
          footerRight={
            quota?.achievement_pct == null
              ? isAr
                ? 'إعداد في الأهداف ←'
                : 'Configure in Targets →'
              : quota.achievement_pct >= 100
              ? isAr
                ? 'متجاوز للمستهدف'
                : 'Exceeding Quota'
              : isAr
              ? 'على المسار'
              : 'On Track'
          }
          onClick={() => setActive('Targets')}
        />
      </div>

      {/* ── Section C: Visual Analytics (Area Chart + Doctor Frequency) ─ */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px', alignItems: 'stretch' }}>
        <div style={{ flex: '2 1 500px' }}>
          <AreaTrendChartCard
            title={isAr ? 'اتجاهات نمو الإيرادات والسرعة البيعية' : 'Monthly Revenue Pacing & Velocity Trajectory'}
            subtitle={
              isAr
                ? 'تحليل مسار المبيعات المحققة (صافي الفواتير) عبر الأشهر التشغيلية الستة الأخيرة'
                : 'Realized invoiced revenue trajectory (net of credits) across recent operating cycles'
            }
            totalText={formatCurrencyCompact(revKpi?.net_revenue_egp ?? 0, 'EGP', lang)}
            growthBadge={
              revKpi?.growth_pct != null
                ? `${revKpi.growth_pct >= 0 ? '+' : ''}${revKpi.growth_pct}% vs baseline`
                : undefined
            }
            dataPoints={revenueTrendPoints}
            labels={trendLabels}
            strokeColor="#2563EB"
            gradientId="adminAreaGrad"
            onClick={() =>
              onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'sales-performance' }) : setActive('Reports')
            }
          />
        </div>

        {/* Doctor Visit Frequency Widget (Replaces Doctor Class Coverage) */}
        <div style={{ flex: '1 1 340px' }}>
          <DoctorVisitFrequencyWidget
            frequency={dashboardData?.doctor_frequency}
            lang={lang}
            onNavigate={() => setActive('Visits')}
          />
        </div>
      </div>

      {/* ── Section D: Action Center ───────────────────────────────── */}
      <ActionCenter items={actionItems} lang={lang} />

      {/* ── Section E: Product Commercial Performance Matrix ───────── */}
      <ProductCommercialPerformanceMatrix
        products={dashboardData?.product_performance ?? []}
        lang={lang}
        onNavigateReports={() =>
          onNavigateWithFilter ? onNavigateWithFilter('Reports', { filter: 'sales-performance' }) : setActive('Reports')
        }
      />

      {/* ── Section F: Bottom 2-Column (Leaderboard & Recent Activity) ─ */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px' }}>
        {/* Top Reps Leaderboard */}
        <div
          className="dashboard-card-section"
          style={{
            background: 'var(--surface, #FFFFFF)',
            borderRadius: '20px',
            border: '1.5px solid var(--border-soft, #E2E8F0)',
            padding: '24px',
            boxShadow: 'var(--card-shadow, 0 2px 12px rgba(15, 23, 42, 0.03))',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'flex-start',
            gap: '16px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Award style={{ width: '18px', height: '18px', color: 'var(--amber-text, #D97706)' }} />
              <h4 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800, color: 'var(--heading-text, #0F172A)' }}>
                {isAr ? 'المندوبون الأعلى تحقيقاً للأهداف' : 'Top Performing Field Representatives'}
              </h4>
            </div>
            <span style={{ fontSize: '0.75rem', color: 'var(--muted-text, #64748B)', fontWeight: 700 }}>
              {isAr ? 'حسب صافي المبيعات' : 'By Net Sales'}
            </span>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {(!dashboardData?.top_reps || dashboardData.top_reps.length === 0) ? (
              <div style={{ padding: '24px', textAlign: 'center', color: '#94A3B8', fontSize: '0.85rem' }}>
                {isAr ? 'لا توجد بيانات مندوبين للفترة المحددة' : 'No representative sales data recorded for this period'}
              </div>
            ) : (
              dashboardData.top_reps.map((rep, idx) => (
                <div
                  key={rep.id}
                  className="leaderboard-row"
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '12px 14px',
                    borderRadius: '12px',
                    background: idx === 0 ? 'linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%)' : 'var(--surface-raised, #F8FAFC)',
                    border: idx === 0 ? '1.5px solid rgba(245, 158, 11, 0.3)' : '1px solid var(--border-soft, #E2E8F0)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <span
                      style={{
                        width: '26px',
                        height: '26px',
                        borderRadius: '50%',
                        background: idx === 0 ? '#F59E0B' : 'var(--surface, #E2E8F0)',
                        color: idx === 0 ? '#FFFFFF' : 'var(--muted-text, #475569)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        fontSize: '0.78rem',
                        fontWeight: 800,
                      }}
                    >
                      #{idx + 1}
                    </span>
                    <div>
                      <div className="leaderboard-rep-name" style={{ fontWeight: 700, fontSize: '0.88rem', color: 'var(--heading-text, #0F172A)' }}>
                        {rep.name}
                      </div>
                    </div>
                  </div>

                  <div style={{ textAlign: isAr ? 'left' : 'right' }}>
                    <div style={{ fontWeight: 800, color: '#059669', fontSize: '0.98rem' }}>
                      {formatCurrencyCompact(rep.sales_egp, 'EGP', lang)}
                    </div>
                    {rep.achievement_pct != null && (
                      <div style={{ fontSize: '0.75rem', color: 'var(--muted-text, #64748B)' }}>
                        {rep.achievement_pct.toFixed(1)}% {isAr ? 'من الهدف' : 'of target'}
                      </div>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Chronological Recent Activity Feed */}
        <RecentActivityFeed items={recentActivities} lang={lang} />
      </div>
    </div>
  )
}
