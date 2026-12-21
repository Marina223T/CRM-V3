'use client'

import { useState } from 'react'
import { Mail, MapPin, Moon, Phone, Save, Shield, Sun, User as UserIcon } from 'lucide-react'
import { Avatar } from '@/ui/design-system/components/Avatar'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { useAuth, type UserRole } from '@/lib/auth'
import * as authService from '@/lib/auth/auth-service'
import { useT } from '@/lib/i18n'

export interface ProfilePageProps {
  userName?: string
  userEmail?: string
  dark: boolean
  onToggleDark: () => void
  onAction: (msg: string) => void
}

function getRoleDisplayLabel(role: UserRole | string, isAr: boolean): string {
  const labels: Record<string, { en: string; ar: string }> = {
    admin: { en: 'Administrator', ar: 'مسؤول النظام' },
    business_unit_manager: { en: 'Business Unit Manager', ar: 'مدير وحدة الأعمال' },
    first_line_manager: { en: 'First Line Manager', ar: 'مشرف خط أول' },
    marketing_manager: { en: 'Marketing Manager', ar: 'مدير التسويق' },
    rep: { en: 'Medical Representative', ar: 'مندوب دعاية طبية' },
  }
  const entry = labels[role]
  return entry ? (isAr ? entry.ar : entry.en) : role
}

export default function ProfilePage({
  userName = 'User',
  userEmail = '',
  dark,
  onToggleDark,
  onAction,
}: ProfilePageProps) {
  const { t, lang } = useT()
  const isAr = lang === 'ar'
  const { user, role, refreshUser } = useAuth()

  const displayName = user?.name || userName
  const displayEmail = user?.email || userEmail
  const effectiveRole = user?.role || role || 'rep'
  const roleLabel = getRoleDisplayLabel(effectiveRole, isAr)

  const [fullNameDraft, setFullNameDraft] = useState<string | null>(null)
  const [phoneDraft, setPhoneDraft] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const fullNameInput = fullNameDraft ?? displayName
  const phoneInput = phoneDraft ?? (user?.phone || '')

  const initials =
    displayName
      .split(' ')
      .filter(Boolean)
      .map((part) => part[0])
      .join('')
      .slice(0, 2)
      .toUpperCase() || 'U'

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault()
    if (saving) return
    const trimmedName = fullNameInput.trim()
    if (trimmedName.length < 2) {
      setSaveError(isAr ? 'الاسم الكامل يجب أن يكون حرفين على الأقل.' : 'Full name must be at least 2 characters.')
      return
    }

    setSaving(true)
    setSaveError(null)
    try {
      await authService.updateOwnProfile({
        full_name: trimmedName,
        phone: phoneInput.trim() || null,
      })
      await refreshUser()
      setFullNameDraft(null)
      setPhoneDraft(null)
      onAction(isAr ? 'تم حفظ بيانات الملف الشخصي بنجاح' : 'Profile updated successfully')
    } catch (err: unknown) {
      setSaveError(err instanceof Error ? err.message : isAr ? 'تعذر حفظ التعديلات' : 'Failed to update profile')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <UserIcon /> {roleLabel.toUpperCase()}
          </span>
          <h1>{t('profile.title')}</h1>
          <p className="story">{t('profile.story')}</p>
        </div>
      </div>

      <div style={{ marginTop: '36px', display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '680px' }}>
        {/* User Identity & Organizational Context Card */}
        <div className="panel" style={{ display: 'flex', alignItems: 'center', gap: '20px', flexWrap: 'wrap' }}>
          <Avatar initials={initials} size="lg" />
          <div style={{ flex: 1, minWidth: '220px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: 0 }}>{displayName}</h2>
              <StatusPill status={user?.status === 'active' || !user ? 'Active' : 'Inactive'} />
            </div>
            <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block', marginTop: '4px' }}>
              {displayEmail}
            </span>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginTop: '10px' }}>
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '5px',
                  padding: '3px 10px',
                  borderRadius: '999px',
                  background: 'var(--ocean-bg, rgba(37, 99, 235, 0.1))',
                  color: 'var(--ocean, #2563eb)',
                  fontSize: '12px',
                  fontWeight: 700,
                }}
              >
                <Shield size={12} />
                {roleLabel}
              </span>
              {user?.region && (
                <span
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    padding: '3px 10px',
                    borderRadius: '999px',
                    background: 'var(--surface-raised, #f1f5f9)',
                    color: 'var(--text-secondary, #334155)',
                    fontSize: '12px',
                    fontWeight: 600,
                  }}
                >
                  <MapPin size={12} />
                  {user.region}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Editable Personal Details & Read-Only Org Fields */}
        <form onSubmit={handleSaveProfile} className="panel" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div>
            <h3 style={{ fontSize: '16px', color: 'var(--heading-text)', margin: '0 0 4px' }}>
              {isAr ? 'البيانات الشخصية والتنظيمية' : 'Personal & Organizational Details'}
            </h3>
            <p style={{ margin: 0, fontSize: '12.5px', color: 'var(--muted-text)' }}>
              {isAr
                ? 'يمكنك تحديث الاسم ورقم الهاتف. البريد الإلكتروني والدور الوظيفي يتم إدارتها بواسطة مسؤول النظام.'
                : 'You can update your display name and phone number. Work email and role are managed by your Administrator.'}
            </p>
          </div>

          <div className="form-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px' }}>
            <label htmlFor="profile-full-name">
              {isAr ? 'الاسم الكامل' : 'Full Name'}
              <input
                id="profile-full-name"
                type="text"
                value={fullNameInput}
                onChange={(e) => setFullNameDraft(e.target.value)}
                disabled={saving}
                required
                minLength={2}
              />
            </label>

            <label htmlFor="profile-phone">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <Phone size={13} />
                {isAr ? 'رقم الهاتف' : 'Phone Number'}
              </span>
              <input
                id="profile-phone"
                type="tel"
                value={phoneInput}
                onChange={(e) => setPhoneDraft(e.target.value)}
                disabled={saving}
                placeholder="+20 100 000 0000"
              />
            </label>

            <label htmlFor="profile-work-email">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <Mail size={13} />
                {isAr ? 'البريد الإلكتروني للعمل' : 'Work Email'}
              </span>
              <input id="profile-work-email" type="email" value={displayEmail} disabled readOnly />
            </label>

            <label htmlFor="profile-role">
              {isAr ? 'الدور الوظيفي' : 'Role'}
              <input id="profile-role" type="text" value={roleLabel} disabled readOnly />
            </label>

            {user?.region && (
              <label htmlFor="profile-region">
                {isAr ? 'الإقليم' : 'Region'}
                <input id="profile-region" type="text" value={user.region} disabled readOnly />
              </label>
            )}
          </div>

          {saveError && <FieldError message={saveError} />}

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button variant="primary" type="submit" loading={saving} disabled={saving}>
              <Save size={15} data-icon="inline-start" />
              {isAr ? 'حفظ التغييرات' : 'Save Changes'}
            </Button>
          </div>
        </form>

        {/* Dark Mode Toggle Card */}
        <div className="panel" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
          <div>
            <h3 style={{ fontSize: '16px', color: 'var(--heading-text)', margin: '0 0 4px' }}>
              {t('profile.themeTitle')}
            </h3>
            <span style={{ fontSize: '13px', color: 'var(--muted-text)' }}>
              {t('profile.currentlyUsing', { theme: dark ? t('header.darkMode') : t('header.lightMode') })}
            </span>
          </div>
          <Button variant="secondary" onClick={onToggleDark}>
            {dark ? <Sun data-icon="inline-start" /> : <Moon data-icon="inline-start" />}
            {t('profile.switchToTheme', { theme: dark ? t('profile.lightMode') : t('profile.darkMode') })}
          </Button>
        </div>
      </div>
    </section>
  )
}
