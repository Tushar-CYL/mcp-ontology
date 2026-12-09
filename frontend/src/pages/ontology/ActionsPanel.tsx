import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, Check, X } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type {
  ActionApproval,
  ActionDef,
  ActionIndustry,
  ActionPerson,
  ActionResult,
  ActionRole,
  ActionRule,
} from '../../api/types'
import { Button } from '../../components/Button'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { useToast } from '../../context/ToastContext'
import { useAsync } from '../../hooks/useAsync'
import { cx } from '../../utils/cx'

function canonicalIndustry(repo?: string | null): ActionIndustry {
  if (!repo) return 'cpg'
  const key = repo.toLowerCase().replace(/\s+/g, '_')
  if (key === 'cpg_personal_care' || key.startsWith('cpg')) return 'cpg'
  if (key.startsWith('pharma') || key.includes('life_science')) return 'pharma'
  if (key.startsWith('retail')) return 'retail'
  return 'cpg'
}

function roleLabel(roles: ActionRole[], id: string): string {
  return roles.find((r) => r.id === id)?.label ?? id.replace(/_/g, ' ')
}

/** First person allowed to run this action. */
function runnerFor(action: ActionDef, people: ActionPerson[]): ActionPerson | null {
  return people.find((p) => action.runners.includes(p.role)) ?? people[0] ?? null
}

/** Approver for a held request: matching role, not the requester. */
function approverFor(row: ActionApproval, people: ActionPerson[]): ActionPerson | null {
  return people.find((p) => p.role === row.needed_role && p.id !== row.requested_by)
    ?? people.find((p) => p.role === row.needed_role)
    ?? null
}

function ruleWhen(entity: string, when: string): string {
  const raw = (when || '').trim()
  if (!raw) return ''
  return raw.replace(/\b([A-Za-z_][\w]*)\b(?=\s*(==|!=|>=|<=|>|<))/g, (field) => {
    if (['and', 'or'].includes(field.toLowerCase())) return field
    return `params.${entity}.${field}`
  }).replace(/^/, 'if ')
}

function RuleRow({ rule, entity, roles }: { rule: ActionRule; entity: string; roles: ActionRole[] }) {
  const label = rule.effect === 'approval'
    ? `approval: ${roleLabel(roles, rule.role || '')}`
    : 'deny'
  return (
    <div className={cx('nao-rule', rule.effect === 'deny' ? 'is-deny' : 'is-hold')}>
      <div className="nao-rule__head">
        <span className="nao-dot" aria-hidden="true" />
        <span className="nao-rule__effect">{label}</span>
        <code>{ruleWhen(entity, rule.when)}</code>
      </div>
      <p>{rule.message}</p>
      {rule.policy ? <blockquote>{rule.policy}</blockquote> : null}
    </div>
  )
}

function ActionCard({ action, roles, onOpen }: {
  action: ActionDef
  roles: ActionRole[]
  onOpen: () => void
}) {
  return (
    <article className="nao-card">
      <header className="nao-card__head">
        <div>
          <h3>{action.label}</h3>
          <code>{action.id}</code>
        </div>
      </header>
      <p className="nao-card__desc">{action.description}</p>
      <div className="nao-roles">
        {action.runners.map((r) => (
          <span key={r} className="nao-role">{roleLabel(roles, r)}</span>
        ))}
      </div>
      <div className="nao-card__rules">
        {action.rules.length ? action.rules.map((rule, i) => (
          <RuleRow key={`${rule.effect}-${i}`} rule={rule} entity={action.entity} roles={roles} />
        )) : (
          <p className="nao-empty-rules">No rules beyond the role check.</p>
        )}
      </div>
      <footer className="nao-card__foot">
        <code>update params.{action.entity}</code>
        <button type="button" className="nao-open" onClick={onOpen} disabled={!action.bound}>Open</button>
      </footer>
    </article>
  )
}

function ResultPanel({ result }: { result: ActionResult }) {
  const ok = result.outcome === 'allowed' || result.outcome === 'applied'
  const hold = result.outcome === 'needs_approval'
  const title = result.outcome === 'denied' ? 'Denied. Nothing has changed.'
    : hold ? 'Held for approval. Nothing has changed yet.'
      : result.outcome === 'applied' ? 'Applied.'
        : result.mode === 'dry_run' ? 'All rules pass. It would be carried out.'
          : 'Allowed.'
  return (
    <div className={cx('nao-result', ok && 'is-ok', hold && 'is-hold', result.outcome === 'denied' && 'is-deny')}>
      <div className="nao-result__tags">
        <span className={cx('nao-pill', ok && 'is-ok', hold && 'is-hold', result.outcome === 'denied' && 'is-deny')}>
          {result.outcome === 'applied' || (result.mode === 'dry_run' && ok) ? 'executed' : result.outcome.replace('_', ' ')}
        </span>
        {result.mode === 'dry_run' ? <span className="nao-pill">dry run</span> : null}
      </div>
      <p>{title}</p>
      {result.message && result.outcome !== 'allowed' ? (
        <ul><li>{result.outcome === 'denied' ? `denied: ${result.message}` : result.message}</li></ul>
      ) : null}
      {result.trace?.length ? (
        <div className="nao-trace">
          <h4>Rule trace</h4>
          <ul>
            {result.trace.map((t, i) => (
              <li key={`${t.when}-${i}`}>
                <code>{t.effect === 'approval' ? `${t.effect}:${t.role || ''}` : (t.when ? t.when.split(' ')[0] : t.effect)}</code>
                <span>{t.when || '—'}</span>
                <em>{t.fired ? (t.effect === 'deny' ? '→ deny' : t.effect === 'approval' ? '→ hold' : '→ fired') : 'did not fire'}</em>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  )
}

function ActionDetail({ oid, industry, action, actions, roles, people, onBack, onChanged }: {
  oid: string
  industry: ActionIndustry
  action: ActionDef
  actions: ActionDef[]
  roles: ActionRole[]
  people: ActionPerson[]
  onBack: () => void
  onChanged: () => void
}) {
  const toast = useToast()
  const [picked, setPicked] = useState(action.id)
  const [recordId, setRecordId] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [result, setResult] = useState<ActionResult | null>(null)
  const current = actions.find((a) => a.id === picked) ?? action
  const person = runnerFor(current, people)
  const options = useAsync(
    (signal) => api.actionOptions(oid, current.id, industry, signal),
    [oid, industry, current.id])

  useEffect(() => {
    setResult(null)
    setRecordId(options.data?.options?.[0]?.id ?? '')
  }, [current.id, options.data])

  const run = async (mode: 'dry' | 'run') => {
    if (!recordId || !person) return
    setBusy(mode)
    try {
      const body = { record_id: recordId, person_id: person.id, industry }
      const next = mode === 'dry'
        ? await api.actionDryRun(oid, current.id, body)
        : await api.actionRun(oid, current.id, body)
      setResult(next)
      onChanged()
      if (mode === 'run') options.reload()
      if (mode === 'run' && next.outcome === 'needs_approval') {
        toast.push({ title: 'Held for approval', message: next.message, tone: 'info' })
      }
    } catch (e) {
      toast.push({ title: 'Action failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="nao-detail">
      <button type="button" className="nao-back" onClick={onBack}>
        <ArrowLeft size={14} /> All actions
      </button>
      <div className="nao-detail__grid">
        <ul className="nao-rail" aria-label="Actions">
          {actions.map((a) => (
            <li key={a.id}>
              <button type="button" className={cx('nao-rail__item', a.id === current.id && 'is-on')}
                onClick={() => setPicked(a.id)}>
                <strong>{a.label}</strong>
                <code>{a.id}</code>
              </button>
            </li>
          ))}
        </ul>
        <div className="nao-workspace">
          <section className="nao-panel">
            <h3>{current.label}</h3>
            {!current.bound ? (
              <p className="nao-miss">No matching <strong>{current.entity}</strong> in this ontology’s data.</p>
            ) : (
              <label className="nao-pick">
                <span>{current.entity}</span>
                <select className="input" value={recordId}
                  onChange={(e) => { setRecordId(e.target.value); setResult(null) }}>
                  <option value="">Choose a {current.entity}…</option>
                  {(options.data?.options ?? []).map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}{o.status ? ` · ${o.status}` : ''}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <div className="nao-btns">
              <Button variant="secondary" disabled={!recordId || !!busy || !person} loading={busy === 'dry'}
                onClick={() => void run('dry')}>Dry run</Button>
              <Button variant="primary" disabled={!recordId || !!busy || !current.bound || !person}
                loading={busy === 'run'} onClick={() => void run('run')}>Run</Button>
            </div>
          </section>
          {result ? <ResultPanel result={result} /> : null}
          <section className="nao-panel">
            <h4>Rules</h4>
            {current.rules.length ? current.rules.map((rule, i) => (
              <RuleRow key={`${rule.effect}-${i}`} rule={rule} entity={current.entity} roles={roles} />
            )) : <p className="nao-empty-rules">No rules beyond the role check.</p>}
          </section>
        </div>
      </div>
    </div>
  )
}

function ApprovalsBlock({ oid, people, roles, tick, onChanged }: {
  oid: string
  people: ActionPerson[]
  roles: ActionRole[]
  tick: number
  onChanged: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState<string | null>(null)
  // All pending approvals (no acting-as filter).
  const state = useAsync((signal) => api.actionApprovals(oid, undefined, undefined, signal), [oid, tick])

  const decide = async (row: ActionApproval, decision: 'approve' | 'reject') => {
    const who = approverFor(row, people)
    if (!who) {
      toast.push({
        title: 'No approver',
        message: `Need someone with role ${roleLabel(roles, row.needed_role)}.`,
        tone: 'error',
      })
      return
    }
    setBusy(row.id)
    try {
      await api.actionDecide(oid, row.id, { person_id: who.id, decision })
      toast.push({
        title: decision === 'approve' ? 'Approved' : 'Rejected',
        message: `${row.action_label || row.action_id} · as ${who.name}`,
        tone: 'success',
      })
      onChanged()
      state.reload()
    } catch (e) {
      toast.push({ title: 'Could not decide', message: describeError(e).message, tone: 'error' })
    } finally {
      setBusy(null)
    }
  }

  if (state.initialLoading) return <LoadingState label="Loading approvals" />
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />

  const waiting = state.data?.waiting ?? []

  return (
    <section className="nao-approvals">
      <h3>Approvals</h3>
      <p>Requests held by rules for another role’s sign-off. Approving re-checks the rules, then applies the change.</p>
      {!waiting.length ? (
        <p className="muted">Nothing waiting. Run an action that needs approval and it will show up here.</p>
      ) : (
        <ul className="nao-queue">
          {waiting.map((row) => (
            <li key={row.id}>
              <div>
                <strong>{row.action_label || row.action_id}</strong>
                <span>{row.record_label || row.record_id}</span>
                <em>
                  from {row.requested_by}
                  {row.requested_by_role ? ` (${roleLabel(roles, row.requested_by_role)})` : ''}
                  {' · '}needs {roleLabel(roles, row.needed_role)}
                </em>
              </div>
              <div className="nao-queue__btns">
                <Button size="sm" variant="primary" icon={<Check size={13} />} disabled={busy === row.id}
                  onClick={() => void decide(row, 'approve')}>Approve</Button>
                <Button size="sm" variant="secondary" icon={<X size={13} />} disabled={busy === row.id}
                  onClick={() => void decide(row, 'reject')}>Reject</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/**
 * Governed Actions — card catalogue bound to this ontology’s data.
 * Dry run / Run use an allowed runner automatically; Approvals decide as the needed role.
 */
export function ActionsPanel({ oid, preferredRepo }: {
  oid: string
  preferredRepo?: string | null
}) {
  const industry = canonicalIndustry(preferredRepo)
  const [openId, setOpenId] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const listing = useAsync((signal) => api.actionsList(oid, industry, signal), [oid, industry, tick])

  const people = listing.data?.people ?? []
  const roles = listing.data?.roles ?? []
  const actions = useMemo(
    () => (listing.data?.actions ?? []).filter((a) => a.bound),
    [listing.data])

  if (listing.initialLoading && !listing.data) return <LoadingState label="Loading actions" />
  if (listing.error) return <ErrorState error={listing.error} onRetry={listing.reload} />
  if (!listing.data) {
    return <EmptyState title="No actions" description="Connect industry data to see governed actions." />
  }

  const open = actions.find((a) => a.id === openId) ?? null

  if (open) {
    return (
      <div className="nao">
        <ActionDetail oid={oid} industry={industry} action={open} actions={actions}
          roles={roles} people={people} onBack={() => setOpenId(null)}
          onChanged={() => setTick((t) => t + 1)} />
      </div>
    )
  }

  return (
    <div className="nao">
      <header className="nao__head">
        <div>
          <h2>Actions</h2>
          <p>The only way to change data. Every action is checked against its rules; a dry run shows which would fire without changing anything.</p>
        </div>
      </header>
      <ApprovalsBlock oid={oid} people={people} roles={roles} tick={tick}
        onChanged={() => setTick((t) => t + 1)} />
      {!actions.length ? (
        <EmptyState title="No matching actions"
          description="None of this industry’s actions bind to tables in this ontology yet." />
      ) : (
        <div className="nao-grid">
          {actions.map((a) => (
            <ActionCard key={a.id} action={a} roles={roles} onOpen={() => setOpenId(a.id)} />
          ))}
        </div>
      )}
    </div>
  )
}
