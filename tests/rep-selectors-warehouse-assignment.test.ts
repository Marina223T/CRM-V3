import test from 'node:test'
import assert from 'node:assert/strict'
import {
  fetchEligibleUsers,
  formatUserRoleLabel,
  isValidUuid,
} from '../src/lib/crm/eligible-users'

test('formatUserRoleLabel and isValidUuid validate roles and UUIDs', () => {
  assert.equal(formatUserRoleLabel('admin'), 'Administrator')
  assert.equal(formatUserRoleLabel('business_unit_manager'), 'Business Unit Manager')
  assert.equal(formatUserRoleLabel('first_line_manager'), 'First-Line Manager')
  assert.equal(formatUserRoleLabel('marketing_manager'), 'Marketing Manager')
  assert.equal(formatUserRoleLabel('rep'), 'Medical Rep')

  assert.equal(isValidUuid('550e8400-e29b-41d4-a716-446655440000'), true)
  assert.equal(isValidUuid('u-admin-1'), false)
  assert.equal(isValidUuid('self'), false)
  assert.equal(isValidUuid(''), false)
  assert.equal(isValidUuid(null), false)
})

test('fetchEligibleUsers calls /admin/users for admin and filters active approved users', async () => {
  const originalFetch = globalThis.fetch
  let calledUrl = ''
  globalThis.fetch = (async (input: any) => {
    calledUrl = String(input)
    return new Response(
      JSON.stringify({
        items: [
          {
            id: '11111111-1111-1111-1111-111111111111',
            full_name: 'Active Rep',
            email: 'rep@test.local',
            role: 'rep',
            region: 'Cairo',
            business_unit: 'Pharma',
            is_active: true,
            is_email_verified: true,
            approval_status: 'approved',
          },
          {
            id: '22222222-2222-2222-2222-222222222222',
            full_name: 'Inactive User',
            email: 'inactive@test.local',
            role: 'rep',
            is_active: false,
            is_email_verified: true,
            approval_status: 'approved',
          },
        ],
        total: 2,
        page: 1,
        page_size: 100,
        total_pages: 1,
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    )
  }) as typeof fetch

  try {
    const users = await fetchEligibleUsers('admin')
    assert.ok(calledUrl.includes('/admin/users?'))
    assert.ok(calledUrl.includes('is_active=true'))
    assert.ok(calledUrl.includes('approval_status=approved'))
    assert.equal(users.length, 1)
    assert.equal(users[0].id, '11111111-1111-1111-1111-111111111111')
    assert.equal(users[0].roleLabel, 'Medical Rep')
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('fetchEligibleUsers calls /ocr/employees for non-admin roles and surfaces errors', async () => {
  const originalFetch = globalThis.fetch
  let calledUrl = ''
  globalThis.fetch = (async (input: any) => {
    calledUrl = String(input)
    return new Response(
      JSON.stringify([
        {
          id: '33333333-3333-3333-3333-333333333333',
          full_name: 'Territory Rep',
          role: 'rep',
          business_unit: 'BU-1',
        },
      ]),
      { status: 200, headers: { 'Content-Type': 'application/json' } }
    )
  }) as typeof fetch

  try {
    const users = await fetchEligibleUsers('first_line_manager')
    assert.ok(calledUrl.endsWith('/ocr/employees'))
    assert.equal(users.length, 1)
    assert.equal(users[0].name, 'Territory Rep')
    assert.equal(users[0].businessUnit, 'BU-1')

    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: 'Forbidden' }), {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      })) as typeof fetch

    await assert.rejects(() => fetchEligibleUsers('marketing_manager'), /Forbidden/)
  } finally {
    globalThis.fetch = originalFetch
  }
})
