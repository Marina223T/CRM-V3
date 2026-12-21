'use client'

import { useState, useMemo } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Calendar as CalendarIcon,
  Clock,
  MapPin,
  User,
  Stethoscope,
  Briefcase,
  AlertCircle,
  Eye,
  Route,
  Bell,
  Activity,
  Hash,
  CheckCircle2,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { Modal } from '@/ui/design-system/components/Modal'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { formatDate } from '@/lib/format'
import { useLiveResource } from '@/lib/hooks/use-live-resource'
import { fetchVisitPlans } from '@/lib/visit-plans/visit-plans-service'
import { visitService } from '@/lib/visits/visit-service'
import { fieldPlanningApi, type EmployeeLeaveItem } from '@/lib/field-planning/field-planning-service'
import type { VisitAlarmDetails } from '@/types/domain'
import type { UserRole } from '@/lib/auth/types'

export type CalendarView = 'month' | 'week' | 'day'

export interface CalendarEvent {
  id: string
  title: string
  date: string // YYYY-MM-DD
  time?: string
  type: 'visit_scheduled' | 'visit_completed' | 'follow_up' | 'vacation' | 'planned_visit'
  repName: string
  clientName?: string
  status: string
  detail?: string
  notes?: string
  rawItem?: any
  planId?: string
  planName?: string
  stopId?: string
  priority?: string
  purpose?: string
  isPlannedVisit?: boolean
}

function parseToIso(dateStr: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return dateStr
  const d = new Date(dateStr)
  if (!isNaN(d.getTime())) {
    return d.toISOString().slice(0, 10)
  }
  return dateStr
}

export interface PlanCalendarProps {
  role?: UserRole | string
  currentUserName?: string
  currentUserId?: string
  businessUnit?: string
  onTriggerAlarm?: (details: VisitAlarmDetails) => void
}

export function PlanCalendar({
  role = 'admin',
  currentUserName = '',
  onTriggerAlarm,
}: PlanCalendarProps = {}) {
  const { t, lang } = useT()

  const { data: calData } = useLiveResource(
    async () => {
      const [plansRes, visitsRes, leavesRes] = await Promise.allSettled([
        fetchVisitPlans(),
        visitService.fetchVisits({ page_size: 200 }),
        fieldPlanningApi.listLeaves(),
      ])
      return {
        plans: plansRes.status === 'fulfilled' ? plansRes.value : [],
        visits: visitsRes.status === 'fulfilled' ? (visitsRes.value.items || []) : [],
        leaves: leavesRes.status === 'fulfilled' ? (leavesRes.value.items || []) : ([] as EmployeeLeaveItem[]),
      }
    },
    ['visit-plans', 'visits'],
  )

  // Current calendar navigation date (defaults to today)
  const [currentDate, setCurrentDate] = useState(() => new Date())
  const [view, setView] = useState<CalendarView>('month')
  const [selectedRep, setSelectedRep] = useState<string>('All')
  const [selectedType, setSelectedType] = useState<string>('All')
  const [activeEvent, setActiveEvent] = useState<CalendarEvent | null>(null)
  const [rescheduleDate, setRescheduleDate] = useState('')
  const [alarmNotice, setAlarmNotice] = useState<string | null>(null)

  const allEvents = useMemo(() => {
    const list: CalendarEvent[] = []
    const visits = calData?.visits || []
    const plans = calData?.plans || []

    for (const v of visits) {
      const iso = parseToIso((v.actual_date || v.planned_date || '').slice(0, 10))
      const isCompleted = v.status === 'completed'
      const clientName = v.hcp_name || v.hco_name || '—'
      list.push({
        id: `v-${v.id}`,
        title: `${clientName}${v.purpose ? ` · ${v.purpose}` : ''}`,
        date: iso,
        type: isCompleted ? 'visit_completed' : 'visit_scheduled',
        repName: v.rep_name || currentUserName || 'Rep',
        clientName,
        status: v.status,
        detail: v.purpose || v.outcome || '',
        notes: v.notes || '',
        rawItem: v,
      })
    }

    for (const plan of plans) {
      if (plan.status !== 'approved') continue
      for (const item of plan.items || []) {
        const clientName = item.hcp_name || item.hco_name || '—'
        list.push({
          id: `plan-${plan.id}-${item.id}`,
          title: `${clientName}${item.objective ? ` · ${item.objective}` : ''}`,
          date: parseToIso(item.planned_date),
          time: item.planned_time || undefined,
          type: 'planned_visit',
          repName: plan.rep_name || currentUserName || 'Rep',
          clientName,
          status: item.status,
          detail: item.objective || item.notes || '',
          notes: item.notes || '',
          rawItem: item,
          planId: plan.id,
          planName: plan.title || 'Visit Plan',
          stopId: item.id,
          purpose: item.objective || undefined,
          isPlannedVisit: true,
        })
      }
    }

    for (const lv of calData?.leaves || []) {
      if (lv.status === 'rejected' || lv.status === 'cancelled') continue
      const isPendingLeave = lv.status === 'pending'
      const start = new Date(`${lv.start_date}T00:00:00Z`)
      const end = new Date(`${lv.end_date}T00:00:00Z`)
      if (isNaN(start.getTime()) || isNaN(end.getTime())) continue
      const cur = new Date(start)
      while (cur <= end) {
        const iso = cur.toISOString().slice(0, 10)
        const empName = lv.user_name || currentUserName || 'Employee'
        list.push({
          id: `leave-${lv.id}-${iso}`,
          title: isPendingLeave
            ? `${lang === 'ar' ? 'إجازة (قيد الانتظار)' : 'Leave (Pending)'}: ${empName}`
            : `${lang === 'ar' ? 'إجازة' : 'Leave'}: ${empName}`,
          date: iso,
          type: 'vacation',
          repName: empName,
          status: lv.status,
          detail: lv.reason || (lang === 'ar' ? 'إجازة موظف' : 'Employee Leave'),
          notes: lv.reason || '',
          rawItem: lv,
        })
        cur.setUTCDate(cur.getUTCDate() + 1)
      }
    }

    return list
  }, [calData, currentUserName, lang])

  const repOptions = useMemo(() => {
    const names = new Set<string>()
    for (const ev of allEvents) {
      if (ev.repName) names.add(ev.repName)
    }
    return Array.from(names).sort()
  }, [allEvents])

  // Filter events by rep and type
  const filteredEvents = useMemo(() => {
    return allEvents.filter((ev) => {
      if (selectedRep !== 'All' && ev.repName !== selectedRep) {
        return false
      }
      if (selectedType !== 'All') {
        if (selectedType === 'visit_scheduled' && ev.type !== 'visit_scheduled') return false
        if (selectedType === 'visit_completed' && ev.type !== 'visit_completed') return false
        if (selectedType === 'follow_up' && ev.type !== 'follow_up') return false
        if (selectedType === 'vacation' && ev.type !== 'vacation') return false
        if (selectedType === 'planned_visit' && ev.type !== 'planned_visit') return false
      }
      return true
    })
  }, [allEvents, selectedRep, selectedType])

  // Navigation handlers
  const handlePrev = () => {
    const next = new Date(currentDate)
    if (view === 'month') next.setMonth(next.getMonth() - 1)
    else if (view === 'week') next.setDate(next.getDate() - 7)
    else next.setDate(next.getDate() - 1)
    setCurrentDate(next)
  }

  const handleNext = () => {
    const next = new Date(currentDate)
    if (view === 'month') next.setMonth(next.getMonth() + 1)
    else if (view === 'week') next.setDate(next.getDate() + 7)
    else next.setDate(next.getDate() + 1)
    setCurrentDate(next)
  }

  const handleToday = () => {
    setCurrentDate(new Date('2026-11-04'))
  }

  // Format header title
  const headerTitle = useMemo(() => {
    const monthNames = [
      'January', 'February', 'March', 'April', 'May', 'June',
      'July', 'August', 'September', 'October', 'November', 'December',
    ]
    const month = monthNames[currentDate.getMonth()]
    const year = currentDate.getFullYear()
    if (view === 'month') return `${month} ${year}`
    if (view === 'week') {
      const start = new Date(currentDate)
      start.setDate(currentDate.getDate() - currentDate.getDay())
      const end = new Date(start)
      end.setDate(start.getDate() + 6)
      return `${month} ${start.getDate()} – ${end.getDate()}, ${year}`
    }
    return `${month} ${currentDate.getDate()}, ${year}`
  }, [currentDate, view])

  // Month Grid Calculation
  const monthDays = useMemo(() => {
    const year = currentDate.getFullYear()
    const month = currentDate.getMonth()
    const firstDay = new Date(year, month, 1)
    const lastDay = new Date(year, month + 1, 0)
    const daysInMonth = lastDay.getDate()
    const startingDayOfWeek = firstDay.getDay() // 0 = Sun

    const days: Array<{ dayNumber: number; dateStr: string; isCurrentMonth: boolean }> = []

    // Previous month padding
    const prevMonthLastDay = new Date(year, month, 0).getDate()
    for (let i = startingDayOfWeek - 1; i >= 0; i--) {
      const d = prevMonthLastDay - i
      const prevDate = new Date(year, month - 1, d).toISOString().slice(0, 10)
      days.push({ dayNumber: d, dateStr: prevDate, isCurrentMonth: false })
    }

    // Current month days
    for (let d = 1; d <= daysInMonth; d++) {
      const dateStr = `${year}-${String(month + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
      days.push({ dayNumber: d, dateStr, isCurrentMonth: true })
    }

    // Next month padding to fill 35 or 42 cells
    const remaining = 35 - days.length > 0 ? 35 - days.length : (42 - days.length > 0 ? 42 - days.length : 0)
    for (let d = 1; d <= remaining; d++) {
      const nextDate = new Date(year, month + 1, d).toISOString().slice(0, 10)
      days.push({ dayNumber: d, dateStr: nextDate, isCurrentMonth: false })
    }

    return days
  }, [currentDate])

  const getEventBadgeStyle = (type: CalendarEvent['type']) => {
    switch (type) {
      case 'visit_completed':
        return { background: 'rgba(16, 185, 129, 0.15)', color: 'var(--green-text, #059669)', border: '1px solid rgba(16, 185, 129, 0.3)' }
      case 'visit_scheduled':
        return { background: 'rgba(37, 99, 235, 0.15)', color: 'var(--link-text, #2563eb)', border: '1px solid rgba(37, 99, 235, 0.3)' }
      case 'follow_up':
        return { background: 'rgba(147, 51, 234, 0.15)', color: 'var(--purple-text, #7c3aed)', border: '1px solid rgba(147, 51, 234, 0.3)' }
      case 'vacation':
        return { background: 'rgba(245, 158, 11, 0.15)', color: 'var(--amber-text, #d97706)', border: '1px solid rgba(245, 158, 11, 0.3)' }
      case 'planned_visit':
        return { background: 'rgba(14, 165, 233, 0.15)', color: 'var(--sky, #0284c7)', border: '1px solid rgba(14, 165, 233, 0.35)' }
    }
  }

  const handleRescheduleConfirm = async () => {
    if (!activeEvent || !rescheduleDate) return
    if (activeEvent.rawItem && activeEvent.rawItem.id && activeEvent.type === 'visit_scheduled') {
      await visitService.updateVisit(activeEvent.rawItem.id, { planned_date: rescheduleDate }).catch(() => {})
      setActiveEvent(null)
      setRescheduleDate('')
    }
  }

  const currentAlarmDetails: VisitAlarmDetails | null = useMemo(() => {
    if (!activeEvent || !activeEvent.clientName) return null
    return {
      doctorName: activeEvent.clientName,
      callNumber: '1',
      coverage: '—',
      isOverdue: false,
      frequency: 'Monthly',
      scheduledDate: activeEvent.date,
      scheduledTime: activeEvent.time,
      visitId: activeEvent.stopId || activeEvent.id,
      repName: activeEvent.repName,
    }
  }, [activeEvent])

  const handleTriggerAlarm = () => {
    if (!activeEvent || !currentAlarmDetails) return
    onTriggerAlarm?.(currentAlarmDetails)
    setAlarmNotice(
      lang === 'ar'
        ? `تم تفعيل تنبيه الزيارة للدكتور ${currentAlarmDetails.doctorName}`
        : `Visit alarm triggered for ${currentAlarmDetails.doctorName}`
    )
    window.setTimeout(() => setAlarmNotice(null), 3000)
  }

  return (
    <div className="panel" style={{ marginTop: '24px', padding: '20px' }}>
      {/* Calendar Header Controls */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '14px', marginBottom: '16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <CalendarIcon style={{ width: '24px', height: '24px', color: 'var(--ocean)' }} />
          <h2 style={{ margin: 0, fontSize: '18px' }}>{headerTitle}</h2>
          <div style={{ display: 'flex', gap: '4px', marginInlineStart: '10px' }}>
            <Button variant="secondary" style={{ padding: '4px 8px' }} onClick={handlePrev}>
              <ChevronLeft size={16} />
            </Button>
            <Button variant="secondary" style={{ padding: '4px 10px', fontSize: '12px' }} onClick={handleToday}>
              {lang === 'ar' ? 'اليوم' : 'Today'}
            </Button>
            <Button variant="secondary" style={{ padding: '4px 8px' }} onClick={handleNext}>
              <ChevronRight size={16} />
            </Button>
          </div>
        </div>

        {/* View Mode Switcher */}
        <div style={{ display: 'flex', gap: '4px', background: 'var(--surface-raised)', padding: '4px', borderRadius: '8px' }}>
          {(['month', 'week', 'day'] as CalendarView[]).map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              style={{
                border: 'none',
                background: view === v ? 'var(--surface)' : 'transparent',
                color: view === v ? 'var(--heading-text)' : 'var(--muted-text)',
                fontWeight: view === v ? 700 : 500,
                padding: '6px 12px',
                borderRadius: '6px',
                fontSize: '12px',
                cursor: 'pointer',
                boxShadow: view === v ? '0 1px 3px rgba(0,0,0,0.1)' : 'none',
              }}
            >
              {v === 'month' ? (lang === 'ar' ? 'شهر' : 'Month') : v === 'week' ? (lang === 'ar' ? 'أسبوع' : 'Week') : (lang === 'ar' ? 'يوم' : 'Day')}
            </button>
          ))}
        </div>
      </div>

      {/* Interactive Filters: Rep and Event Type */}
      <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap', marginBottom: '16px', padding: '10px 14px', background: 'var(--surface-raised)', borderRadius: '10px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <User size={14} style={{ color: 'var(--muted-text)' }} />
          <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'المندوب:' : 'Representative:'}
          </span>
          <select
            value={selectedRep}
            onChange={(e) => setSelectedRep(e.target.value)}
            style={{
              padding: '4px 8px',
              borderRadius: '6px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface)',
              fontSize: '12px',
              color: 'var(--heading-text)',
            }}
          >
            <option value="All">{lang === 'ar' ? 'جميع المندوبين' : 'All Representatives'}</option>
            {repOptions.map((name) => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Briefcase size={14} style={{ color: 'var(--muted-text)' }} />
          <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>
            {lang === 'ar' ? 'نوع النشاط:' : 'Event Type:'}
          </span>
          <select
            value={selectedType}
            onChange={(e) => setSelectedType(e.target.value)}
            style={{
              padding: '4px 8px',
              borderRadius: '6px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface)',
              fontSize: '12px',
              color: 'var(--heading-text)',
            }}
          >
            <option value="All">{lang === 'ar' ? 'جميع الأنشطة' : 'All Event Types'}</option>
            <option value="planned_visit">{lang === 'ar' ? 'زيارات الخطة المعتمدة' : 'Approved Planned Visits'}</option>
            <option value="visit_scheduled">{lang === 'ar' ? 'زيارات مجدولة' : 'Scheduled Visits'}</option>
            <option value="visit_completed">{lang === 'ar' ? 'زيارات مكتملة' : 'Completed Visits'}</option>
            <option value="follow_up">{lang === 'ar' ? 'أنشطة متابعة' : 'Follow-up Activities'}</option>
            <option value="vacation">{lang === 'ar' ? 'إجازات الموظفين' : 'Employee Vacations'}</option>
          </select>
        </div>

        {/* Legend */}
        <div style={{ marginInlineStart: 'auto', display: 'flex', gap: '10px', fontSize: '11px', flexWrap: 'wrap' }}>
          <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#0284c7' }} />
            {lang === 'ar' ? 'خطة معتمدة' : 'Planned Visit'}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#2563eb' }} />
            {lang === 'ar' ? 'مجدولة' : 'Scheduled'}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#059669' }} />
            {lang === 'ar' ? 'مكتملة' : 'Completed'}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#7c3aed' }} />
            {lang === 'ar' ? 'متابعة' : 'Follow-up'}
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#d97706' }} />
            {lang === 'ar' ? 'إجازة' : 'Vacation'}
          </span>
        </div>
      </div>

      {/* Notice feedback */}
      {alarmNotice && (
        <div style={{ padding: '8px 14px', marginBottom: '12px', borderRadius: '8px', background: 'rgba(14, 165, 233, 0.1)', color: '#0284c7', fontSize: '12px', fontWeight: 600 }}>
          {alarmNotice}
        </div>
      )}

      {/* MONTH VIEW */}
      {view === 'month' && (
        <div style={{ border: '1px solid var(--border-soft)', borderRadius: '10px', overflowX: 'auto' }}>
          <div style={{ minWidth: '640px' }}>
          {/* Day Headers */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', background: 'var(--surface-raised)', borderBottom: '1px solid var(--border-soft)', textAlign: 'center', padding: '8px 0', fontSize: '12px', fontWeight: 600, color: 'var(--muted-text)' }}>
            {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => (
              <div key={d}>{d}</div>
            ))}
          </div>

          {/* Day Cells Grid */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)' }}>
            {monthDays.map((cell, idx) => {
              const dayEvents = filteredEvents.filter((ev) => ev.date === cell.dateStr)
              const isToday = cell.dateStr === '2026-11-04'

              return (
                <div
                  key={idx}
                  style={{
                    minHeight: '88px',
                    borderRight: (idx + 1) % 7 === 0 ? 'none' : '1px solid var(--border-soft)',
                    borderBottom: '1px solid var(--border-soft)',
                    padding: '6px',
                    background: cell.isCurrentMonth
                      ? (isToday ? 'rgba(37, 99, 235, 0.04)' : 'var(--surface)')
                      : 'var(--surface-raised)',
                    opacity: cell.isCurrentMonth ? 1 : 0.5,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                    <span
                      style={{
                        fontSize: '11px',
                        fontWeight: isToday ? 800 : 500,
                        color: isToday ? 'var(--link-text, var(--ocean))' : 'var(--heading-text)',
                        width: '20px',
                        height: '20px',
                        borderRadius: '50%',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        background: isToday ? 'rgba(37, 99, 235, 0.15)' : 'transparent',
                      }}
                    >
                      {cell.dayNumber}
                    </span>
                    {dayEvents.length > 0 && (
                      <span style={{ fontSize: '10px', color: 'var(--muted-text)' }}>
                        {dayEvents.length}
                      </span>
                    )}
                  </div>

                  {/* Compact Event Pills */}
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                    {dayEvents.slice(0, 3).map((ev) => {
                      const isPendingVac = ev.type === 'vacation' && ev.status === 'pending'
                      const badgeStyle = isPendingVac
                        ? {
                            background: 'rgba(245, 158, 11, 0.08)',
                            color: '#b45309',
                            border: '1px dashed rgba(217, 119, 6, 0.75)',
                          }
                        : getEventBadgeStyle(ev.type)
                      const prefixIcon = ev.type === 'planned_visit' ? '📋 ' : isPendingVac ? '⏳ ' : ev.time ? `${ev.time} ` : ''
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => setActiveEvent(ev)}
                          style={{
                            ...badgeStyle,
                            borderRadius: '4px',
                            padding: '2px 4px',
                            fontSize: '10px',
                            fontWeight: 600,
                            textAlign: 'start',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            cursor: 'pointer',
                            display: 'block',
                            width: '100%',
                          }}
                          title={`${ev.time ? ev.time + ' · ' : ''}${ev.title}`}
                        >
                          {prefixIcon}{ev.clientName || ev.title}
                        </button>
                      )
                    })}
                    {dayEvents.length > 3 && (
                      <span style={{ fontSize: '9px', color: 'var(--muted-text)', paddingInlineStart: '2px' }}>
                        +{dayEvents.length - 3} more
                      </span>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
          </div>
        </div>
      )}

      {/* WEEK & DAY VIEW */}
      {(view === 'week' || view === 'day') && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          {filteredEvents.length > 0 ? (
            filteredEvents.map((ev) => {
              const badgeStyle = getEventBadgeStyle(ev.type)
              return (
                <div
                  key={ev.id}
                  onClick={() => setActiveEvent(ev)}
                  style={{
                    padding: '12px 16px',
                    borderRadius: '10px',
                    border: '1px solid var(--border-soft)',
                    background: 'var(--surface)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    cursor: 'pointer',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.02)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                    <div
                      style={{
                        ...badgeStyle,
                        width: '36px',
                        height: '36px',
                        borderRadius: '8px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      {ev.type === 'vacation' ? (
                        <Briefcase size={18} />
                      ) : ev.type === 'planned_visit' ? (
                        <Route size={18} />
                      ) : (
                        <Stethoscope size={18} />
                      )}
                    </div>
                    <div>
                      <strong style={{ fontSize: '14px', display: 'block' }}>{ev.title}</strong>
                      <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                        📅 {formatDate(ev.date, lang)} {ev.time ? `· ⏰ ${ev.time}` : ''} · 👤 {ev.repName}
                        {ev.planName && ` · 📋 ${ev.planName}`}
                      </span>
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <StatusPill status={ev.status} />
                    <Eye size={16} style={{ color: 'var(--muted-text)' }} />
                  </div>
                </div>
              )
            })
          ) : (
            <div style={{ padding: '32px', textAlign: 'center', color: 'var(--muted-text)' }}>
              {lang === 'ar' ? 'لا توجد أنشطة مجدولة لهذه الفترة.' : 'No scheduled activities for this date range.'}
            </div>
          )}
        </div>
      )}

      {/* Event Detail Modal */}
      <Modal isOpen={Boolean(activeEvent)} onClose={() => setActiveEvent(null)}>
        {activeEvent && (
          <div style={{ padding: '24px', maxWidth: '520px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '12px' }}>
              <div>
                <span
                  style={{
                    fontSize: '11px',
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: '0.04em',
                    padding: '2px 6px',
                    borderRadius: '4px',
                    ...getEventBadgeStyle(activeEvent.type),
                  }}
                >
                  {activeEvent.type === 'planned_visit'
                    ? (lang === 'ar' ? 'خطة زيارات معتمدة' : 'APPROVED VISIT PLAN')
                    : activeEvent.type.replace('_', ' ').toUpperCase()}
                </span>
                <h3 style={{ margin: '8px 0 2px', fontSize: '16px' }}>{activeEvent.title}</h3>
              </div>
              <StatusPill status={activeEvent.status} />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13px', margin: '14px 0', borderTop: '1px solid var(--border-soft)', borderBottom: '1px solid var(--border-soft)', padding: '12px 0' }}>
              {activeEvent.planName && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Route size={14} style={{ color: 'var(--ocean)' }} />
                  <span><strong>{lang === 'ar' ? 'خطة الزيارات:' : 'Visit Plan:'}</strong> {activeEvent.planName}</span>
                </div>
              )}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Stethoscope size={14} style={{ color: 'var(--muted-text)' }} />
                <span><strong>{lang === 'ar' ? 'العميل / الطبيب:' : 'HCP / HCO:'}</strong> {activeEvent.clientName}</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <CalendarIcon size={14} style={{ color: 'var(--muted-text)' }} />
                <span><strong>{lang === 'ar' ? 'التاريخ المحدد:' : 'Scheduled Date:'}</strong> {formatDate(activeEvent.date, lang)}</span>
              </div>
              {activeEvent.time && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Clock size={14} style={{ color: 'var(--muted-text)' }} />
                  <span><strong>{lang === 'ar' ? 'الوقت المحدد:' : 'Scheduled Time:'}</strong> {activeEvent.time}</span>
                </div>
              )}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <User size={14} style={{ color: 'var(--muted-text)' }} />
                <span><strong>{lang === 'ar' ? 'المندوب المعين:' : 'Assigned Rep:'}</strong> {activeEvent.repName}</span>
              </div>
              {activeEvent.priority && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <AlertCircle size={14} style={{ color: 'var(--muted-text)' }} />
                  <span><strong>{lang === 'ar' ? 'الفئة / الأولوية:' : 'Priority:'}</strong> {activeEvent.priority}</span>
                </div>
              )}
              {activeEvent.detail && (
                <div style={{ marginTop: '4px', color: 'var(--muted-text)' }}>
                  <strong>{lang === 'ar' ? 'الغرض / التفاصيل:' : 'Purpose / Details:'}</strong> {activeEvent.detail}
                </div>
              )}
              {activeEvent.notes && (
                <div style={{ fontStyle: 'italic', color: 'var(--muted-text)' }}>
                  &ldquo;{activeEvent.notes}&rdquo;
                </div>
              )}
            </div>

            {/* Visit Alarm & Doctor Details Section */}
            {currentAlarmDetails && (
              <div
                style={{
                  marginTop: '12px',
                  padding: '14px',
                  borderRadius: '12px',
                  background: 'var(--surface-raised)',
                  border: '1px solid var(--border-soft)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Bell size={16} style={{ color: 'var(--ocean)' }} />
                    <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--heading-text)' }}>
                      {lang === 'ar' ? 'تنبيه موعد الزيارة وبيانات التغطية' : 'Visit Alarm & Doctor Coverage'}
                    </span>
                  </div>
                  <Button
                    variant="primary"
                    style={{ fontSize: '11px', padding: '3px 8px', height: '26px' }}
                    onClick={handleTriggerAlarm}
                  >
                    <Bell size={12} data-icon="inline-start" /> {lang === 'ar' ? 'تفعيل التنبيه' : 'Trigger Alarm'}
                  </Button>
                </div>

                {/* 1. Prominent Doctor Name */}
                <div style={{ marginBottom: '10px' }}>
                  <span style={{ fontSize: '11px', color: 'var(--muted-text)', textTransform: 'uppercase', letterSpacing: '0.04em', fontWeight: 600 }}>
                    {lang === 'ar' ? 'اسم الطبيب' : 'Doctor Name'}
                  </span>
                  <div style={{ fontSize: '16px', fontWeight: 800, color: 'var(--heading-text)', marginTop: '2px' }}>
                    {currentAlarmDetails.doctorName}
                  </div>
                </div>

                {/* 2. Call Number, Coverage, Frequency Cards */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(3, 1fr)',
                    gap: '8px',
                  }}
                >
                  <div style={{ padding: '8px', borderRadius: '8px', background: 'var(--surface)', border: '1px solid var(--border-soft)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--muted-text)' }}>
                      <Hash size={12} /> {lang === 'ar' ? 'رقم الزيارة' : 'Call Number'}
                    </div>
                    <div style={{ fontSize: '13px', fontWeight: 700, color: 'var(--heading-text)', marginTop: '4px' }}>
                      {currentAlarmDetails.callNumber}
                    </div>
                  </div>

                  <div style={{ padding: '8px', borderRadius: '8px', background: 'var(--surface)', border: '1px solid var(--border-soft)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--muted-text)' }}>
                      <Activity size={12} /> {lang === 'ar' ? 'التغطية' : 'Coverage'}
                    </div>
                    <div style={{ fontSize: '12px', fontWeight: 700, color: currentAlarmDetails.isOverdue ? '#ef4444' : '#16a34a', marginTop: '4px' }}>
                      {currentAlarmDetails.coverage}
                    </div>
                  </div>

                  <div style={{ padding: '8px', borderRadius: '8px', background: 'var(--surface)', border: '1px solid var(--border-soft)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: '11px', color: 'var(--muted-text)' }}>
                      <CalendarIcon size={12} /> {lang === 'ar' ? 'المعدل المطلوب' : 'Frequency'}
                    </div>
                    <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--heading-text)', marginTop: '4px' }}>
                      {currentAlarmDetails.frequency}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Reschedule Visit if active event is a visit from visitsStore */}
            {activeEvent.rawItem && activeEvent.rawItem.id && activeEvent.type === 'visit_scheduled' && (
              <div style={{ marginTop: '12px', padding: '10px 12px', borderRadius: '8px', background: 'var(--surface-raised)' }}>
                <span style={{ fontSize: '12px', fontWeight: 600, display: 'block', marginBottom: '6px' }}>
                  {lang === 'ar' ? 'إعادة جدولة هذا الموعد:' : 'Reschedule this visit:'}
                </span>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <input
                    type="date"
                    value={rescheduleDate}
                    onChange={(e) => setRescheduleDate(e.target.value)}
                    style={{
                      padding: '6px 10px',
                      borderRadius: '6px',
                      border: '1px solid var(--border-soft)',
                      background: 'var(--surface)',
                      fontSize: '12px',
                      flex: 1,
                    }}
                  />
                  <Button
                    variant="primary"
                    style={{ fontSize: '12px', padding: '4px 10px' }}
                    disabled={!rescheduleDate}
                    onClick={handleRescheduleConfirm}
                  >
                    {lang === 'ar' ? 'تأكيد الموعد' : 'Update'}
                  </Button>
                </div>
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '16px' }}>
              <Button variant="secondary" onClick={() => setActiveEvent(null)}>
                {lang === 'ar' ? 'إغلاق' : 'Close'}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
