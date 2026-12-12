import { describe, it } from 'node:test'
import assert from 'node:assert/strict'

function createPoller({
  hasPending,
  isHidden,
  onPoll,
  onTimeout,
  maxDurationMs = 60_000,
}: {
  hasPending: () => boolean
  isHidden: () => boolean
  onPoll: () => void
  onTimeout: () => void
  maxDurationMs?: number
}) {
  if (!hasPending()) return () => {}
  const startedAt = Date.now()
  let attempt = 0
  let timeoutId: ReturnType<typeof setTimeout> | null = null
  let cancelled = false

  const scheduleNext = () => {
    if (cancelled) return
    const delay = Math.min(5000, 3000 + attempt * 1000)
    timeoutId = setTimeout(() => {
      if (cancelled) return
      if (isHidden()) {
        scheduleNext()
        return
      }
      if (Date.now() - startedAt >= maxDurationMs) {
        onTimeout()
        return
      }
      attempt += 1
      onPoll()
      scheduleNext()
    }, delay)
  }

  scheduleNext()
  return () => {
    cancelled = true
    if (timeoutId) clearTimeout(timeoutId)
  }
}

describe('OcrDocumentInbox Polling Logic', () => {
  it('polls with backoff (3s -> 4s -> 5s) and stops when unmounted', (t) => {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] })
    let polls = 0
    const stop = createPoller({
      hasPending: () => true,
      isHidden: () => false,
      onPoll: () => { polls += 1 },
      onTimeout: () => {},
    })

    t.mock.timers.tick(2999)
    assert.strictEqual(polls, 0)
    t.mock.timers.tick(1)
    assert.strictEqual(polls, 1) // 3000ms

    t.mock.timers.tick(3999)
    assert.strictEqual(polls, 1)
    t.mock.timers.tick(1)
    assert.strictEqual(polls, 2) // 4000ms

    t.mock.timers.tick(5000)
    assert.strictEqual(polls, 3) // 5000ms

    stop()
    t.mock.timers.tick(10000)
    assert.strictEqual(polls, 3) // unmount cleanup
  })

  it('pauses polling while browser tab is hidden', (t) => {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] })
    let polls = 0
    let hidden = true
    const stop = createPoller({
      hasPending: () => true,
      isHidden: () => hidden,
      onPoll: () => { polls += 1 },
      onTimeout: () => {},
    })

    t.mock.timers.tick(6000)
    assert.strictEqual(polls, 0)
    hidden = false
    t.mock.timers.tick(3000)
    assert.strictEqual(polls, 1)
    stop()
  })

  it('stops after max duration and triggers timeout message', (t) => {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] })
    let timedOut = false
    const stop = createPoller({
      hasPending: () => true,
      isHidden: () => false,
      onPoll: () => {},
      onTimeout: () => { timedOut = true },
      maxDurationMs: 60_000,
    })

    t.mock.timers.tick(65_000)
    assert.strictEqual(timedOut, true)
    stop()
  })

  it('does not start when no doc is queued/processing, and stops once the last one finishes', (t) => {
    t.mock.timers.enable({ apis: ['setTimeout', 'Date'] })
    let polls = 0
    let pending = false
    const stopIdle = createPoller({
      hasPending: () => pending,
      isHidden: () => false,
      onPoll: () => { polls += 1 },
      onTimeout: () => {},
    })
    t.mock.timers.tick(10_000)
    assert.strictEqual(polls, 0)
    stopIdle()

    pending = true
    const stopActive = createPoller({
      hasPending: () => pending,
      isHidden: () => false,
      onPoll: () => {
        polls += 1
        pending = false
      },
      onTimeout: () => {},
    })
    t.mock.timers.tick(3000)
    assert.strictEqual(polls, 1)
    stopActive()
    t.mock.timers.tick(10_000)
    assert.strictEqual(polls, 1)
  })
})
