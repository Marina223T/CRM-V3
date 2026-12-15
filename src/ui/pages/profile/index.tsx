import { useState } from 'react'
import { Moon, Send, Sun, User } from 'lucide-react'
import { Avatar } from '@/ui/design-system/components/Avatar'
import { Button } from '@/ui/design-system/components/Button'
import { StatusPill } from '@/ui/design-system/components/StatusPill'
import { TelegramLinkModal } from '@/ui/pages/invoices/components/TelegramLinkModal'
import { useT } from '@/lib/i18n'

export interface ProfilePageProps {
  userName?: string
  userEmail?: string
  dark: boolean
  onToggleDark: () => void
  onAction: (msg: string) => void
}

export default function ProfilePage({
  userName = 'User',
  userEmail = '',
  dark,
  onToggleDark,
  onAction,
}: ProfilePageProps) {
  const { t } = useT()
  const [telegramModalOpen, setTelegramModalOpen] = useState(false)

  const initials = userName
    .split(' ')
    .filter(Boolean)
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase() || 'U'

  return (
    <section className="content">
      <div className="page-intro">
        <div>
          <span className="eyebrow">
            <User /> {t('profile.eyebrow')}
          </span>
          <h1>{t('profile.title')}</h1>
          <p className="story">
            {t('profile.story')}
          </p>
        </div>
      </div>

      <div style={{ marginTop: '36px', display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '640px' }}>
        {/* User Identity Card */}
        <div className="panel" style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
          <Avatar initials={initials} size="lg" />
          <div style={{ flex: 1 }}>
            <h2 style={{ fontSize: '20px', color: 'var(--heading-text)', margin: '0 0 4px' }}>
              {userName}
            </h2>
            <span style={{ fontSize: '13px', color: 'var(--muted-text)', display: 'block' }}>
              {userEmail}
            </span>
            <div style={{ marginTop: '8px' }}>
              <StatusPill status="Healthy" />
            </div>
          </div>
        </div>

        {/* Link Telegram Card */}
        <div className="panel">
          <div style={{ display: 'flex', gap: '16px' }}>
            <div
              style={{
                width: '42px',
                height: '42px',
                borderRadius: '12px',
                background: 'var(--blue-tint)',
                color: 'var(--ocean)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
              }}
            >
              <Send style={{ width: '20px', height: '20px' }} />
            </div>
            <div>
              <h3 style={{ fontSize: '16px', color: 'var(--heading-text)', margin: '0 0 6px' }}>
                {t('profile.telegramTitle')}
              </h3>
              <p style={{ fontSize: '13px', color: 'var(--muted-text)', margin: '0 0 12px', lineHeight: 1.5 }}>
                {t('profile.telegramDesc')}
              </p>
            </div>
          </div>
          <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'flex-end' }}>
            <Button
              variant="primary"
              onClick={() => setTelegramModalOpen(true)}
            >
              <Send data-icon="inline-start" />
              {t('profile.linkTelegram')}
            </Button>
          </div>
        </div>

        <TelegramLinkModal
          isOpen={telegramModalOpen}
          onClose={() => setTelegramModalOpen(false)}
        />

        {/* Dark Mode Toggle Card */}
        <div className="panel" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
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
