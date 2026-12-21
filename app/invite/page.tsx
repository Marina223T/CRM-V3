'use client'

import { Suspense } from 'react'
import { LanguageProvider } from '@/lib/i18n'
import LoginPage from '@/ui/pages/login'
import { InviteAcceptForm } from '@/ui/pages/invite/InviteAcceptForm'

export default function InvitePage() {
  return (
    <LanguageProvider>
      <LoginPage>
        <Suspense
          fallback={
            <div style={{ textAlign: 'center', padding: '24px 0', color: 'var(--muted-text)', fontSize: '14px' }}>
              Loading invitation...
            </div>
          }
        >
          <InviteAcceptForm />
        </Suspense>
      </LoginPage>
    </LanguageProvider>
  )
}
