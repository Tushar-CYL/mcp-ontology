import { useEffect, useRef, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { RefreshPolicy, RefreshResult } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { useAsync } from '../../hooks/useAsync'
import { cx } from '../../utils/cx'
import { timeAgo } from '../../utils/onto'

const EVERY: Array<{ label: string; hours: number | null }> = [
  { label: 'Off', hours: null },
  { label: 'Every hour', hours: 1 },
  { label: 'Every 6 hours', hours: 6 },
  { label: 'Daily', hours: 24 },
  { label: 'Weekly', hours: 168 },
]

const POLICY: Array<{ value: RefreshPolicy; label: string; hint: string }> = [
  {
    value: 'notify',
    label: 'Ask the reviewer',
    hint: 'When source data changes, open a draft and send it to the person who certified this version.',
  },
  {
    value: 'auto',
    label: 'Publish if only numbers moved',
    hint: 'Same definitions, new counts: publish a new version under the same certification. Structural changes still go to review.',
  },
]

const ACTION_TEXT: Record<RefreshResult['action'], string> = {
  none: 'Data unchanged',
  sent_for_review: 'Data changed — sent back for review',
  draft_for_owner: 'Data changed — new draft waiting for the owner',
  republished: 'Data changed — new version published',
  already_waiting: 'Data changed — already waiting for review',
  error: 'Could not read the source',
  busy: 'A check is already running',
}

/** How a live ontology keeps up with its data: schedule, policy, check now. */
export function KeepFresh({ oid, onChanged }: { oid: string; onChanged?: () => void }) {
  const state = useAsync((signal) => api.refreshState(oid, signal), [oid])
  const [hours, setHours] = useState<number | null>(null)
  const [policy, setPolicy] = useState<RefreshPolicy>('notify')
  const [busy, setBusy] = useState<'save' | 'run' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])

  const d = state.data
  useEffect(() => {
    if (d) { setHours(d.every_hours); setPolicy(d.policy === 'off' ? 'notify' : d.policy) }
  }, [d?.every_hours, d?.policy]) // eslint-disable-line react-hooks/exhaustive-deps

  if (state.initialLoading && !d) return <LoadingState label="Loading refresh settings" />
  if (state.error || !d) return <ErrorState error={state.error} onRetry={state.reload} />

  const save = async () => {
    setBusy('save'); setError(null); setSaved(false)
    try {
      await api.refreshSet(oid, { every_hours: hours, policy: hours ? policy : 'off' })
      setSaved(true); state.reload()
    } catch (e) { setError(describeError(e).message) } finally { setBusy(null) }
  }
  const run = async () => {
    setBusy('run'); setError(null)
    try {
      const { job_id } = await api.refreshRun(oid)
      for (let i = 0; i < 600 && alive.current; i++) {
        await new Promise((r) => setTimeout(r, 1000))
        const job = await api.eoJob(job_id)
        if (job.status === 'failed') throw new Error(job.error ?? 'The check failed')
        if (job.status === 'done') break
      }
      state.reload(); onChanged?.()
    } catch (e) { setError(describeError(e).message) } finally { if (alive.current) setBusy(null) }
  }

  const last = d.last_result
  return (
    <section className="fresh" aria-label="Keep it fresh">
      <div className="fresh__head">
        <div>
          <h4>Keep it fresh</h4>
          <p className="fresh__lede">Schedule checks against the source data, then choose what happens when it drifts.</p>
        </div>
        {d.health.state === 'current' ? <Badge tone="teal" dot>Data current</Badge> : null}
        {d.health.state === 'stale' ? <Badge tone="amber">Data changed since publishing</Badge> : null}
      </div>

      <div className="fresh__grid">
        <label className="fresh__schedule">
          <span>Check the data</span>
          <select
            className="input"
            value={hours ?? ''}
            onChange={(e) => setHours(e.target.value ? Number(e.target.value) : null)}
          >
            {EVERY.map((o) => (
              <option key={o.label} value={o.hours ?? ''}>{o.label}</option>
            ))}
          </select>
        </label>

        <fieldset className="fresh__policy" disabled={!hours}>
          <legend>When the data changed</legend>
          <div className="fresh__policy-list">
            {POLICY.map((p) => (
              <label key={p.value} className={cx('fresh__radio', policy === p.value && 'is-on')}>
                <input
                  type="radio"
                  name={`policy-${oid}`}
                  checked={policy === p.value}
                  onChange={() => setPolicy(p.value)}
                />
                <span>
                  <strong>{p.label}</strong>
                  <small>{p.hint}</small>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      <div className="fresh__actions">
        <Button size="sm" variant="primary" loading={busy === 'save'} onClick={save}>
          Save schedule
        </Button>
        <Button
          size="sm"
          variant="secondary"
          icon={<RefreshCw size={13} />}
          loading={busy === 'run'}
          onClick={run}
        >
          Check now
        </Button>
        {saved ? <span className="fresh__saved">Saved</span> : null}
      </div>

      <p className="fresh__last">
        {last ? (
          <>
            <strong>{ACTION_TEXT[last.action]}</strong>
            {' · '}
            {timeAgo(last.at)}
            {last.summary ? ` · ${last.summary}` : ''}
            {last.error ? ` · ${last.error}` : ''}
          </>
        ) : (
          'Not checked yet.'
        )}
        {d.next_due_at && hours ? (
          <>
            {' '}
            Next check {timeAgo(d.next_due_at) === 'just now' ? 'now' : `at ${d.next_due_at.replace('T', ' ').slice(0, 16)}`}.
          </>
        ) : null}
      </p>
      {error ? <p className="fresh__error" role="alert">{error}</p> : null}
    </section>
  )
}
