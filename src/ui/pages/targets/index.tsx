'use client'

import { useState, useEffect, useCallback } from 'react'
import {
  Target as TargetIcon,
  Plus,
  Search,
  TrendingUp,
  Award,
  CheckCircle2,
  RefreshCw,
  AlertCircle,
  Users,
  Banknote,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { targetsApi } from '@/lib/targets/targets-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import { showSuccessToast, emitDataChanged } from '@/lib/feedback/mutation-feedback'
import type {
  Target,
  TargetType,
  TargetSummary,
  PeriodType,
  ScopeType,
  TargetStatus,
  ManualAchievementEntry,
} from '@/lib/targets/targets-service'
import { TargetCard } from './components/TargetCard'
import { TargetFormModal } from './components/TargetFormModal'
import { SubmitManualAchievementModal } from './components/SubmitManualAchievementModal'
import { PendingApprovalsSection } from './components/PendingApprovalsSection'
import { TargetArchiveModal } from './components/TargetArchiveModal'
import { TargetDetailModal } from './components/TargetDetailModal'
import { AllocateTargetModal } from './components/AllocateTargetModal'

// ─── Helpers ─────────────────────────────────────────────────────────────────

function formatNumber(value: string | null | undefined): string {
  if (!value) return '0'
  const n = parseFloat(value)
  if (isNaN(n)) return '0'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(0)}K`
  return n.toFixed(0)
}

function formatEGP(value: string | null | undefined): string {
  if (!value) return 'EGP 0'
  const n = parseFloat(value)
  if (isNaN(n)) return 'EGP 0'
  if (n >= 1_000_000) return `EGP ${(n / 1_000_000).toFixed(2)}M`
  if (n >= 1_000) return `EGP ${(n / 1_000).toFixed(0)}K`
  return `EGP ${n.toFixed(0)}`
}

// ─── KPI Strip ───────────────────────────────────────────────────────────────

interface KpiCardProps {
  icon: React.ReactNode
  label: string
  value: string
  sub?: string
  color?: string
}

function KpiCard({ icon, label, value, sub, color = 'var(--sky, #0284c7)' }: KpiCardProps) {
  return (
    <div
      style={{
        padding: '18px 20px',
        borderRadius: '16px',
        background: 'var(--card-bg, #ffffff)',
        border: '1px solid var(--border-card, #e2e8f0)',
        boxShadow: '0 2px 10px rgba(0,0,0,0.04)',
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        flex: 1,
        minWidth: '160px',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color }}>
        {icon}
        <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>{label}</span>
      </div>
      <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--heading-text)' }}>{value}</div>
      {sub && <div style={{ fontSize: '11px', color: 'var(--muted-text)' }}>{sub}</div>}
    </div>
  )
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export interface TargetsPageProps {
  role?: string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
  onAction?: (message: string) => void
}

export default function TargetsPage({ role = 'admin' }: TargetsPageProps) {
  const { t, lang } = useT()
  const isAdmin = role === 'admin'
  const canManageRepTargets = isAdmin || role === 'business_unit_manager' || role === 'first_line_manager'

  // ── State
  const [targets, setTargets] = useState<Target[]>([])
  const [summary, setSummary] = useState<TargetSummary | null>(null)
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const pageSize = 24

  const [loading, setLoading] = useState(true)
  const [summaryLoading, setSummaryLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [search, setSearch] = useState('')
  const [filterType, setFilterType] = useState<TargetType | ''>('')
  const [filterPeriod, setFilterPeriod] = useState<PeriodType | ''>('')
  const [filterScope, setFilterScope] = useState<ScopeType | ''>('')
  const [filterStatus, setFilterStatus] = useState<TargetStatus | ''>('')

  const [showForm, setShowForm] = useState(false)
  const [editTarget, setEditTarget] = useState<Target | null>(null)
  const [detailTarget, setDetailTarget] = useState<Target | null>(null)
  const [archiveTarget, setArchiveTarget] = useState<Target | null>(null)
  const [showArchive, setShowArchive] = useState(false)
  const [allocatingTarget, setAllocatingTarget] = useState<Target | null>(null)
  const [showManualModal, setShowManualModal] = useState(false)
  const [pendingApprovals, setPendingApprovals] = useState<ManualAchievementEntry[]>([])

  const canSubmitManual = role === 'rep' || role === 'first_line_manager' || role === 'business_unit_manager'
  const canApproveManual = isAdmin || role === 'first_line_manager' || role === 'business_unit_manager'

  // ── Data fetchers
  const fetchSummary = useCallback(async () => {
    setSummaryLoading(true)
    try {
      const s = await targetsApi.getSummary()
      setSummary(s)
    } catch {
      // non-fatal
    } finally {
      setSummaryLoading(false)
    }
  }, [])

  const fetchTargets = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await targetsApi.listTargets({
        target_type: filterType || undefined,
        period_type: filterPeriod || undefined,
        scope_type: filterScope || undefined,
        status: filterStatus || undefined,
        page,
        page_size: pageSize,
      })
      setTargets(res.items)
      setTotal(res.total)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }, [filterType, filterPeriod, filterScope, filterStatus, page])

  const fetchPendingApprovals = useCallback(async () => {
    if (!canApproveManual) return
    try {
      const list = await targetsApi.listPendingManualAchievements()
      setPendingApprovals(list)
    } catch {
      // non-fatal
    }
  }, [canApproveManual])

  useEffect(() => {
    fetchSummary()
    fetchTargets()
    fetchPendingApprovals()
  }, [fetchSummary, fetchTargets, fetchPendingApprovals])

  useLiveRefresh(['targets', 'invoices'], () => {
    void fetchSummary()
    void fetchTargets()
    void fetchPendingApprovals()
  })

  // ── Derived: client-side text search
  const displayed = targets.filter(t => {
    if (!search.trim()) return true
    const q = search.toLowerCase()
    return (
      t.name.toLowerCase().includes(q) ||
      (t.name_ar && t.name_ar.toLowerCase().includes(q)) ||
      (t.scope_name && t.scope_name.toLowerCase().includes(q)) ||
      (t.product_name && t.product_name.toLowerCase().includes(q))
    )
  })

  const handleEdit = (t: Target) => {
    setEditTarget(t)
    setShowForm(true)
  }

  const handleArchiveClick = (t: Target) => {
    setArchiveTarget(t)
    setShowArchive(true)
  }

  const handleSaved = () => {
    fetchTargets()
    fetchSummary()
    emitDataChanged('targets', 'dashboard', 'reports')
  }

  const selectStyle: React.CSSProperties = {
    height: '36px',
    padding: '0 10px',
    borderRadius: '8px',
    border: '1px solid var(--border-input, #cbd5e1)',
    background: 'var(--card-bg, #ffffff)',
    color: 'var(--heading-text)',
    fontSize: '12.5px',
    cursor: 'pointer',
  }

  return (
    <section className="content" style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

      {/* ── Page Header */}
      <div className="page-intro" style={{ flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 320px', minWidth: 0 }}>
          <span className="eyebrow">
            <TargetIcon /> {t('targets.eyebrow')}
          </span>
          <h1>{t('targets.title')}</h1>
          <p className="story">
            {lang === 'ar'
              ? 'الأداء الفعلي محسوب من سجلات PostgreSQL فقط — لا بيانات وهمية'
              : 'Live achievement calculated from real PostgreSQL records — no mock data'}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' }}>
          <Button
            variant="secondary"
            onClick={() => { fetchTargets(); fetchSummary() }}
            disabled={loading}
            title={lang === 'ar' ? 'تحديث' : 'Refresh'}
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            <span>{lang === 'ar' ? 'تحديث' : 'Refresh'}</span>
          </Button>
          {canSubmitManual && (
            <Button
              variant="secondary"
              onClick={() => setShowManualModal(true)}
            >
              <Plus size={15} />
              <span>{lang === 'ar' ? 'تقديم تحقيق يدوي' : 'Submit Manual Achievement'}</span>
            </Button>
          )}
          {canManageRepTargets && (
            <Button
              variant="primary"
              onClick={() => { setEditTarget(null); setShowForm(true) }}
            >
              <Plus size={16} />
              <span>{lang === 'ar' ? 'إضافة مستهدف' : 'Add Target'}</span>
            </Button>
          )}
        </div>
      </div>

      {/* ── KPI Strip */}
      <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap' }}>
        <KpiCard
          icon={<TargetIcon size={16} />}
          label={lang === 'ar' ? 'إجمالي المستهدفات' : 'Total Targets'}
          value={summaryLoading ? '…' : String(summary?.total_targets ?? 0)}
          sub={lang === 'ar' ? `${summary?.active_targets ?? 0} نشط` : `${summary?.active_targets ?? 0} active`}
          color="var(--sky, #0284c7)"
        />
        {summary && Object.entries(summary.by_type || {}).length > 0 ? (
          Object.entries(summary.by_type).map(([tt, data]) => {
            if (!data) return null
            const isMoney = tt === 'sales_value' || tt === 'collection_value'
            const isQty = tt === 'sales_quantity' || tt === 'sellout_quantity' || tt === 'sample_quantity'
            const typeLabels: Record<string, { en: string; ar: string }> = {
              sales_value: { en: 'Sales Value', ar: 'قيمة المبيعات' },
              collection_value: { en: 'Collection Value', ar: 'قيمة التحصيل' },
              sales_quantity: { en: 'Sales Quantity', ar: 'كمية المبيعات' },
              sellout_quantity: { en: 'Sell-out Quantity', ar: 'كمية البيع للعملاء' },
              sample_quantity: { en: 'Sample Quantity', ar: 'كمية العينات' },
              visit_count: { en: 'Doctor Visits', ar: 'زيارات الأطباء' },
            }
            const lbl = typeLabels[tt] ? (lang === 'ar' ? typeLabels[tt].ar : typeLabels[tt].en) : tt
            const fmtPrimary = (v: string | null | undefined) => {
              if (isMoney) return formatEGP(v)
              const n = parseFloat(v || '0')
              if (tt === 'visit_count') return `${Math.round(n).toLocaleString()} ${lang === 'ar' ? 'زيارة' : 'visits'}`
              return `${Math.round(n).toLocaleString()} ${lang === 'ar' ? 'وحدة' : 'units'}`
            }
            const pctStr = data.attainment_pct ? `${parseFloat(data.attainment_pct).toFixed(1)}%` : '—'
            const subParts = [
              `${lang === 'ar' ? 'المتحقق:' : 'Achieved:'} ${fmtPrimary(data.achieved_value)} (${pctStr})`,
            ]
            if (isQty && data.target_monetary_value) {
              subParts.push(`${lang === 'ar' ? 'القيمة:' : 'Value:'} ${formatEGP(data.target_monetary_value)}`)
            }
            return (
              <KpiCard
                key={tt}
                icon={isMoney ? <Banknote size={16} /> : <TrendingUp size={16} />}
                label={`${lbl} (${data.target_count})`}
                value={summaryLoading ? '…' : fmtPrimary(data.target_value)}
                sub={subParts.join(' · ')}
                color={tt === 'collection_value' ? 'var(--green-text, #10b981)' : 'var(--purple-text, #7c3aed)'}
              />
            )
          })
        ) : (
          <KpiCard
            icon={<Banknote size={16} />}
            label={lang === 'ar' ? 'إجمالي قيمة المستهدفات' : 'Total Target Value'}
            value={summaryLoading ? '…' : formatEGP(summary?.total_target_value)}
            color="var(--purple-text, #7c3aed)"
          />
        )}
        <KpiCard
          icon={<Award size={16} />}
          label={lang === 'ar' ? 'نسبة الإنجاز الإجمالية' : 'Overall Attainment'}
          value={
            summaryLoading
              ? '…'
              : summary?.overall_attainment_pct
                ? `${parseFloat(summary.overall_attainment_pct).toFixed(1)}%`
                : '—'
          }
          sub={
            !summaryLoading && !summary?.overall_attainment_pct && Object.keys(summary?.by_type || {}).length > 1
              ? (lang === 'ar' ? 'غير متاح لأنواع مختلطة' : 'Not available for mixed types')
              : undefined
          }
          color={
            summary?.overall_attainment_pct && parseFloat(summary.overall_attainment_pct) >= 100
              ? 'var(--green-text, #10b981)'
              : 'var(--amber-text, #f59e0b)'
          }
        />
      </div>

      {/* ── Product Targets Summary (Same Period & Scope) */}
      {summary?.product_groups && summary.product_groups.length > 0 && (
        <div
          style={{
            padding: '14px 16px',
            borderRadius: '14px',
            border: '1px solid var(--border-subtle, #e2e8f0)',
            background: 'var(--card-bg, #fff)',
            display: 'grid',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
            <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
              {lang === 'ar' ? 'إجمالي مستهدفات المنتجات (نفس الفترة والنطاق)' : 'Product Targets Summary (Same Period & Scope)'}
            </strong>
          </div>
          {summary.product_groups.map((grp, gIdx) => (
            <div key={`${grp.scope_type}-${grp.scope_id || 'all'}-${gIdx}`} style={{ display: 'grid', gap: '8px', padding: '10px 12px', borderRadius: '10px', background: 'var(--input-bg, #f8fafc)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', fontSize: '13px' }}>
                <span>
                  <strong>{grp.scope_name || grp.scope_type}</strong> · {grp.period_start.slice(0, 10)} → {grp.period_end.slice(0, 10)}
                </span>
                <span>
                  {lang === 'ar' ? 'إجمالي القيمة المحسوبة:' : 'Total Computed Value:'}{' '}
                  <strong style={{ color: 'var(--purple-text, #7c3aed)' }}>
                    {grp.total_computed_value ? formatEGP(grp.total_computed_value) : '—'}
                  </strong>
                  {grp.total_achieved_value != null && (
                    <span style={{ marginInlineStart: '12px', color: 'var(--green-text, #10b981)' }}>
                      {lang === 'ar' ? 'المتحقق:' : 'Achieved:'} <strong>{formatEGP(grp.total_achieved_value)}</strong>
                    </span>
                  )}
                </span>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' }}>
                  <thead>
                    <tr style={{ textAlign: 'start', borderBottom: '1px solid var(--border-subtle, #e2e8f0)', color: 'var(--muted-text)' }}>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'المنتج' : 'Product'}</th>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'الوحدات' : 'Units'}</th>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'سعر الوحدة' : 'Unit Price'}</th>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'القيمة المحسوبة' : 'Computed Value'}</th>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'الوحدات المحققة' : 'Achieved Units'}</th>
                      <th style={{ padding: '6px 8px' }}>{lang === 'ar' ? 'القيمة المحققة' : 'Achieved Value'}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {grp.products.map((p) => (
                      <tr key={p.target_id} style={{ borderBottom: '1px solid var(--border-subtle, #f1f5f9)' }}>
                        <td style={{ padding: '6px 8px', fontWeight: 600 }}>{p.product_name || p.product_id}</td>
                        <td style={{ padding: '6px 8px' }}>{p.units != null ? Number(p.units).toLocaleString() : '—'}</td>
                        <td style={{ padding: '6px 8px' }}>{p.unit_price != null ? formatEGP(p.unit_price) : '—'}</td>
                        <td style={{ padding: '6px 8px', fontWeight: 600 }}>{p.computed_value != null ? formatEGP(p.computed_value) : '—'}</td>
                        <td style={{ padding: '6px 8px' }}>{p.achieved_units != null ? Number(p.achieved_units).toLocaleString() : '—'}</td>
                        <td style={{ padding: '6px 8px' }}>{p.achieved_value != null ? formatEGP(p.achieved_value) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ── Pending Achievement Approvals Inbox */}
      {canApproveManual && (
        <PendingApprovalsSection
          entries={pendingApprovals}
          onDecided={() => {
            void fetchSummary()
            void fetchTargets()
            void fetchPendingApprovals()
          }}
        />
      )}

      {/* ── Filters */}
      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
        {/* Search */}
        <div style={{ position: 'relative', flex: '1', minWidth: '220px', maxWidth: '340px' }}>
          <Search size={14} style={{ position: 'absolute', top: '50%', transform: 'translateY(-50%)', insetInlineStart: '10px', color: 'var(--muted-text)' }} />
          <input
            type="text"
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder={lang === 'ar' ? 'بحث في المستهدفات...' : 'Search targets…'}
            style={{
              width: '100%',
              height: '36px',
              paddingInlineStart: '32px',
              paddingInlineEnd: '12px',
              borderRadius: '8px',
              border: '1px solid var(--border-input, #cbd5e1)',
              background: 'var(--card-bg, #fff)',
              fontSize: '12.5px',
              color: 'var(--heading-text)',
              boxSizing: 'border-box',
            }}
          />
        </div>

        {/* Target Type filter */}
        <select value={filterType} onChange={e => { setFilterType(e.target.value as TargetType | ''); setPage(1) }} style={selectStyle}>
          <option value="">{lang === 'ar' ? 'جميع الأنواع' : 'All Types'}</option>
          <option value="sales_value">{lang === 'ar' ? 'قيمة المبيعات' : 'Sales Value'}</option>
          <option value="sales_quantity">{lang === 'ar' ? 'كمية المبيعات' : 'Sales Quantity'}</option>
          <option value="sellout_quantity">{lang === 'ar' ? 'كمية بيع للعملاء' : 'Sell-out Qty'}</option>
          <option value="visit_count">{lang === 'ar' ? 'الزيارات' : 'Visit Count'}</option>
          <option value="sample_quantity">{lang === 'ar' ? 'العينات' : 'Sample Qty'}</option>
          <option value="collection_value">{lang === 'ar' ? 'التحصيل' : 'Collection'}</option>
        </select>

        {/* Period filter */}
        <select value={filterPeriod} onChange={e => { setFilterPeriod(e.target.value as PeriodType | ''); setPage(1) }} style={selectStyle}>
          <option value="">{lang === 'ar' ? 'جميع الفترات' : 'All Periods'}</option>
          <option value="monthly">{lang === 'ar' ? 'شهري' : 'Monthly'}</option>
          <option value="quarterly">{lang === 'ar' ? 'ربع سنوي' : 'Quarterly'}</option>
          <option value="yearly">{lang === 'ar' ? 'سنوي' : 'Yearly'}</option>
          <option value="custom">{lang === 'ar' ? 'مخصص' : 'Custom'}</option>
        </select>

        {/* Scope filter */}
        <select value={filterScope} onChange={e => { setFilterScope(e.target.value as ScopeType | ''); setPage(1) }} style={selectStyle}>
          <option value="">{lang === 'ar' ? 'جميع النطاقات' : 'All Scopes'}</option>
          <option value="company">{lang === 'ar' ? 'الشركة' : 'Company'}</option>
          <option value="bum">{lang === 'ar' ? 'مدير وحدة الأعمال (BUM)' : 'Business Unit Manager (BUM)'}</option>
          <option value="territory">{lang === 'ar' ? 'المنطقة' : 'Territory'}</option>
          <option value="flm_team">{lang === 'ar' ? 'فريق FLM' : 'FLM Team'}</option>
          <option value="rep">{lang === 'ar' ? 'مندوب' : 'Rep'}</option>
          <option value="distributor">{lang === 'ar' ? 'موزع' : 'Distributor'}</option>
        </select>

        {/* Status filter */}
        <select value={filterStatus} onChange={e => { setFilterStatus(e.target.value as TargetStatus | ''); setPage(1) }} style={selectStyle}>
          <option value="">{lang === 'ar' ? 'النشطة وغير النشطة' : 'All Statuses (Excl. Archived)'}</option>
          <option value="active">{lang === 'ar' ? 'نشط' : 'Active'}</option>
          <option value="inactive">{lang === 'ar' ? 'غير نشط' : 'Inactive'}</option>
          <option value="archived">{lang === 'ar' ? 'مؤرشف' : 'Archived'}</option>
        </select>
      </div>

      {/* ── Error */}
      {error && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '14px 18px', borderRadius: '12px', background: 'rgba(225,29,72,0.07)', border: '1px solid rgba(225,29,72,0.2)', color: 'var(--rose-text, #e11d48)' }}>
          <AlertCircle size={18} />
          <span style={{ fontSize: '13px' }}>{error}</span>
          <button onClick={fetchTargets} style={{ marginInlineStart: 'auto', fontSize: '12px', padding: '4px 10px', border: '1px solid rgba(225,29,72,0.3)', borderRadius: '6px', background: 'transparent', cursor: 'pointer', color: 'var(--rose-text, #e11d48)' }}>
            {lang === 'ar' ? 'إعادة المحاولة' : 'Retry'}
          </button>
        </div>
      )}

      {/* ── Loading skeleton */}
      {loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(300px, 100%), 1fr))', gap: '16px' }}>
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} style={{ height: '220px', borderRadius: '18px', background: 'var(--surface-raised, #f1f5f9)', animation: 'pulse 1.5s ease-in-out infinite' }} />
          ))}
        </div>
      )}

      {/* ── Empty State */}
      {!loading && !error && displayed.length === 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '48px 24px', textAlign: 'center', background: 'var(--card-bg, #fff)', borderRadius: '16px', border: '1px solid var(--border-card, #e2e8f0)' }}>
          <TargetIcon size={44} style={{ color: 'var(--muted-text)', marginBottom: '12px' }} />
          <h3 style={{ fontSize: '16px', fontWeight: 700, margin: '0 0 6px', color: 'var(--heading-text)' }}>
            {lang === 'ar' ? 'لا توجد مستهدفات' : 'No targets found'}
          </h3>
          <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: '0 0 16px', maxWidth: '360px' }}>
            {canManageRepTargets
              ? (lang === 'ar' ? 'أنشئ أول مستهدف للبدء في تتبع الأداء' : 'Create the first target to start tracking performance')
              : (lang === 'ar' ? 'لا توجد مستهدفات مرئية لك حالياً' : 'No targets are currently visible to you')}
          </p>
          {canSubmitManual && (
            <Button
              variant="secondary"
              onClick={() => setShowManualModal(true)}
            >
              <Plus size={15} />
              <span>{lang === 'ar' ? 'تقديم تحقيق يدوي' : 'Submit Manual Achievement'}</span>
            </Button>
          )}
          {canManageRepTargets && (
            <Button variant="primary" onClick={() => { setEditTarget(null); setShowForm(true) }}>
              <Plus size={14} /> {lang === 'ar' ? 'إضافة مستهدف' : 'Add Target'}
            </Button>
          )}
        </div>
      )}

      {!loading && !error && displayed.length > 0 && (
        <>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(min(300px, 100%), 1fr))',
              gap: '16px',
            }}
          >
            {displayed.map(t => (
              <TargetCard
                key={t.id}
                target={t}
                onViewDetails={setDetailTarget}
                onEdit={handleEdit}
                onArchive={handleArchiveClick}
                onAllocate={setAllocatingTarget}
                canManage={isAdmin || (canManageRepTargets && t.scope_type === 'rep')}
                canAllocate={
                  t.status === 'active' &&
                  ((isAdmin && (t.scope_type === 'bum' || t.scope_type === 'flm_team')) ||
                    (role === 'business_unit_manager' && t.scope_type === 'bum') ||
                    (role === 'first_line_manager' && t.scope_type === 'flm_team'))
                }
              />
            ))}
          </div>

          {/* Pagination */}
          {total > pageSize && (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '12px', marginTop: '8px' }}>
              <button
                disabled={page === 1}
                onClick={() => setPage(p => p - 1)}
                style={{ padding: '6px 14px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--card-bg)', color: 'var(--heading-text)', cursor: page === 1 ? 'not-allowed' : 'pointer', opacity: page === 1 ? 0.4 : 1 }}
              >
                {lang === 'ar' ? 'السابق' : 'Prev'}
              </button>
              <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
                {lang === 'ar' ? `صفحة ${page} من ${Math.ceil(total / pageSize)}` : `Page ${page} of ${Math.ceil(total / pageSize)}`}
              </span>
              <button
                disabled={page >= Math.ceil(total / pageSize)}
                onClick={() => setPage(p => p + 1)}
                style={{ padding: '6px 14px', borderRadius: '8px', border: '1px solid var(--border-soft)', background: 'var(--card-bg)', color: 'var(--heading-text)', cursor: page >= Math.ceil(total / pageSize) ? 'not-allowed' : 'pointer', opacity: page >= Math.ceil(total / pageSize) ? 0.4 : 1 }}
              >
                {lang === 'ar' ? 'التالي' : 'Next'}
              </button>
            </div>
          )}
        </>
      )}

      {/* ── Modals */}
      <TargetDetailModal
        isOpen={Boolean(detailTarget)}
        target={detailTarget}
        onClose={() => setDetailTarget(null)}
        onEdit={handleEdit}
        onArchive={handleArchiveClick}
        canManage={Boolean(detailTarget && (isAdmin || (canManageRepTargets && detailTarget.scope_type === 'rep')))}
      />

      <TargetFormModal
        isOpen={showForm}
        onClose={() => setShowForm(false)}
        onSaved={handleSaved}
        targetToEdit={editTarget}
        role={role}
      />

      <TargetArchiveModal
        isOpen={showArchive}
        target={archiveTarget}
        onClose={() => setShowArchive(false)}
        onArchived={handleSaved}
      />

      <AllocateTargetModal
        key={allocatingTarget?.id || 'alloc-closed'}
        isOpen={Boolean(allocatingTarget)}
        parentTarget={allocatingTarget}
        role={role}
        onClose={() => setAllocatingTarget(null)}
        onAllocated={handleSaved}
      />

      <SubmitManualAchievementModal
        isOpen={showManualModal}
        targets={targets}
        onClose={() => setShowManualModal(false)}
        onSubmitted={() => {
          void fetchSummary()
          void fetchTargets()
          void fetchPendingApprovals()
        }}
      />
    </section>
  )
}
