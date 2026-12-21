'use client'

import { useState, useMemo, useEffect, useCallback } from 'react'
import {
  Plus,
  Stethoscope,
  Search,
  LayoutList,
  LayoutGrid,
  MapPin,
  Calendar,
  CheckCircle2,
  Clock,
  AlertCircle,
  AlertTriangle,
  HelpCircle,
  RefreshCw,
  Users,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Chip } from '@/ui/design-system/components/Chip'
import { EmptyState } from '@/ui/design-system/components/EmptyState'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { VisitListItem, getVisitGpsBadge } from './components/VisitListItem'
import { VisitDetailDrawer } from './components/VisitDetailDrawer'
import { visitService, type VisitRecord as ApiVisitRecord, type VisitStats } from '@/lib/visits/visit-service'
import { useLiveRefresh } from '@/lib/hooks/use-live-resource'
import type { UserRole } from '@/lib/auth/types'
import { useT } from '@/lib/i18n'
import { formatRepName } from '@/lib/format'
import { type VisitRecord, type VisitGpsVerdict } from './types'

export interface VisitsPageProps {
  onNewVisit: () => void
  filterRep?: string | null
  onClearFilter?: () => void
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'V'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

function mapApiVisitToUi(v: ApiVisitRecord, lang: string): VisitRecord {
  const d = new Date(v.actual_date || v.planned_date)
  const dateFormatted = d.toLocaleDateString(lang === 'ar' ? 'ar-EG' : 'en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
  const timeFormatted = d.toLocaleTimeString(lang === 'ar' ? 'ar-EG' : 'en-US', {
    hour: '2-digit',
    minute: '2-digit',
  })

  let statusLabel = 'Scheduled'
  if (v.status === 'completed') statusLabel = 'Completed'
  else if (v.status === 'cancelled') statusLabel = 'Cancelled'
  else if (v.status === 'not_visited') statusLabel = 'Not Visited'
  else if (v.status === 'rescheduled') statusLabel = 'Rescheduled'

  const outcomeStr = v.outcome || v.purpose || (v.reaction ? `Reaction: ${v.reaction}` : '')
  const verdict: VisitGpsVerdict =
    v.gps_verdict === 'verified' ||
    v.gps_verdict === 'flagged' ||
    v.gps_verdict === 'low_confidence' ||
    v.gps_verdict === 'unverifiable'
      ? v.gps_verdict
      : 'unverifiable'

  return {
    id: v.visit_code || v.id,
    apiId: v.id,
    repId: v.rep_id,
    isUnplanned: Boolean(v.is_unplanned ?? !v.plan_item_id),
    rawStatus: v.status,
    plannedDateIso: v.planned_date,
    notVisitedReason: v.not_visited_reason || undefined,
    rescheduleReason: v.reschedule_reason || undefined,
    originalPlannedDate: v.original_planned_date || undefined,
    capOverrideById: v.cap_override_by_id || undefined,
    capOverrideByName: v.cap_override_by_name || undefined,
    capOverrideAt: v.cap_override_at || undefined,
    capOverrideReason: v.cap_override_reason || undefined,
    clientName: v.hcp_name || v.hco_name || 'HCP',
    clientName_ar: v.hcp_name_ar || v.hcp_name || v.hco_name || 'HCP',
    hcoName: v.hco_name || undefined,
    repName: v.rep_name || 'Rep',
    repName_ar: v.rep_name || 'Rep',
    date: dateFormatted,
    date_ar: dateFormatted,
    time: timeFormatted,
    detail:
      v.purpose ||
      (v.products && v.products.length > 0
        ? v.products.map((p) => p.product_name || p.product_id).join(', ')
        : 'Field Detailing Visit'),
    detail_ar:
      v.purpose ||
      (v.products && v.products.length > 0
        ? v.products.map((p) => p.product_name_ar || p.product_name || p.product_id).join(', ')
        : 'زيارة ترويجية ميدانية'),
    outcome: outcomeStr || undefined,
    locationStatus: v.location_status || undefined,
    status: statusLabel,
    productsPresented: (v.products || []).map((p) => p.product_name || p.product_id),
    samplesQuantity: Number(v.samples_quantity) || 0,
    reactionEmoji: v.reaction === 'interested' ? '👍' : v.reaction === 'not_interested' ? '👎' : '😐',
    reactionLabel: v.reaction || 'Standard Encounter',
    notes: v.notes || '',
    nextVisitDate: v.next_visit_date
      ? new Date(v.next_visit_date).toLocaleDateString(lang === 'ar' ? 'ar-EG' : 'en-US', {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        })
      : '',
    gpsVerified: Boolean(v.gps_verified && verdict === 'verified'),
    capturedAccuracy: v.captured_accuracy != null ? Number(v.captured_accuracy) : null,
    gpsDistanceM: v.gps_distance_m != null ? Number(v.gps_distance_m) : null,
    gpsVerdict: verdict,
    gpsFlags: Array.isArray(v.gps_flags) ? v.gps_flags : [],
    isDoubleVisit: v.is_double_visit,
    jointRepId: v.joint_rep_id || undefined,
    jointRepName: v.joint_rep_name || undefined,
    jointVisitStatus: (v.joint_visit_status as any) || undefined,
  }
}

export default function VisitsPage({
  onNewVisit,
  filterRep,
  onClearFilter,
  role = 'admin',
  currentUserName = 'Alex Morgan',
  currentUserId,
}: VisitsPageProps) {
  const { t, lang } = useT()
  const [apiVisits, setApiVisits] = useState<ApiVisitRecord[]>([])
  const [stats, setStats] = useState<VisitStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [selectedVisit, setSelectedVisit] = useState<VisitRecord | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [viewMode, setViewMode] = useState<'list' | 'cards'>('list')
  const [statusFilter, setStatusFilter] = useState<'all' | 'Completed' | 'Scheduled' | 'Cancelled'>('all')

  const loadVisits = useCallback(async () => {
    try {
      setLoading(true)
      setError(null)
      const [listRes, statsRes] = await Promise.all([
        visitService.fetchVisits({
          page_size: 200,
          status: statusFilter === 'all' ? undefined : statusFilter.toLowerCase(),
          search: searchQuery.trim() || undefined,
        }),
        visitService.fetchVisitStats(),
      ])
      setApiVisits(listRes.items || [])
      setStats(statsRes)
    } catch (err: any) {
      setStats(null)
      setApiVisits([])
      setError(err?.message || 'Failed to load visits from database.')
    } finally {
      setLoading(false)
    }
  }, [statusFilter, searchQuery])

  useEffect(() => {
    loadVisits()
  }, [loadVisits])

  useLiveRefresh(['visits', 'visit-plans', 'clients'], loadVisits)

  const uiVisits = useMemo(() => {
    return apiVisits.map((v) => mapApiVisitToUi(v, lang))
  }, [apiVisits, lang])

  const displayedVisits = useMemo(() => {
    if (!filterRep) return uiVisits
    return uiVisits.filter((v) => v.repName.toLowerCase() === filterRep.toLowerCase())
  }, [uiVisits, filterRep])

  const hasActiveFilter = statusFilter !== 'all' || searchQuery.trim().length > 0 || Boolean(filterRep)

  return (
    <section className="content">
      {/* Page Header */}
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <Stethoscope /> {t('visits.eyebrow')}
          </span>
          <h1>{t('visits.title')}</h1>
          <p className="story">{t('visits.subtitle')}</p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <Button variant="secondary" onClick={loadVisits} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> {lang === 'ar' ? 'تحديث' : 'Refresh'}
          </Button>
          <Button variant="primary" onClick={onNewVisit}>
            <Plus data-icon="inline-start" /> {t('visits.newVisit')}
          </Button>
        </div>
      </div>

      {/* Filter Tabs with Live SQL Counts */}
      {!error && stats && (
        <div style={{ display: 'flex', gap: '8px', margin: '20px 0 16px', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => setStatusFilter('all')}
            style={{
              padding: '6px 14px',
              borderRadius: '20px',
              border: statusFilter === 'all' ? '1px solid var(--accent-primary, #2563eb)' : '1px solid var(--border-soft)',
              background: statusFilter === 'all' ? 'rgba(37, 99, 235, 0.1)' : 'var(--surface)',
              color: statusFilter === 'all' ? 'var(--accent-primary, #2563eb)' : 'var(--muted-text)',
              fontWeight: 600,
              fontSize: '13px',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <Stethoscope size={14} />
            {lang === 'ar' ? 'الكل' : 'All'} ({stats.total_visits.toLocaleString()})
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('Completed')}
            style={{
              padding: '6px 14px',
              borderRadius: '20px',
              border: statusFilter === 'Completed' ? '1px solid #059669' : '1px solid var(--border-soft)',
              background: statusFilter === 'Completed' ? 'rgba(16, 185, 129, 0.1)' : 'var(--surface)',
              color: statusFilter === 'Completed' ? '#059669' : 'var(--muted-text)',
              fontWeight: 600,
              fontSize: '13px',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <CheckCircle2 size={14} />
            {lang === 'ar' ? 'مكتملة' : 'Completed'} ({stats.completed_count.toLocaleString()})
          </button>

          <button
            type="button"
            onClick={() => setStatusFilter('Scheduled')}
            style={{
              padding: '6px 14px',
              borderRadius: '20px',
              border: statusFilter === 'Scheduled' ? '1px solid #2563eb' : '1px solid var(--border-soft)',
              background: statusFilter === 'Scheduled' ? 'rgba(37, 99, 235, 0.1)' : 'var(--surface)',
              color: statusFilter === 'Scheduled' ? '#2563eb' : 'var(--muted-text)',
              fontWeight: 600,
              fontSize: '13px',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <Clock size={14} />
            {lang === 'ar' ? 'مجدولة' : 'Scheduled'} ({stats.scheduled_count.toLocaleString()})
          </button>

          {stats.cancelled_count > 0 && (
            <button
              type="button"
              onClick={() => setStatusFilter('Cancelled')}
              style={{
                padding: '6px 14px',
                borderRadius: '20px',
                border: statusFilter === 'Cancelled' ? '1px solid #e11d48' : '1px solid var(--border-soft)',
                background: statusFilter === 'Cancelled' ? 'rgba(225, 29, 72, 0.1)' : 'var(--surface)',
                color: statusFilter === 'Cancelled' ? '#e11d48' : 'var(--muted-text)',
                fontWeight: 600,
                fontSize: '13px',
                cursor: 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
              }}
            >
              {lang === 'ar' ? 'ملغاة' : 'Cancelled'} ({stats.cancelled_count.toLocaleString()})
            </button>
          )}
        </div>
      )}

      {/* Four Real-Data Stat Cards (only rendered when stats succeeded; never show zeros on error) */}
      {!error && stats && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: '16px',
            marginBottom: '20px',
          }}
        >
          {/* Card 1: Total Visits */}
          <div className="panel" style={{ padding: '20px' }}>
            <div className="panel-head" style={{ marginBottom: '8px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <span className="eyebrow" style={{ fontSize: '11px' }}>
                  {lang === 'ar' ? 'إجمالي الزيارات' : 'Total Visits'}
                </span>
                <h3 style={{ fontSize: '24px', margin: '4px 0 0', fontWeight: 700 }}>
                  {stats.total_visits.toLocaleString()}
                </h3>
              </div>
              <div
                style={{
                  width: '38px',
                  height: '38px',
                  borderRadius: '10px',
                  background: 'rgba(27, 53, 84, 0.10)',
                  color: 'var(--navy, #1B3554)',
                  display: 'grid',
                  placeItems: 'center',
                  flexShrink: 0,
                }}
              >
                <Stethoscope size={20} />
              </div>
            </div>
            <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `${stats.completed_count} مكتملة · ${stats.scheduled_count} مجدولة`
                : `${stats.completed_count} completed · ${stats.scheduled_count} scheduled`}
            </p>
          </div>

          {/* Card 2: Completed This Month */}
          <div className="panel" style={{ padding: '20px' }}>
            <div className="panel-head" style={{ marginBottom: '8px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <span className="eyebrow" style={{ fontSize: '11px' }}>
                  {lang === 'ar' ? 'مكتملة هذا الشهر' : 'Completed This Month'}
                </span>
                <h3 style={{ fontSize: '24px', margin: '4px 0 0', fontWeight: 700 }}>
                  {stats.completed_this_month.toLocaleString()}
                </h3>
              </div>
              <div
                style={{
                  width: '38px',
                  height: '38px',
                  borderRadius: '10px',
                  background: 'rgba(16, 185, 129, 0.12)',
                  color: '#10b981',
                  display: 'grid',
                  placeItems: 'center',
                  flexShrink: 0,
                }}
              >
                <CheckCircle2 size={20} />
              </div>
            </div>
            <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `${stats.completed_count} إجمالي الزيارات المكتملة`
                : `${stats.completed_count} total completed visits`}
            </p>
          </div>

          {/* Card 3: Scheduled Ahead */}
          <div className="panel" style={{ padding: '20px' }}>
            <div className="panel-head" style={{ marginBottom: '8px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <span className="eyebrow" style={{ fontSize: '11px' }}>
                  {lang === 'ar' ? 'مجدولة قادمة' : 'Scheduled Ahead'}
                </span>
                <h3 style={{ fontSize: '24px', margin: '4px 0 0', fontWeight: 700 }}>
                  {stats.scheduled_ahead.toLocaleString()}
                </h3>
              </div>
              <div
                style={{
                  width: '38px',
                  height: '38px',
                  borderRadius: '10px',
                  background: 'rgba(37, 99, 235, 0.12)',
                  color: '#2563eb',
                  display: 'grid',
                  placeItems: 'center',
                  flexShrink: 0,
                }}
              >
                <Calendar size={20} />
              </div>
            </div>
            <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `${stats.scheduled_count} إجمالي المجدولة · ${stats.cancelled_count} ملغاة`
                : `${stats.scheduled_count} total scheduled · ${stats.cancelled_count} cancelled`}
            </p>
          </div>

          {/* Card 4: Missing GPS / Check-in */}
          <div className="panel" style={{ padding: '20px' }}>
            <div className="panel-head" style={{ marginBottom: '8px', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <span className="eyebrow" style={{ fontSize: '11px' }}>
                  {lang === 'ar' ? 'بدون تحقق GPS / تسجيل حضور' : 'Missing GPS / Check-in'}
                </span>
                <h3 style={{ fontSize: '24px', margin: '4px 0 0', fontWeight: 700 }}>
                  {stats.missing_gps_or_checkin.toLocaleString()}
                </h3>
              </div>
              <div
                style={{
                  width: '38px',
                  height: '38px',
                  borderRadius: '10px',
                  background: 'rgba(245, 158, 11, 0.12)',
                  color: '#d97706',
                  display: 'grid',
                  placeItems: 'center',
                  flexShrink: 0,
                }}
              >
                <MapPin size={20} />
              </div>
            </div>
            <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted-text)' }}>
              {lang === 'ar'
                ? `${stats.gps_verified_count} زيارة موثقة بـ GPS`
                : `${stats.gps_verified_count} GPS verified visits`}
            </p>
          </div>
        </div>
      )}

      {/* Toolbar: Search and View Toggle (no dead Filters button) */}
      <div
        className="collection-toolbar"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          marginTop: error || !stats ? '20px' : '0px',
          flexWrap: 'wrap',
        }}
      >
        <div
          className="search-input-wrap"
          style={{
            position: 'relative',
            flex: 1,
            minWidth: '240px',
            maxWidth: '420px',
          }}
        >
          <Search
            size={16}
            style={{
              position: 'absolute',
              insetInlineStart: '12px',
              top: '50%',
              transform: 'translateY(-50%)',
              color: 'var(--muted-text)',
              pointerEvents: 'none',
            }}
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={lang === 'ar' ? 'بحث عن طبيب، مؤسسة، مندوب أو نتيجة...' : 'Search doctor, HCO, rep, or outcome...'}
            style={{
              width: '100%',
              padding: '8px 12px',
              paddingInlineStart: '36px',
              borderRadius: '8px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface)',
              color: 'var(--heading-text)',
              fontSize: '13px',
            }}
          />
        </div>

        {/* View Toggle (List vs Cards) */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <Button
            variant={viewMode === 'list' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('list')}
            aria-label="List view"
            style={{ height: '34px', padding: '0 10px' }}
          >
            <LayoutList size={15} />
          </Button>
          <Button
            variant={viewMode === 'cards' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('cards')}
            aria-label="Card grid view"
            style={{ height: '34px', padding: '0 10px' }}
          >
            <LayoutGrid size={15} />
          </Button>
        </div>
      </div>

      {/* Removable filter chip when filtered by rep from TopRepsPanel */}
      {filterRep && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '16px' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>{t('visits.filteredByRep')}</span>
          <Chip active onClick={onClearFilter} title={t('visits.clearFilter')}>
            {formatRepName(filterRep, lang)} &times;
          </Chip>
        </div>
      )}

      {/* Error state */}
      {error && (
        <div
          style={{
            marginTop: '20px',
            padding: '16px',
            borderRadius: '10px',
            background: 'rgba(239, 68, 68, 0.08)',
            border: '1px solid rgba(239, 68, 68, 0.25)',
            color: '#ef4444',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
            <AlertCircle size={18} />
            <span>{error}</span>
          </div>
          <Button variant="secondary" onClick={loadVisits} style={{ height: '32px', fontSize: '12px' }}>
            <RefreshCw size={13} style={{ marginInlineEnd: '4px' }} />
            {lang === 'ar' ? 'إعادة المحاولة' : 'Retry'}
          </Button>
        </div>
      )}

      {/* Loading state */}
      {loading && !error && (
        <div style={{ padding: '60px 0', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
          {lang === 'ar' ? 'جارٍ تحميل الزيارات من قاعدة البيانات...' : 'Loading visits from PostgreSQL database...'}
        </div>
      )}

      {/* Visits List or Cards Grid */}
      {!loading && !error && (
        <div style={{ marginTop: '20px' }} className="collection-list">
          {displayedVisits.length > 0 ? (
            viewMode === 'list' ? (
              displayedVisits.map((visit) => (
                <VisitListItem
                  key={visit.id}
                  item={visit}
                  onClick={() => setSelectedVisit(visit)}
                />
              ))
            ) : (
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))',
                  gap: '14px',
                }}
              >
                {displayedVisits.map((visit) => {
                  const clientName = lang === 'ar' && visit.clientName_ar ? visit.clientName_ar : visit.clientName
                  const repName = lang === 'ar' && visit.repName_ar ? visit.repName_ar : visit.repName
                  const outcomeText = visit.outcome || (lang === 'ar' && visit.detail_ar ? visit.detail_ar : visit.detail)
                  const entityLabel = visit.hcoName ? (lang === 'ar' ? 'مؤسسة' : 'HCO') : (lang === 'ar' ? 'طبيب' : 'HCP')
                  const gpsBadge = getVisitGpsBadge(visit, lang)

                  return (
                    <div
                      key={visit.id}
                      className="collection-card"
                      onClick={() => setSelectedVisit(visit)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          setSelectedVisit(visit)
                        }
                      }}
                      style={{
                        padding: '16px',
                        borderRadius: '14px',
                        border: '1px solid var(--border-soft)',
                        background: 'var(--surface)',
                        display: 'flex',
                        flexDirection: 'column',
                        justifyContent: 'space-between',
                        cursor: 'pointer',
                        gap: '12px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                          <div
                            style={{
                              width: '40px',
                              height: '40px',
                              borderRadius: '10px',
                              background: visit.hcoName ? 'rgba(37, 99, 235, 0.12)' : 'rgba(5, 150, 105, 0.12)',
                              color: visit.hcoName ? '#2563eb' : '#059669',
                              display: 'grid',
                              placeItems: 'center',
                              fontWeight: 700,
                              fontSize: '13px',
                              flexShrink: 0,
                            }}
                          >
                            {getInitials(clientName)}
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                              <span
                                style={{
                                  fontSize: '10.5px',
                                  fontWeight: 700,
                                  padding: '1px 6px',
                                  borderRadius: '5px',
                                  background: visit.hcoName ? 'rgba(37, 99, 235, 0.1)' : 'rgba(5, 150, 105, 0.1)',
                                  color: visit.hcoName ? '#2563eb' : '#059669',
                                }}
                              >
                                {entityLabel}
                              </span>
                              {visit.isDoubleVisit && (
                                <span
                                  style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: '3px',
                                    fontSize: '10.5px',
                                    padding: '1px 6px',
                                    borderRadius: '5px',
                                    background: 'rgba(2, 132, 199, 0.1)',
                                    color: 'var(--ocean, #0284c7)',
                                    fontWeight: 600,
                                  }}
                                >
                                  <Users size={10} />
                                  {lang === 'ar' ? 'مشتركة' : 'Double'}
                                </span>
                              )}
                            </div>
                            <strong style={{ fontSize: '14.5px', color: 'var(--heading-text)', display: 'block', marginTop: '3px' }}>
                              {clientName}{visit.hcoName ? ` · ${visit.hcoName}` : ''}
                            </strong>
                          </div>
                        </div>
                        <StatusPill status={visit.status} />
                      </div>

                      <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '12px', color: 'var(--muted-text)' }}>
                        <div>{repName}{visit.jointRepName ? ` + ${visit.jointRepName}` : ''}</div>
                        <div>{visit.date}{visit.time ? ` (${visit.time})` : ''}</div>
                        {outcomeText && <div style={{ color: 'var(--body-text)' }}>{outcomeText}</div>}
                      </div>

                      <div style={{ borderTop: '1px solid var(--border-soft)', paddingTop: '10px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', fontSize: '11.5px' }}>
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '4px',
                            padding: '2px 8px',
                            borderRadius: '999px',
                            background: gpsBadge.bg,
                            color: gpsBadge.color,
                            fontWeight: 600,
                          }}
                        >
                          {gpsBadge.kind === 'verified' ? (
                            <CheckCircle2 size={11} />
                          ) : gpsBadge.kind === 'flagged' ? (
                            <AlertTriangle size={11} />
                          ) : (
                            <HelpCircle size={11} />
                          )}
                          {gpsBadge.label}
                        </span>
                        <span style={{ color: 'var(--muted-text)', fontFamily: 'monospace' }}>{visit.id}</span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )
          ) : (stats?.total_visits ?? 0) === 0 && !hasActiveFilter ? (
            <EmptyState
              icon={Stethoscope}
              message={lang === 'ar' ? 'لا توجد زيارات مسجلة حتى الآن.' : 'No visits recorded yet.'}
            />
          ) : (
            <EmptyState
              icon={Stethoscope}
              message={t('visits.noMatch')}
            />
          )}
        </div>
      )}

      {/* Visit detail drawer */}
      <VisitDetailDrawer
        isOpen={Boolean(selectedVisit)}
        onClose={() => setSelectedVisit(null)}
        visit={selectedVisit}
        currentUserName={currentUserName}
        currentUserId={currentUserId}
        role={role}
        onAction={() => {
          void loadVisits()
        }}
      />
    </section>
  )
}
