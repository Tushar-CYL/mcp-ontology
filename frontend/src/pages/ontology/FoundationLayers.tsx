import { useEffect, useMemo, useState } from 'react'
import { Check, GitBranch, Layers3, RefreshCw, Search, Workflow } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { KnowledgeItem, KnowledgeStatus } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { useToast } from '../../context/ToastContext'
import { useAsync } from '../../hooks/useAsync'
import { cx } from '../../utils/cx'
import { formatCount } from '../../utils/onto'

const INDUSTRIES = [
  { id: 'cpg', label: 'CPG / FMCG' },
  { id: 'pharma', label: 'Pharma / Life Sciences' },
  { id: 'retail', label: 'Retail' },
] as const

/** The old personal-care seed is the formulation slice of the CPG chain. */
function canonicalRepo(repo?: string | null): string | null {
  if (!repo) return null
  if (repo === 'cpg_personal_care') return 'cpg'
  return repo
}

function norm(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, ' ').replace(/\s+/g, ' ').trim()
}

export type ChainThing = { name: string; records: number }

function matchedThing(item: KnowledgeItem, things: ChainThing[]): ChainThing | undefined {
  const keys = new Set([termOf(item), ...synonymsOf(item)].map(norm).filter(Boolean))
  return things.find((t) => keys.has(norm(t.name)))
}

function stagePicture(stage: KnowledgeItem, items: KnowledgeItem[], things: ChainThing[]) {
  const children = items.filter((i) => i.payload?.stage_id === stage.id
    && (i.payload?.kind === 'entity' || i.payload?.kind === 'area'))
  const hits = children.flatMap((item) => {
    const thing = matchedThing(item, things)
    return thing ? [{ item, thing }] : []
  })
  const records = hits.reduce((n, h) => n + h.thing.records, 0)
  return { hits, records }
}

function chainInsight(stages: KnowledgeItem[], items: KnowledgeItem[], things: ChainThing[]): string {
  if (!stages.length) return ''
  if (!things.length) return 'Connect data to see which stages this file actually reaches.'
  const rows = stages.map((stage) => ({ stage, ...stagePicture(stage, items, things) }))
  const hit = rows.filter((r) => r.hits.length)
  const miss = rows.filter((r) => !r.hits.length)
  if (!hit.length) {
    return 'Nothing in this file matches this industry chain. The names below are the industry map, not findings from your tables.'
  }
  const covered = hit.map((r) => {
    const names = r.hits.slice(0, 3).map((h) => `${termOf(h.item)} (${formatCount(h.thing.records)})`)
    const more = r.hits.length > 3 ? `, +${r.hits.length - 3} more` : ''
    return `${termOf(r.stage)} — ${names.join(', ')}${more}`
  })
  let text = `This file reaches ${hit.length} of ${stages.length} stages. ${covered.join('. ')}.`
  if (miss.length) text += ` No records for ${miss.map((r) => termOf(r.stage)).join(', ')}.`
  return text
}
const STATUS_TONE: Record<KnowledgeStatus, 'teal' | 'amber' | 'indigo' | 'slate' | 'neutral'> = {
  Draft: 'slate',
  'In Review': 'amber',
  Approved: 'teal',
  Published: 'indigo',
}

function termOf(item: KnowledgeItem): string {
  const p = item.payload || {}
  return String(p.term ?? p.name ?? item.id)
}

function defOf(item: KnowledgeItem): string {
  return String(item.payload?.definition ?? '')
}

function synonymsOf(item: KnowledgeItem): string[] {
  const syn = item.payload?.synonyms
  return Array.isArray(syn) ? syn.map(String).filter(Boolean) : []
}

/** Only Draft / In Review need steward actions. Approved & Published are read-only. */
function reviewActions(status: KnowledgeStatus): KnowledgeStatus[] {
  if (status === 'Draft') return ['In Review', 'Approved']
  if (status === 'In Review') return ['Approved', 'Draft']
  return []
}

function useIndustry(preferred?: string | null) {
  const initial = canonicalRepo(preferred)
  const [repo, setRepo] = useState<string | null>(initial)
  useEffect(() => { setRepo(canonicalRepo(preferred)) }, [preferred])
  return { repo, setRepo }
}

function StatusBadge({ status }: { status: KnowledgeStatus }) {
  return <Badge tone={STATUS_TONE[status] ?? 'neutral'}>{status}</Badge>
}

function ReviewButtons({ item, busy, onStatus }: {
  item: KnowledgeItem
  busy: boolean
  onStatus: (status: KnowledgeStatus) => void
}) {
  const actions = reviewActions(item.approval_status)
  if (!actions.length) return null
  return (
    <div className="found__card-actions">
      {actions.map((s) => (
        <Button key={s} size="sm"
          variant={s === 'Approved' ? 'primary' : 'secondary'}
          disabled={busy}
          onClick={() => onStatus(s)}>
          {s === 'Approved' ? <><Check size={13} /> Approve</> : s === 'In Review' ? 'Send to review' : 'Back to draft'}
        </Button>
      ))}
    </div>
  )
}

/**
 * Domain = business glossary (research: Atlan / Collate / Datahub pattern).
 * Compact list + detail. Approve only for Draft / In Review.
 */
export function DomainPanel({ preferredRepo, things = [] }: {
  preferredRepo?: string | null
  things?: ChainThing[]
}) {
  const toast = useToast()
  const { repo, setRepo } = useIndustry(preferredRepo)
  const [tick, setTick] = useState(0)
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const found = useAsync(
    (signal) => (repo ? api.knowledgeFoundation(repo, signal) : Promise.resolve(null)),
    [repo, tick])

  const items = useMemo(() => {
    let all = found.data?.domain ?? []
    const needle = q.trim().toLowerCase()
    if (needle) {
      all = all.filter((i) => {
        const blob = `${termOf(i)} ${defOf(i)} ${i.id} ${synonymsOf(i).join(' ')}`.toLowerCase()
        return blob.includes(needle)
      })
    }
    return all
  }, [found.data, q])

  const stages = items.filter((i) => i.payload?.kind === 'stage')
    .sort((a, b) => Number(a.payload?.order || 0) - Number(b.payload?.order || 0))
  const selected = items.find((i) => i.id === picked)
    ?? stages[0]
    ?? null

  const setStatus = async (item: KnowledgeItem, status: KnowledgeStatus) => {
    if (!repo) return
    setBusy(item.id)
    try {
      await api.knowledgeSetStatus(repo, 'domain', item.id, { status, by: 'you' })
      setTick((t) => t + 1)
      toast.push({ title: `${termOf(item)} → ${status}`, tone: 'success' })
    } catch (e) {
      toast.push({ title: 'Could not update status', message: describeError(e).message, tone: 'error' })
    } finally {
      setBusy(null)
    }
  }

  if (!repo) {
    return (
      <EmptyState icon={Layers3} title="No industry foundation"
        description="This ontology was built from the data alone. Choose CPG, Pharma, or Retail when you connect a dataset, and Domain will show that value chain." />
    )
  }
  if (found.initialLoading) return <LoadingState label="Loading the value chain" />
  if (found.error) return <ErrorState error={found.error} onRetry={found.reload} />

  const needsReview = (found.data?.domain ?? []).filter((i) => i.approval_status === 'Draft' || i.approval_status === 'In Review').length
  const board = stages.length ? stages : []
  const insight = chainInsight(board, items, things)

  return (
    <div className="found found--chain">
      <header className="found__bar">
        <div className="found__bar-left">
          <strong>Domain</strong>
          <span className="muted">{found.data?.label || 'Industry value chain'}</span>
          {needsReview ? <Badge tone="amber">{needsReview} to review</Badge> : null}
        </div>
        <div className="found__bar-right">
          <select className="input input--sm" value={repo} aria-label="Industry foundation"
            onChange={(e) => setRepo(e.target.value)}>
            {INDUSTRIES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
          <Button size="sm" variant="ghost" icon={<RefreshCw size={14} />}
            onClick={() => setTick((t) => t + 1)}>Refresh</Button>
        </div>
      </header>

      {insight ? <p className="chain__insight">{insight}</p> : null}

      <div className="found__toolbar">
        <label className="found__search">
          <Search size={14} aria-hidden="true" />
          <input className="input input--sm" value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="Search the chain" aria-label="Search the chain" />
        </label>
      </div>

      {!board.length ? (
        <EmptyState icon={Layers3} title="No value chain"
          description="This foundation has no stages yet." />
      ) : (
        <div className="chain" aria-label="Domain value chain">
          {board.map((stage, index) => {
            const areas = items.filter((i) => i.payload?.stage_id === stage.id && i.payload?.kind === 'area')
            const entities = items.filter((i) => i.payload?.stage_id === stage.id && i.payload?.kind === 'entity')
            const picture = stagePicture(stage, items, things)
            return (
              <section key={stage.id} className={cx('chain__col', picture.hits.length > 0 && 'is-hit', selected?.id === stage.id && 'is-on')}>
                <button type="button" className="chain__stage" onClick={() => setPicked(stage.id)}>
                  <span className="chain__num">{index + 1}</span>
                  <span>{termOf(stage)}</span>
                  <em>{picture.hits.length ? `${picture.hits.length} in this file · ${formatCount(picture.records)} records` : 'No records in this file'}</em>
                </button>
                <ul>
                  {areas.map((area) => (
                    <li key={area.id}>
                      <button type="button"
                        className={cx('chain__chip', selected?.id === area.id && 'is-on', matchedThing(area, things) && 'is-hit')}
                        onClick={() => setPicked(area.id)}>
                        {termOf(area)}
                        {matchedThing(area, things) ? <small>{formatCount(matchedThing(area, things)!.records)}</small> : null}
                      </button>
                    </li>
                  ))}
                  {entities.map((entity) => (
                    <li key={entity.id}>
                      <button type="button"
                        className={cx('chain__chip is-entity', selected?.id === entity.id && 'is-on', matchedThing(entity, things) && 'is-hit')}
                        onClick={() => setPicked(entity.id)}>
                        {termOf(entity)}
                        {matchedThing(entity, things) ? <small>{formatCount(matchedThing(entity, things)!.records)}</small> : null}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )
          })}
        </div>
      )}

      {selected ? (
        <article className="found__detail">
          <div className="found__card-top">
            <h3>{termOf(selected)}</h3>
            <StatusBadge status={selected.approval_status} />
          </div>
          <p>{(() => {
            const hit = matchedThing(selected, things)
            if (hit) return `${formatCount(hit.records)} records in this file. ${defOf(selected)}`
            if (selected.payload?.kind === 'stage') {
              const picture = stagePicture(selected, items, things)
              if (picture.hits.length) {
                return picture.hits.map((h) => `${termOf(h.item)}: ${formatCount(h.thing.records)} records`).join('. ') + '.'
              }
              return `No records in this file for ${termOf(selected)}. ${defOf(selected)}`
            }
            return defOf(selected) || 'No definition yet.'
          })()}</p>
          {synonymsOf(selected).length && selected.payload?.kind === 'area' ? (
            <p className="muted">{synonymsOf(selected).join(' · ')}</p>
          ) : null}
          <div className="found__meta">
            {(selected.provenance || []).map((p) => <span key={p} className="found__tag">{p}</span>)}
          </div>
          <ReviewButtons item={selected} busy={busy === selected.id}
            onStatus={(s) => setStatus(selected, s)} />
        </article>
      ) : null}
    </div>
  )
}

/**
 * Process = activity spine + rework loops (research: BPMN stage strip + detail).
 * Compact horizontal flow; approve only when Draft / In Review.
 */
export function ProcessPanel({ preferredRepo, things = [] }: {
  preferredRepo?: string | null
  things?: ChainThing[]
}) {
  const toast = useToast()
  const { repo, setRepo } = useIndustry(preferredRepo)
  const [tick, setTick] = useState(0)
  const [picked, setPicked] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const found = useAsync(
    (signal) => (repo ? api.knowledgeFoundation(repo, signal) : Promise.resolve(null)),
    [repo, tick])

  const stages = found.data?.flow?.stages ?? found.data?.process ?? []
  const loops = found.data?.flow?.loops ?? []
  const selected = stages.find((i) => i.id === picked) ?? stages[0] ?? null
  const areas = (found.data?.domain ?? []).filter((i) => i.payload?.kind === 'area' && i.payload?.stage_id === selected?.id)

  const setStatus = async (item: KnowledgeItem, status: KnowledgeStatus) => {
    if (!repo) return
    setBusy(item.id)
    try {
      await api.knowledgeSetStatus(repo, 'process', item.id, { status, by: 'you' })
      setTick((t) => t + 1)
      toast.push({ title: `${termOf(item)} → ${status}`, tone: 'success' })
    } catch (e) {
      toast.push({ title: 'Could not update status', message: describeError(e).message, tone: 'error' })
    } finally {
      setBusy(null)
    }
  }

  if (!repo) {
    return (
      <EmptyState icon={Workflow} title="No industry foundation"
        description="This ontology was built from the data alone. Choose CPG, Pharma, or Retail when you connect a dataset, and Process will show that value chain in order." />
    )
  }
  if (found.initialLoading) return <LoadingState label="Loading the value chain" />
  if (found.error) return <ErrorState error={found.error} onRetry={found.reload} />

  const insight = chainInsight(stages, found.data?.domain ?? [], things)

  return (
    <div className="found found--chain">
      <header className="found__bar">
        <div className="found__bar-left">
          <strong>Process</strong>
          <span className="muted">{found.data?.label || 'Value chain'}</span>
        </div>
        <div className="found__bar-right">
          <select className="input input--sm" value={repo} aria-label="Industry foundation"
            onChange={(e) => setRepo(e.target.value)}>
            {INDUSTRIES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
          <Button size="sm" variant="ghost" icon={<RefreshCw size={14} />}
            onClick={() => setTick((t) => t + 1)}>Refresh</Button>
        </div>
      </header>

      {insight ? <p className="chain__insight">{insight}</p> : null}

      {loops.length ? (
        <div className="found__loops" aria-label="Rework loops">
          <GitBranch size={14} aria-hidden="true" />
          {loops.map((l, i) => (
            <span key={`${l.from}-${l.to}-${i}`} className="found__loop">
              {l.from} <em>{l.predicate.replace(/_/g, ' ')}</em> {l.to}
            </span>
          ))}
        </div>
      ) : null}

      {!stages.length ? (
        <EmptyState icon={Workflow} title="No process"
          description="This foundation has no stages yet." />
      ) : (
        <>
          <ol className="found__spine" aria-label="Process stages">
            {stages.map((item, i) => {
              const picture = stagePicture(item, found.data?.domain ?? [], things)
              return (
                <li key={item.id}>
                  <button type="button"
                    className={cx('found__spine-step', selected?.id === item.id && 'is-on', picture.hits.length > 0 && 'is-hit')}
                    onClick={() => setPicked(item.id)}>
                    <span className="found__spine-num">{i + 1}</span>
                    <span className="found__spine-label">{termOf(item)}</span>
                  </button>
                  {i < stages.length - 1 ? <span className="found__spine-arrow" aria-hidden="true">→</span> : null}
                </li>
              )
            })}
          </ol>

          {selected ? (
            <article className="found__detail">
              <div className="found__card-top">
                <h3>{termOf(selected)}</h3>
                <StatusBadge status={selected.approval_status} />
              </div>
              <p>{defOf(selected) || 'No definition yet.'}</p>
              {areas.length ? (
                <p className="muted">{areas.map((a) => termOf(a)).join(' · ')}</p>
              ) : null}
              <div className="found__meta">
                {(selected.provenance || []).map((p) => <span key={p} className="found__tag">{p}</span>)}
              </div>
              <ReviewButtons item={selected} busy={busy === selected.id}
                onStatus={(s) => setStatus(selected, s)} />
            </article>
          ) : null}
        </>
      )}
    </div>
  )
}
