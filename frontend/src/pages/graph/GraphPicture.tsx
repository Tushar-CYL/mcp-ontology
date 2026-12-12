import { useCallback, useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, Globe2, Link2, Lock, Network, Plus, Route, Share2 } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { KgConnectionPage, KgEntity, KgGlobe, KgOverview, KgPath, KgPicture } from '../../api/types'
import { Button } from '../../components/Button'
import { DrawerClose } from '../../components/DrawerClose'
import { LayerSearchTools, textHit } from '../../components/LayerSearchTools'
import { LoadingState } from '../../components/LoadingState'
import { useToast } from '../../context/ToastContext'
import { useAsync } from '../../hooks/useAsync'
import { formatCount } from '../../utils/onto'
import { EntityPicker } from './EntityPicker'
import { ExploreCanvas } from './ExploreGraph'
import { GlobeGraph } from './GlobeGraph'
import { InfraGraph } from './InfraGraph'

type GNode = KgPicture['nodes'][number]
type GEdge = KgPicture['edges'][number]

// Cluster colours like a text-network product (EY yellow reserved for selection).
const PALETTE = ['#5B9BD5', '#70AD47', '#ED7D31', '#9c82d4', '#27acaa', '#FF6B6B', '#F2C94C', '#4ECDC4', '#A78BFA', '#F472B6']

/** The knowledge graph as a picture of real records. Click to see one; expand to grow. */
type View = 'globes' | 'flow' | 'explore'
const VIEWS: Array<{ id: View; label: string; icon: typeof Globe2; hint: string }> = [
  { id: 'flow', label: 'Record by record', icon: Network, hint: 'Interactive 2D knowledge graph of real records and their links' },
  { id: 'globes', label: 'Globes', icon: Globe2, hint: 'One globe per kind of thing, its records inside' },
  { id: 'explore', label: 'Connections', icon: Share2, hint: 'Concepts or source tables as linked bubbles' },
]

export function GraphPicture({ oid, overview }: { oid: string; overview?: KgOverview | null }) {
  const [view, setView] = useState<View>('flow')
  const globe = useAsync<KgGlobe>((signal) => api.kgGlobe(oid, signal), [oid])
  const first = useAsync((signal) => api.kgSample(oid, signal), [oid])
  const [gNodes, setGNodes] = useState<GNode[]>([])
  const [gEdges, setGEdges] = useState<GEdge[]>([])
  const [fNodes, setFNodes] = useState<GNode[]>([])
  const [fEdges, setFEdges] = useState<GEdge[]>([])
  const isExplore = view === 'explore'
  const isGlobe = view === 'globes'
  const nodes = isGlobe ? gNodes : fNodes
  const edges = isGlobe ? gEdges : fEdges
  const setNodes = isGlobe ? setGNodes : setFNodes
  const setEdges = isGlobe ? setGEdges : setFEdges
  const [selected, setSelected] = useState<GNode | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)

  useEffect(() => {
    if (globe.data) { setGNodes(globe.data.nodes); setGEdges(globe.data.edges) }
  }, [globe.data])
  // Record-by-record = one connected network across kinds. Prefer the denser
  // globe picture (every kind + real links); fall back to the sample.
  useEffect(() => {
    if (globe.data?.nodes?.length) {
      setFNodes(globe.data.nodes)
      setFEdges(globe.data.edges)
    } else if (first.data) {
      setFNodes(first.data.nodes)
      setFEdges(first.data.edges)
    }
  }, [globe.data, first.data])

  const [topicFilter, setTopicFilter] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  const merge = useCallback((pic: KgPicture) => {
    setNodes((ns) => [...ns, ...pic.nodes.filter((n) => !ns.some((x) => x.id === n.id))])
    setEdges((es) => [...es, ...pic.edges.filter((e) => !es.some((x) => x.id === e.id))])
  }, [setNodes, setEdges])

  const expand = async (n: Pick<GNode, 'set' | 'key'>) => {
    setBusy(true)
    setNote(null)
    try {
      const pic = await api.kgExpand(oid, n.set, n.key)
      const fresh = pic.nodes.filter((x) => !nodes.some((y) => y.id === x.id)).length
      merge(pic)
      setNote(fresh ? `Added ${fresh} connected record${fresh > 1 ? 's' : ''}.` : 'Everything it connects to is already shown.')
      return pic
    } catch (e) {
      setNote(describeError(e).message)
      return null
    } finally {
      setBusy(false)
    }
  }

  // The same colour for a kind of thing in every view: biggest kinds first.
  const order = useMemo(() => {
    const ranked = (globe.data?.things ?? []).map((t) => t.thing)
    const rest = [...new Set([...gNodes, ...fNodes].map((n) => n.thing))].filter((t) => !ranked.includes(t))
    return [...ranked, ...rest.sort()]
  }, [globe.data, gNodes, fNodes])
  const colours = useMemo(() => new Map(order.map((t, i) => [t, PALETTE[i % PALETTE.length]])), [order])
  const totals = useMemo(() => new Map((globe.data?.things ?? []).map((t) => [t.thing, t.records])), [globe.data])

  const byThing = useMemo(() => {
    const counts = new Map<string, number>()
    for (const n of fNodes) counts.set(n.thing, (counts.get(n.thing) ?? 0) + 1)
    const total = Math.max(fNodes.length, 1)
    return order
      .filter((t) => counts.has(t))
      .map((t) => ({ thing: t, count: counts.get(t)!, pct: Math.round((counts.get(t)! / total) * 100), colour: colours.get(t) ?? '#888' }))
  }, [fNodes, order, colours])

  const visibleNodes = useMemo(() => {
    return nodes.filter((n) => {
      if (topicFilter && n.thing !== topicFilter) return false
      return textHit(query, n.label || n.key, n.thing)
    })
  }, [nodes, topicFilter, query])
  const visibleIds = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes])
  const visibleEdges = useMemo(
    () => edges.filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target)),
    [edges, visibleIds],
  )

  const statements = useMemo(() => {
    const byId = new Map(fNodes.map((n) => [n.id, n]))
    return fEdges.slice(0, 80).map((e) => {
      const a = byId.get(e.source)
      const b = byId.get(e.target)
      return {
        id: e.id,
        sourceId: e.source,
        targetId: e.target,
        text: `[[${a?.label || a?.key || e.source}]] ${e.label || 'related to'} [[${b?.label || b?.key || e.target}]]`,
        link: e.label || 'relatedTo',
        fromThing: a?.thing ?? '',
        toThing: b?.thing ?? '',
      }
    }).filter((s) => s.fromThing)
  }, [fNodes, fEdges])

  const source = isExplore ? null : isGlobe ? globe : (globe.data ? globe : first)
  if (source?.initialLoading && !source.data) return <LoadingState label="Drawing the graph" />
  if (source && !source.data) return <p className="kgb__error">{describeError(source.error).message}</p>
  if (isExplore && !overview) return <LoadingState label="Drawing the graph" />
  const kinds = new Set(nodes.map((n) => n.thing)).size
  const blurb = isExplore
    ? 'Concepts or source tables as linked bubbles. Switch Terms / Tables on the canvas.'
    : isGlobe
      ? `${kinds} kinds · ${nodes.length} records · ${edges.length} links — each globe is one kind of thing`
      : 'One 3D knowledge graph of your real records. Orbit to explore, click a record for its source links, use topic chips to focus.'

  const short = (s: string, max = 64) => (s.length <= max ? s : `${s.slice(0, max - 1)}…`)
  const selectedStatements = selected
    ? statements
      .filter((s) => s.sourceId === selected.id || s.targetId === selected.id)
      .slice(0, 8)
      .map((s) => ({ ...s, text: short(s.text, 72) }))
    : []

  return (
    <section className="kgp" aria-label="The knowledge graph">
      {!isExplore ? (
        <LayerSearchTools
          placeholder="Search records…"
          countLabel={`${formatCount(visibleNodes.length)} of ${formatCount(nodes.length)} records`}
          query={query}
          onQueryChange={setQuery}
        />
      ) : null}
      <div className="kgp__bar">
        <div className="kgp__bar-start">
          <h2>{isExplore ? 'Connections' : isGlobe ? 'Globes' : 'Record by record'}</h2>
          <p className="kg-muted">{blurb}</p>
        </div>
        <div className="kgp__views" role="tablist" aria-label="How to draw the graph">
          {VIEWS.map((v) => {
            const Icon = v.icon
            return (
              <button key={v.id} type="button" role="tab" aria-selected={view === v.id} title={v.hint}
                className={view === v.id ? 'is-on' : undefined}
                onClick={() => { setView(v.id); setSelected(null); setNote(null); setTopicFilter(null) }}>
                <Icon size={14} aria-hidden="true" /> {v.label}
              </button>
            )
          })}
        </div>
        <div className="kgp__bar-end">
          {!isExplore ? (
            <div className="kgp__find">
              <EntityPicker oid={oid} label="Find a record" placeholder="Find a record to add"
                onPick={async (h) => {
                  const pic = await expand(h)
                  const hit = pic?.nodes.find((x) => x.set === h.set && x.key === h.key)
                  if (hit) setSelected(hit)
                }} />
            </div>
          ) : null}
        </div>
      </div>

      {isGlobe ? (
        <div className="kgp__legend">
          {[...colours.entries()].map(([thing, c]) => (
            <span key={thing}><i style={{ background: c }} /> {thing}</span>
          ))}
          <span className="kg-muted">{nodes.length} records shown{totals.size
            ? ` of ${[...totals.values()].reduce((a, b) => a + b, 0).toLocaleString()}` : ''}</span>
        </div>
      ) : null}

      <div className={view === 'flow' ? 'kgp__body kgp__body--stage' : 'kgp__body'}>
        {isExplore && overview ? (
          <div className="kgp__canvas kgp__canvas--globe kgp__canvas--explore">
            <ExploreCanvas overview={overview} />
          </div>
        ) : isGlobe ? (
          <div className="kgp__canvas kgp__canvas--globe">
            <GlobeGraph nodes={visibleNodes} edges={visibleEdges} colours={colours} order={order} totals={totals}
              mode="globes" selected={selected?.id ?? null}
              onSelect={(id) => setSelected(visibleNodes.find((n) => n.id === id) ?? null)} />
          </div>
        ) : (
          <div className="kgp__canvas kgp__canvas--flow kgp__canvas--infra kgp__canvas--stage">
            <InfraGraph nodes={visibleNodes} edges={visibleEdges} colours={colours}
              selected={selected?.id ?? null}
              topicFilter={topicFilter}
              onSelect={(id) => setSelected(visibleNodes.find((n) => n.id === id) ?? null)}
              onBackground={() => { setSelected(null); setTopicFilter(null) }} />

            <div className="kginfra-topics-float" aria-label="Topics">
              {byThing.slice(0, 8).map((t) => (
                <button key={t.thing} type="button"
                  className={topicFilter === t.thing ? 'is-on' : undefined}
                  style={{ ['--topic' as string]: t.colour }}
                  onClick={() => setTopicFilter((cur) => cur === t.thing ? null : t.thing)}>
                  <b>{t.pct}%</b> {t.thing}
                </button>
              ))}
              {topicFilter ? (
                <button type="button" className="kginfra-topics__clear" onClick={() => setTopicFilter(null)}>Clear</button>
              ) : null}
            </div>

            {selected ? (
              <aside className="kginfra-source-float" aria-label="Source for selected record">
                <header>
                  <h3>Source</h3>
                  <span>{selected.label || selected.key}</span>
                </header>
                <ul>
                  {selectedStatements.length ? selectedStatements.map((s) => (
                    <li key={s.id}>
                      <p>{s.text}</p>
                      <div className="kginfra-source__tags">
                        <span>{s.link}</span>
                      </div>
                    </li>
                  )) : <li className="kg-muted">No linked statements for this record.</li>}
                </ul>
              </aside>
            ) : null}
          </div>
        )}
        {!isExplore && selected ? (
          <RecordPanel oid={oid} node={selected} colour={colours.get(selected.thing)} busy={busy}
            onExpand={() => void expand(selected)} onClose={() => setSelected(null)}
            onOpen={async (ref) => {
              const pic = await expand(ref)
              const hit = pic?.nodes.find((x) => x.set === ref.set && x.key === ref.key)
              if (hit) setSelected(hit)
            }}
            onPath={(path) => {
              const steps = path.steps ?? []
              const pn: GNode[] = steps.map((st) => ({ id: `${st.set}|${st.key}`, set: st.set, key: st.key,
                thing: st.thing, label: st.label }))
              const pe: GEdge[] = steps.slice(1).map((st, i) => ({ id: `path:${pn[i].id}->${pn[i + 1].id}`,
                source: pn[i].id, target: pn[i + 1].id, label: st.via ?? '' }))
              merge({ nodes: pn, edges: pe })
              setNote(`Path drawn: ${steps.length - 1} step${steps.length === 2 ? '' : 's'}.`)
            }} />
        ) : null}
      </div>
      {note ? <p className="kg-muted">{note}</p> : null}
    </section>
  )
}

function RecordPanel({ oid, node, colour, busy, onExpand, onClose, onOpen, onPath }: {
  oid: string
  node: GNode
  colour?: string
  busy: boolean
  onExpand: () => void
  onClose: () => void
  onOpen: (ref: { set: string; key: string }) => void
  onPath: (path: KgPath) => void
}) {
  const toast = useToast()
  const e = useAsync((signal) => api.kgEntity(oid, node.set, node.key, signal), [oid, node.set, node.key])
  const life = useAsync((signal) => api.lifecycle(oid, signal), [oid])
  const canApprove = Boolean(life.data?.rbac?.can_approve ?? life.data?.rbac?.open_access ?? true)
  const [open, setOpen] = useState<string | null>(null)
  const [path, setPath] = useState<KgPath | null>(null)
  const [pathBusy, setPathBusy] = useState(false)
  const [pathError, setPathError] = useState<string | null>(null)
  const [linkKey, setLinkKey] = useState('')
  const [linkBusy, setLinkBusy] = useState(false)
  const findPath = async (to: { set: string; key: string }) => {
    setPathBusy(true)
    setPathError(null)
    try {
      const found = await api.kgPath(oid, { set: node.set, key: node.key }, to, 6)
      setPath(found)
      if (found.found) onPath(found)
    } catch (err) {
      setPathError(describeError(err).message)
    } finally {
      setPathBusy(false)
    }
  }
  return (
    <aside className="kgp__panel" aria-label="Record">
      <div className="kgp__panel-head">
        <span className="kgp__thing"><i style={{ background: colour }} /> {node.thing}</span>
        <DrawerClose onClose={onClose} />
      </div>
      <h3>{node.label ?? node.key}</h3>
      <Button size="sm" variant="primary" icon={<Plus size={14} />} loading={busy} onClick={onExpand}>
        Show its connections
      </Button>
      {e.data ? (
        <>
          {e.data.same_as?.resolved ? (
            <div className="kgp__sameas" role="status">
              <p className="kgp__sameas-title">
                <Link2 size={14} aria-hidden="true" /> Resolved identity
              </p>
              <p className="kg-muted">
                Canonical <code>{e.data.same_as.canonical}</code>
                {' · '}{e.data.same_as.members.length} keys count as one
              </p>
              <ul className="kgp__sameas-list">
                {e.data.same_as.members.map((k) => (
                  <li key={k} className={k === e.data!.key ? 'is-here' : undefined}>
                    <code>{k}</code>{k === e.data!.key ? ' (this record)' : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : canApprove ? (
            <div className="kgp__sameas">
              <p className="kgp__sameas-title">
                <Link2 size={14} aria-hidden="true" /> Same as…
              </p>
              <p className="kg-muted">Link another id of this {e.data.thing} so counts and context treat them as one.</p>
              <form
                className="kgp__sameas-form"
                onSubmit={(ev) => {
                  ev.preventDefault()
                  const other = linkKey.trim()
                  if (!other || other === e.data!.key || linkBusy) return
                  setLinkBusy(true)
                  void api.kgSameAsDecide(oid, {
                    thing: e.data!.thing,
                    a_key: e.data!.key,
                    b_key: other,
                    action: 'approve',
                  }).then(() => {
                    toast.push({ title: 'Same-as approved', message: 'KG, Semantic, and Context will honor this link.', tone: 'success' })
                    setLinkKey('')
                    e.reload()
                  }).catch((err) => {
                    toast.push({ title: 'Could not link', message: describeError(err).message, tone: 'error' })
                  }).finally(() => setLinkBusy(false))
                }}
              >
                <input
                  className="input"
                  value={linkKey}
                  onChange={(ev) => setLinkKey(ev.target.value)}
                  placeholder="Other record id"
                  aria-label="Other record id to mark as the same"
                />
                <Button type="submit" size="sm" variant="secondary" loading={linkBusy} disabled={!linkKey.trim()}>
                  Approve same-as
                </Button>
              </form>
            </div>
          ) : (
            <div className="kgp__sameas">
              <p className="kgp__sameas-title">
                <Link2 size={14} aria-hidden="true" /> Same as…
              </p>
              <p className="kg-muted">
                Approving identity links needs the approver role
                {life.data?.rbac?.role ? ` (you are ${life.data.rbac.role})` : ''}.
              </p>
            </div>
          )}
          <dl className="kgp__fields">
            {e.data.fields.slice(0, 10).map((f) => (
              <div key={f.column}>
                <dt>{f.label}</dt>
                <dd>{f.value === null || f.value === '' ? <span className="kg-muted">empty</span> : String(f.value)}
                  {f.personal ? <Lock size={11} aria-label="Personal data, masked" /> : null}</dd>
              </div>
            ))}
          </dl>
          <p className="kgp__hint">Linked records, by kind of link. Open one to see them all.</p>
          <ul className="kgp__links">
            {e.data.connections.map((c) => {
              const id = `${c.direction}:${c.link}`
              const count = c.direction === 'in' ? c.count : c.broken ? 0 : 1
              const isOpen = open === id
              return (
                <li key={id} className={isOpen ? 'is-open' : undefined}>
                  <button type="button" className="kgp__link" aria-expanded={isOpen} disabled={!count}
                    onClick={() => setOpen(isOpen ? null : id)}>
                    {isOpen ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
                    <span>{c.text}</span>
                    <strong>{c.direction === 'out' && c.broken ? 'missing' : count.toLocaleString('en-US')}</strong>
                  </button>
                  {isOpen && e.data ? <Linked oid={oid} entity={e.data} c={c} onOpen={onOpen} /> : null}
                </li>
              )
            })}
          </ul>
          <div className="kgp__path">
            <span className="kgp__hint"><Route size={13} aria-hidden="true" /> How is it connected to…</span>
            <EntityPicker oid={oid} label="Connected to" placeholder="Another record, by id or name"
              onPick={(h) => void findPath(h)} />
            {pathBusy ? <p className="kg-muted">Following the links…</p> : null}
            {pathError ? <p className="kgb__error">{pathError}</p> : null}
            {path && !pathBusy ? (
              path.found && path.steps ? (
                <ol className="kgp__chain">
                  {path.steps.map((st, i) => (
                    <li key={`${st.set}|${st.key}`}>
                      {i > 0 && st.via ? <span className="kg-muted">{st.via}</span> : null}
                      <button type="button" onClick={() => onOpen(st)}>{st.thing}: {st.label ?? st.key}</button>
                    </li>
                  ))}
                </ol>
              ) : <p className="kg-muted">{path.text ?? 'No chain of proven links joins them.'}</p>
            ) : null}
          </div>
        </>
      ) : <p className="kg-muted">Loading...</p>}
    </aside>
  )
}

/** Drill-down: the records linked through one link, 25 at a time, narrowed by a word. */
function Linked({ oid, entity, c, onOpen }: {
  oid: string
  entity: KgEntity
  c: KgEntity['connections'][number]
  onOpen: (ref: { set: string; key: string }) => void
}) {
  // Graph sources (RDF / triples) list their first few, as before.
  const graphOnly = entity.set.startsWith('graph:')
  const [q, setQ] = useState('')
  const [pages, setPages] = useState<KgConnectionPage[]>([])
  const [loading, setLoading] = useState(!graphOnly)
  const [err, setErr] = useState<string | null>(null)
  const load = useCallback(async (offset: number, word: string) => {
    setLoading(true)
    setErr(null)
    try {
      const page = await api.kgConnection(oid, entity.set, entity.key, c.link, offset, word)
      setPages((ps) => (offset ? [...ps, page] : [page]))
    } catch (e) {
      setErr(describeError(e).message)
    } finally {
      setLoading(false)
    }
  }, [oid, entity.set, entity.key, c.link])
  useEffect(() => {
    if (graphOnly) return undefined
    const t = setTimeout(() => void load(0, q), q ? 300 : 0)
    return () => clearTimeout(t)
  }, [graphOnly, load, q])
  const items = graphOnly ? c.items : pages.flatMap((p) => p.items)
  const last = pages[pages.length - 1]
  const matching = last ? last.matching : c.count
  return (
    <div className="kgp__drill">
      {!graphOnly && c.count > 10 ? (
        <input className="input" value={q} placeholder={`Find one of the ${c.count.toLocaleString('en-US')}`}
          aria-label="Find a linked record" onChange={(ev) => setQ(ev.target.value)} />
      ) : null}
      {err ? <p className="kgb__error">{err}</p> : null}
      <ul>
        {items.map((it) => (
          <li key={`${it.set}|${it.key}`}>
            <button type="button" onClick={() => onOpen(it)} title="Add to the picture and open it">
              {it.label ?? it.key}
            </button>
          </li>
        ))}
      </ul>
      {loading ? <p className="kg-muted">Loading…</p> : null}
      {!graphOnly && !loading && items.length < matching ? (
        <Button size="sm" variant="ghost" onClick={() => void load(items.length, q)}>
          Show more ({(matching - items.length).toLocaleString('en-US')} left)
        </Button>
      ) : null}
      {!graphOnly && !loading && q && !matching ? <p className="kg-muted">None match “{q}”.</p> : null}
    </div>
  )
}
