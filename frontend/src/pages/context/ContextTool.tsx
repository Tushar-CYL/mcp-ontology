import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, Brain, Plus, SearchX, X } from 'lucide-react'
import { api } from '../../api/client'
import type { CtxChart, CtxGraphNode, CtxGraphOverview, CtxInsights } from '../../api/types'
import { LayerAskAssistant, type AskSeed } from '../../components/LayerAskAssistant'
import { Button } from '../../components/Button'
import { EChart } from '../../components/EChart'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { useAsync } from '../../hooks/useAsync'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { formatCount } from '../../utils/onto'
import { chartOption, compact } from './charts'
import { ContextGraph } from './ContextGraph'

function contextSuggestions(
  name: string,
  graph: CtxGraphOverview | null | undefined,
  glance: CtxInsights | null | undefined,
): string[] {
  const out = [
    `What context surrounds the main entities in ${name}?`,
    'Which actions and events sit around the proved connections?',
  ]
  for (const q of graph?.questions ?? []) out.push(q)
  for (const k of (glance?.kpis ?? []).slice(0, 2)) {
    if (k.question) out.push(k.question)
  }
  return out.filter((t, i, a) => a.indexOf(t) === i).slice(0, 6)
}

/** Context = data glance + layered context graph (entities → actions → events). */
export function ContextTool() {
  useDocumentTitle('Context')
  const { oid } = useParams()
  const navigate = useNavigate()
  const list = useAsync((signal) => api.ontoList(signal), [])
  const ontologies = useMemo(() => list.data?.ontologies ?? [], [list.data])

  useEffect(() => {
    if (oid || !ontologies.length) return
    const latest = [...ontologies].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
    navigate(`/tools/context/${encodeURIComponent(latest.id)}`, { replace: true })
  }, [oid, ontologies, navigate])

  if (list.initialLoading && !list.data) return <div className="page"><LoadingState label="Loading" /></div>
  if (list.error) return <div className="page"><ErrorState error={list.error} onRetry={list.reload} /></div>
  if (!ontologies.length) {
    return (
      <div className="page">
        <PageHeader title="Context" />
        <EmptyState icon={Brain} title="Connect your data first"
          description="Build an ontology first. Context shows your data and the story graph around its connections."
          action={<Button variant="primary" icon={<Plus size={15} />} onClick={() => navigate('/tools/ontology/new')}>Connect data</Button>} />
      </div>
    )
  }
  if (!oid) return <div className="page"><LoadingState label="Opening" /></div>
  const current = ontologies.find((o) => o.id === oid)
  if (!current) {
    return (
      <div className="page">
        <PageHeader title="Context" />
        <EmptyState icon={SearchX} title="This data is no longer here"
          description={<>There is nothing called <code>{oid}</code>.</>}
          action={<Button variant="primary" onClick={() => navigate('/tools/context', { replace: true })}>Open the latest</Button>} />
      </div>
    )
  }
  return (
    <Workspace key={oid} oid={oid} name={current.name}
      choices={ontologies.map((o) => ({ id: o.id, name: o.name }))}
      onSwitch={(id) => navigate(`/tools/context/${encodeURIComponent(id)}`)} />
  )
}

function Workspace({ oid, name, choices, onSwitch }: {
  oid: string
  name: string
  choices: Array<{ id: string; name: string }>
  onSwitch: (id: string) => void
}) {
  const graph = useAsync((signal) => api.ctxGraph(oid, signal), [oid])
  const glance = useAsync((signal) => api.ctxInsights(oid, signal), [oid])
  const [seedAsk, setSeedAsk] = useState<AskSeed | null>(null)
  const [picked, setPicked] = useState<CtxGraphNode | null>(null)
  const openAsk = (q: AskSeed) => setSeedAsk(q)
  const askNode = (node: CtxGraphNode) => {
    if (!node.question) return
    openAsk({
      question: node.question,
      nodeId: node.id,
      seedFacts: node.seed_facts?.length ? node.seed_facts : undefined,
    })
  }
  const g = graph.data
  const data = glance.data
  const loading = (graph.initialLoading && !g) || (glance.initialLoading && !data)
  const error = graph.error || glance.error

  return (
    <div className="page page--fill layer-with-ask">
      <div className="layer-shell">
        <div className="layer-shell__main">
          <PageHeader title={name}
            actions={choices.length > 1 ? (
              <select className="input" value={oid} aria-label="Choose data" onChange={(e) => onSwitch(e.target.value)}>
                {choices.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            ) : null} />

          {loading ? <LoadingState label="Reading context" /> : null}
          {error && !g && !data ? <ErrorState error={error} onRetry={() => { graph.reload(); glance.reload() }} /> : null}

          {data?.kpis?.length ? (
            <section className="cx-kpis" aria-label="Key numbers from data">
              {data.kpis.map((k) => (
                <button key={k.label} type="button" className="cx-kpi" onClick={() => openAsk(k.question)}
                  title={`Ask: ${k.question}`}>
                  <span className="cx-kpi__value">{compact(k.value)}{k.unit ? <small> {k.unit}</small> : null}</span>
                  <span className="cx-kpi__label">{k.label}</span>
                </button>
              ))}
            </section>
          ) : null}

          {g ? (
            <section className="cg-shell">
              <div className="cg-toolbar" aria-label="Context summary">
                <span><b>{formatCount(g.summary.entities)}</b> entities</span>
                <span><b>{formatCount(g.summary.actions)}</b> actions</span>
                <span><b>{formatCount(g.summary.events)}</b> events</span>
                <span><b>{formatCount(g.summary.results)}</b> results</span>
                <span><b>{formatCount(g.summary.links)}</b> links</span>
              </div>
              <div className="cg-stage">
                <ContextGraph
                  nodes={g.nodes}
                  links={g.links}
                  selectedId={picked?.id ?? null}
                  onSelect={setPicked}
                />
                {picked ? (
                  <aside className="cg-detail" aria-label="Selected node">
                    <header>
                      <div>
                        <em>{picked.kind}</em>
                        <strong>{picked.label}</strong>
                      </div>
                      <button type="button" aria-label="Close" onClick={() => setPicked(null)}>
                        <X size={14} />
                      </button>
                    </header>
                    {picked.detail ? <p>{picked.detail}</p> : null}
                    {picked.question ? (
                      <Button size="sm" variant="primary" onClick={() => askNode(picked)}>
                        Ask about this
                      </Button>
                    ) : null}
                  </aside>
                ) : null}
              </div>
            </section>
          ) : null}

          {data?.charts?.length ? (
            <section className="cx-grid" aria-label="Charts from data">
              {data.charts.map((c) => (
                <ChartCard key={c.id} c={c} onAsk={() => openAsk(c.question)} />
              ))}
            </section>
          ) : null}
        </div>

        <LayerAskAssistant
          oid={oid}
          layer="context"
          seedQuestion={seedAsk}
          onSeedConsumed={() => setSeedAsk(null)}
          suggestions={contextSuggestions(name, g, data)}
          stats={(
            <p>
              Context · <b>{formatCount(g?.summary.entities ?? 0)}</b> entities
              {' '}· <b>{formatCount(data?.kpis.length ?? 0)}</b> numbers
              {' '}· <b>{formatCount(data?.charts.length ?? 0)}</b> charts.
            </p>
          )}
        />
      </div>
    </div>
  )
}

function ChartCard({ c, onAsk }: { c: CtxChart; onAsk: () => void }) {
  const option = useMemo(() => chartOption(c.kind, c.x, c.y, c.y_label, c.horizontal), [c])
  return (
    <article className="cx-card">
      <header>
        <h3>{c.title}</h3>
        {c.subtitle ? <p>{c.subtitle}</p> : null}
      </header>
      <EChart option={option} ariaLabel={c.title}
        height={c.horizontal ? Math.max(220, c.x.length * 26) : 240} />
      {c.question ? (
        <button type="button" className="cx-card__ask" onClick={onAsk}>
          <ArrowRight size={13} aria-hidden="true" /> {c.question}
        </button>
      ) : null}
    </article>
  )
}
