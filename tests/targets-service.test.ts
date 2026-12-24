import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { targetsApi } from '@/lib/targets/targets-service'

describe('targetsApi request, error handling, and idempotency', () => {
  it('creates and updates a target via POST /targets and PATCH /targets/{id} without retrying', async () => {
    const originalFetch = globalThis.fetch
    const calls: Array<{ url: string; method: string; headers: Record<string, string> }> = []
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      calls.push({ url, method, headers: (init?.headers || {}) as Record<string, string> })
      return new Response(
        JSON.stringify({ id: 'tgt-1', name: 'Company Target', target_value: '50000' }),
        { status: method === 'POST' ? 201 : 200, headers: { 'Content-Type': 'application/json' } },
      )
    }) as typeof fetch

    try {
      const created = await targetsApi.createTarget(
        {
          name: 'Company Target',
          target_type: 'sales_value',
          scope_type: 'company',
          period_type: 'monthly',
          period_start: '2026-12-01T00:00:00.000Z',
          period_end: '2026-12-31T23:59:59.000Z',
          target_value: 50000,
        },
        'attempt-key-123',
      )
      assert.equal(created.id, 'tgt-1')
      assert.equal(calls.length, 1)
      assert.equal(calls[0].method, 'POST')
      assert.equal(calls[0].headers['X-Idempotency-Key'], 'attempt-key-123')

      const updated = await targetsApi.updateTarget('tgt-1', { target_value: 60000 })
      assert.equal(updated.id, 'tgt-1')
      assert.equal(calls.length, 2)
      assert.equal(calls[1].method, 'PATCH')
    } finally {
      globalThis.fetch = originalFetch
    }
  })

  it('logs enumerable error details on network failure and never retries POST', async () => {
    const originalFetch = globalThis.fetch
    const originalError = console.error
    let fetchCount = 0
    const logged: unknown[] = []
    console.error = (...args: unknown[]) => {
      logged.push(args)
    }
    globalThis.fetch = (async () => {
      fetchCount += 1
      throw new TypeError('Failed to fetch')
    }) as typeof fetch

    try {
      await assert.rejects(
        () =>
          targetsApi.createTarget(
            {
              name: 'Company Target',
              target_type: 'sales_value',
              scope_type: 'company',
              period_type: 'monthly',
              period_start: '2026-12-01T00:00:00.000Z',
              period_end: '2026-12-31T23:59:59.000Z',
              target_value: 50000,
            },
            'attempt-key-net',
          ),
        /Unable to connect to the server/,
      )
      assert.equal(fetchCount, 1, 'POST must not be silently retried on network failure')
      const payload = logged[0] as [string, { name?: string; message?: string; method?: string }]
      assert.equal(payload[1].name, 'TypeError')
      assert.equal(payload[1].message, 'Failed to fetch')
      assert.equal(payload[1].method, 'POST')
    } finally {
      globalThis.fetch = originalFetch
      console.error = originalError
    }
  })

  it('surfaces 422 validation, 401 unauthorized, and 500 server errors cleanly', async () => {
    const originalFetch = globalThis.fetch
    const originalError = console.error
    console.error = () => {}
    const scenarios = [
      {
        status: 422,
        body: { detail: [{ loc: ['body', 'target_value'], msg: 'Input should be greater than 0' }] },
        expected: /target_value: Input should be greater than 0/,
      },
      {
        status: 401,
        body: { detail: 'Session expired' },
        expected: /Session expired/,
      },
      {
        status: 500,
        body: { detail: 'Internal error' },
        expected: /Internal error/,
      },
    ]

    try {
      for (const s of scenarios) {
        globalThis.fetch = (async () =>
          new Response(JSON.stringify(s.body), {
            status: s.status,
            headers: { 'Content-Type': 'application/json' },
          })) as typeof fetch
        await assert.rejects(() => targetsApi.getSummary(), s.expected)
      }
    } finally {
      globalThis.fetch = originalFetch
      console.error = originalError
    }
  })
})
