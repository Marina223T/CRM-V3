import { useEffect, useState } from 'react'
import { Calendar, CheckCircle2, Clock, MapPin, Package, Stethoscope, User, Users, Camera, CalendarClock, XCircle, AlertTriangle } from 'lucide-react'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useT } from '@/lib/i18n'
import { formatProductName } from '@/lib/format'
import { getVisitImage } from '@/lib/storage/visitImageDb'
import { visitService } from '@/lib/visits/visit-service'
import { emitDataChanged } from '@/lib/feedback/mutation-feedback'
import { canMarkNotVisited, canRescheduleVisit } from '../visit-lifecycle-helpers'
import type { UserRole } from '@/lib/auth/types'
import type { VisitRecord } from '../types'

export interface VisitDetailDrawerProps {
  isOpen: boolean
  onClose: () => void
  visit: VisitRecord | null
  currentUserName?: string
  currentUserId?: string
  role?: UserRole | string
  onAction?: (msg: string) => void
}

export function VisitDetailDrawer({
  isOpen,
  onClose,
  visit,
  currentUserId,
  role = 'admin',
  onAction,
}: VisitDetailDrawerProps) {
  const { t, lang } = useT()
  const isAr = lang === 'ar'
  const [loadedImageUrl, setLoadedImageUrl] = useState<string | null>(null)
  const [imageLoadError, setImageLoadError] = useState<string | null>(null)

  const [activeAction, setActiveAction] = useState<'none' | 'not_visited' | 'reschedule'>('none')
  const [notVisitedReason, setNotVisitedReason] = useState('')
  const [rescheduleDate, setRescheduleDate] = useState('')
  const [rescheduleReason, setRescheduleReason] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  useEffect(() => {
    void Promise.resolve().then(() => {
      setActiveAction('none')
      setNotVisitedReason('')
      setRescheduleDate('')
      setRescheduleReason('')
      setActionError(null)
    })
  }, [visit?.id, isOpen])

  useEffect(() => {
    let active = true
    setLoadedImageUrl(visit?.presentationImage || null)
    setImageLoadError(null)

    if (!visit?.presentationImage && visit?.presentationImageId) {
      getVisitImage(visit.presentationImageId)
        .then((url) => {
          if (active) setLoadedImageUrl(url)
        })
        .catch((err) => {
          if (active) setImageLoadError((err as Error).message)
        })
    }
    return () => {
      active = false
    }
  }, [visit?.id, visit?.presentationImage, visit?.presentationImageId])

  if (!isOpen || !visit) return null

  const clientName = lang === 'ar' ? (visit.clientName_ar || visit.clientName) : visit.clientName
  const repName = lang === 'ar' ? (visit.repName_ar || visit.repName) : visit.repName
  const date = lang === 'ar' ? (visit.date_ar || visit.date) : visit.date

  return (
    <StandardModal
      isOpen={isOpen}
      title={clientName}
      kicker={t('visits.detail.kicker', { id: visit.id })}
      onClose={onClose}
      size="md"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        {/* Verification & Status Banner */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderRadius: '14px',
            background: 'var(--blue-tint)',
            border: '1px solid var(--border-subtle)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <MapPin style={{ width: '16px', height: '16px', color: 'var(--ocean)' }} />
            <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--ocean)' }}>
              {visit.gpsVerified ? t('visits.detail.gpsVerified') : t('visits.detail.standardLog')}
            </span>
          </div>
          <StatusPill status={visit.status} />
        </div>

        {/* Date, Time & Rep Meta */}
        <div className="panel" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Clock style={{ width: '16px', height: '16px', color: 'var(--muted-text)' }} />
            <span style={{ fontSize: '13px', color: 'var(--card-text)' }}>
              <strong>{t('visits.detail.dateTime')}</strong> {date} at {visit.time}
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <User style={{ width: '16px', height: '16px', color: 'var(--muted-text)' }} />
            <span style={{ fontSize: '13px', color: 'var(--card-text)' }}>
              <strong>{t('visits.detail.representative')}</strong> {repName}
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Stethoscope style={{ width: '16px', height: '16px', color: 'var(--muted-text)' }} />
            <span style={{ fontSize: '13px', color: 'var(--card-text)' }}>
              <strong>{t('visits.detail.doctorClinic')}</strong> {clientName}
            </span>
          </div>
        </div>

        {/* Admin Cap Override Marker */}
        {(visit.capOverrideReason || visit.capOverrideAt) && (
          <div
            className="panel"
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: '6px',
              border: '1.5px solid rgba(217, 119, 6, 0.35)',
              background: 'rgba(245, 158, 11, 0.08)',
              padding: '12px 14px',
              borderRadius: '12px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <span
                style={{
                  padding: '2px 8px',
                  borderRadius: '999px',
                  fontSize: '11px',
                  fontWeight: 700,
                  background: 'rgba(217, 119, 6, 0.16)',
                  color: '#b45309',
                  border: '1px solid rgba(217, 119, 6, 0.4)',
                }}
              >
                {isAr ? 'تجاوز حد الزيارات (Cap Override)' : 'Cap Override'}
              </span>
              <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                {visit.capOverrideByName
                  ? (isAr ? `بواسطة: ${visit.capOverrideByName}` : `Allowed by ${visit.capOverrideByName}`)
                  : (isAr ? 'بواسطة: المسؤول' : 'Allowed by Administrator')}
                {visit.capOverrideAt ? ` · ${new Date(visit.capOverrideAt).toLocaleString()}` : ''}
              </span>
            </div>
            {visit.capOverrideReason && (
              <div style={{ fontSize: '12.5px', color: 'var(--card-text)' }}>
                <strong>{isAr ? 'السبب:' : 'Reason:'}</strong> {visit.capOverrideReason}
              </div>
            )}
          </div>
        )}

        {/* Double Visit Details */}
        {visit.isDoubleVisit && (
          <div
            className="panel"
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
              border: '1.5px solid rgba(2, 132, 199, 0.25)',
              background: 'rgba(2, 132, 199, 0.04)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Users style={{ width: '16px', height: '16px', color: 'var(--ocean)' }} />
                <span className="eyebrow" style={{ color: 'var(--ocean)', fontWeight: 700 }}>
                  {lang === 'ar' ? 'زيارة مشتركة (DOUBLE VISIT)' : 'DOUBLE VISIT (JOINT VISIT)'}
                </span>
              </div>
              <span
                style={{
                  padding: '2px 8px',
                  borderRadius: '12px',
                  fontSize: '11px',
                  fontWeight: 700,
                  background:
                    visit.jointVisitStatus === 'Accepted'
                      ? 'rgba(22, 163, 74, 0.15)'
                      : visit.jointVisitStatus === 'Rejected'
                      ? 'rgba(239, 68, 68, 0.15)'
                      : 'rgba(245, 158, 11, 0.15)',
                  color:
                    visit.jointVisitStatus === 'Accepted'
                      ? '#16a34a'
                      : visit.jointVisitStatus === 'Rejected'
                      ? '#ef4444'
                      : '#d97706',
                }}
              >
                {visit.jointVisitStatus === 'Accepted'
                  ? (lang === 'ar' ? 'مقبولة / مؤكدة' : 'Confirmed / Accepted')
                  : visit.jointVisitStatus === 'Rejected'
                  ? (lang === 'ar' ? 'مرفوضة' : 'Rejected')
                  : (lang === 'ar' ? 'قيد الانتظار' : 'Pending Response')}
              </span>
            </div>

            <div style={{ fontSize: '12.5px', color: 'var(--card-text)', lineHeight: 1.5 }}>
              <div>
                <strong>{lang === 'ar' ? 'المندوب الأساسي: ' : 'Primary Representative: '}</strong>
                {repName}
              </div>
              <div>
                <strong>{lang === 'ar' ? 'المشارك في الزيارة: ' : 'Joint Participant: '}</strong>
                {visit.jointRepName}
              </div>
            </div>

            {currentUserId &&
              visit.jointRepId === currentUserId &&
              (!visit.jointVisitStatus || visit.jointVisitStatus === 'Pending') &&
              visit.status !== 'Cancelled' && (
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '4px' }}>
                  <Button
                    variant="primary"
                    disabled={actionBusy}
                    onClick={async () => {
                      setActionBusy(true)
                      setActionError(null)
                      try {
                        await visitService.respondJointVisit(visit.id, 'Accepted')
                        emitDataChanged('visits', 'notifications', 'dashboard')
                        onAction?.(isAr ? 'تم قبول الزيارة المزدوجة' : 'Double Visit approved')
                        onClose()
                      } catch (err: unknown) {
                        setActionError(err instanceof Error ? err.message : 'Failed to approve')
                      } finally {
                        setActionBusy(false)
                      }
                    }}
                  >
                    {isAr ? 'موافقة على الزيارة' : 'Approve'}
                  </Button>
                  <Button
                    variant="secondary"
                    disabled={actionBusy}
                    onClick={async () => {
                      setActionBusy(true)
                      setActionError(null)
                      try {
                        await visitService.respondJointVisit(visit.id, 'Rejected')
                        emitDataChanged('visits', 'notifications', 'dashboard')
                        onAction?.(isAr ? 'تم رفض الزيارة المزدوجة' : 'Double Visit rejected')
                        onClose()
                      } catch (err: unknown) {
                        setActionError(err instanceof Error ? err.message : 'Failed to reject')
                      } finally {
                        setActionBusy(false)
                      }
                    }}
                  >
                    {isAr ? 'رفض' : 'Reject'}
                  </Button>
                </div>
              )}
          </div>
        )}

        {/* Products & Samples */}
        <div className="panel">
          <span className="eyebrow" style={{ display: 'block', marginBottom: '8px' }}>
            {t('visits.detail.productsEyebrow')}
          </span>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '14px' }}>
            {visit.productsPresented.map((product) => (
              <span
                key={product}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '6px 12px',
                  borderRadius: '99px',
                  background: 'var(--paper)',
                  border: '1px solid var(--border-subtle)',
                  fontSize: '12px',
                  fontWeight: 600,
                  color: 'var(--card-text)',
                }}
              >
                <Package style={{ width: '14px', height: '14px', color: 'var(--ocean)' }} />
                {formatProductName(product, lang)}
              </span>
            ))}
          </div>
          <div style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
            <strong>{t('visits.detail.samplesDelivered')}</strong> {t('visits.detail.unitsTransferred', { qty: visit.samplesQuantity })}
          </div>
        </div>

        {/* Physician Reaction */}
        <div className="panel">
          <span className="eyebrow" style={{ display: 'block', marginBottom: '8px' }}>
            {t('visits.detail.reactionEyebrow')}
          </span>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <span style={{ fontSize: '24px' }} role="img" aria-label="Reaction">
              {visit.reactionEmoji}
            </span>
            <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--heading-text)' }}>
              {visit.reactionLabel}
            </span>
          </div>
        </div>

        {/* Field Notes */}
        <div className="panel">
          <span className="eyebrow" style={{ display: 'block', marginBottom: '8px' }}>
            {t('visits.detail.notesEyebrow')}
          </span>
          <p style={{ fontSize: '13px', lineHeight: 1.6, color: 'var(--card-text)', margin: 0 }}>
            {visit.notes}
          </p>
        </div>

        {/* Doctor Presentation Image */}
        {(loadedImageUrl || visit.presentationImageId || imageLoadError) && (
          <div className="panel">
            <span className="eyebrow" style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '8px' }}>
              <Camera size={14} color="var(--ocean)" />
              {lang === 'ar' ? 'صورة العرض التقديمي المرفقة' : 'Doctor Presentation Photo'}
            </span>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {loadedImageUrl ? (
                <>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={loadedImageUrl}
                    alt={visit.presentationImageName || 'Doctor presentation'}
                    style={{
                      width: '100%',
                      maxHeight: '220px',
                      objectFit: 'cover',
                      borderRadius: '8px',
                      border: '1px solid var(--border-soft)',
                    }}
                  />
                </>
              ) : imageLoadError ? (
                <span style={{ fontSize: '12px', color: 'var(--rose-text, #ef4444)' }}>
                  {lang === 'ar' ? `تعذر تحميل الصورة: ${imageLoadError}` : `Failed to load image: ${imageLoadError}`}
                </span>
              ) : (
                <span style={{ fontSize: '12px', color: 'var(--muted-text)' }}>
                  {lang === 'ar' ? 'جارٍ تحميل الصورة من التخزين المحلي...' : 'Loading presentation image...'}
                </span>
              )}
              <span style={{ fontSize: '11px', color: 'var(--muted-text)' }}>
                {visit.presentationImageName || 'presentation-photo.jpg'}
              </span>
            </div>
          </div>
        )}

        {/* Next Scheduled Visit */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '12px',
            padding: '14px 18px',
            borderRadius: '16px',
            background: 'var(--paper)',
            border: '1px solid var(--border-subtle)',
          }}
        >
          <Calendar style={{ width: '20px', height: '20px', color: 'var(--ocean)' }} />
          <div>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700, display: 'block' }}>
              {t('visits.detail.nextFollowUp')}
            </span>
            <strong style={{ fontSize: '14px', color: 'var(--heading-text)' }}>
              {visit.nextVisitDate}
            </strong>
          </div>
          <CheckCircle2 style={{ marginInlineStart: 'auto', width: '18px', height: '18px', color: 'var(--green-text)' }} />
        </div>

        {/* Lifecycle Metadata (Not Visited / Rescheduled) */}
        {(visit.notVisitedReason || visit.rescheduleReason) && (
          <div className="panel" style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '12.5px' }}>
            {visit.notVisitedReason && (
              <div style={{ color: '#b91c1c' }}>
                <strong>{isAr ? 'سبب عدم الزيارة: ' : 'Not Visited Reason: '}</strong>
                {visit.notVisitedReason}
              </div>
            )}
            {visit.rescheduleReason && (
              <div style={{ color: '#b45309' }}>
                <strong>{isAr ? 'سبب إعادة الجدولة: ' : 'Reschedule Reason: '}</strong>
                {visit.rescheduleReason}
                {visit.originalPlannedDate && (
                  <span style={{ color: 'var(--muted-text)', marginInlineStart: '8px' }}>
                    ({isAr ? 'الموعد الأصلي:' : 'Original:'} {visit.originalPlannedDate.slice(0, 10)})
                  </span>
                )}
              </div>
            )}
          </div>
        )}

        {/* Lifecycle Actions for Eligible Planned Visits */}
        {(canMarkNotVisited(visit, role, currentUserId) || canRescheduleVisit(visit, role, currentUserId)) && (
          <div className="panel" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {canMarkNotVisited(visit, role, currentUserId) && (
                <Button
                  variant={activeAction === 'not_visited' ? 'primary' : 'secondary'}
                  disabled={actionBusy}
                  onClick={() => {
                    setActionError(null)
                    setActiveAction(activeAction === 'not_visited' ? 'none' : 'not_visited')
                  }}
                >
                  <XCircle size={14} /> {isAr ? 'تسجيل لم تتم الزيارة' : 'Mark Not Visited'}
                </Button>
              )}
              {canRescheduleVisit(visit, role, currentUserId) && (
                <Button
                  variant={activeAction === 'reschedule' ? 'primary' : 'secondary'}
                  disabled={actionBusy}
                  onClick={() => {
                    setActionError(null)
                    setActiveAction(activeAction === 'reschedule' ? 'none' : 'reschedule')
                  }}
                >
                  <CalendarClock size={14} /> {isAr ? 'إعادة جدولة' : 'Reschedule'}
                </Button>
              )}
            </div>

            {actionError && (
              <div style={{ padding: '8px 10px', borderRadius: '8px', background: 'rgba(220,38,38,0.08)', color: '#b91c1c', fontSize: '12px', display: 'flex', gap: '6px', alignItems: 'center' }}>
                <AlertTriangle size={14} /> <span>{actionError}</span>
              </div>
            )}

            {activeAction === 'not_visited' && (
              <div style={{ display: 'grid', gap: '8px' }}>
                <label style={{ fontSize: '12px', fontWeight: 600 }}>
                  {isAr ? 'سبب عدم إتمام الزيارة (إلزامي)' : 'Reason for Not Visited (mandatory)'}
                </label>
                <textarea
                  rows={2}
                  value={notVisitedReason}
                  onChange={(e) => setNotVisitedReason(e.target.value)}
                  placeholder={isAr ? 'اكتب السبب...' : 'Explain why the planned visit did not occur...'}
                  style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)', fontSize: '13px' }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                  <Button variant="secondary" disabled={actionBusy} onClick={() => setActiveAction('none')}>
                    {isAr ? 'إلغاء' : 'Cancel'}
                  </Button>
                  <Button
                    variant="primary"
                    disabled={actionBusy || !notVisitedReason.trim()}
                    onClick={async () => {
                      setActionBusy(true)
                      setActionError(null)
                      try {
                        await visitService.markNotVisited(visit.apiId || visit.id, notVisitedReason.trim())
                        emitDataChanged('visits')
                        onAction?.(isAr ? 'تم تسجيل الزيارة كـ لم تتم' : 'Visit marked as Not Visited')
                        onClose()
                      } catch (err) {
                        setActionError(err instanceof Error ? err.message : 'Failed to mark Not Visited')
                      } finally {
                        setActionBusy(false)
                      }
                    }}
                  >
                    {isAr ? 'تأكيد' : 'Confirm Not Visited'}
                  </Button>
                </div>
              </div>
            )}

            {activeAction === 'reschedule' && (
              <div style={{ display: 'grid', gap: '8px' }}>
                <label style={{ fontSize: '12px', fontWeight: 600 }}>
                  {isAr ? 'التاريخ الجديد المخطط (إلزامي)' : 'New Planned Date (mandatory)'}
                </label>
                <input
                  type="date"
                  min={new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())}
                  value={rescheduleDate}
                  onChange={(e) => setRescheduleDate(e.target.value)}
                  style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)', fontSize: '13px' }}
                />
                <label style={{ fontSize: '12px', fontWeight: 600 }}>
                  {isAr ? 'سبب إعادة الجدولة (إلزامي)' : 'Reschedule Reason (mandatory)'}
                </label>
                <textarea
                  rows={2}
                  value={rescheduleReason}
                  onChange={(e) => setRescheduleReason(e.target.value)}
                  placeholder={isAr ? 'سبب تأجيل الموعد...' : 'Reason for rescheduling...'}
                  style={{ padding: '8px 10px', borderRadius: '8px', border: '1px solid var(--border-soft)', fontSize: '13px' }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                  <Button variant="secondary" disabled={actionBusy} onClick={() => setActiveAction('none')}>
                    {isAr ? 'إلغاء' : 'Cancel'}
                  </Button>
                  <Button
                    variant="primary"
                    disabled={actionBusy || !rescheduleDate || !rescheduleReason.trim()}
                    onClick={async () => {
                      setActionBusy(true)
                      setActionError(null)
                      try {
                        await visitService.rescheduleVisit(
                          visit.apiId || visit.id,
                          `${rescheduleDate}T09:00:00+02:00`,
                          rescheduleReason.trim(),
                        )
                        emitDataChanged('visits')
                        onAction?.(isAr ? 'تمت إعادة جدولة الزيارة' : 'Visit rescheduled')
                        onClose()
                      } catch (err) {
                        setActionError(err instanceof Error ? err.message : 'Failed to reschedule visit')
                      } finally {
                        setActionBusy(false)
                      }
                    }}
                  >
                    {isAr ? 'تأكيد الجدولة' : 'Confirm Reschedule'}
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </StandardModal>
  )
}
