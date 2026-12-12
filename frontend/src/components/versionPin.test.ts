import { describe, expect, it } from 'vitest'
import type { Lifecycle } from '../api/types'
import {
  livePinFromLifecycle,
  resolvePinStatus,
  staleMessage,
  type VersionPin,
} from './versionPin'

function life(over: Partial<Lifecycle> = {}): Lifecycle {
  return {
    ontology_id: 'demo',
    status: 'published',
    label: 'Published',
    recorded_status: 'published',
    note: '',
    assigned_to: '',
    submitted_by: null,
    submitted_at: null,
    review_note: '',
    certified_by: 'Asha',
    certified_at: '2026-01-01T00:00:00Z',
    certify_note: '',
    cert_mode: 'self',
    live_version: 3,
    live_ref: 'demo@v3',
    changes_since_live: { added: 0, removed: 0, changed: 0, total: 0 },
    allowed: [],
    owner: 'Asha',
    history: [],
    versions: [],
    health: { state: 'current', label: 'Fresh', sources: [] },
    ...over,
  }
}

describe('versionPin', () => {
  it('builds live pin from lifecycle', () => {
    const pin = livePinFromLifecycle('demo', life())
    expect(pin.ref).toBe('demo@v3')
    expect(pin.version).toBe(3)
  })

  it('falls back to oid@vN when live_ref missing', () => {
    const pin = livePinFromLifecycle('demo', life({ live_ref: null, live_version: 2 }))
    expect(pin.ref).toBe('demo@v2')
  })

  it('auto-uses live pin when nothing stored', () => {
    const status = resolvePinStatus('demo', life(), null)
    expect(status.pin.ref).toBe('demo@v3')
    expect(status.stale).toBe(false)
  })

  it('marks stale when draft has changes since live', () => {
    const stored: VersionPin = {
      oid: 'demo', ref: 'demo@v3', version: 3, pinnedAt: '2026-01-01T00:00:00Z',
    }
    const status = resolvePinStatus(
      'demo',
      life({ changes_since_live: { added: 2, removed: 0, changed: 1, total: 3 } }),
      stored,
    )
    expect(status.stale).toBe(true)
    expect(staleMessage(status)).toMatch(/3 changes/)
  })

  it('marks stale when pin is behind a newer publish', () => {
    const stored: VersionPin = {
      oid: 'demo', ref: 'demo@v2', version: 2, pinnedAt: '2026-01-01T00:00:00Z',
    }
    const status = resolvePinStatus('demo', life({ live_version: 4, live_ref: 'demo@v4' }), stored)
    expect(status.stale).toBe(true)
    expect(staleMessage(status)).toMatch(/newer publish/)
  })

  it('explains draft-only when nothing published', () => {
    const status = resolvePinStatus(
      'demo',
      life({ live_version: null, live_ref: null, status: 'draft', label: 'Draft' }),
      null,
    )
    expect(status.pin.ref).toBe('')
    expect(staleMessage(status)).toMatch(/No published version/)
  })
})
