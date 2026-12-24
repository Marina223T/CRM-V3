'use client'

import { useState } from 'react'
import {
  Settings2,
  User,
  SunMoon,
  Languages,
  Bell,
  ShieldCheck,
  Server,
  Target,
  Boxes,
  ArrowLeft,
  ChevronRight,
  Sparkles,
  CalendarDays,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { useBackHandler } from '@/lib/useBackHandler'
import { AccountProfileSection } from './components/AccountProfileSection'
import { AppearanceSection } from './components/AppearanceSection'
import { LanguageRegionSection } from './components/LanguageRegionSection'
import { NotificationsPrefSection } from './components/NotificationsPrefSection'
import { SecurityAccessSection } from './components/SecurityAccessSection'
import { SystemInfoSection } from './components/SystemInfoSection'
import { VisitFrequencySection } from './components/VisitFrequencySection'
import { SampleQuotaSection } from './components/SampleQuotaSection'
import { RolePermissionsSection } from './components/RolePermissionsSection'
import { BusinessPlanSection } from './components/BusinessPlanSection'

export type SettingsSectionId =
  | 'account'
  | 'visit-frequency'
  | 'sample-quota'
  | 'business-plan'
  | 'role-permissions'
  | 'appearance'
  | 'language'
  | 'notifications'
  | 'security'
  | 'system'

export interface AdminSettingsPageProps {
  currentUserName?: string
  currentUserEmail?: string
  role?: 'admin' | 'rep'
  dark?: boolean
  onToggleDark?: () => void
  onAction?: (msg: string) => void
  initialSection?: SettingsSectionId | null
}

export default function AdminSettingsPage({
  currentUserName = 'Alex Morgan',
  currentUserEmail = 'alex.morgan@navigen.eg',
  role = 'admin',
  dark = false,
  onToggleDark,
  onAction,
  initialSection = null,
}: AdminSettingsPageProps) {
  const { t, lang } = useT()
  const [activeSection, setActiveSection] = useState<SettingsSectionId | null>(initialSection)

  useBackHandler(() => {
    if (activeSection) {
      setActiveSection(null)
      return true
    }
    return false
  })

  const settingCards: Array<{
    id: SettingsSectionId
    group: 'commercial' | 'preferences' | 'security'
    titleEn: string
    titleAr: string
    descEn: string
    descAr: string
    tagEn: string
    tagAr: string
    icon: any
    color: string
    bgColor: string
  }> = [
    // 1. Commercial & Field Operations
    {
      id: 'sample-quota',
      group: 'commercial',
      titleEn: 'Doctor Sample Quotas & Overrides',
      titleAr: 'حصص العينات والتجاوزات الطبية',
      descEn: 'Configure doctor tier sample quotas, compliance limits, and exception workflows.',
      descAr: 'تحديد حصص العينات بحسب تصنيف الأطباء، وحدود المطابقة وقواعد الاستثناءات.',
      tagEn: 'Commercial Policy',
      tagAr: 'سياسات التوزيع',
      icon: Boxes,
      color: '#10b981',
      bgColor: 'rgba(16, 185, 129, 0.12)',
    },
    {
      id: 'visit-frequency',
      group: 'commercial',
      titleEn: 'Visit Frequency & Targets',
      titleAr: 'تكرار وأهداف الزيارات الميدانية',
      descEn: 'Set representative visit cycles, territory coverage KPIs, and doctor tier schedules.',
      descAr: 'جدولة دورات زيارات المناديب، ومؤشرات التغطية الجغرافية والتخصصية.',
      tagEn: 'Field Operations',
      tagAr: 'العمليات الميدانية',
      icon: Target,
      color: '#2563eb',
      bgColor: 'rgba(37, 99, 235, 0.12)',
    },
    {
      id: 'business-plan',
      group: 'commercial',
      titleEn: 'Business Plan & Holidays',
      titleAr: 'خطة العمل والإجازات الرسمية',
      descEn: 'Configure working days, Daily Report deadline, timezone, and official holidays.',
      descAr: 'إعداد أيام العمل والموعد النهائي للتقرير اليومي والإجازات الرسمية.',
      tagEn: 'Daily Report Policy',
      tagAr: 'سياسة التقارير اليومية',
      icon: CalendarDays,
      color: '#0f766e',
      bgColor: 'rgba(13, 148, 136, 0.12)',
    },

    // 2. Personal Preferences & Localization
    {
      id: 'account',
      group: 'preferences',
      titleEn: 'Account & Profile',
      titleAr: 'الحساب والملف الشخصي',
      descEn: 'Manage personal administrator profile, verified contact email, and user role.',
      descAr: 'إدارة الملف الشخصي للمسؤول، والبريد الإلكتروني المعتمد، ومعلومات الصلاحية.',
      tagEn: 'Profile',
      tagAr: 'الملف الشخصي',
      icon: User,
      color: '#0284c7',
      bgColor: 'rgba(14, 165, 233, 0.12)',
    },
    {
      id: 'appearance',
      group: 'preferences',
      titleEn: 'Appearance & Themes',
      titleAr: 'المظهر والسمة البصرية',
      descEn: 'Toggle Light and Dark modes, contrast balance, and interface density.',
      descAr: 'التبديل بين الوضع الفاتح والداكن، وتعديل تباين النصوص وكثافة الواجهة.',
      tagEn: 'Visual Theme',
      tagAr: 'السمة البصرية',
      icon: SunMoon,
      color: '#8b5cf6',
      bgColor: 'rgba(139, 92, 246, 0.12)',
    },
    {
      id: 'language',
      group: 'preferences',
      titleEn: 'Language & Regional Localization',
      titleAr: 'اللغة والمنطقة والتنسيقات',
      descEn: 'Switch between English (LTR) and Arabic (RTL), currency formats, and calendar dates.',
      descAr: 'التبديل بين العربية والإنجليزية، وتنسيق العملة (جنيه مصري) وتواريخ التقويم.',
      tagEn: 'Bilingual / RTL',
      tagAr: 'ثنائي اللغة',
      icon: Languages,
      color: '#d97706',
      bgColor: 'rgba(217, 119, 6, 0.12)',
    },

    // 3. Platform Security & System
    {
      id: 'role-permissions',
      group: 'security',
      titleEn: 'Centralized Role & Manager Permissions',
      titleAr: 'الصلاحيات المركزية للأدوار والمديرين',
      descEn: 'Manage shared FLM/BUM permissions including Transfer Doctor and allowed pages.',
      descAr: 'إدارة الصلاحيات المشتركة لمديري الخط الأول والوحدات بما في ذلك نقل الأطباء.',
      tagEn: 'Unified FLM/BUM',
      tagAr: 'صلاحيات موحدة',
      icon: ShieldCheck,
      color: '#2563eb',
      bgColor: 'rgba(37, 99, 235, 0.12)',
    },
    {
      id: 'security',
      group: 'security',
      titleEn: 'Security & Access Control',
      titleAr: 'الأمان وإدارة الصلاحيات',
      descEn: 'Review authentication policies, password hashing rules, and RBAC permissions.',
      descAr: 'مراجعة أمان تسجيل الدخول، وسياسات التشفير وصلاحيات المستخدمين.',
      tagEn: 'Enterprise RBAC',
      tagAr: 'صلاحيات الدخول',
      icon: ShieldCheck,
      color: '#059669',
      bgColor: 'rgba(5, 150, 105, 0.12)',
    },
    {
      id: 'system',
      group: 'security',
      titleEn: 'System Telemetry & Database',
      titleAr: 'معلومات النظام وقاعدة البيانات',
      descEn: 'Inspect PostgreSQL engine health, API version runtime, and active services.',
      descAr: 'فحص اتصال قاعدة بيانات PostgreSQL، وبيئة تشغيل النظام والخدمات الفعالة.',
      tagEn: 'v2.0 Infrastructure',
      tagAr: 'البنية التحتية',
      icon: Server,
      color: '#64748b',
      bgColor: 'rgba(100, 116, 139, 0.14)',
    },
  ]

  const activeCard = settingCards.find((c) => c.id === activeSection)

  const groups = [
    {
      id: 'commercial',
      titleEn: 'Commercial Governance & Field Operations',
      titleAr: 'الحوكمة التجارية والعمليات الميدانية',
      descEn: 'Doctor sample allocation, compliance thresholds, and representative visit cycles.',
      descAr: 'تخصيص العينات الطبية، وحدود المطابقة ودورات زيارات المناديب.',
    },
    {
      id: 'preferences',
      titleEn: 'Personal Preferences & Localization',
      titleAr: 'التفضيلات الشخصية والواجهة',
      descEn: 'Account identity, visual theme appearance, and bilingual localization.',
      descAr: 'هوية الحساب، والمظهر البصري، وخيارات التوطين اللغوي.',
    },
    {
      id: 'security',
      titleEn: 'Platform Security & Infrastructure',
      titleAr: 'أمان المنصة والبنية التحتية',
      descEn: 'Enterprise access governance, database health, and technical telemetry.',
      descAr: 'حوكمة الصلاحيات المؤسسية، وسلامة قاعدة البيانات ومؤشرات النظام.',
    },
  ]

  return (
    <section className="content" style={{ paddingBottom: '60px' }}>
      {/* Intro Header */}
      <div className="page-intro" style={{ marginBottom: '24px' }}>
        <div>
          <span className="eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <Settings2 style={{ width: '14px', height: '14px' }} /> {t('admin.settings.eyebrow')}
          </span>
          <h1 style={{ fontSize: '28px', fontWeight: 800, margin: '6px 0 4px', color: 'var(--heading-text)' }}>
            {t('admin.settings.title')}
          </h1>
          <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted-text)', lineHeight: 1.45 }}>
            {t('admin.settings.story')}
          </p>
        </div>
      </div>

      {activeSection === null ? (
        /* Modern Settings Dashboard Grid */
        <div style={{ display: 'flex', flexDirection: 'column', gap: '32px' }}>
          {groups.map((group) => {
            const groupCards = settingCards.filter((c) => c.group === group.id)

            return (
              <div key={group.id} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ borderBottom: '1px solid var(--border-soft)', paddingBottom: '8px' }}>
                  <h2 style={{ fontSize: '16px', fontWeight: 700, margin: '0 0 4px', color: 'var(--heading-text)' }}>
                    {lang === 'ar' ? group.titleAr : group.titleEn}
                  </h2>
                  <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: 0 }}>
                    {lang === 'ar' ? group.descAr : group.descEn}
                  </p>
                </div>

                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
                    gap: '16px',
                  }}
                >
                  {groupCards.map((card) => {
                    const Icon = card.icon
                    const title = lang === 'ar' ? card.titleAr : card.titleEn
                    const desc = lang === 'ar' ? card.descAr : card.descEn
                    const tag = lang === 'ar' ? card.tagAr : card.tagEn

                    return (
                      <div
                        key={card.id}
                        className="panel"
                        onClick={() => setActiveSection(card.id)}
                        role="button"
                        tabIndex={0}
                        style={{
                          padding: '20px',
                          display: 'flex',
                          flexDirection: 'column',
                          justifyContent: 'space-between',
                          gap: '14px',
                          cursor: 'pointer',
                          transition: 'all 0.2s ease',
                          borderRadius: '16px',
                          position: 'relative',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
                          <div
                            style={{
                              width: '44px',
                              height: '44px',
                              borderRadius: '12px',
                              background: card.bgColor,
                              color: card.color,
                              display: 'grid',
                              placeItems: 'center',
                              flexShrink: 0,
                            }}
                          >
                            <Icon size={22} />
                          </div>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                              <h3 style={{ fontSize: '15px', fontWeight: 700, margin: 0, color: 'var(--heading-text)' }}>
                                {title}
                              </h3>
                              <ChevronRight size={16} style={{ color: 'var(--muted-text)' }} />
                            </div>
                            <p style={{ fontSize: '12px', color: 'var(--muted-text)', margin: '6px 0 0', lineHeight: 1.45 }}>
                              {desc}
                            </p>
                          </div>
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingTop: '10px', borderTop: '1px solid var(--border-soft)' }}>
                          <span
                            style={{
                              fontSize: '10px',
                              fontWeight: 700,
                              letterSpacing: '0.04em',
                              padding: '2px 8px',
                              borderRadius: '6px',
                              background: 'var(--surface-raised, rgba(0,0,0,0.06))',
                              color: 'var(--muted-text)',
                            }}
                          >
                            {tag}
                          </span>
                          <span style={{ fontSize: '12px', color: card.color, fontWeight: 600 }}>
                            {lang === 'ar' ? 'عرض الإعدادات ←' : 'Open settings →'}
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        /* Active Section View with Breadcrumb & Quick Switcher */
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          {/* Top Breadcrumb Navigation */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '12px',
              padding: '12px 16px',
              borderRadius: '12px',
              background: 'var(--surface)',
              border: '1px solid var(--border-soft)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
              <button
                type="button"
                onClick={() => setActiveSection(null)}
                style={{
                  background: 'none',
                  border: 'none',
                  color: 'var(--ocean, #2563eb)',
                  cursor: 'pointer',
                  padding: 0,
                  fontWeight: 600,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '4px',
                }}
              >
                <ArrowLeft size={14} style={{ transform: lang === 'ar' ? 'scaleX(-1)' : undefined }} />
                {lang === 'ar' ? 'مركز الإعدادات' : 'Settings Hub'}
              </button>
              <span style={{ color: 'var(--muted-text)' }}>/</span>
              <strong style={{ color: 'var(--heading-text)' }}>
                {activeCard ? (lang === 'ar' ? activeCard.titleAr : activeCard.titleEn) : activeSection}
              </strong>
            </div>

            <Button variant="secondary" onClick={() => setActiveSection(null)}>
              <ArrowLeft size={14} /> {lang === 'ar' ? 'العودة للمركز' : 'Back to Hub'}
            </Button>
          </div>

          {/* Render Active Section Component */}
          <div>
            {activeSection === 'account' && (
              <AccountProfileSection
                currentUserName={currentUserName}
                currentUserEmail={currentUserEmail}
                role={role}
                onAction={onAction}
              />
            )}

            {activeSection === 'visit-frequency' && (
              <VisitFrequencySection
                role={role}
                currentUserName={currentUserName}
                onAction={onAction}
              />
            )}

            {activeSection === 'sample-quota' && (
              <SampleQuotaSection />
            )}

            {activeSection === 'business-plan' && (
              <BusinessPlanSection onAction={onAction} />
            )}

            {activeSection === 'role-permissions' && (
              <RolePermissionsSection onAction={onAction} />
            )}

            {activeSection === 'appearance' && (
              <AppearanceSection
                dark={dark}
                onToggleDark={onToggleDark}
                onAction={onAction}
              />
            )}

            {activeSection === 'language' && (
              <LanguageRegionSection
                onAction={onAction}
              />
            )}

            {activeSection === 'security' && (
              <SecurityAccessSection
                currentUserName={currentUserName}
                role={role}
                onAction={onAction}
              />
            )}

            {activeSection === 'system' && (
              <SystemInfoSection
                onAction={onAction}
              />
            )}
          </div>
        </div>
      )}
    </section>
  )
}

