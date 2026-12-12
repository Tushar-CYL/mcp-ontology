import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Pin, RefreshCw } from 'lucide-react'
import { api } from '../api/client'
import type { Lifecycle } from '../api/types'
import { useAsync } from '../hooks/useAsync'
import { DrawerClose } from './DrawerClose'
import {
  livePinFromLifecycle,
  readPin,
  resolvePinStatus,
  staleMessage,
  writePin,
  type PinStatus,
} from './versionPin'

function dismissKey(oid: string, status: PinStatus): string {
  return `strata-pin-dismiss:${oid}:${status.pin.ref || 'draft'}:${status.stale ? 'stale' : 'ok'}:${status.changes.total}`
}

function wasDismissed(key: string): boolean {
  try {
    return sessionStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

function markDismissed(key: string): void {
  try {
    sessionStorage.setItem(key, '1')
  } catch { /* ignore */ }
}

/**
 * Pin notice for Context / Chat: keeps the hard pin in storage, but only
 * surfaces a closable popup when the pin is draft/stale (no permanent strip).
 */
export function VersionPinBanner({ oid }: { oid: string }) {
  const life = useAsync((signal) => api.lifecycle(oid, signal), [oid])
  const [status, setStatus] = useState<PinStatus | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!life.data) return
    const stored = readPin(oid)
    const next = resolvePinStatus(oid, life.data, stored)
    if (!stored?.ref && next.pin.ref) writePin(next.pin)
    else if (!stored) writePin(next.pin)
    setStatus(next)
    const needsNotice = next.stale || !next.pin.ref
    const key = dismissKey(oid, next)
    setOpen(needsNotice && !wasDismissed(key))
  }, [oid, life.data])

  const close = () => {
    if (status) markDismissed(dismissKey(oid, status))
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (status) markDismissed(dismissKey(oid, status))
        setOpen(false)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, oid, status])

  const repin = (data: Lifecycle) => {
    const pin = livePinFromLifecycle(oid, data)
    writePin(pin)
    const next = resolvePinStatus(oid, data, pin)
    setStatus(next)
    markDismissed(dismissKey(oid, next))
    setOpen(false)
  }

  if (!open || !status) return null

  const msg = staleMessage(status)
  const canRepin = Boolean(
    life.data
    && status.liveRef
    && (status.stale
      || (status.pin.version != null
        && status.liveVersion != null
        && status.pin.version < status.liveVersion)),
  )

  return (
    <div className="version-pin-backdrop" onClick={close} role="presentation">
      <div
        className="version-pin-pop"
        role="dialog"
        aria-modal="true"
        aria-labelledby="version-pin-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="version-pin-pop__head">
          <span className="version-pin-pop__icon" aria-hidden="true"><Pin size={16} /></span>
          <h2 id="version-pin-title">{status.pin.ref || 'Draft (unpinned)'}</h2>
          <DrawerClose onClose={close} />
        </div>
        <p className="version-pin-pop__body">{msg}</p>
        <div className="version-pin-pop__actions">
          {canRepin && life.data ? (
            <button type="button" className="version-pin-pop__btn" onClick={() => repin(life.data!)}>
              <RefreshCw size={14} aria-hidden="true" /> Repin to {status.liveRef}
            </button>
          ) : null}
          <Link className="version-pin-pop__link" to="/tools/repository" onClick={close}>
            Repository
          </Link>
          <button type="button" className="version-pin-pop__btn version-pin-pop__btn--ghost" onClick={close}>
            Close
          </button>
        </div>
      </div>
    </div>
  )
}
