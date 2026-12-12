import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { BadgeCheck, Check, Copy, Rocket, Send, Undo2, X } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { Lifecycle, LifecycleState } from '../../api/types'
import { Badge, type BadgeTone } from '../../components/Badge'
import { Button } from '../../components/Button'
import { useAsync } from '../../hooks/useAsync'
import { timeAgo } from '../../utils/onto'

const TONE: Record<LifecycleState, BadgeTone> = {
  draft: 'slate',
  in_review: 'amber',
  changes_requested: 'rose',
  certified: 'indigo',
  published: 'teal',
}

type Panel = 'submit' | 'certify' | 'changes' | 'publish' | null

/**
 * Where this ontology is in its life, who it is with, and the next step the
 * signed-in person may take. Draft -> in review -> certified -> published.
 */
export function LifecycleBar({ oid, onChange }: { oid: string; onChange?: () => void }) {
  const life = useAsync((signal) => api.lifecycle(oid, signal), [oid])
  const [panel, setPanel] = useState<Panel>(null)
  const [reviewer, setReviewer] = useState('')
  const [note, setNote] = useState('')
  const [ack, setAck] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [statusPopOpen, setStatusPopOpen] = useState(true)

  const data = life.data
  useEffect(() => { setStatusPopOpen(true) }, [oid, data?.status, data?.note, data?.live_ref])
  if (!data) return null

  const done = () => { setPanel(null); setNote(''); setAck(false); setError(null); life.reload(); onChange?.() }
  const run = async (action: () => Promise<Lifecycle>) => {
    setBusy(true); setError(null)
    try { await action(); done() } catch (e) { setError(describeError(e).message) } finally { setBusy(false) }
  }
  const can = (a: string) => (data.allowed as string[]).includes(a)
  const copyRef = async () => {
    if (!data.live_ref) return
    try { await navigator.clipboard.writeText(data.live_ref); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* no clipboard */ }
  }
  const conflictBlocked = Boolean(error && /disagrees/i.test(error))
  const statusMsg = statusLine(data)
  const showStatusPop = statusPopOpen && Boolean(statusMsg || data.note || data.live_ref)

  return (
    <section className="lifecycle" aria-label="Ontology status">
      <div className="lifecycle__row">
        <Badge tone={TONE[data.status]} dot>{data.label}</Badge>
        {data.rbac?.role && data.rbac.role !== 'open' ? (
          <Badge tone={data.rbac.can_publish ? 'teal' : data.rbac.can_edit ? 'indigo' : 'slate'} dot>
            Your role · {data.rbac.role}
          </Badge>
        ) : null}
        <div className="lifecycle__actions">
          {can('submit') ? <Button size="sm" variant="primary" icon={<Send size={13} />}
            onClick={() => setPanel(panel === 'submit' ? null : 'submit')}>Submit for review</Button> : null}
          {can('certify_self') ? <Button size="sm" variant="secondary" icon={<BadgeCheck size={13} />}
            onClick={() => setPanel(panel === 'certify' ? null : 'certify')}>Certify myself</Button> : null}
          {can('certify') ? <Button size="sm" variant="primary" icon={<BadgeCheck size={13} />}
            onClick={() => setPanel(panel === 'certify' ? null : 'certify')}>Certify</Button> : null}
          {can('request_changes') ? <Button size="sm" variant="secondary" icon={<Undo2 size={13} />}
            onClick={() => setPanel(panel === 'changes' ? null : 'changes')}>Request changes</Button> : null}
          {can('publish') ? <Button size="sm" variant="primary" icon={<Rocket size={13} />}
            onClick={() => setPanel(panel === 'publish' ? null : 'publish')}>Publish</Button> : null}
        </div>
      </div>

      {showStatusPop ? createPortal(
        <div className={`api-pop lifecycle-status-pop ${data.status === 'draft' || data.note ? 'api-pop--neutral' : 'api-pop--ok'}`}
          role="status" aria-live="polite">
          <span className="api-pop__dot" aria-hidden="true" />
          <div className="api-pop__body">
            <strong>{data.label}</strong>
            {data.live_ref ? (
              <button type="button" className="lifecycle-status-pop__ref" onClick={copyRef}
                title="Copy the id agents use">
                {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                {data.live_ref}
              </button>
            ) : null}
            {statusMsg ? <p>{statusMsg}</p> : null}
            {data.note ? <p>{data.note}</p> : null}
          </div>
          <button type="button" className="api-pop__x" aria-label="Dismiss status"
            onClick={() => setStatusPopOpen(false)}>
            <X size={14} />
          </button>
        </div>,
        document.body,
      ) : null}

      {data.status === 'in_review' && data.review_note ? (
        <p className="lifecycle__note lifecycle__note--ask">
          <strong>{data.submitted_by === 'scheduler' ? 'Sent by the scheduled refresh:' : 'Note from the submitter:'}</strong>{' '}
          {data.review_note}
        </p>
      ) : null}
      {data.status === 'changes_requested' && data.review_note ? (
        <p className="lifecycle__note lifecycle__note--ask">
          <strong>{data.assigned_to || 'The reviewer'} asked for changes:</strong> {data.review_note}
        </p>
      ) : null}

      {panel ? (
        <div className="lifecycle__panel">
          {panel === 'submit' ? (
            <>
              <label>Business domain expert to review it (email)
                <input className="input" type="email" value={reviewer} placeholder="expert@company.com"
                  onChange={(e) => setReviewer(e.target.value)} />
              </label>
              <label>Note for the reviewer (optional)
                <textarea className="input input--area" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <p className="lifecycle__hint">They get access to this ontology and see it in their review inbox.</p>
              <Button variant="primary" size="sm" loading={busy} disabled={!reviewer.includes('@')}
                onClick={() => run(() => api.lifecycleSubmit(oid, { reviewer, note }))}>Send for review</Button>
            </>
          ) : null}
          {panel === 'certify' ? (
            <>
              <label>Certification note (optional)
                <textarea className="input input--area" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              {data.allowed.includes('certify_self') ? (
                <p className="lifecycle__hint">No reviewer is assigned, so this is recorded as <strong>self-certified</strong>.</p>
              ) : null}
              {conflictBlocked ? (
                <label className="lifecycle__check">
                  <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                  I know these fields still disagree with the data, and certify anyway (this is recorded).
                </label>
              ) : null}
              <Button variant="primary" size="sm" loading={busy} disabled={conflictBlocked && !ack}
                onClick={() => run(() => api.lifecycleCertify(oid, { note, acknowledge_conflicts: ack }))}>
                Certify this ontology
              </Button>
            </>
          ) : null}
          {panel === 'changes' ? (
            <>
              <label>What needs to change?
                <textarea className="input input--area" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <Button variant="primary" size="sm" loading={busy} disabled={!note.trim()}
                onClick={() => run(() => api.lifecycleRequestChanges(oid, { note }))}>Send back to the creator</Button>
            </>
          ) : null}
          {panel === 'publish' ? (
            <>
              <p className="lifecycle__hint">
                Publishing makes this the live version. Agents and the repository use it, and it gets a unique id
                {data.live_version ? <> (the next version after <strong>{data.live_ref}</strong>)</> : null}.
              </p>
              <label>Release note (optional)
                <textarea className="input input--area" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <Button variant="primary" size="sm" loading={busy} icon={<Rocket size={13} />}
                onClick={() => run(() => api.lifecyclePublish(oid, { notes: note }))}>Publish now</Button>
            </>
          ) : null}
          {error ? <p className="lifecycle__error" role="alert">{error}</p> : null}
        </div>
      ) : null}
    </section>
  )
}

function statusLine(d: Lifecycle): string {
  switch (d.status) {
    case 'draft':
      return d.live_ref
        ? `Working on a new version. Agents keep using ${d.live_ref} until it is certified and published.`
        : 'Working draft. Only you and your reviewer see it, and agents cannot use it yet.'
    case 'in_review':
      return `With ${d.assigned_to || 'a reviewer'} for review${d.submitted_at ? ` since ${timeAgo(d.submitted_at)}` : ''}.`
    case 'changes_requested':
      return 'Sent back to the creator. Update it and submit it again.'
    case 'certified':
      return `Certified by ${d.certified_by || 'a reviewer'}${d.cert_mode === 'self' ? ' (self-certified)' : ''}. Publish it to make it live.`
    case 'published':
      return `Live as ${d.live_ref}${d.certified_by ? ` · certified by ${d.certified_by}` : ''}${d.cert_mode === 'self' ? ' (self-certified)' : ''}${d.cert_mode === 'legacy' ? ' · published before certification existed' : ''}.`
    default:
      return ''
  }
}
