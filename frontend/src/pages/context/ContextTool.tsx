import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Brain, MessageSquare, Plus, SearchX, X } from 'lucide-react'
import { api } from '../../api/client'
import type { CtxGraphNode, CtxGraphOverview, CtxInsights } from '../../api/types'
import { LayerAskAssistant, type AskSeed } from '../../components/LayerAskAssistant'
import { Button } from '../../components/Button'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { PageHeader } from '../../components/PageHeader'
import { useAsync } from '../../hooks/useAsync'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { formatCount } from '../../utils/onto'
import {
  ContextGraph,
  KIND_META,
  displayLabel,
  flowNeighbors,
  formatCtxValue,
  kindOf,
  linkVerb,
  pickNodes,
  uniqueLinkLabels,
} from './ContextGraph'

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

/** Context = network map + kind/link filters + detail + ask drawer. */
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
          description="Build an ontology first. Context shows how meaning flows through your data."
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
    <Workspace key={oid} oid={oid} name={current.name} />
  )
}

function Workspace({ oid, name }: {
  oid: string
  name: string
}) {
  const graph = useAsync((signal) => api.ctxGraph(oid, signal), [oid])
  const glance = useAsync((signal) => api.ctxInsights(oid, signal), [oid])
  const [seedAsk, setSeedAsk] = useState<AskSeed | null>(null)
  const [picked, setPicked] = useState<CtxGraphNode | null>(null)
  const [askOpen, setAskOpen] = useState(false)
  const [kindOn, setKindOn] = useState<Record<string, boolean>>({
    entity: true, action: true, event: true, result: true,
  })
  const [relOn, setRelOn] = useState<Record<string, boolean>>({})

  const g = graph.data
  const data = glance.data
  const loading = graph.initialLoading && !g
  const error = graph.error

  const relLabels = useMemo(
    () => (g ? uniqueLinkLabels(g.links) : []),
    [g],
  )

  useEffect(() => {
    if (!relLabels.length) return
    setRelOn((prev) => {
      const next = { ...prev }
      let changed = false
      for (const r of relLabels) {
        if (next[r] === undefined) {
          next[r] = true
          changed = true
        }
      }
      return changed ? next : prev
    })
  }, [relLabels])

  const enabledKinds = useMemo(
    () => new Set(Object.entries(kindOn).filter(([, on]) => on).map(([k]) => k)),
    [kindOn],
  )
  const enabledRels = useMemo(
    () => new Set(Object.entries(relOn).filter(([, on]) => on).map(([k]) => k)),
    [relOn],
  )

  const openAsk = (q: AskSeed) => {
    setSeedAsk(q)
    setAskOpen(true)
  }
  const askNode = (node: CtxGraphNode) => {
    if (!node.question) {
      setAskOpen(true)
      return
    }
    openAsk({
      question: node.question,
      nodeId: node.id,
      seedFacts: node.seed_facts?.length ? node.seed_facts : undefined,
    })
  }

  const visibleCount = useMemo(() => {
    if (!g) return { nodes: 0, links: 0 }
    const shown = pickNodes(g.nodes).filter((n) => enabledKinds.has(kindOf(n)))
    const ids = new Set(shown.map((n) => n.id))
    const links = g.links.filter(
      (l) => ids.has(l.source) && ids.has(l.target) && enabledRels.has(linkVerb(l.label)),
    )
    return { nodes: shown.length, links: links.length }
  }, [g, enabledKinds, enabledRels])

  return (
    <div className="page page--fill cx-page">
      {loading ? <LoadingState label="Reading context" /> : null}
      {error && !g ? <ErrorState error={error} onRetry={() => { graph.reload(); glance.reload() }} /> : null}

      {g ? (
        <section className="cg-shell">
          <div className={`cg-stage${picked ? ' cg-stage--split' : ''}`}>
            <aside className="cg-legend" aria-label="Filter kinds and links">
              <h3>Kinds</h3>
              <ul className="cg-legend__list">
                {Object.entries(KIND_META).map(([key, meta]) => (
                  <li key={key}>
                    <label className="cg-legend__row">
                      <input
                        type="checkbox"
                        checked={kindOn[key] !== false}
                        onChange={() => setKindOn((s) => ({ ...s, [key]: !s[key] }))}
                      />
                      <i style={{ background: meta.color }} aria-hidden="true" />
                      <span>{meta.label}</span>
                    </label>
                  </li>
                ))}
              </ul>
              <h3>Links</h3>
              <p className="cg-legend__count">
                <b>{formatCount(visibleCount.nodes)}</b> shown · <b>{formatCount(visibleCount.links)}</b> links
              </p>
              {relLabels.length ? (
                <ul className="cg-legend__list cg-legend__list--rels">
                  {relLabels.map((r) => (
                    <li key={r}>
                      <label className="cg-legend__row">
                        <input
                          type="checkbox"
                          checked={relOn[r] !== false}
                          onChange={() => setRelOn((s) => ({ ...s, [r]: s[r] === false }))}
                        />
                        <span>{r}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              ) : null}
            </aside>

            <div className="cg-stage__graph">
              <ContextGraph
                nodes={g.nodes}
                links={g.links}
                selectedId={picked?.id ?? null}
                onSelect={setPicked}
                enabledKinds={enabledKinds}
                enabledRels={enabledRels.size ? enabledRels : new Set(relLabels)}
              />
            </div>

            {picked ? (
              <FlowExpand
                focus={picked}
                nodes={g.nodes}
                links={g.links}
                onClose={() => setPicked(null)}
                onAsk={() => askNode(picked)}
                onPick={setPicked}
              />
            ) : null}
          </div>
        </section>
      ) : null}

      <button
        type="button"
        className="cx-ask-fab"
        aria-label="Open ask assistant"
        aria-expanded={askOpen}
        onClick={() => setAskOpen(true)}
      >
        <MessageSquare size={18} aria-hidden="true" />
        <span>Ask</span>
      </button>

      {askOpen ? (
        <div className="cx-ask-layer cx-ask-layer--right" role="presentation">
          <button type="button" className="cx-ask-scrim" aria-label="Close ask" onClick={() => setAskOpen(false)} />
          <aside className="cx-ask-drawer cx-ask-drawer--right" role="dialog" aria-modal="true" aria-label="Ask about context">
            <header className="cx-ask-drawer__head">
              <strong>Ask · Context</strong>
              <button type="button" aria-label="Close" onClick={() => setAskOpen(false)}>
                <X size={16} />
              </button>
            </header>
            <div className="cx-ask-drawer__body">
              <LayerAskAssistant
                oid={oid}
                layer="context"
                seedQuestion={seedAsk}
                onSeedConsumed={() => setSeedAsk(null)}
                suggestions={contextSuggestions(name, g, data)}
                stats={(
                  <p>
                    Context · <b>{formatCount(g?.summary.entities ?? 0)}</b> entities
                    {' '}· <b>{formatCount(g?.summary.links ?? 0)}</b> links
                  </p>
                )}
              />
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  )
}

function FlowExpand({ focus, nodes, links, onClose, onAsk, onPick }: {
  focus: CtxGraphNode
  nodes: CtxGraphNode[]
  links: CtxGraphLinkLike[]
  onClose: () => void
  onAsk: () => void
  onPick: (n: CtxGraphNode) => void
}) {
  const { groups, edges } = flowNeighbors(focus, nodes, links)
  const meta = KIND_META[kindOf(focus)]
  return (
    <aside className="cg-expand" aria-label="Selected node">
      <header className="cg-expand__head">
        <div>
          <em style={meta ? { color: meta.color } : undefined}>{meta?.label || kindOf(focus)}</em>
          <strong>{focus.label}</strong>
        </div>
        <button type="button" aria-label="Close" onClick={onClose}><X size={16} /></button>
      </header>
      {focus.detail ? <p className="cg-expand__detail">{focus.detail}</p> : null}
      {focus.value != null ? (
        <p className="cg-expand__value">{formatCtxValue(Number(focus.value))}</p>
      ) : null}

      <div className="cg-expand__flow">
        {groups.map((g) => (
          <div key={g.kind} className={`cg-expand__lane is-${g.kind}`}>
            <h4>{g.title}</h4>
            <ul>
              {g.items.map((n) => (
                <li key={n.id} className={n.id === focus.id ? 'is-focus' : undefined}>
                  <button type="button" className="cg-expand__pick" onClick={() => onPick(n)}>
                    <span>{displayLabel(n, 28)}</span>
                    {n.value != null ? <b>{formatCtxValue(Number(n.value))}</b> : null}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      {edges.length ? (
        <div className="cg-expand__edges">
          <h4>Connections</h4>
          <ul>
            {edges.slice(0, 14).map((e, i) => (
              <li key={`${e.from}-${e.to}-${i}`}>
                <span>{e.from}</span>
                <em>{e.label}</em>
                <span>{e.to}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <Button size="sm" variant="primary" onClick={onAsk}>Ask about this</Button>
    </aside>
  )
}

type CtxGraphLinkLike = import('../../api/types').CtxGraphLink
