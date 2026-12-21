'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import {
  AlertTriangle,
  Check,
  Clock,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { FieldError } from '@/ui/design-system/components/FieldError'
import * as authService from '@/lib/auth/auth-service'
import { useT } from '@/lib/i18n'

type InviteViewState =
  | 'validating'
  | 'ready'
  | 'invalid'
  | 'revoked'
  | 'expired'
  | 'accepted'
  | 'network-error'
  | 'success'

function getPasswordStrength(pw: string) {
  let score = 0
  if (pw.length >= 8) score++
  if (/[a-zA-Z]/.test(pw) && /[0-9]/.test(pw)) score++
  if (/[^a-zA-Z0-9]/.test(pw)) score++
  if (pw.length >= 12) score++

  if (score <= 1) return { score, labelKey: 'invite.strengthWeak' as const, color: 'var(--rose, #d9798b)' }
  if (score === 2) return { score, labelKey: 'invite.strengthFair' as const, color: 'var(--amber-text, #d4a24c)' }
  if (score === 3) return { score, labelKey: 'invite.strengthGood' as const, color: 'var(--ocean, #3f6593)' }
  return { score, labelKey: 'invite.strengthStrong' as const, color: 'var(--story-em, #3e9a78)' }
}

function PasswordInput({
  id,
  value,
  onChange,
  disabled,
  placeholder,
  autoComplete,
}: {
  id: string
  value: string
  onChange: (v: string) => void
  disabled?: boolean
  placeholder?: string
  autoComplete?: string
}) {
  const [show, setShow] = useState(false)
  return (
    <div style={{ position: 'relative' }}>
      <input
        id={id}
        type={show ? 'text' : 'password'}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        placeholder={placeholder}
        autoComplete={autoComplete}
        required
        style={{ paddingInlineEnd: '40px' }}
      />
      <button
        type="button"
        tabIndex={-1}
        onClick={() => setShow((prev) => !prev)}
        style={{
          position: 'absolute',
          insetInlineEnd: '10px',
          top: '50%',
          transform: 'translateY(-50%)',
          background: 'none',
          border: 'none',
          cursor: 'pointer',
          color: 'var(--muted-text)',
          padding: '4px',
          display: 'flex',
        }}
        aria-label={show ? 'Hide password' : 'Show password'}
      >
        {show ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  )
}

function formatRoleLabel(role?: string | null): string {
  if (!role) return ''
  return role
    .split('_')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

export function InviteAcceptForm() {
  const { t } = useT()
  const router = useRouter()
  const searchParams = useSearchParams()
  const rawToken =
    searchParams.get('token') ||
    searchParams.get('invitation') ||
    searchParams.get('invite_token') ||
    ''

  const [viewState, setViewState] = useState<InviteViewState>(() =>
    rawToken.trim() ? 'validating' : 'invalid'
  )
  const [inviteInfo, setInviteInfo] = useState<authService.ValidateInvitationResult | null>(null)
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const submitLockRef = useRef(false)

  const runValidation = useCallback(async (tokenToCheck: string) => {
    try {
      const result = await authService.validateInvitation(tokenToCheck)
      setInviteInfo(result)
      if (result.valid) {
        if (result.full_name) {
          setFullName(result.full_name)
        }
        setViewState('ready')
      } else {
        setViewState(result.status === 'valid' ? 'ready' : result.status)
      }
    } catch (err: unknown) {
      setErrorMessage(err instanceof Error ? err.message : t('invite.networkErrorMessage'))
      setViewState('network-error')
    }
  }, [t])

  useEffect(() => {
    const trimmed = rawToken.trim()
    if (!trimmed) return
    let active = true
    authService
      .validateInvitation(trimmed)
      .then((result) => {
        if (!active) return
        setInviteInfo(result)
        if (result.valid) {
          if (result.full_name) {
            setFullName(result.full_name)
          }
          setViewState('ready')
        } else {
          setViewState(result.status === 'valid' ? 'ready' : result.status)
        }
      })
      .catch((err: unknown) => {
        if (!active) return
        setErrorMessage(err instanceof Error ? err.message : t('invite.networkErrorMessage'))
        setViewState('network-error')
      })
    return () => {
      active = false
    }
  }, [rawToken, t])

  const handleRetry = () => {
    const trimmed = rawToken.trim()
    if (!trimmed) {
      setViewState('invalid')
      return
    }
    setViewState('validating')
    setErrorMessage(null)
    void runValidation(trimmed)
  }

  const goToLogin = () => {
    router.push('/')
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitLockRef.current || submitting) return

    if (!rawToken.trim()) {
      setErrorMessage(t('invite.invalidMessage'))
      return
    }
    if (password.length < 8 || !/[a-zA-Z]/.test(password) || !/[0-9]/.test(password)) {
      setErrorMessage(t('invite.errorPasswordWeak'))
      return
    }
    if (password !== confirmPassword) {
      setErrorMessage(t('invite.errorPasswordMismatch'))
      return
    }

    submitLockRef.current = true
    setSubmitting(true)
    setErrorMessage(null)
    try {
      await authService.acceptInvitation(rawToken, password, fullName)
      setViewState('success')
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : t('invite.errorGeneric')
      const lower = msg.toLowerCase()
      if (lower.includes('expired')) {
        setViewState('expired')
      } else if (lower.includes('already been accepted')) {
        setViewState('accepted')
      } else if (lower.includes('invalid') || lower.includes('revoked')) {
        setViewState('invalid')
      } else {
        setErrorMessage(msg)
      }
    } finally {
      setSubmitting(false)
      submitLockRef.current = false
    }
  }

  const strength = password ? getPasswordStrength(password) : null

  if (viewState === 'validating') {
    return (
      <div style={{ textAlign: 'center', padding: '24px 0' }}>
        <div
          style={{
            width: '56px',
            height: '56px',
            borderRadius: '50%',
            background: 'var(--ocean-bg, rgba(63,101,147,0.1))',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            marginBottom: '16px',
          }}
        >
          <Loader2 size={24} className="animate-spin" style={{ color: 'var(--ocean, #3f6593)' }} />
        </div>
        <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: '0 0 8px' }}>
          {t('invite.validatingTitle')}
        </h2>
        <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: 0 }}>
          {t('invite.validatingSubtitle')}
        </p>
      </div>
    )
  }

  if (viewState === 'success') {
    return (
      <div style={{ textAlign: 'center', padding: '12px 0' }}>
        <div
          style={{
            width: '56px',
            height: '56px',
            borderRadius: '50%',
            background: 'var(--story-em-bg, rgba(62,154,120,0.12))',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            marginBottom: '14px',
          }}
        >
          <Check size={24} style={{ color: 'var(--story-em, #3e9a78)' }} />
        </div>
        <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: '0 0 8px' }}>
          {t('invite.successTitle')}
        </h2>
        <p style={{ fontSize: '14px', color: 'var(--secondary-text)', margin: '0 0 24px', lineHeight: 1.5 }}>
          {t('invite.successMessage')}
        </p>
        <Button variant="primary" className="full-button" onClick={goToLogin}>
          {t('invite.goToLogin')}
        </Button>
      </div>
    )
  }

  if (
    viewState === 'invalid' ||
    viewState === 'revoked' ||
    viewState === 'expired' ||
    viewState === 'accepted' ||
    viewState === 'network-error'
  ) {
    const isExpired = viewState === 'expired'
    const isAccepted = viewState === 'accepted'
    const isNetwork = viewState === 'network-error'

    const title = isExpired
      ? t('invite.expiredTitle')
      : isAccepted
        ? t('invite.acceptedTitle')
        : isNetwork
          ? t('invite.networkErrorTitle')
          : t('invite.invalidTitle')

    const message = isExpired
      ? t('invite.expiredMessage')
      : isAccepted
        ? t('invite.acceptedMessage')
        : isNetwork
          ? errorMessage || t('invite.networkErrorMessage')
          : t('invite.invalidMessage')

    const Icon = isExpired ? Clock : isAccepted ? ShieldCheck : AlertTriangle
    const iconBg = isAccepted
      ? 'var(--ocean-bg, rgba(63,101,147,0.1))'
      : 'rgba(217, 121, 139, 0.12)'
    const iconColor = isAccepted ? 'var(--ocean, #3f6593)' : 'var(--rose, #d9798b)'

    return (
      <div style={{ textAlign: 'center', padding: '12px 0' }}>
        <div
          style={{
            width: '56px',
            height: '56px',
            borderRadius: '50%',
            background: iconBg,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            marginBottom: '14px',
          }}
        >
          <Icon size={24} style={{ color: iconColor }} />
        </div>
        <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: '0 0 8px' }}>
          {title}
        </h2>
        <p style={{ fontSize: '14px', color: 'var(--secondary-text)', margin: '0 0 24px', lineHeight: 1.5 }}>
          {message}
        </p>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          {isNetwork && (
            <Button variant="primary" className="full-button" onClick={handleRetry}>
              <RefreshCw size={15} />
              {t('invite.retry')}
            </Button>
          )}
          <Button variant={isNetwork ? 'secondary' : 'primary'} className="full-button" onClick={goToLogin}>
            {isAccepted ? t('invite.goToLogin') : t('invite.backToLogin')}
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div>
      <div style={{ textAlign: 'center', marginBottom: '18px' }}>
        <div
          style={{
            width: '52px',
            height: '52px',
            borderRadius: '50%',
            background: 'var(--ocean-bg, rgba(63,101,147,0.1))',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            marginBottom: '12px',
          }}
        >
          <KeyRound size={22} style={{ color: 'var(--ocean, #3f6593)' }} />
        </div>
        <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: '0 0 6px' }}>
          {t('invite.title')}
        </h2>
        <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: 0, lineHeight: 1.45 }}>
          {t('invite.subtitle')}
        </p>
      </div>

      {(inviteInfo?.email_masked || inviteInfo?.role) && (
        <div
          style={{
            background: 'var(--input-bg, #f8fafc)',
            border: '1px solid var(--border-subtle, #e2e8f0)',
            borderRadius: '10px',
            padding: '10px 14px',
            marginBottom: '16px',
            fontSize: '12.5px',
            color: 'var(--secondary-text)',
            display: 'flex',
            flexDirection: 'column',
            gap: '4px',
          }}
        >
          {inviteInfo.email_masked && (
            <div style={{ fontWeight: 600, color: 'var(--heading-text)' }}>
              {inviteInfo.email_masked}
            </div>
          )}
          {inviteInfo.role && (
            <div>
              {t('invite.invitedAs')}: <strong>{formatRoleLabel(inviteInfo.role)}</strong>
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="form-grid" style={{ gridTemplateColumns: '1fr' }}>
        <label htmlFor="invite-full-name">
          {t('invite.fullNameLabel')}
          <input
            id="invite-full-name"
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            disabled={submitting}
            placeholder={t('invite.fullNamePlaceholder')}
          />
        </label>

        <label htmlFor="invite-password">
          {t('invite.passwordLabel')}
          <PasswordInput
            id="invite-password"
            value={password}
            onChange={setPassword}
            disabled={submitting}
            placeholder={t('invite.passwordPlaceholder')}
            autoComplete="new-password"
          />
          {strength && (
            <div style={{ marginTop: '6px' }}>
              <div style={{ display: 'flex', gap: '4px', marginBottom: '4px' }}>
                {[1, 2, 3, 4].map((i) => (
                  <div
                    key={i}
                    style={{
                      flex: 1,
                      height: '4px',
                      borderRadius: '2px',
                      background: i <= strength.score ? strength.color : 'var(--border-subtle)',
                      transition: 'background 0.2s',
                    }}
                  />
                ))}
              </div>
              <span style={{ fontSize: '11px', color: strength.color }}>{t(strength.labelKey)}</span>
            </div>
          )}
        </label>

        <label htmlFor="invite-confirm-password">
          {t('invite.confirmPasswordLabel')}
          <PasswordInput
            id="invite-confirm-password"
            value={confirmPassword}
            onChange={setConfirmPassword}
            disabled={submitting}
            placeholder={t('invite.confirmPasswordPlaceholder')}
            autoComplete="new-password"
          />
        </label>

        {errorMessage && <FieldError message={errorMessage} />}

        <Button
          variant="primary"
          className="full-button"
          type="submit"
          loading={submitting}
          disabled={submitting || !password || !confirmPassword}
        >
          {t('invite.submitButton')}
        </Button>

        <button
          type="button"
          onClick={goToLogin}
          disabled={submitting}
          style={{
            background: 'none',
            border: 'none',
            color: 'var(--ocean, #3f6593)',
            fontSize: '13px',
            fontWeight: 500,
            cursor: 'pointer',
            padding: '4px 0',
            textAlign: 'center',
          }}
        >
          {t('invite.backToLogin')}
        </button>
      </form>
    </div>
  )
}
