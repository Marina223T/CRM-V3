import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

describe('Auth logout & notification polling guards', () => {
  it('AuthProvider clears user state immediately in handleSignOut before awaiting logout API', () => {
    const src = fs.readFileSync(path.resolve('src/lib/auth/AuthProvider.tsx'), 'utf8')
    const idx = src.indexOf('const handleSignOut')
    assert.ok(idx !== -1)
    const block = src.slice(idx, idx + 160)
    const setNullIdx = block.indexOf('setUser(null)')
    const awaitLogoutIdx = block.indexOf('await authService.signOut()')
    assert.ok(setNullIdx !== -1 && awaitLogoutIdx !== -1)
    assert.ok(setNullIdx < awaitLogoutIdx, 'setUser(null) must run before await authService.signOut()')
  })

  it('App.tsx gates unread-count polling on user?.id and resets count on logout', () => {
    const src = fs.readFileSync(path.resolve('src/ui/App.tsx'), 'utf8')
    assert.ok(src.includes('enabled: Boolean(user?.id)'), 'unread-count useLiveResource must be gated by user?.id')
    assert.ok(src.includes("setUnreadCountRes({ unread_count: 0 })"), 'logout handler must clear stale unread count')
    assert.ok(src.includes('user?.id ? (unreadCountRes?.unread_count ?? 0) : 0'))
  })
})
