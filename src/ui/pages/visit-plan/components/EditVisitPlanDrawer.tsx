import { useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { useT } from '@/lib/i18n'
import type { VisitPlan } from '@/types/domain'
import type { UserRole } from '@/lib/auth/types'
import {
  apiAddVisitPlanItem,
  apiCreateVisitPlan,
  apiDeleteVisitPlanItem,
  apiGetVisitPlan,
  apiSubmitVisitPlan,
  apiUpdateVisitPlan,
  apiUpdateVisitPlanItem,
  buildStopDraftsFromApiPlan,
  diffPlanStops,
  toIsoDateInput,
  toTimeInput,
  type ApiVisitPlan,
  type PlanStopDraft,
} from '@/lib/visit-plans/visit-plans-service'
import { emitDataChanged, showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

import { API_BASE } from '@/lib/api/base-url'

interface ApiHcpOption {
  id: string
  full_name?: string
  name?: string
  specialty_name?: string | null
  territory_name?: string | null
}

interface ApiRepOption {
  id: string
  full_name: string
  role: string
}

export interface EditVisitPlanDrawerProps {
  plan: VisitPlan | null
  isOpen: boolean
  onClose: () => void
  onSaved: (plan: ApiVisitPlan) => void
  currentUserName?: string
  currentUserId?: string
  role?: UserRole | string
}

export function EditVisitPlanDrawer(props: EditVisitPlanDrawerProps) {
  if (!props.isOpen) return null
  return <EditVisitPlanDrawerInner {...props} key={props.plan?.id ?? 'new-visit-plan'} />
}

function EditVisitPlanDrawerInner({
  plan,
  onClose,
  onSaved,
  currentUserId,
  role = 'admin',
}: EditVisitPlanDrawerProps) {
  const { lang } = useT()
  const isCreate = !plan
  const isRepLocked = role === 'rep'
  const [today] = useState(() => new Date().toISOString().slice(0, 10))
  const [nextWeek] = useState(() => new Date(Date.now() + 6 * 86400000).toISOString().slice(0, 10))

  const [title, setTitle] = useState(() => plan?.name || '')
  const [repId, setRepId] = useState(() => plan?.repId || currentUserId || '')
  const [startDate, setStartDate] = useState(() => toIsoDateInput(plan?.startDate) || today)
  const [endDate, setEndDate] = useState(() => toIsoDateInput(plan?.endDate) || nextWeek)
  const [notes, setNotes] = useState(() => plan?.notes || '')
  const initialMappedStops: PlanStopDraft[] = plan
    ? (plan.stops || []).map((s) => ({
        id: s.id,
        isExisting: true,
        hcpId: s.clientId || '',
        plannedDate: toIsoDateInput(s.plannedDate) || toIsoDateInput(plan.startDate) || today,
        plannedTime: toTimeInput(s.plannedTime),
        objective: s.purpose || '',
      }))
    : [{ id: 'stop-init-1', isExisting: false, hcpId: '', plannedDate: today, plannedTime: '10:00', objective: '' }]
  const [initialStops, setInitialStops] = useState<PlanStopDraft[]>(() => (plan ? initialMappedStops : []))
  const [stops, setStops] = useState<PlanStopDraft[]>(() => initialMappedStops)

  const [hcps, setHcps] = useState<ApiHcpOption[]>([])
  const [reps, setReps] = useState<ApiRepOption[]>([])
  const [loadingRefs, setLoadingRefs] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const hcpReq = fetch(`${API_BASE}/crm/hcps?limit=200`, { credentials: 'include' })
    const repReq = !isRepLocked
      ? fetch(`${API_BASE}/admin/users?page=1&page_size=100`, { credentials: 'include' })
      : Promise.resolve(null)
    const detailReq = plan?.id ? apiGetVisitPlan(plan.id).catch(() => null) : Promise.resolve(null)

    Promise.all([hcpReq, repReq, detailReq])
      .then(async ([hRes, rRes, freshPlan]) => {
        if (!active) return
        if (freshPlan) {
          setTitle(freshPlan.title || '')
          setRepId(freshPlan.rep_id || '')
          setStartDate(toIsoDateInput(freshPlan.period_start))
          setEndDate(toIsoDateInput(freshPlan.period_end))
          setNotes(freshPlan.notes || '')
          const freshDrafts = buildStopDraftsFromApiPlan(freshPlan)
          setInitialStops(freshDrafts)
          setStops(freshDrafts)
        }
        if (hRes.ok) {
          const hd = await hRes.json()
          const list: ApiHcpOption[] = Array.isArray(hd.items) ? hd.items : []
          setHcps(list)
          if (isCreate && list.length > 0) {
            setStops((prev) =>
              prev.map((s, idx) => (idx === 0 && !s.hcpId ? { ...s, hcpId: list[0].id } : s)),
            )
          }
        }
        if (rRes && rRes.ok) {
          const rd = await rRes.json()
          const uList: ApiRepOption[] = Array.isArray(rd.items) ? rd.items : Array.isArray(rd) ? rd : []
          const allUsers = uList
          setReps(allUsers)
          if (isCreate && !currentUserId && allUsers.length > 0) {
            setRepId(allUsers[0].id)
          }
        }
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoadingRefs(false)
      })

    return () => {
      active = false
    }
  }, [isCreate, plan?.id, currentUserId, isRepLocked])

  const isDirty = isCreate
    ? Boolean(title.trim() || notes.trim() || stops.some((s) => s.objective.trim()))
    : Boolean(
        title !== (plan?.name || '') ||
          startDate !== toIsoDateInput(plan?.startDate) ||
          endDate !== toIsoDateInput(plan?.endDate) ||
          notes !== (plan?.notes || '') ||
          JSON.stringify(stops) !== JSON.stringify(initialStops),
      )

  const validate = (): boolean => {
    setError(null)
    if (!startDate || !endDate) {
      setError(lang === 'ar' ? 'تواريخ الخطة مطلوبة' : 'Start and end dates are required')
      return false
    }
    if (endDate < startDate) {
      setError(lang === 'ar' ? 'تاريخ النهاية يجب أن يكون بعد البداية' : 'End date must be on or after start date')
      return false
    }
    if (stops.filter((s) => s.hcpId).length === 0) {
      setError(lang === 'ar' ? 'يرجى إضافة طبيب واحد على الأقل' : 'Please select at least one HCP stop')
      return false
    }
    return true
  }

  const persistPlan = async (submitForApproval: boolean) => {
    if (!validate()) return
    setSaving(true)
    setError(null)
    try {
      let saved: ApiVisitPlan
      if (isCreate) {
        const items = stops
          .filter((s) => s.hcpId)
          .map((s) => ({
            hcp_id: s.hcpId,
            planned_date: s.plannedDate || startDate,
            planned_time: s.plannedTime ? `${s.plannedTime}:00` : null,
            objective: s.objective.trim() || null,
          }))
        saved = await apiCreateVisitPlan({
          rep_id: isRepLocked ? undefined : repId || undefined,
          title: title.trim() || `Visit Plan ${startDate}`,
          period_start: startDate,
          period_end: endDate,
          notes: notes.trim() || null,
          items,
        })
      } else {
        saved = await apiUpdateVisitPlan(plan.id, {
          title: title.trim() || plan.name,
          period_start: startDate,
          period_end: endDate,
          notes: notes.trim(),
        })

        const { removedIds, updated, added } = diffPlanStops(initialStops, stops)
        for (const itemId of removedIds) {
          saved = await apiDeleteVisitPlanItem(plan.id, itemId)
        }
        for (const st of updated) {
          saved = await apiUpdateVisitPlanItem(plan.id, st.id, {
            hcp_id: st.hcpId,
            planned_date: st.plannedDate || startDate,
            planned_time: st.plannedTime ? `${st.plannedTime.slice(0, 5)}:00` : null,
            objective: st.objective.trim() || null,
          })
        }
        for (const st of added) {
          saved = await apiAddVisitPlanItem(plan.id, {
            hcp_id: st.hcpId,
            planned_date: st.plannedDate || startDate,
            planned_time: st.plannedTime ? `${st.plannedTime.slice(0, 5)}:00` : null,
            objective: st.objective.trim() || null,
          })
        }
      }

      if (submitForApproval && (saved.status === 'draft' || saved.status === 'rejected')) {
        saved = await apiSubmitVisitPlan(saved.id)
      }

      const label = saved.title || saved.id
      showSuccessToast(
        submitForApproval
          ? (lang === 'ar' ? `تم إرسال الخطة "${label}" للاعتماد (${saved.status})` : `Visit plan "${label}" submitted (${saved.status})`)
          : (lang === 'ar' ? `تم حفظ الخطة "${label}" (${saved.status})` : `Visit plan "${label}" saved (${saved.status})`),
      )
      emitDataChanged('visit-plans', 'dashboard')
      onSaved(saved)
      onClose()
    } catch (err) {
      const msg = showErrorToast(err, lang === 'ar' ? 'فشل حفظ خطة الزيارات' : 'Failed to save visit plan')
      setError(msg)
    } finally {
      setSaving(false)
    }
  }

  const inputStyle = {
    padding: '8px 12px',
    borderRadius: '8px',
    border: '1px solid var(--border-soft)',
    background: 'var(--surface-raised)',
    color: 'var(--heading-text)',
    fontSize: '13px',
    width: '100%',
    boxSizing: 'border-box' as const,
  }

  const labelStyle = {
    display: 'flex',
    flexDirection: 'column' as const,
    gap: '4px',
    fontSize: '12px',
    fontWeight: 600,
    color: 'var(--muted-text)',
  }

  return (
    <StandardModal
      isOpen
      isDirty={isDirty}
      onClose={onClose}
      closeDisabled={saving}
      size="lg"
      kicker={isCreate ? (lang === 'ar' ? 'خطة زيارات جديدة' : 'NEW VISIT PLAN') : (lang === 'ar' ? 'تعديل خطة الزيارات' : 'EDIT VISIT PLAN')}
      title={isCreate ? (lang === 'ar' ? 'إنشاء خطة زيارات' : 'Create Visit Plan') : plan.name}
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose} disabled={saving}>
            {lang === 'ar' ? 'إلغاء' : 'Cancel'}
          </Button>
          {isCreate || plan?.status === 'Draft' || plan?.status === 'Rejected' ? (
            <>
              <Button
                variant="secondary"
                type="button"
                onClick={() => void persistPlan(false)}
                loading={saving}
                data-testid="save-visit-plan-draft-btn"
              >
                {lang === 'ar' ? 'حفظ كمسودة' : 'Save Draft'}
              </Button>
              <Button
                variant="primary"
                type="button"
                onClick={() => void persistPlan(true)}
                loading={saving}
                data-testid="submit-visit-plan-btn"
              >
                {lang === 'ar' ? 'حفظ وإرسال للاعتماد' : 'Save & Submit for Approval'}
              </Button>
            </>
          ) : (
            <Button
              variant="primary"
              type="button"
              onClick={() => void persistPlan(false)}
              loading={saving}
              data-testid="save-visit-plan-changes-btn"
            >
              {lang === 'ar' ? 'حفظ التعديلات' : 'Save Changes'}
            </Button>
          )}
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        {error && <FieldError message={error} />}

        <div style={{ display: 'grid', gridTemplateColumns: isRepLocked ? '1fr' : '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'عنوان الخطة' : 'Plan Title'}
            <input
              style={inputStyle}
              name="title"
              data-testid="visit-plan-title-input"
              placeholder={lang === 'ar' ? 'مثال: خطة الأسبوع الأول - القاهرة' : 'e.g. Week 1 Cairo Coverage Plan'}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>

          {!isRepLocked && isCreate && (
            <label style={labelStyle}>
              {lang === 'ar' ? 'المستخدم المسؤول' : 'Assigned User'}
              <select style={inputStyle} value={repId} onChange={(e) => setRepId(e.target.value)}>
                <option value="">{lang === 'ar' ? '-- المستخدم الحالي --' : '-- Current User --'}</option>
                {reps.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.role ? `${r.full_name} (${r.role.replace(/_/g, ' ')})` : r.full_name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
          <label style={labelStyle}>
            {lang === 'ar' ? 'تاريخ البداية' : 'Period Start'} *
            <input type="date" min={isCreate ? today : undefined} style={inputStyle} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </label>
          <label style={labelStyle}>
            {lang === 'ar' ? 'تاريخ النهاية' : 'Period End'} *
            <input type="date" min={isCreate ? (startDate || today) : undefined} style={inputStyle} value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </label>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--heading-text)' }}>
                {lang === 'ar' ? 'الزيارات المخططة (الأطباء)' : 'Planned Stops (HCPs)'} *
              </span>
              <Button
                type="button"
                variant="secondary"
                onClick={() =>
                  setStops((prev) => [
                    ...prev,
                    { id: `stop-${Date.now()}`, hcpId: hcps[0]?.id || '', plannedDate: startDate, plannedTime: '11:00', objective: '' },
                  ])
                }
              >
                <Plus size={14} /> {lang === 'ar' ? 'إضافة زيارة' : 'Add Stop'}
              </Button>
            </div>

            {stops.map((stop, idx) => (
                <div
                  key={stop.id}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '2fr 1.2fr 1fr 1.5fr auto',
                    gap: '8px',
                    alignItems: 'center',
                    padding: '8px',
                    borderRadius: '8px',
                    border: '1px solid var(--border-soft)',
                  }}
                >
                  <select
                    style={inputStyle}
                    value={stop.hcpId}
                    data-testid={`visit-plan-hcp-select-${idx}`}
                    onChange={(e) =>
                      setStops((prev) => prev.map((s) => (s.id === stop.id ? { ...s, hcpId: e.target.value } : s)))
                    }
                  >
                    <option value="">
                      {loadingRefs && hcps.length === 0
                        ? (lang === 'ar' ? 'جاري تحميل الأطباء...' : 'Loading HCPs...')
                        : (lang === 'ar' ? 'اختر طبيباً...' : 'Select HCP...')}
                    </option>
                    {hcps.map((h) => (
                      <option key={h.id} value={h.id}>
                        {h.full_name || h.name}{h.territory_name ? ` (${h.territory_name})` : ''}
                      </option>
                    ))}
                  </select>
                  <input
                    type="date"
                    min={isCreate ? today : undefined}
                    style={inputStyle}
                    value={stop.plannedDate}
                    onChange={(e) =>
                      setStops((prev) => prev.map((s) => (s.id === stop.id ? { ...s, plannedDate: e.target.value } : s)))
                    }
                  />
                  <input
                    type="time"
                    style={inputStyle}
                    value={stop.plannedTime}
                    onChange={(e) =>
                      setStops((prev) => prev.map((s) => (s.id === stop.id ? { ...s, plannedTime: e.target.value } : s)))
                    }
                  />
                  <input
                    style={inputStyle}
                    placeholder={lang === 'ar' ? 'الهدف' : 'Objective'}
                    value={stop.objective}
                    onChange={(e) =>
                      setStops((prev) => prev.map((s) => (s.id === stop.id ? { ...s, objective: e.target.value } : s)))
                    }
                  />
                  {stops.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setStops((prev) => prev.filter((s) => s.id !== stop.id))}
                      aria-label="Remove stop"
                      style={{ background: 'transparent', border: 'none', color: '#dc2626', cursor: 'pointer', padding: '4px' }}
                    >
                      <Trash2 size={15} />
                    </button>
                  )}
                </div>
              ))}
          </div>

        <label style={labelStyle}>
          {lang === 'ar' ? 'ملاحظات' : 'Notes'}
          <textarea
            name="notes"
            data-testid="visit-plan-notes-input"
            style={{ ...inputStyle, minHeight: '56px', resize: 'vertical' }}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </label>
      </div>
    </StandardModal>
  )
}
