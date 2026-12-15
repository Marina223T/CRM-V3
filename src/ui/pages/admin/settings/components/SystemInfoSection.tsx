'use client'

import { useState } from 'react'
import { Info, Database, Cloud, Server, ShieldCheck, CheckCircle2, Mail } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { useT } from '@/lib/i18n'
import { showErrorToast, showSuccessToast } from '@/lib/feedback/mutation-feedback'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1'

function getCsrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {}
  const match = document.cookie.match(/(?:^|;\s*)navigen_csrf=([^;]+)/)
  return match ? { 'X-CSRF-Token': decodeURIComponent(match[1]) } : {}
}

export interface SystemInfoSectionProps {
  onAction?: (msg: string) => void
}

export function SystemInfoSection({ onAction }: SystemInfoSectionProps) {
  const { t, lang } = useT()
  const [testEmail, setTestEmail] = useState('')
  const [sendingTest, setSendingTest] = useState(false)
  const [testResult, setTestResult] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)

  const handleSendTestEmail = async () => {
    const target = testEmail.trim()
    if (!target) {
      setTestResult({ kind: 'error', text: lang === 'ar' ? 'يرجى إدخال البريد الإلكتروني' : 'Please enter a recipient email address.' })
      return
    }
    setSendingTest(true)
    setTestResult(null)
    try {
      const res = await fetch(`${API_BASE}/admin/email/test`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...getCsrfHeaders() },
        body: JSON.stringify({ to_email: target }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        const errMsg = typeof data?.detail === 'string' ? data.detail : `SMTP test failed (${res.status})`
        setTestResult({ kind: 'error', text: errMsg })
        return
      }
      const okMsg = `Sent via ${data.provider || 'smtp'} to ${data.recipient || target} (message_id: ${data.message_id || 'ok'})`
      setTestResult({ kind: 'success', text: okMsg })
      showSuccessToast(okMsg)
    } catch (err) {
      const msg = showErrorToast(err, 'Failed to send test email')
      setTestResult({ kind: 'error', text: msg })
    } finally {
      setSendingTest(false)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '22px' }}>
      {/* System Overview Card */}
      <div
        style={{
          padding: '22px',
          borderRadius: '16px',
          border: '1px solid var(--border-card, #e2e8f0)',
          background: 'var(--card-bg, #ffffff)',
          display: 'flex',
          flexDirection: 'column',
          gap: '16px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Server size={18} style={{ color: 'var(--sky, #0284c7)' }} />
          <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>
            {lang === 'ar' ? 'معلومات بيئة النظام والإصدار' : 'System Environment & Build Information'}
          </strong>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
            gap: '14px',
          }}
        >
          <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #f1f5f9)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'اسم المنظومة' : 'Application Name'}
            </span>
            <strong style={{ fontSize: '14px', color: 'var(--heading-text)', display: 'block', marginTop: '2px' }}>
              Navigen Distribution Suite
            </strong>
          </div>

          <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #f1f5f9)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'رقم الإصدار' : 'Version'}
            </span>
            <strong style={{ fontSize: '14px', color: 'var(--sky, #0284c7)', display: 'block', marginTop: '2px' }}>
              v2.4.0 (Enterprise Suite)
            </strong>
          </div>

          <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #f1f5f9)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'محرك التخزين النشط' : 'Storage Engine'}
            </span>
            <strong style={{ fontSize: '14px', color: 'var(--emerald, #10b981)', display: 'block', marginTop: '2px' }}>
              Backend API (PostgreSQL)
            </strong>
          </div>

          <div style={{ padding: '12px 14px', borderRadius: '12px', background: 'var(--surface-raised, #f8fafc)', border: '1px solid var(--border-subtle, #f1f5f9)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted-text)', display: 'block' }}>
              {lang === 'ar' ? 'الفترة المرجعية للنظام' : 'System Reference Period'}
            </span>
            <strong style={{ fontSize: '14px', color: 'var(--heading-text)', display: 'block', marginTop: '2px' }}>
              October 2026 (Q4 Cycle)
            </strong>
          </div>
        </div>
      </div>

      {/* Feature Capability Matrix: Live vs Future Backend */}
      <div
        style={{
          padding: '22px',
          borderRadius: '16px',
          border: '1px solid var(--border-card, #e2e8f0)',
          background: 'var(--card-bg, #ffffff)',
          display: 'flex',
          flexDirection: 'column',
          gap: '14px',
        }}
      >
        <div>
          <strong style={{ fontSize: '15px', color: 'var(--heading-text)', display: 'block' }}>
            {lang === 'ar' ? 'مصفوفة تكامل الإعدادات والقدرات' : 'Settings Capabilities Matrix'}
          </strong>
          <span style={{ fontSize: '12px', color: 'var(--muted-text)', marginTop: '2px', display: 'block' }}>
            {lang === 'ar'
              ? 'توضيح شفاف للتفضيلات الفعالة محلياً مقارنة بالإعدادات التي تتطلب خدمات سحابية خلفية'
              : 'Clear architectural boundary between live client-side preferences and future backend endpoints'}
          </span>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {[
            {
              title: lang === 'ar' ? 'لغة الواجهة وتخطيط RTL' : 'Language & RTL Layout',
              type: 'live',
              desc: lang === 'ar' ? 'يعمل بالكامل فورياً ويحفظ تفضيل المتصفح' : 'Fully functional in real-time; persists to client storage',
            },
            {
              title: lang === 'ar' ? 'السمة الداكنة والفاتحة' : 'Dark & Light Mode Themes',
              type: 'live',
              desc: lang === 'ar' ? 'يعمل بالكامل فورياً ويغير متغيرات CSS' : 'Fully functional in real-time; updates CSS tokens',
            },
            {
              title: lang === 'ar' ? 'تفضيلات فئات الإشعارات والكثافة' : 'Notification Categories & Density',
              type: 'live',
              desc: lang === 'ar' ? 'يعمل محلياً ويتحكم في فلاتر وتدفق الإشعارات' : 'Active in mock stores across active sessions',
            },
            {
              title: lang === 'ar' ? 'المزامنة السحابية المركزية مع قاعدة البيانات' : 'Central Database Sync & Replication',
              type: 'backend',
              desc: lang === 'ar' ? 'يتطلب ربط واجهات API وخوادم PostgreSQL/ERP في المراحل القادمة' : 'Planned for upcoming cloud backend and PostgreSQL service integration',
            },
            {
              title: lang === 'ar' ? 'إشعارات تيليجرام وخدمات البريد الفعلي' : 'Telegram Bot Webhooks & Push Services',
              type: 'backend',
              desc: lang === 'ar' ? 'يتطلب خادم وسيط ومفاتيح API لـ Telegram Bot و Push Gateway' : 'Requires external bot server and WebPush service credentials',
            },
          ].map((item, idx) => (
            <div
              key={idx}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '12px 14px',
                borderRadius: '10px',
                background: 'var(--surface-raised, #f8fafc)',
                border: '1px solid var(--border-subtle, #f1f5f9)',
                flexWrap: 'wrap',
                gap: '8px',
              }}
            >
              <div>
                <strong style={{ fontSize: '13px', color: 'var(--heading-text)' }}>{item.title}</strong>
                <span style={{ fontSize: '11.5px', color: 'var(--muted-text)', display: 'block', marginTop: '2px' }}>
                  {item.desc}
                </span>
              </div>

              <span
                style={{
                  padding: '3px 8px',
                  borderRadius: '6px',
                  fontSize: '11px',
                  fontWeight: 700,
                  background: item.type === 'live' ? 'rgba(16, 185, 129, 0.1)' : 'rgba(100, 116, 139, 0.1)',
                  color: item.type === 'live' ? 'var(--emerald, #10b981)' : 'var(--muted-text, #64748b)',
                }}
              >
                {item.type === 'live'
                  ? lang === 'ar' ? 'فعال في المتصفح' : 'Live Preference'
                  : lang === 'ar' ? 'يتطلب Backend قادم' : 'Backend Phase'}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* SMTP Email Verification Card */}
      <div
        style={{
          padding: '22px',
          borderRadius: '16px',
          border: '1px solid var(--border-card, #e2e8f0)',
          background: 'var(--card-bg, #ffffff)',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Mail size={18} style={{ color: 'var(--sky, #0284c7)' }} />
          <strong style={{ fontSize: '15px', color: 'var(--heading-text)' }}>
            {lang === 'ar' ? 'اختبار إعدادات البريد الإلكتروني (SMTP)' : 'SMTP Email Configuration Test'}
          </strong>
        </div>
        <span style={{ fontSize: '12.5px', color: 'var(--muted-text)' }}>
          {lang === 'ar'
            ? 'أرسل رسالة تجريبية للتحقق من إعدادات خادم البريد الإلكتروني.'
            : 'Send a live test email via POST /api/v1/admin/email/test to verify your SMTP credentials.'}
        </span>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            type="email"
            value={testEmail}
            onChange={(e) => setTestEmail(e.target.value)}
            placeholder="recipient@example.com"
            style={{
              flex: '1 1 260px',
              padding: '9px 12px',
              borderRadius: '8px',
              border: '1px solid var(--border-soft)',
              background: 'var(--surface-raised)',
              color: 'var(--heading-text)',
              fontSize: '13px',
            }}
          />
          <Button
            variant="primary"
            type="button"
            onClick={handleSendTestEmail}
            loading={sendingTest}
            disabled={sendingTest}
          >
            {lang === 'ar' ? 'إرسال بريد تجريبي' : 'Send Test Email'}
          </Button>
        </div>
        {testResult && (
          <div
            role={testResult.kind === 'error' ? 'alert' : 'status'}
            style={{
              padding: '10px 12px',
              borderRadius: '8px',
              fontSize: '12.5px',
              fontWeight: 600,
              background: testResult.kind === 'error' ? 'rgba(225, 29, 72, 0.08)' : 'rgba(16, 185, 129, 0.1)',
              color: testResult.kind === 'error' ? 'var(--rose, #e11d48)' : 'var(--emerald, #059669)',
            }}
          >
            {testResult.text}
          </div>
        )}
      </div>
    </div>
  )
}
