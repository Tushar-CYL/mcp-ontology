import type { Lifecycle } from '../api/types'

/** What Context / Chat pin against when answering. */
export type VersionPin = {
  oid: string
  /** e.g. cpg-demo@v3 — empty when nothing published yet. */
  ref: string
  version: number | null
  pinnedAt: string
}

export type PinStatus = {
  pin: VersionPin
  /** Published live version available on the server. */
  liveVersion: number | null
  liveRef: string | null
  /** Draft has edits since the pinned published version. */
  stale: boolean
  /** Counts of draft drift vs live publish. */
  changes: { added: number; removed: number; changed: number; total: number }
  /** Human status from lifecycle. */
  statusLabel: string
}

function storageKey(oid: string): string {
  return `strata-version-pin:${oid}`
}

export function readPin(oid: string): VersionPin | null {
  try {
    const raw = localStorage.getItem(storageKey(oid))
    if (!raw) return null
    const parsed = JSON.parse(raw) as VersionPin
    if (!parsed || parsed.oid !== oid) return null
    return {
      oid,
      ref: typeof parsed.ref === 'string' ? parsed.ref : '',
      version: typeof parsed.version === 'number' ? parsed.version : null,
      pinnedAt: typeof parsed.pinnedAt === 'string' ? parsed.pinnedAt : new Date().toISOString(),
    }
  } catch {
    return null
  }
}

export function writePin(pin: VersionPin): void {
  try {
    localStorage.setItem(storageKey(pin.oid), JSON.stringify(pin))
  } catch { /* quota */ }
}

export function clearPin(oid: string): void {
  try {
    localStorage.removeItem(storageKey(oid))
  } catch { /* ignore */ }
}

/** Build the canonical agent pin ref from lifecycle. */
export function livePinFromLifecycle(oid: string, life: Lifecycle, now = new Date().toISOString()): VersionPin {
  const version = life.live_version
  const ref = life.live_ref
    || (version != null ? `${oid}@v${version}` : '')
  return { oid, ref, version, pinnedAt: now }
}

/**
 * Resolve pin + stale state.
 * - If nothing stored, auto-pin to current live publish (or empty draft pin).
 * - Stale when draft has changes since live, or stored version is behind live.
 */
export function resolvePinStatus(oid: string, life: Lifecycle, stored: VersionPin | null): PinStatus {
  const live = livePinFromLifecycle(oid, life)
  const pin = stored?.ref
    ? stored
    : live
  if (!stored?.ref && live.ref) {
    // Caller should persist; we still return the resolved pin.
  }
  const changes = life.changes_since_live ?? { added: 0, removed: 0, changed: 0, total: 0 }
  const behindLive = (
    live.version != null
    && pin.version != null
    && pin.version < live.version
  )
  const stale = behindLive || (pin.version != null && (changes.total ?? 0) > 0)
  return {
    pin,
    liveVersion: live.version,
    liveRef: live.ref || null,
    stale,
    changes,
    statusLabel: life.label || life.status,
  }
}

export function staleMessage(status: PinStatus): string {
  if (!status.pin.ref) {
    return 'No published version yet — answers use the working draft. Publish to pin a stable id for agents.'
  }
  if (status.liveVersion != null && status.pin.version != null && status.pin.version < status.liveVersion) {
    return `Pinned to ${status.pin.ref}; newer publish ${status.liveRef ?? `v${status.liveVersion}`} is available.`
  }
  if (status.changes.total > 0) {
    return `Pinned to ${status.pin.ref}; working draft has ${status.changes.total} change${status.changes.total === 1 ? '' : 's'} since that publish.`
  }
  return `Pinned to ${status.pin.ref}`
}
