'use client'

import { useEffect, useState, useMemo } from 'react'
import { Check } from 'lucide-react'
import { Avatar } from '@/ui/design-system/components/Avatar'
import { FilterDropdown } from '@/ui/design-system/components/FilterDropdown'
import { useT } from '@/lib/i18n'
import { reportsApi, type ReportQueryParams } from '@/lib/reports/reports-service'
import type { UserRole } from '@/lib/auth/types'

export interface ReportFiltersState {
  month: string
  regions: string[]
  reps: string[]
  products: string[]
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

export function buildReportApiParams(filters: ReportFiltersState): ReportQueryParams {
  const params: ReportQueryParams = {}
  const m = (filters.month || '').trim()
  if (m && m !== 'All Time') {
    const monthMatch = m.match(/^([A-Za-z]+)\s+(\d{4})$/)
    if (monthMatch) {
      const mIdx = MONTH_NAMES.findIndex((n) => n.toLowerCase() === monthMatch[1].toLowerCase())
      const yr = parseInt(monthMatch[2], 10)
      if (mIdx >= 0 && !isNaN(yr)) {
        const lastDay = new Date(yr, mIdx + 1, 0).getDate()
        const mm = String(mIdx + 1).padStart(2, '0')
        params.start_date = `${yr}-${mm}-01T00:00:00`
        params.end_date = `${yr}-${mm}-${String(lastDay).padStart(2, '0')}T23:59:59`
      }
    } else if (m.startsWith('Q3 2026')) {
      params.start_date = '2026-07-01T00:00:00'
      params.end_date = '2026-09-30T23:59:59'
    } else if (m.startsWith('Q2 2026')) {
      params.start_date = '2026-04-01T00:00:00'
      params.end_date = '2026-06-30T23:59:59'
    } else if (m === 'YTD 2026') {
      params.start_date = '2026-01-01T00:00:00'
      params.end_date = '2026-12-31T23:59:59'
    }
  }
  const uuidRe = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
  if (filters.products.length === 1 && uuidRe.test(filters.products[0])) {
    params.product_id = filters.products[0]
  }
  if (filters.reps.length === 1 && uuidRe.test(filters.reps[0])) {
    params.rep_id = filters.reps[0]
  }
  return params
}

export interface ReportFiltersProps {
  filters: ReportFiltersState
  onChangeFilters: (f: ReportFiltersState) => void
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
  availableFilters?: Array<'month' | 'region' | 'rep' | 'product'>
}

export function getCurrentReportMonthLabel(now: Date = new Date()): string {
  return `${MONTH_NAMES[now.getMonth()]} ${now.getFullYear()}`
}

function getAvailableReportMonths(now: Date = new Date()): string[] {
  const months: string[] = ['All Time']
  for (let i = 0; i < 6; i++) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1)
    months.push(`${MONTH_NAMES[d.getMonth()]} ${d.getFullYear()}`)
  }
  const yr = now.getFullYear()
  months.push(`Q3 ${yr} (Jul - Sep)`, `Q2 ${yr} (Apr - Jun)`, `YTD ${yr}`)
  return months
}

const ALL_MONTHS = getAvailableReportMonths()
const ALL_REGIONS_DEFAULT = ['Central District', 'North District', 'West District', 'East District', 'South District']
const ALL_PRODUCTS = ['Bevato', 'Naviro D3 50,000 IU', 'Naviro D3 10,000 IU', 'Naviro D3 Drops', 'Navigen Product 5']

export function ReportFilters({
  filters,
  onChangeFilters,
  role = 'admin',
  currentUserName = 'Alex Morgan',
  currentUserId,
  businessUnit,
  availableFilters,
}: ReportFiltersProps) {
  const { t, lang } = useT()
  const [openDropdown, setOpenDropdown] = useState<'month' | 'region' | 'rep' | 'product' | null>(null)

  const [draftMonth, setDraftMonth] = useState(filters.month)
  const [draftRegions, setDraftRegions] = useState<string[]>(filters.regions)
  const [draftReps, setDraftReps] = useState<string[]>(filters.reps)
  const [draftProducts, setDraftProducts] = useState<string[]>(filters.products)

  // Determine authorized field reps based on user role & direct reporting hierarchy
  const [apiReps, setApiReps] = useState<string[]>([])

  useEffect(() => {
    if (role === 'rep') {
      setApiReps(currentUserName ? [currentUserName] : [])
      return
    }
    let active = true
    reportsApi
      .getVisitsMedical({})
      .then((res) => {
        if (!active) return
        const names = Array.from(new Set((res.by_rep ?? []).map((r) => r.rep_name))).filter(Boolean)
        setApiReps(names)
      })
      .catch(() => {
        if (active) setApiReps([])
      })
    return () => {
      active = false
    }
  }, [role, currentUserName])

  const authorizedReps = apiReps

  // Determine authorized regions based on role
  const authorizedRegions = useMemo(() => {
    return ALL_REGIONS_DEFAULT
  }, [])

  const showMonth = !availableFilters || availableFilters.includes('month')
  const showRegion = !availableFilters || availableFilters.includes('region')
  const showRep = (!availableFilters || availableFilters.includes('rep')) && role !== 'rep'
  const showProduct = !availableFilters || availableFilters.includes('product')

  const openFilter = (type: 'month' | 'region' | 'rep' | 'product') => {
    if (openDropdown === type) {
      setOpenDropdown(null)
      return
    }
    setDraftMonth(filters.month)
    setDraftRegions(filters.regions)
    setDraftReps(filters.reps)
    setDraftProducts(filters.products)
    setOpenDropdown(type)
  }

  const toggleMultiSelect = (item: string, list: string[], setList: (arr: string[]) => void) => {
    if (list.includes(item)) {
      setList(list.filter((x) => x !== item))
    } else {
      setList([...list, item])
    }
  }

  const handleApplyMonth = () => {
    onChangeFilters({ ...filters, month: draftMonth })
    setOpenDropdown(null)
  }

  const handleClearMonth = () => {
    const defaultMonth = 'October 2026'
    setDraftMonth(defaultMonth)
    onChangeFilters({ ...filters, month: defaultMonth })
    setOpenDropdown(null)
  }

  const handleApplyRegions = () => {
    onChangeFilters({ ...filters, regions: draftRegions })
    setOpenDropdown(null)
  }

  const handleClearRegions = () => {
    setDraftRegions([])
    onChangeFilters({ ...filters, regions: [] })
    setOpenDropdown(null)
  }

  const handleApplyReps = () => {
    onChangeFilters({ ...filters, reps: draftReps })
    setOpenDropdown(null)
  }

  const handleClearReps = () => {
    setDraftReps([])
    onChangeFilters({ ...filters, reps: [] })
    setOpenDropdown(null)
  }

  const handleApplyProducts = () => {
    onChangeFilters({ ...filters, products: draftProducts })
    setOpenDropdown(null)
  }

  const handleClearProducts = () => {
    setDraftProducts([])
    onChangeFilters({ ...filters, products: [] })
    setOpenDropdown(null)
  }

  // Label generators
  const monthLabel = filters.month
  const regionsLabel =
    filters.regions.length === 0
      ? t('reports.filters.allRegions')
      : filters.regions.length === 1
      ? filters.regions[0]
      : t('reports.filters.regionsCount', { count: filters.regions.length })

  const repsLabel =
    role === 'rep'
      ? currentUserName
      : filters.reps.length === 0
      ? t('reports.filters.allReps')
      : filters.reps.length === 1
      ? filters.reps[0]
      : t('reports.filters.repsCount', { count: filters.reps.length })

  const productsLabel =
    filters.products.length === 0
      ? t('reports.filters.allProducts')
      : filters.products.length === 1
      ? filters.products[0]
      : t('reports.filters.productsCount', { count: filters.products.length })

  return (
    <div className="reports-filters-row" style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
      {/* 1. Month Dropdown */}
      {showMonth && (
        <FilterDropdown
          label={monthLabel}
          active={filters.month !== 'October 2026'}
          isOpen={openDropdown === 'month'}
          onToggle={() => openFilter('month')}
          onClose={() => setOpenDropdown(null)}
          title={t('reports.filters.selectMonth')}
          width={240}
          onReset={handleClearMonth}
          resetLabel={t('common.reset')}
          onApply={handleApplyMonth}
        >
          {ALL_MONTHS.map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setDraftMonth(m)}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '8px 10px',
                borderRadius: '8px',
                border: 'none',
                background: draftMonth === m ? 'var(--blue-tint)' : 'transparent',
                color: draftMonth === m ? 'var(--ocean)' : 'var(--card-text)',
                fontSize: '13px',
                fontWeight: draftMonth === m ? 700 : 500,
                cursor: 'pointer',
                textAlign: 'start',
              }}
            >
              <span>{m}</span>
              {draftMonth === m && <Check style={{ width: '14px', height: '14px' }} />}
            </button>
          ))}
        </FilterDropdown>
      )}

      {/* 2. Regions Dropdown */}
      {showRegion && (
        <FilterDropdown
          label={regionsLabel}
          active={filters.regions.length > 0}
          isOpen={openDropdown === 'region'}
          onToggle={() => openFilter('region')}
          onClose={() => setOpenDropdown(null)}
          title={t('reports.filters.filterRegions')}
          width={260}
          onReset={handleClearRegions}
          resetLabel={t('common.clear')}
          onApply={handleApplyRegions}
        >
          {authorizedRegions.map((reg) => {
            const checked = draftRegions.includes(reg)
            return (
              <label
                key={reg}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '8px 10px',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  fontSize: '13px',
                  color: 'var(--card-text)',
                  background: checked ? 'var(--blue-tint)' : 'transparent',
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleMultiSelect(reg, draftRegions, setDraftRegions)}
                  style={{ cursor: 'pointer', accentColor: 'var(--ocean)' }}
                />
                <span>{reg}</span>
              </label>
            )
          })}
        </FilterDropdown>
      )}

      {/* 3. Reps Dropdown (Scoped to direct reports or BU reps) */}
      {showRep && (
        <FilterDropdown
          label={repsLabel}
          active={filters.reps.length > 0}
          isOpen={openDropdown === 'rep'}
          onToggle={() => openFilter('rep')}
          onClose={() => setOpenDropdown(null)}
          title={t('reports.filters.fieldReps')}
          width={260}
          onReset={handleClearReps}
          resetLabel={t('common.clear')}
          onApply={handleApplyReps}
        >
          {authorizedReps.map((r) => {
            const checked = draftReps.includes(r)
            const initials = r.split(' ').map((n) => n[0]).join('')
            return (
              <label
                key={r}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '8px 10px',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  fontSize: '13px',
                  color: 'var(--card-text)',
                  background: checked ? 'var(--blue-tint)' : 'transparent',
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleMultiSelect(r, draftReps, setDraftReps)}
                  style={{ cursor: 'pointer', accentColor: 'var(--ocean)' }}
                />
                <Avatar initials={initials} size="sm" />
                <span>{r}</span>
              </label>
            )
          })}
        </FilterDropdown>
      )}

      {/* 4. Products Dropdown */}
      {showProduct && (
        <FilterDropdown
          label={productsLabel}
          active={filters.products.length > 0}
          isOpen={openDropdown === 'product'}
          onToggle={() => openFilter('product')}
          onClose={() => setOpenDropdown(null)}
          title={lang === 'ar' ? 'تصفية المنتجات' : 'Filter Products'}
          width={260}
          onReset={handleClearProducts}
          resetLabel={t('common.clear')}
          onApply={handleApplyProducts}
        >
          {ALL_PRODUCTS.map((p) => {
            const checked = draftProducts.includes(p)
            return (
              <label
                key={p}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '8px 10px',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  fontSize: '13px',
                  color: 'var(--card-text)',
                  background: checked ? 'var(--blue-tint)' : 'transparent',
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleMultiSelect(p, draftProducts, setDraftProducts)}
                  style={{ cursor: 'pointer', accentColor: 'var(--ocean)' }}
                />
                <span>{p}</span>
              </label>
            )
          })}
        </FilterDropdown>
      )}
    </div>
  )
}
