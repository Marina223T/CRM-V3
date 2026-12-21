import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('Invitation acceptance route and permission visibility', () => {
  it('/invite App Router page exists and wraps InviteAcceptForm in LanguageProvider and Suspense', () => {
    const pagePath = path.resolve('app/invite/page.tsx')
    assert.ok(fs.existsSync(pagePath), 'app/invite/page.tsx must exist so /invite does not 404')
    const src = fs.readFileSync(pagePath, 'utf8')
    assert.ok(src.includes('LanguageProvider'))
    assert.ok(src.includes('Suspense'))
    assert.ok(src.includes('InviteAcceptForm'))
  })

  it('InviteAcceptForm reads token from query params, validates it, checks password rules, and never renders raw token in an input', () => {
    const formPath = path.resolve('src/ui/pages/invite/InviteAcceptForm.tsx')
    const src = fs.readFileSync(formPath, 'utf8')
    assert.ok(src.includes("searchParams.get('token')"))
    assert.ok(src.includes('authService.validateInvitation'))
    assert.ok(src.includes('authService.acceptInvitation'))
    assert.ok(src.includes('password !== confirmPassword'))
    assert.ok(src.includes('password.length < 8'))
    assert.ok(!src.includes('placeholder="Paste invitation token"'), 'must not expose raw token input on /invite')
    assert.ok(src.includes('submitLockRef'), 'must guard against duplicate submissions')
  })

  it('auth-service.ts provides validateInvitation and acceptInvitation against /auth endpoints', () => {
    const src = fs.readFileSync(path.resolve('src/lib/auth/auth-service.ts'), 'utf8')
    assert.ok(src.includes('/auth/validate-invitation'))
    assert.ok(src.includes('/auth/accept-invitation'))
  })

  it('CommandPalette, MoreGrid, and BUMDashboard filter navigation shortcuts with canAccessPage', () => {
    const cp = fs.readFileSync(path.resolve('src/ui/layout/CommandPalette.tsx'), 'utf8')
    const mg = fs.readFileSync(path.resolve('src/ui/pages/more/components/MoreGrid.tsx'), 'utf8')
    const bum = fs.readFileSync(path.resolve('src/ui/pages/home/components/BUMDashboard.tsx'), 'utf8')
    assert.ok(cp.includes('canAccessPage('))
    assert.ok(mg.includes('canAccessPage('))
    assert.ok(bum.includes('canAccessPage('))
  })
})
