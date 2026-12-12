import { LogOut } from 'lucide-react'
import { Button } from '@/ui/design-system/components/Button'
import { StandardModal } from '@/ui/design-system/components/Modal'
import { useT } from '@/lib/i18n'
import { loginMockData } from '../mock-data'

export interface LogoutConfirmDialogProps {
  isOpen?: boolean
  onClose: () => void
  onConfirmLogout: () => void
}

export function LogoutConfirmDialog({
  isOpen = true,
  onClose,
  onConfirmLogout,
}: LogoutConfirmDialogProps) {
  const { t, lang } = useT()
  if (!isOpen) return null

  const title = lang === 'ar' ? 'هل تريد تسجيل الخروج من نافيجين؟' : 'Log out of Navigen?'
  const kicker = lang === 'ar' ? 'تأكيد' : 'CONFIRMATION'
  const sessionNotice = lang === 'ar' ? loginMockData.sessionNotice_ar : loginMockData.sessionNotice

  return (
    <StandardModal
      isOpen={isOpen}
      onClose={onClose}
      title={title}
      kicker={kicker}
      size="sm"
      footer={
        <>
          <Button variant="secondary" type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" type="button" onClick={onConfirmLogout}>
            <LogOut data-icon="inline-start" /> {t('nav.logout')}
          </Button>
        </>
      }
    >
      <p className="sheet-copy" style={{ margin: 0 }}>{sessionNotice}</p>
    </StandardModal>
  )
}
