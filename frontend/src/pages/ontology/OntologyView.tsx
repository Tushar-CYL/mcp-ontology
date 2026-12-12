import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight, Check, ChevronLeft, CircleCheck, CircleDashed, KeyRound,
  Link2, List, Lock, MessageSquare, Pencil, Plus, Search, ShieldCheck, TriangleAlert, X,
} from 'lucide-react'
import { api, describeError } from '../../api/client'
import type {
  OntoCheck, OntoDrySuggestion, OntoField, OntoInterface, OntoThing, OntoView as View,
} from '../../api/types'
import { Button } from '../../components/Button'
import { DrawerClose } from '../../components/DrawerClose'
import { ProvenanceDrawer, type Evidence } from '../../components/ProvenanceDrawer'
import { evidenceForField, evidenceForLink, evidenceForThing } from '../../components/provenanceBuilders'
import { useToast } from '../../context/ToastContext'
import { cx } from '../../utils/cx'
import {
  CHECK, SET_BY, conflictCount, filterFields,
  formatCount, matchLabel, relatedThings, thingProof,
} from '../../utils/onto'
import { AskAboutButton, OntologyAssistant } from './OntologyAssistant'
import { OntoMap } from './OntoMap'
import { WhatDepends } from '../../components/WhatDepends'
export type Tab = 'overview' | 'map'

const CHECK_ICON: Record<OntoCheck, typeof CircleCheck> = {
  verified: CircleCheck, conflict: TriangleAlert, unchecked: CircleDashed,
}

/** The ontology: overview (things and fields), map, and how to use it. */
export function OntologyView({ view, tab, onTab, onChange, onNew, onAll }: {
  view: View
  tab: Tab
  onTab: (tab: Tab) => void
  onChange: (next?: View) => void
  onDeleted: () => void
  /** Kept for callers; dataset switch lives in AppShell. */
  oid?: string
  others?: Array<{ id: string; name: string }>
  onSwitch?: (id: string) => void
  onNew?: () => void
  onAll?: () => void
}) {
  const [selected, setSelected] = useState<string | null>(null)
  const [onlyConflicts, setOnlyConflicts] = useState(false)
  const [seedAsk, setSeedAsk] = useState<string | null>(null)
  const [askOpen, setAskOpen] = useState(false)
  const [toolsHost, setToolsHost] = useState<HTMLDivElement | null>(null)
  const [countHost, setCountHost] = useState<HTMLDivElement | null>(null)
  const [topHost, setTopHost] = useState<HTMLElement | null>(null)
  const showListTools = tab === 'overview' && !selected

  useEffect(() => {
    setTopHost(document.getElementById('topbar-workspace'))
    return () => setTopHost(null)
  }, [])

  /** Open the right-side ask drawer (same pattern as Context). */
  const openAsk = (question?: string) => {
    if (question) setSeedAsk(question)
    setAskOpen(true)
  }

  const locked = tab === 'overview' || tab === 'map'
  // Dataset switch lives in AppShell; this slot is term count / search / filter / All / New.
  const toolbar = (
    <div className="onto-toolbar onto-toolbar--topbar">
      <div
        className="onto-toolbar__count"
        ref={setCountHost}
        hidden={!showListTools}
        aria-hidden={!showListTools}
      />
      <div
        className="onto-toolbar__tools"
        ref={setToolsHost}
        hidden={!showListTools}
        aria-hidden={!showListTools}
      />
      {onAll ? <Button variant="ghost" size="sm" icon={<List size={14} />} onClick={onAll}>All</Button> : null}
      {onNew ? <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={onNew}>New</Button> : null}
    </div>
  )

  // Overview / Map live in the Ontology side-nav — no duplicate top tabs.
  return (
    <div className={cx('onto', locked ? 'onto--locked' : 'onto--scroll')}>
      {topHost ? createPortal(toolbar, topHost) : null}
      <div className="onto-shell">
        <div className="onto-shell__main">
          {tab === 'overview' ? (
            <Explorer view={view} selected={selected} onSelect={setSelected}
              onlyConflicts={onlyConflicts} onOnlyConflicts={setOnlyConflicts} onChange={onChange}
              onAskAbout={openAsk}
              toolsHost={showListTools ? toolsHost : null}
              countHost={showListTools ? countHost : null} />
          ) : null}
          {tab === 'map' ? (
            <div className="onto-fill">
              <OntoMap view={view} selected={view.things.find((t) => t.key === selected)?.name}
                onOpen={(key) => { setSelected(key); onTab('overview') }} />
            </div>
          ) : null}
        </div>
      </div>

      <button
        type="button"
        className="cx-ask-fab"
        aria-label="Open ask assistant"
        aria-expanded={askOpen}
        onClick={() => openAsk()}
      >
        <MessageSquare size={18} aria-hidden="true" />
        <span>Ask</span>
      </button>

      {askOpen ? (
        <div className="cx-ask-layer cx-ask-layer--right" role="presentation">
          <button type="button" className="cx-ask-scrim" aria-label="Close ask" onClick={() => setAskOpen(false)} />
          <aside className="cx-ask-drawer cx-ask-drawer--right" role="dialog" aria-modal="true" aria-label="Ask about ontology">
            <header className="cx-ask-drawer__head">
              <strong>Ask · Ontology</strong>
              <DrawerClose onClose={() => setAskOpen(false)} />
            </header>
            <div className="cx-ask-drawer__body">
              <OntologyAssistant
                view={view}
                seedQuestion={seedAsk}
                onSeedConsumed={() => setSeedAsk(null)}
              />
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  )
}

/* ------------------------------------------------------------------ overview */
const OBJECT_FILTERS = ['Terms', 'Column Attributes', 'SQL Attributes', 'Links', 'Tables', 'Columns'] as const
type HitKind = typeof OBJECT_FILTERS[number]
type Hit = { id: string; kind: HitKind; title: string; body: string; path: string; thing: string }

function Explorer({ view, selected, onSelect, onlyConflicts, onOnlyConflicts, onChange, onAskAbout, toolsHost, countHost }: {
  view: View
  selected: string | null
  onSelect: (key: string | null) => void
  onlyConflicts: boolean
  onOnlyConflicts: (on: boolean) => void
  onChange: (next?: View) => void
  onAskAbout?: (q: string) => void
  toolsHost?: HTMLDivElement | null
  countHost?: HTMLDivElement | null
}) {
  const picked = selected && !selected.includes(':') ? `term:${selected}` : selected
  return (
    <>
      <div className="onto-fill" hidden={picked != null}>
        <ThingList view={view} onOpen={(hit) => onSelect(hit.id)} onAskAbout={onAskAbout}
          toolsHost={picked == null ? toolsHost : null}
          countHost={picked == null ? countHost : null}
          onChange={onChange} />
      </div>
      {picked ? (
        <div className="onto-page onto-page--scroll">
          <button type="button" className="term__back" onClick={() => onSelect(null)}>
            <ChevronLeft size={15} aria-hidden="true" /> Back
          </button>
          <Opened view={view} picked={picked} onlyConflicts={onlyConflicts}
            onOnlyConflicts={onOnlyConflicts} onChange={onChange}
            onOpen={(id) => onSelect(id)} />
        </div>
      ) : null}
    </>
  )
}

function ThingList({ view, onOpen, onAskAbout, toolsHost, countHost, onChange }: {
  view: View
  onOpen: (hit: Hit) => void
  onAskAbout?: (q: string) => void
  toolsHost?: HTMLDivElement | null
  countHost?: HTMLDivElement | null
  onChange: (next?: View) => void
}) {
  const navigate = useNavigate()
  const toast = useToast()
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [chip, setChip] = useState<'All' | HitKind>('All')
  const [ifaceFilter, setIfaceFilter] = useState<string | null>(null)
  const [newIface, setNewIface] = useState('')
  const [ifaceBusy, setIfaceBusy] = useState(false)
  const [dryTips, setDryTips] = useState<OntoDrySuggestion[]>([])
  const [dryBusy, setDryBusy] = useState(false)
  const [pendingDelete, setPendingDelete] = useState<OntoInterface | null>(null)
  const searchBox = useRef<HTMLDivElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const interfaces = view.interfaces || []
  useEffect(() => {
    if (searchOpen) searchInput.current?.focus()
  }, [searchOpen])
  useEffect(() => {
    let cancelled = false
    api.ontoDrySuggestions(view.id)
      .then((r) => { if (!cancelled) setDryTips(r.suggestions || []) })
      .catch(() => { if (!cancelled) setDryTips([]) })
    return () => { cancelled = true }
  }, [view.id, view.version, view.summary?.interfaces, view.things.length])
  useEffect(() => {
    if (!searchOpen) return
    const close = (event: MouseEvent) => {
      const t = event.target as Node
      if (searchBox.current && !searchBox.current.contains(t)) setSearchOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setSearchOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [searchOpen])
  const needle = query.trim().toLowerCase()
  const searching = needle.length > 0
  const showAllTerms = chip === 'Terms'
  const textHit = (title: string, body: string) => {
    if (!needle) return true
    if (title.toLowerCase().includes(needle)) return true
    return body.toLowerCase().includes(needle)
  }
  const termPool = ifaceFilter
    ? view.things.filter((t) => (t.implements || []).includes(ifaceFilter))
    : view.things
  const showCards = !searching || showAllTerms
  const things = termPool.filter((thing) => {
    if (showAllTerms) return true
    if (!searching) return true
    return textHit(thing.name, thing.description)
  })

  const createInterface = async () => {
    const name = newIface.trim()
    if (!name) return
    setIfaceBusy(true)
    try {
      onChange(await api.ontoCreateInterface(view.id, { name }))
      setNewIface('')
    } catch (e) {
      toast.push({ title: 'Interface not created', message: describeError(e).message, tone: 'error' })
    } finally {
      setIfaceBusy(false)
    }
  }

  const toggleLock = async (iface: OntoInterface) => {
    setIfaceBusy(true)
    try {
      onChange(await api.ontoLockInterface(view.id, iface.key, !iface.locked))
    } catch (e) {
      toast.push({ title: 'Lock failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setIfaceBusy(false)
    }
  }

  const askDeleteInterface = (iface: OntoInterface) => {
    if (iface.locked) {
      toast.push({ title: 'Unlock first', message: `“${iface.name}” is locked. Unlock it, then delete.`, tone: 'error' })
      return
    }
    setPendingDelete(iface)
  }

  const confirmDeleteInterface = async () => {
    const iface = pendingDelete
    if (!iface) return
    setIfaceBusy(true)
    try {
      onChange(await api.ontoDeleteInterface(view.id, iface.key))
      if (ifaceFilter === iface.key) setIfaceFilter(null)
      setPendingDelete(null)
      toast.push({ title: `Deleted “${iface.name}”`, tone: 'success' })
    } catch (e) {
      toast.push({ title: 'Not deleted', message: describeError(e).message, tone: 'error' })
    } finally {
      setIfaceBusy(false)
    }
  }

  const applyDry = async (tip: OntoDrySuggestion) => {
    if (tip.kind !== 'interface' || !tip.proposed_interface) return
    setDryBusy(true)
    try {
      onChange(await api.ontoDryApply(view.id, {
        name: tip.proposed_interface,
        things: tip.things.map((t) => t.key),
        properties: tip.shared_fields.slice(0, 12),
      }))
      setDryTips((prev) => prev.filter((t) => t.id !== tip.id))
    } catch (e) {
      toast.push({ title: 'Could not create interface', message: describeError(e).message, tone: 'error' })
    } finally {
      setDryBusy(false)
    }
  }
  const allHits = (() => {
    if (!searching) return [] as Hit[]
    const out: Hit[] = []
    const seen = new Set<string>()
    for (const thing of view.things) {
      const add = (hit: Hit) => {
        if (seen.has(hit.id) || !textHit(hit.title, hit.body)) return
        seen.add(hit.id)
        out.push(hit)
      }
      add({ id: `term:${thing.key}`, kind: 'Terms', title: thing.name, body: thing.description, path: '', thing: thing.key })
      for (const table of thing.tables) add({ id: `table:${table}`, kind: 'Tables', title: table.split('.').pop() || table, body: '', path: table, thing: thing.key })
      for (const field of thing.fields) {
        add({ id: `attr:${field.key}`, kind: 'Column Attributes', title: field.label || field.column, body: field.meaning, path: `Term: ${thing.name}`, thing: thing.key })
        add({ id: `col:${field.key}`, kind: 'Columns', title: field.column, body: field.meaning, path: field.table || thing.tables[0] || '', thing: thing.key })
      }
      for (const link of view.links) if (link.from_thing === thing.name) add({ id: `link:${link.key}`, kind: 'Links', title: link.label, body: `${link.from} = ${link.to}`, path: link.to_thing, thing: thing.key })
      for (const calc of view.calculations) if (calc.thing === thing.name) add({ id: `sql:${thing.key}:${calc.name || 'measure'}`, kind: 'SQL Attributes', title: calc.name || 'measure', body: calc.description || '', path: thing.name, thing: thing.key })
    }
    return out
  })()
  const shownHits = chip === 'All' ? allHits : allHits.filter((hit) => hit.kind === chip)
  const counts = OBJECT_FILTERS
    .map((kind) => {
      const count = kind === 'Terms'
        ? termPool.length
        : allHits.filter((hit) => hit.kind === kind).length
      return [kind, count] as const
    })
    .filter((row) => row[1] > 0)
  const linkCount = (name: string) => view.links.filter((l) => l.from_thing === name || l.to_thing === name).length
  const relatedCount = (name: string) => {
    const r = relatedThings(view.links, name)
    return r.direct.length + r.indirect.length
  }
  const runSearch = () => {
    setQuery(draft.trim())
    setChip('All')
  }

  const toolbarTools = (
    <div className="term-tools__actions" ref={searchBox}>
      {searchOpen ? (
        <form className="term-search__inline"
          onSubmit={(event) => { event.preventDefault(); runSearch() }}>
          <Search size={14} aria-hidden="true" />
          <input ref={searchInput} value={draft} placeholder="Search terms…"
            aria-label="Search terms"
            onChange={(e) => {
              setDraft(e.target.value)
              if (!e.target.value.trim()) { setQuery(''); setChip('All') }
            }} />
          {draft ? (
            <button type="button" aria-label="Clear search"
              onClick={() => { setDraft(''); setQuery(''); setChip('All') }}>
              <X size={13} />
            </button>
          ) : null}
          <button type="button" className="term-search__inline-close" aria-label="Close search"
            onClick={() => setSearchOpen(false)}>
            <X size={14} />
          </button>
        </form>
      ) : (
        <button type="button" className={cx('term-icon-btn', searching && 'is-on')}
          aria-label="Search" aria-expanded={false}
          onClick={() => setSearchOpen(true)}>
          <Search size={16} />
        </button>
      )}
    </div>
  )

  const countLabel = searching
    ? `${shownHits.length} results`
    : `${things.length} of ${view.things.length} terms`

  return (
    <div className="onto-page onto-page--fixed">
      {toolsHost ? createPortal(toolbarTools, toolsHost) : null}
      {countHost ? createPortal(
        <p className="onto-toolbar__count-text">{countLabel}</p>,
        countHost,
      ) : null}
      {searching ? (
        <div className="onto-page__chrome">
          <div className="hit-chips">
            <button type="button" className={chip === 'All' ? 'is-on' : ''} onClick={() => setChip('All')}>All {allHits.length}</button>
            {counts.map(([kind, count]) => (
              <button key={kind} type="button" className={chip === kind ? 'is-on' : ''} onClick={() => {
                setChip(kind)
                if (kind === 'Terms') { setDraft(''); setQuery('') }
              }}>{kind} {count}</button>
            ))}
          </div>
        </div>
      ) : null}
      <div className="onto-page__scroll">
        {!searching ? (
          <div className="iface-bar" aria-label="Interfaces">
            <div className="iface-bar__head">
              <h3>Interfaces <span className="tcard__count">{interfaces.length}</span></h3>
              <p className="muted">Shared contracts — filter terms by what they implement.</p>
            </div>
            <div className="tchips">
              <button type="button" className={cx('tchip', !ifaceFilter && 'is-on')}
                onClick={() => setIfaceFilter(null)}>All terms</button>
              {interfaces.map((iface) => (
                <span key={iface.key}
                  className={cx('tchip', 'tchip--iface', ifaceFilter === iface.key && 'is-on')}>
                  <button type="button" className="tchip__label"
                    title={iface.description || iface.name}
                    onClick={() => setIfaceFilter(ifaceFilter === iface.key ? null : iface.key)}>
                    {iface.name}
                    {iface.locked ? <Lock size={11} aria-label="locked" /> : null}
                    <span className="tcard__count">{iface.implements.length}</span>
                  </button>
                  <button type="button" aria-label={`Delete ${iface.name}`}
                    title={iface.locked ? 'Unlock before deleting' : `Delete ${iface.name}`}
                    disabled={ifaceBusy || iface.locked}
                    onClick={(e) => { e.stopPropagation(); askDeleteInterface(iface) }}>
                    <X size={12} />
                  </button>
                </span>
              ))}
            </div>
            {pendingDelete ? createPortal(
              <div className="api-pop api-pop--error iface-delete-pop" role="alertdialog"
                aria-labelledby="iface-del-title" aria-describedby="iface-del-msg">
                <span className="api-pop__dot" aria-hidden="true" />
                <div className="api-pop__body">
                  <strong id="iface-del-title">Delete “{pendingDelete.name}”?</strong>
                  <p id="iface-del-msg">
                    {pendingDelete.implements.length
                      ? `Also unlinks ${pendingDelete.implements.length} term${pendingDelete.implements.length === 1 ? '' : 's'}.`
                      : 'This removes the shared contract.'}
                  </p>
                  <div className="iface-delete-pop__actions">
                    <Button size="sm" variant="ghost" disabled={ifaceBusy}
                      onClick={() => setPendingDelete(null)}>Cancel</Button>
                    <Button size="sm" variant="danger" loading={ifaceBusy}
                      onClick={() => void confirmDeleteInterface()}>Delete</Button>
                  </div>
                </div>
                <button type="button" className="api-pop__x" aria-label="Close"
                  onClick={() => setPendingDelete(null)}>
                  <X size={14} />
                </button>
              </div>,
              document.body,
            ) : null}
            <form className="iface-bar__create"
              onSubmit={(e) => { e.preventDefault(); void createInterface() }}>
              <input className="input" value={newIface} placeholder="New interface name…"
                aria-label="New interface name"
                onChange={(e) => setNewIface(e.target.value)} />
              <Button size="sm" variant="primary" loading={ifaceBusy} type="submit"
                icon={<Plus size={14} />} disabled={!newIface.trim()}>
                Define
              </Button>
              {ifaceFilter ? (
                <Button size="sm" variant="ghost" loading={ifaceBusy}
                  icon={<Lock size={14} />}
                  onClick={() => {
                    const iface = interfaces.find((i) => i.key === ifaceFilter)
                    if (iface) void toggleLock(iface)
                  }}>
                  {interfaces.find((i) => i.key === ifaceFilter)?.locked ? 'Unlock' : 'Lock'}
                </Button>
              ) : null}
            </form>
            {dryTips.length ? (
              <div className="dry-tips" aria-label="DRY suggestions">
                <p className="tcard__sub">DRY suggestions</p>
                {dryTips.slice(0, 4).map((tip) => (
                  <div key={tip.id} className="dry-tip">
                    <div>
                      <strong>
                        {tip.kind === 'interface'
                          ? `Interface · ${tip.proposed_interface}`
                          : 'Merge lookalikes'}
                      </strong>
                      <span className="muted"> · {Math.round(tip.score * 100)}% match</span>
                      <p>{tip.reason}</p>
                      <p className="muted">
                        {tip.things.map((t) => t.name).join(' · ')}
                        {tip.shared_fields.length
                          ? ` — shared: ${tip.shared_fields.slice(0, 6).join(', ')}`
                          : ''}
                      </p>
                    </div>
                    {tip.kind === 'interface' && tip.proposed_interface ? (
                      <Button size="sm" variant="primary" loading={dryBusy}
                        onClick={() => void applyDry(tip)}>
                        Create interface
                      </Button>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
        {showCards ? (
          <div className="tlist">
            {things.map((t) => {
              const { proved, disagrees, todo } = thingProof(t)
              const sql = view.calculations.filter((c) => c.thing === t.name).length
              const status = disagrees ? { label: `${disagrees} need a look`, cls: 'is-bad' }
                : todo ? { label: `${todo} to check`, cls: 'is-warn' }
                  : { label: 'Confirmed', cls: 'is-ok' }
              const cells: Array<[string, string]> = [
                ['Column Attributes', String(t.fields.length)],
                ['SQL Attributes', String(sql)],
                ['Related Terms', String(relatedCount(t.name))],
                ['Zones', view.name],
                ['Links', String(linkCount(t.name))],
                ['Records', t.records ? formatCount(t.records) : '–'],
                ['Proved', String(proved)],
              ]
              const openTerm = () => onOpen({
                id: `term:${t.key}`, kind: 'Terms', title: t.name,
                body: t.description, path: '', thing: t.key,
              })
              return (
                <div
                  key={t.key}
                  className="tlist-card"
                  role="button"
                  tabIndex={0}
                  onClick={openTerm}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openTerm() }
                  }}
                >
                  <div className="tlist-card__head">
                    <div className="tlist-card__id"><h3>{t.name}</h3></div>
                    <div className="tlist-card__meta">
                      {onAskAbout ? (
                        <AskAboutButton onClick={() => onAskAbout(
                          `Explain "${t.name}" in "${view.name}" in detail: `
                          + `definition, ${t.fields.length} fields, ${linkCount(t.name)} links, `
                          + `${t.records ? formatCount(t.records) + ' records' : 'no record count'}, `
                          + 'and what I should ask next.',
                        )} />
                      ) : null}
                      <span className={cx('term__status', status.cls)}>{status.label}</span>
                    </div>
                  </div>
                  <p className="tlist-card__desc">{t.description || 'No Description Available'}</p>
                  <div className="term-grid">
                    {cells.map(([label, value]) => (
                      <div key={label}><header>{label}</header><p><strong>{value}</strong></p></div>
                    ))}
                  </div>
                </div>
              )
            })}
            {!things.length ? <p className="onto-list__empty">Nothing matches these filters.</p> : null}
          </div>
        ) : null}
        {searching && !showCards ? (
          <div className="hit-list">
            {shownHits.map((hit) => (
              <button key={hit.id} type="button" className="hit-row" onClick={() => {
                if (hit.kind === 'Tables' || hit.kind === 'Columns') {
                  navigate(`/data?oid=${encodeURIComponent(view.id)}&pick=${encodeURIComponent(hit.id)}`)
                  return
                }
                onOpen(hit)
              }}>
                <span>
                  <strong><Mark text={hit.title} query={needle} /></strong>
                  {hit.body ? <em><Mark text={hit.body} query={needle} /></em> : null}
                  {hit.path ? <small>{hit.path}</small> : null}
                </span>
                <b>{hit.kind === 'Column Attributes' ? 'Column Attribute' : hit.kind === 'SQL Attributes' ? 'SQL Attribute' : hit.kind.replace(/s$/, '')}</b>
              </button>
            ))}
            {!shownHits.length ? (
              <div className="hit-empty">
                <Search size={28} aria-hidden="true" />
                <strong>No Results Match Your Search</strong>
                <span>Don't give up, search harder!</span>
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  )
}

function Mark({ text, query }: { text: string; query: string }) {
  const at = query ? text.toLowerCase().indexOf(query) : -1
  if (at < 0) return <>{text}</>
  return <>{text.slice(0, at)}<mark>{text.slice(at, at + query.length)}</mark>{text.slice(at + query.length)}</>
}

/** The terms list and the page you get when a card is opened. */
export function OntologyTerms({ view, onChange }: { view: View; onChange: (next?: View) => void }) {
  const [selected, setSelected] = useState<string | null>(null)
  const [onlyConflicts, setOnlyConflicts] = useState(false)
  return (
    <Explorer view={view} selected={selected} onSelect={setSelected}
      onlyConflicts={onlyConflicts} onOnlyConflicts={setOnlyConflicts} onChange={onChange} />
  )
}

export function placeOf(raw: string, fallbackDb: string) {
  const parts = raw.split('.').filter(Boolean)
  const table = parts.pop() || raw
  const schema = parts.length > 1 ? parts.pop() || 'public' : 'public'
  const database = parts.join('.') || fallbackDb
  return { database, schema, table }
}

function Opened({ view, picked, onlyConflicts, onOnlyConflicts, onChange, onOpen }: {
  view: View
  picked: string
  onlyConflicts: boolean
  onOnlyConflicts: (on: boolean) => void
  onChange: (next?: View) => void
  onOpen: (id: string) => void
}) {
  const cut = picked.indexOf(':')
  const head = picked.slice(0, cut)
  const rest = picked.slice(cut + 1)
  const thing = head === 'table'
    ? view.things.find((item) => item.tables.includes(rest))
    : head === 'attr' || head === 'col'
      ? view.things.find((item) => item.fields.some((field) => field.key === rest))
      : head === 'link'
        ? view.things.find((item) => item.name === view.links.find((link) => link.key === rest)?.from_thing)
        : head === 'sql'
          ? view.things.find((item) => item.key === rest.slice(0, rest.indexOf(':')))
          : view.things.find((item) => item.key === rest)
  if (!thing) return <p className="muted">This is no longer in the ontology.</p>
  if (head === 'table') return <TablePage view={view} thing={thing} table={rest} onOpen={onOpen} />
  if (head === 'col' || head === 'attr') {
    const field = thing.fields.find((item) => item.key === rest)
    if (!field) return <p className="muted">This column is no longer in the ontology.</p>
    return <ColumnPage view={view} thing={thing} field={field} attribute={head === 'attr'} onChange={onChange} />
  }
  if (head === 'link') {
    const link = view.links.find((item) => item.key === rest)
    if (!link) return <p className="muted">This link is no longer in the ontology.</p>
    return (
      <section className="catalog">
        <h2>{link.label}</h2>
        <p>{link.from} = {link.to}</p>
        <p>{link.match != null ? matchLabel(link.match) : ''} {link.triples != null ? `· ${formatCount(link.triples)} records` : ''}</p>
        <button type="button" className="tchip" onClick={() => onOpen(`term:${thing.key}`)}>{thing.name}</button>
      </section>
    )
  }
  if (head === 'sql') {
    const calc = view.calculations.find((item) => item.thing === thing.name && rest.endsWith(item.name))
    return (
      <section className="catalog">
        <h2>{calc?.name || 'SQL attribute'}</h2>
        <p>{calc?.description || 'No description.'}</p>
        {calc ? <pre className="catalog__sql">{calc.expression}</pre> : null}
      </section>
    )
  }
  return (
    <ThingDetail key={thing.key} view={view} thing={thing} query=""
      onlyConflicts={onlyConflicts} onOnlyConflicts={onOnlyConflicts} onChange={onChange}
      onOpen={(name) => { const next = view.things.find((item) => item.name === name); if (next) onOpen(`term:${next.key}`) }} />
  )
}

export function TablePage({ view, thing, table, onOpen }: { view: View; thing: OntoThing; table: string; onOpen: (id: string) => void }) {
  const place = placeOf(table, view.sources[0] || view.name)
  const columns = thing.fields.filter((field) => !field.table || field.table === table || thing.tables.length === 1)
  return (
    <section className="catalog" aria-label={place.table}>
      <h2>{place.table}</h2>
      <div className="tcard">
        <div className="tcard__head"><h3>Description</h3></div>
        <p className="term__desc">{thing.description || 'No description yet'}</p>
      </div>
      <div className="tcard">
        <div className="tcard__head"><h3>Information</h3></div>
        <div className="catalog__facts">
          <div><span>Type</span><strong>base table</strong></div>
          <div><span>Name</span><strong>{place.table}</strong></div>
          <div><span>Schema</span><strong>{place.schema}</strong></div>
          <div><span>Database</span><strong>{place.database}</strong></div>
          <div><span>Columns</span><strong>{columns.length}</strong></div>
          <div><span>Records</span><strong>{formatCount(thing.records)}</strong></div>
          <div><span>Term</span><button type="button" onClick={() => onOpen(`term:${thing.key}`)}>{thing.name}</button></div>
        </div>
      </div>
      <div className="tcard">
        <div className="tcard__head"><h3>Columns ({columns.length})</h3></div>
        <table className="catalog__table">
          <thead><tr><th>#</th><th>Name</th><th>Type</th><th>Data check</th><th>Certified</th></tr></thead>
          <tbody>
            {columns.map((field, index) => (
              <tr key={field.key}>
                <td>{index + 1}</td>
                <td><button type="button" onClick={() => onOpen(`col:${field.key}`)}>{field.column}</button></td>
                <td>{field.type || 'text'}</td>
                <td>{CHECK[field.check].label}</td>
                <td>{field.certified ? 'Yes' : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export function ColumnPage({ view, thing, field, attribute, onChange }: {
  view: View; thing: OntoThing; field: OntoField; attribute: boolean; onChange?: (next?: View) => void
}) {
  const toast = useToast()
  const [certBusy, setCertBusy] = useState(false)
  const [evidence, setEvidence] = useState<Evidence | null>(null)
  const place = placeOf(field.table || thing.tables[0] || thing.name, view.sources[0] || view.name)
  const position = Math.max(1, thing.fields.findIndex((item) => item.key === field.key) + 1)
  const toggleCertify = async () => {
    if (!onChange) return
    setCertBusy(true)
    try {
      onChange(await api.ontoCertifyField(view.id, field.key, !field.certified))
    } catch (e) {
      toast.push({ title: 'Certify failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setCertBusy(false)
    }
  }
  return (
    <section className="catalog" aria-label={attribute ? field.label : field.column}>
      <h2>{attribute ? field.label : field.column}</h2>
      <div className="tcard">
        <div className="tcard__head"><h3>Description</h3></div>
        <p className="term__desc">{field.meaning || 'No description yet'}</p>
        {field.proof ? <p className="muted">{field.proof}</p> : null}
      </div>
      <div className="tcard">
        <div className="tcard__head">
          <h3>Information</h3>
          <div className="term__actions">
            <Button size="sm" variant="ghost" icon={<ShieldCheck size={14} />}
              onClick={() => setEvidence(evidenceForField(field, thing.name))}>
              Why trust
            </Button>
            {onChange ? (
              <Button size="sm" variant={field.certified ? 'ghost' : 'primary'} loading={certBusy}
                onClick={toggleCertify}>
                {field.certified ? 'Uncertify' : 'Certify attribute'}
              </Button>
            ) : null}
          </div>
        </div>
        <div className="catalog__facts">
          <div><span>{attribute ? 'Attribute' : 'Column'}</span><strong>{attribute ? field.label : field.column}</strong></div>
          <div><span>Data type</span><strong>{field.type || 'text'}</strong></div>
          <div><span>Table</span><strong>{place.table}</strong></div>
          <div><span>Position</span><strong>{position}</strong></div>
          <div><span>Role</span><strong>{field.role_label || '—'}</strong></div>
          <div><span>Data check</span><strong>{CHECK[field.check].label}</strong></div>
          <div><span>Certified</span><strong>{field.certified ? `Yes${field.certified_by ? ` · ${field.certified_by}` : ''}` : 'Not yet'}</strong></div>
          <div><span>Set by</span><strong>{SET_BY[field.by] ?? field.by}</strong></div>
          <div><span>Term</span><strong>{thing.name}</strong></div>
        </div>
      </div>
      {field.links_to ? <p>Links to {field.links_to}</p> : null}
      {field.personal ? <p>Personal data: {field.personal}</p> : null}
      <p className="muted">Database {place.database} · schema {place.schema}</p>
      <ProvenanceDrawer evidence={evidence} onClose={() => setEvidence(null)} />
    </section>
  )
}

function ThingDetail({ view, thing, query, onlyConflicts, onOnlyConflicts, onChange, onOpen }: {
  view: View
  thing: OntoThing
  query: string
  onlyConflicts: boolean
  onOnlyConflicts: (on: boolean) => void
  onChange: (next?: View) => void
  onOpen: (thingName: string) => void
}) {
  const toast = useToast()
  const [renaming, setRenaming] = useState(false)
  const [name, setName] = useState(thing.name)
  const [description, setDescription] = useState(thing.description)
  const [editing, setEditing] = useState<string | null>(null)
  const [sqlOpen, setSqlOpen] = useState(false)
  const [sqlName, setSqlName] = useState('')
  const [sqlText, setSqlText] = useState('')
  const [sqlNote, setSqlNote] = useState('')
  const [sqlDesc, setSqlDesc] = useState('')
  const [sqlBusy, setSqlBusy] = useState(false)
  const [certBusy, setCertBusy] = useState(false)
  const [ifaceBusy, setIfaceBusy] = useState(false)
  const [addIface, setAddIface] = useState('')
  const [evidence, setEvidence] = useState<Evidence | null>(null)
  const fields = filterFields(thing.fields, query, onlyConflicts)
  const links = view.links.filter((l) => l.from_thing === thing.name || l.to_thing === thing.name)
  const calcs = view.calculations.filter((c) => c.thing === thing.name || c.thing_key === thing.key)
  const processEdges = thing.process_edges?.length
    ? thing.process_edges
    : (view.process_links || []).filter((p) => p.thing === thing.name || p.thing_key === thing.key)
  const bad = conflictCount(thing)
  const { direct: related, indirect: relatedVia } = relatedThings(view.links, thing.name)
  const { disagrees, todo } = thingProof(thing)
  const status = thing.certified ? { label: 'Certified', cls: 'is-ok' }
    : disagrees ? { label: `${disagrees} need a look`, cls: 'is-bad' }
      : todo ? { label: `${todo} to check`, cls: 'is-warn' }
        : { label: 'Confirmed by the data', cls: 'is-ok' }
  const allIfaces = view.interfaces || []
  const thingIfaces = allIfaces.filter((i) => (thing.implements || []).includes(i.key))
  const availableIfaces = allIfaces.filter((i) => !(thing.implements || []).includes(i.key))

  const saveThing = async () => {
    try {
      onChange(await api.ontoEditThing(view.id, { key: thing.key, name, description }))
      setRenaming(false)
    } catch (e) {
      toast.push({ title: 'Not saved', message: describeError(e).message, tone: 'error' })
    }
  }
  const toggleCertify = async () => {
    setCertBusy(true)
    try {
      onChange(await api.ontoCertifyThing(view.id, thing.key, !thing.certified))
    } catch (e) {
      toast.push({ title: 'Certify failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setCertBusy(false)
    }
  }
  const implementIface = async (key: string) => {
    if (!key) return
    setIfaceBusy(true)
    try {
      onChange(await api.ontoImplementInterface(view.id, thing.key, key))
      setAddIface('')
    } catch (e) {
      toast.push({ title: 'Implement failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setIfaceBusy(false)
    }
  }
  const removeIface = async (key: string) => {
    setIfaceBusy(true)
    try {
      onChange(await api.ontoRemoveImplement(view.id, thing.key, key))
    } catch (e) {
      toast.push({ title: 'Remove failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setIfaceBusy(false)
    }
  }

  return (
    <section className="term" aria-label={thing.name}>
      <header className="term__head">
        <div className="term__id">
          <div className="term__title">
            {renaming
              ? <input className="input" value={name} aria-label="Name" onChange={(e) => setName(e.target.value)} />
              : <h2>{thing.name}</h2>}
            <span className={cx('term__status', status.cls)}>{status.label}</span>
            {thing.by ? (
              <span className={cx('term__source', thing.by === 'standard' && 'is-standard')}
                title={`Where this definition came from: ${SET_BY[thing.by] ?? thing.by}`}>
                {SET_BY[thing.by] ?? thing.by}
              </span>
            ) : null}
            {thing.process_stage ? (
              <span className="term__source" title="Process stage after domain remap">
                Process · {thing.process_stage}
              </span>
            ) : null}
          </div>
        </div>
        <div className="term__actions">
          {renaming ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => { setRenaming(false); setName(thing.name); setDescription(thing.description) }}>Cancel</Button>
              <Button size="sm" variant="primary" icon={<Check size={14} />} onClick={saveThing}>Save</Button>
            </>
          ) : (
            <Button size="sm" variant="primary" icon={<Pencil size={14} />} onClick={() => setRenaming(true)}>Edit</Button>
          )}
          <Button size="sm" variant="ghost" icon={<ShieldCheck size={14} />}
            onClick={() => setEvidence(evidenceForThing(thing, view.name))}>
            Why trust
          </Button>
          <Button size="sm" variant={thing.certified ? 'ghost' : 'primary'} loading={certBusy}
            onClick={toggleCertify}>
            {thing.certified ? 'Uncertify' : 'Certify term'}
          </Button>
          <Button size="sm" variant="primary" onClick={() => { setSqlOpen(true); setSqlNote('') }}>Create New SQL Attribute</Button>
        </div>
      </header>

      <div className="term__body">
        <div className="term__main">
          <div className="tcard">
            <div className="tcard__head"><h3>Description</h3></div>
            {renaming ? (
              <textarea className="input input--area" rows={3} value={description} aria-label="Description"
                onChange={(e) => setDescription(e.target.value)} />
            ) : (
              <p className="term__desc">{thing.description || <span className="muted">No description yet</span>}</p>
            )}
            <WhatDepends key={thing.name} oid={view.id} kind="thing" target={thing.name} compact />
          </div>

          <div className="tcard">
            <div className="tcard__head"><h3>Synonyms</h3></div>
            <p className="term__desc muted">None</p>
          </div>

          <div className="tcard">
            <div className="tcard__head">
              <h3>Implements <span className="tcard__count">{thingIfaces.length}</span></h3>
            </div>
            {thingIfaces.length ? (
              <div className="tchips">
                {thingIfaces.map((iface) => (
                  <span key={iface.key} className="tchip tchip--iface">
                    {iface.name}
                    {iface.locked ? <Lock size={11} aria-label="locked" /> : null}
                    <button type="button" aria-label={`Stop implementing ${iface.name}`}
                      disabled={ifaceBusy}
                      onClick={() => void removeIface(iface.key)}>
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            ) : (
              <p className="term__desc muted">No interfaces yet — pick one below.</p>
            )}
            {availableIfaces.length ? (
              <form className="iface-bar__create" style={{ marginTop: 12 }}
                onSubmit={(e) => { e.preventDefault(); void implementIface(addIface) }}>
                <select className="input" value={addIface} aria-label="Implement interface"
                  onChange={(e) => setAddIface(e.target.value)}>
                  <option value="">Implement an interface…</option>
                  {availableIfaces.map((iface) => (
                    <option key={iface.key} value={iface.key}>{iface.name}</option>
                  ))}
                </select>
                <Button size="sm" variant="primary" type="submit" loading={ifaceBusy}
                  disabled={!addIface}>Add</Button>
              </form>
            ) : null}
          </div>

          <div className="tcard">
            <div className="tcard__head"><h3>Entities <span className="tcard__count">{thing.tables.length}</span></h3></div>
            {thing.tables.length ? (
              <div className="tchips">{thing.tables.map((table) => <code key={table} className="tchip">{table}</code>)}</div>
            ) : <p className="term__desc muted">None</p>}
          </div>

          <div className="tcard">
            <div className="tcard__head"><h3>Zones</h3></div>
            <div className="tchips"><span className="tchip">{view.name}</span></div>
          </div>

          {related.length || relatedVia.length ? (
            <div className="tcard">
              <div className="tcard__head"><h3>Related things <span className="tcard__count">{related.length + relatedVia.length}</span></h3></div>
              {related.length ? (
                <div className="tchips">
                  {related.map((n) => (
                    <button key={n} type="button" className="tchip" onClick={() => onOpen(n)}>{n}</button>
                  ))}
                </div>
              ) : null}
              {relatedVia.length ? (
                <>
                  <p className="tcard__sub">Connected through a shared record</p>
                  <div className="tchips">
                    {relatedVia.map((r) => (
                      <button key={r.thing} type="button" className="tchip tchip--via" onClick={() => onOpen(r.thing)}>
                        {r.thing} <small>via {r.through}</small>
                      </button>
                    ))}
                  </div>
                </>
              ) : null}
            </div>
          ) : null}

          <div className="tcard">
            <div className="tcard__head">
              <h3>Column Attributes <span className="tcard__count">{thing.fields.length}</span></h3>
              {bad ? (
                <label className="term__filter">
                  <input type="checkbox" checked={onlyConflicts} onChange={(e) => onOnlyConflicts(e.target.checked)} />
                  Only fields to check ({bad})
                </label>
              ) : null}
            </div>
            <div className="onto-fields">
              <div className="onto-fields__head" aria-hidden="true">
                <span>Attribute Name</span><span>Description</span><span>Type</span><span>Data check</span><span />
              </div>
              {fields.map((f) => editing === f.key ? (
                <FieldEditor key={f.key} oid={view.id} field={f} roles={view.roles}
                  onDone={(next) => { setEditing(null); if (next) onChange(next) }} />
              ) : (
                <FieldRow key={f.key} oid={view.id} field={f} thingName={thing.name}
                  onEdit={() => setEditing(f.key)} onOpen={onOpen} onChange={onChange}
                  onProvenance={(next) => setEvidence(next)} />
              ))}
              {!fields.length ? <p className="onto-fields__empty">No field matches.</p> : null}
            </div>
          </div>

          <div className="tcard">
            <div className="tcard__head"><h3>Links <span className="tcard__count">{links.length}</span></h3></div>
            <ul className="onto-links">
              {links.map((l) => {
                const other = l.from_thing === thing.name ? l.to_thing : l.from_thing
                const proved = l.data_proved || l.check === 'verified'
                return (
                  <li key={l.key}>
                    <Link2 size={16} aria-hidden="true" />
                    <div>
                      <button type="button" className="onto-links__title" onClick={() => onOpen(other)}>{l.label}</button>
                      <p>{l.triples != null
                        ? <span>{formatCount(l.triples)} times in the data{l.relation ? <> · <code>{l.relation}</code></> : null}</span>
                        : <><code>{l.from}</code> = <code>{l.to}</code></>}
                        {proved ? <span className="onto-pill onto-pill--ok">data-proved</span> : null}
                        {l.match != null ? <span className="onto-pill onto-pill--ok">{matchLabel(l.match)}</span> : null}
                        {l.declared ? <span className="onto-pill">from {l.declared}</span> : null}
                        <button type="button" className="onto-pill" onClick={() => setEvidence(evidenceForLink(l))}>
                          Why trust
                        </button>
                      </p>
                    </div>
                  </li>
                )
              })}
              {!links.length ? <li className="onto-fields__empty">{thing.name} is not linked to other things.</li> : null}
              {view.built?.hidden_relations ? (
                <li className="onto-links__more">
                  Plus {formatCount(view.built.hidden_relations)} rarer relations
                  ({formatCount(view.built.hidden_triples ?? 0)} triples) in the whole graph, counted but not listed.
                </li>
              ) : null}
            </ul>
          </div>

          <div className="tcard">
            <div className="tcard__head">
              <h3>Process uses / produces <span className="tcard__count">{processEdges.length}</span></h3>
            </div>
            {processEdges.length ? (
              <ul className="onto-links">
                {processEdges.map((e, i) => (
                  <li key={`${e.activity_id}-${e.predicate}-${i}`}>
                    <Link2 size={16} aria-hidden="true" />
                    <div>
                      <strong className="onto-links__title">{e.predicate}</strong>
                      <p>
                        {e.activity_name || e.stage || e.activity_id}
                        {e.stage && e.activity_name !== e.stage
                          ? <span className="onto-pill">{e.stage}</span> : null}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="term__desc muted">No Process edge yet — pick an industry foundation on Connect and rebuild.</p>
            )}
          </div>

          <div className="tcard">
            <div className="tcard__head"><h3>SQL Attributes <span className="tcard__count">{calcs.length}</span></h3></div>
            {calcs.length ? (
              <div className="onto-calcs">
                {calcs.map((c) => (
                  <div key={c.key || c.name}>
                    <strong>{c.name}</strong>
                    {c.status ? (
                      <span className={cx('onto-pill', c.status === 'certified' && 'onto-pill--ok')}>
                        {c.status}
                      </span>
                    ) : null}
                    <code>{c.expression}</code>
                    {c.description ? <p>{c.description}</p> : null}
                    {c.key && c.source === 'term' && c.status !== 'certified' ? (
                      <div className="onto-row">
                        <Button size="sm" variant="ghost" onClick={async () => {
                          try {
                            onChange(await api.ontoCertifySqlAttr(view.id, c.key!))
                          } catch (e) {
                            toast.push({ title: 'Certify failed', message: describeError(e).message, tone: 'error' })
                          }
                        }}>Certify</Button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : <p className="term__desc muted">SQL Attribute Does Not Exist</p>}
          </div>
        </div>
      </div>
      {sqlOpen ? (
        <div className="sql-modal" role="presentation" onMouseDown={() => setSqlOpen(false)}>
          <form className="sql-modal__card" role="dialog" aria-label="Create New SQL Attribute" onMouseDown={(event) => event.stopPropagation()}
            onSubmit={async (event) => {
              event.preventDefault()
              if (!sqlName.trim() || !sqlText.trim()) return
              setSqlBusy(true)
              try {
                onChange(await api.ontoSaveSqlAttr(view.id, {
                  thing: thing.key,
                  name: sqlName.trim(),
                  expression: sqlText.trim(),
                  description: sqlDesc.trim(),
                }))
                setSqlName(''); setSqlDesc(''); setSqlText(''); setSqlOpen(false)
              } catch (e) {
                setSqlNote(describeError(e).message)
              } finally {
                setSqlBusy(false)
              }
            }}>
            <header><h2>Create New SQL Attribute</h2><DrawerClose onClose={() => setSqlOpen(false)} /></header>
            <label>Attribute Name<input className="input" value={sqlName} onChange={(e) => setSqlName(e.target.value)} /></label>
            <label>Description (Optional)<textarea className="input input--area" rows={2} value={sqlDesc} onChange={(e) => setSqlDesc(e.target.value)} /></label>
            <label>SQL<textarea className="input input--area sql-modal__sql" rows={6} placeholder="SELECT ..." value={sqlText} onChange={(e) => setSqlText(e.target.value)} /></label>
            {sqlNote ? <p className="muted">{sqlNote}</p> : null}
            <div className="onto-row">
              <Button type="button" size="sm" variant="ghost" loading={sqlBusy} onClick={async () => {
                try {
                  const r = await api.ontoValidateSqlAttr(view.id, sqlText.trim(), thing.key)
                  setSqlNote(r.reason || (r.ok ? 'OK' : 'Invalid'))
                } catch (e) {
                  setSqlNote(describeError(e).message)
                }
              }}>Validate SQL</Button>
              <Button type="submit" size="sm" variant="primary" loading={sqlBusy}
                disabled={!sqlName.trim() || !sqlText.trim()}>Create</Button>
            </div>
          </form>
        </div>
      ) : null}
      <ProvenanceDrawer evidence={evidence} onClose={() => setEvidence(null)} />
    </section>
  )
}

function FieldRow({ oid, field, thingName, onEdit, onOpen, onChange, onProvenance }: {
  oid: string
  field: OntoField
  thingName: string
  onEdit: () => void
  onOpen: (thing: string) => void
  onChange: (next?: View) => void
  onProvenance: (next: Evidence) => void
}) {
  const toast = useToast()
  const [certBusy, setCertBusy] = useState(false)
  const check = CHECK[field.check]
  const Icon = CHECK_ICON[field.check]
  const toggleCertify = async () => {
    setCertBusy(true)
    try {
      onChange(await api.ontoCertifyField(oid, field.key, !field.certified))
    } catch (e) {
      toast.push({ title: 'Certify failed', message: describeError(e).message, tone: 'error' })
    } finally {
      setCertBusy(false)
    }
  }
  return (
    <div className={cx('onto-field', `is-${field.check}`, field.certified && 'is-certified')}>
      <div className="onto-field__name">
        <span>{field.role === 'identifier' ? <KeyRound size={13} aria-label="Key" /> : null} {field.label}</span>
        <code>{field.column}</code>
      </div>
      <div className="onto-field__meaning">
        {field.meaning}
        {field.links_to ? (
          <button type="button" className="onto-field__link" onClick={() => onOpen(field.links_to!)}>
            <ArrowRight size={12} aria-hidden="true" /> {field.links_to}
          </button>
        ) : null}
        {field.personal ? (
          <span className="onto-field__personal" title="Personal data: Ask and agents avoid showing these values unless a question is about one record">
            <Lock size={12} aria-hidden="true" /> Personal data ({field.personal})
          </span>
        ) : null}
      </div>
      <div className="onto-field__type">
        <span className="onto-pill">{field.role_label}</span>
        {field.unit ? <span className="onto-pill onto-pill--unit">{field.unit}</span> : null}
        {field.certified ? <span className="onto-pill onto-pill--ok">Certified</span> : null}
      </div>
      <div className="onto-field__check" title={check.hint}>
        <span className={`onto-check onto-check--${field.check}`}><Icon size={14} aria-hidden="true" /> {check.label}</span>
        {field.proof ? <span className="onto-field__proof">{field.proof}</span> : null}
        <span className="onto-field__by">Set by {SET_BY[field.by]}</span>
        {field.certified ? (
          <span className="onto-field__review is-approved">
            Certified{field.certified_by ? ` by ${field.certified_by}` : ''}
          </span>
        ) : null}
        {field.review === 'approved' ? <span className="onto-field__review is-approved">Approved by a person</span> : null}
        {field.review === 'rejected' ? <span className="onto-field__review is-rejected">Rejected by a person: not used in answers</span> : null}
        {field.review === 'needs_you' ? <span className="onto-field__review is-open">Waiting for a person</span> : null}
      </div>
      <div className="onto-field__edit">
        <button type="button" className="onto-field__cert" disabled={certBusy}
          onClick={toggleCertify}
          aria-label={field.certified ? `Uncertify ${field.label}` : `Certify ${field.label}`}
          title={field.certified ? 'Uncertify this attribute' : 'Certify this attribute'}>
          {field.certified ? 'Uncertify' : 'Certify'}
        </button>
        <button type="button" onClick={() => onProvenance(evidenceForField(field, thingName))}
          aria-label={`Why trust ${field.label}`} title="Why trust this attribute">
          <ShieldCheck size={14} />
        </button>
        <button type="button" onClick={onEdit} aria-label={`Edit ${field.label}`}><Pencil size={14} /></button>
      </div>
    </div>
  )
}

function FieldEditor({ oid, field, roles, onDone }: {
  oid: string
  field: OntoField
  roles: Record<string, string>
  onDone: (next?: View) => void
}) {
  const toast = useToast()
  const [label, setLabel] = useState(field.label)
  const [meaning, setMeaning] = useState(field.meaning)
  const [role, setRole] = useState(field.role)
  const [unit, setUnit] = useState(field.unit ?? '')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      onDone(await api.ontoEditField(oid, { key: field.key, label, meaning, role, unit }))
      toast.push({ title: `Saved ${label}`, tone: 'success' })
    } catch (e) {
      toast.push({ title: 'Not saved', message: describeError(e).message, tone: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="onto-field onto-field--editing">
      <div className="onto-field__name">
        <input className="input" value={label} aria-label="Field name" onChange={(e) => setLabel(e.target.value)} />
        <code>{field.column}</code>
      </div>
      <div className="onto-field__meaning">
        <textarea className="input input--area" rows={3} value={meaning} aria-label="Meaning"
          onChange={(e) => setMeaning(e.target.value)} />
      </div>
      <div className="onto-field__type">
        <select className="input" value={role} aria-label="Type" onChange={(e) => setRole(e.target.value)}>
          {Object.entries(roles).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
        </select>
        <input className="input" value={unit} placeholder="Unit (EUR, kg…)" aria-label="Unit"
          onChange={(e) => setUnit(e.target.value)} />
      </div>
      <div className="onto-field__save">
        <Button size="sm" variant="primary" icon={<Check size={14} />} loading={busy} onClick={save}>Save</Button>
        <Button size="sm" variant="ghost" onClick={() => onDone()}>Cancel</Button>
      </div>
      <div className="onto-field__impact">
        <WhatDepends oid={oid} kind="field" target={field.key} open />
      </div>
    </div>
  )
}

