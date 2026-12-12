import { useState, useEffect } from 'react'
import { Send, Copy, Check, Clock, AlertCircle } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { ocrApi, type TelegramLinkTokenResponse } from '@/lib/ocr/ocr-service'
import { useT } from '@/lib/i18n'

interface TelegramLinkModalProps {
  isOpen: boolean
  onClose: () => void
}

export function TelegramLinkModal({ isOpen, onClose }: TelegramLinkModalProps) {
  const { lang } = useT()
  const [loading, setLoading] = useState(false)
  const [linkData, setLinkData] = useState<TelegramLinkTokenResponse | null>(null)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const fetchToken = async () => {
    setLoading(true)
    setError(null)
    setCopied(false)
    try {
      const res = await ocrApi.generateTelegramLinkToken()
      setLinkData(res)
    } catch (err: any) {
      setError(err.message || 'Failed to generate linking token.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (isOpen) {
      fetchToken()
    } else {
      setLinkData(null)
      setError(null)
    }
  }, [isOpen])

  const handleCopy = () => {
    if (linkData?.linking_token) {
      navigator.clipboard.writeText(`/link ${linkData.linking_token}`)
      setCopied(true)
      setTimeout(() => setCopied(false), 3000)
    }
  }

  if (!isOpen) return null

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={lang === 'ar' ? 'ربط حساب تيليجرام' : 'Link Telegram Bot'}
      kicker="OCR Bot Integration"
      size="sm"
      footer={
        <Button variant="secondary" type="button" onClick={onClose}>
          {lang === 'ar' ? 'إغلاق' : 'Close'}
        </Button>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {/* Info */}
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: '12px',
              padding: '14px',
              background: 'rgba(59,130,246,0.08)',
              border: '1px solid rgba(59,130,246,0.25)',
              borderRadius: '10px',
            }}
          >
            <Send size={18} style={{ color: '#3b82f6', flexShrink: 0, marginTop: '1px' }} />
            <div>
              <p style={{ margin: 0, fontWeight: 600, fontSize: '13px', color: 'var(--heading-text)' }}>
                {lang === 'ar' ? 'بوت Navigen OCR الرسمي' : 'Official Navigen OCR Bot'}
              </p>
              <p style={{ margin: '4px 0 0', fontSize: '12px', color: 'var(--muted-text)', lineHeight: 1.5 }}>
                {lang === 'ar'
                  ? 'اربط حسابك لإرسال صور ومستندات الفواتير مباشرة من تطبيق تيليجرام وسيتم استخراج بياناتها آليًا.'
                  : 'Link your account to submit invoice photos and PDFs directly from Telegram for instant OCR intake.'}
              </p>
            </div>
          </div>

          {/* State: error / loading / token */}
          {error ? (
            <div
              style={{
                padding: '12px 14px',
                background: 'rgba(239,68,68,0.08)',
                border: '1px solid var(--rose-text, #ef4444)',
                borderRadius: '10px',
                color: 'var(--rose-text, #ef4444)',
                fontSize: '13px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <AlertCircle size={16} />
              {error}
            </div>
          ) : loading ? (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--muted-text)', fontSize: '13px' }}>
              <Clock size={22} style={{ display: 'block', margin: '0 auto 10px', animation: 'spin 2s linear infinite' }} />
              {lang === 'ar' ? 'جاري إنشاء رمز ربط آمن...' : 'Generating secure verification code...'}
            </div>
          ) : linkData ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              {/* Token display */}
              <div
                style={{
                  padding: '16px',
                  background: 'var(--surface)',
                  border: '1px solid var(--border-soft)',
                  borderRadius: '10px',
                  textAlign: 'center',
                }}
              >
                <span style={{ fontSize: '11px', color: 'var(--muted-text)', textTransform: 'uppercase', display: 'block', marginBottom: '8px' }}>
                  {lang === 'ar' ? 'أمر الربط المباشر (صالح لمدة 15 دقيقة)' : 'Command to Send (Expires in 15 mins)'}
                </span>
                <code
                  style={{
                    fontSize: '18px',
                    fontFamily: 'monospace',
                    fontWeight: 700,
                    color: 'var(--heading-text)',
                    letterSpacing: '0.08em',
                    display: 'block',
                    marginBottom: '12px',
                    wordBreak: 'break-all',
                  }}
                >
                  /link {linkData.linking_token}
                </code>
                <Button variant="secondary" onClick={handleCopy}>
                  {copied ? <Check size={14} style={{ color: 'var(--emerald, #10b981)' }} data-icon="inline-start" /> : <Copy size={14} data-icon="inline-start" />}
                  {copied ? (lang === 'ar' ? 'تم النسخ!' : 'Copied!') : (lang === 'ar' ? 'نسخ الأمر' : 'Copy Command')}
                </Button>
              </div>

              {/* Steps */}
              <div
                style={{
                  borderTop: '1px solid var(--border-soft)',
                  paddingTop: '12px',
                  fontSize: '12px',
                  color: 'var(--muted-text)',
                }}
              >
                <p style={{ fontWeight: 600, color: 'var(--heading-text)', margin: '0 0 8px' }}>
                  {lang === 'ar' ? 'خطوات التفعيل:' : 'Steps to Activate:'}
                </p>
                <ol style={{ margin: 0, paddingInlineStart: '18px', lineHeight: 1.7 }}>
                  <li>
                    {lang === 'ar'
                      ? `افتح تطبيق تيليجرام وابحث عن البوت: @${linkData.bot_username || 'NavigenInvoiceBot'}`
                      : `Open Telegram and find: @${linkData.bot_username || 'NavigenInvoiceBot'}`}
                  </li>
                  <li>
                    {lang === 'ar'
                      ? 'أرسل الأمر المنسوخ أعلاه للتحقق من هويتك.'
                      : 'Send the copied command above to verify your identity.'}
                  </li>
                  <li>
                    {lang === 'ar'
                      ? 'بعد استلام رسالة التأكيد، أرسل صور أو ملفات الفواتير مباشرة للبوت.'
                      : 'After confirmation, send invoice photos or PDFs directly to the bot.'}
                  </li>
                </ol>
              </div>
            </div>
          ) : null}
      </div>
    </StandardModal>
  )
}
