import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight, Check, ChevronLeft, CircleCheck, CircleDashed, Filter, KeyRound,
  Link2, List, Lock, MessageSquare, Pencil, Plus, Search, TriangleAlert, X,
} from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { OntoCheck, OntoField, OntoThing, OntoView as View } from '../../api/types'
import { Button } from '../../components/Button'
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
export function OntologyView({ view, tab, onTab, onChange,
  oid, others = [], onSwitch, onNew, onAll }: {
  view: View
  tab: Tab
  onTab: (tab: Tab) => void
  onChange: (next?: View) => void
  onDeleted: () => void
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
  const showListTools = tab === 'overview' && !selected

  /** Open the right-side ask drawer (same pattern as Context). */
  const openAsk = (question?: string) => {
    if (question) setSeedAsk(question)
    setAskOpen(true)
  }

  const locked = tab === 'overview' || tab === 'map'
  // Overview / Map live in the Ontology side-nav — no duplicate top tabs.
  return (
    <div className={cx('onto', locked ? 'onto--locked' : 'onto--scroll')}>
      <div className="onto-toolbar">
        {others.length > 1 && oid && onSwitch ? (
          <select className="input input--sm" value={oid} aria-label="Switch ontology"
            onChange={(e) => onSwitch(e.target.value)}>
            {others.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select>
        ) : <strong className="onto-toolbar__name">{view.name}</strong>}
        <div
          className="onto-toolbar__count"
          ref={setCountHost}
          hidden={!showListTools}
          aria-hidden={!showListTools}
        />
        <span className="onto-toolbar__spacer" />
        <div
          className="onto-toolbar__tools"
          ref={setToolsHost}
          hidden={!showListTools}
          aria-hidden={!showListTools}
        />
        {onAll ? <Button variant="ghost" size="sm" icon={<List size={14} />} onClick={onAll}>All</Button> : null}
        {onNew ? <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={onNew}>New</Button> : null}
      </div>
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
              <button type="button" aria-label="Close" onClick={() => setAskOpen(false)}>
                <X size={16} />
              </button>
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
          countHost={picked == null ? countHost : null} />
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

function ThingList({ view, onOpen, onAskAbout, toolsHost, countHost }: {
  view: View
  onOpen: (hit: Hit) => void
  onAskAbout?: (q: string) => void
  toolsHost?: HTMLDivElement | null
  countHost?: HTMLDivElement | null
}) {
  const navigate = useNavigate()
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [filterOpen, setFilterOpen] = useState(false)
  const [inDescription, setInDescription] = useState(true)
  const [objects, setObjects] = useState<Set<string>>(() => new Set(OBJECT_FILTERS))
  const [chip, setChip] = useState<'All' | HitKind>('All')
  const roles = [...new Set(view.things.flatMap((thing) => thing.fields.map((field) => field.role_label).filter(Boolean)))]
  const tagOptions = ['Blanks', ...roles]
  const [tags, setTags] = useState<Set<string>>(() => new Set(tagOptions))
  const dataOptions = [...new Set(view.sources.length ? view.sources : [view.name])]
  const [dataOn, setDataOn] = useState<Set<string>>(() => new Set(dataOptions))
  const [draftObjects, setDraftObjects] = useState<Set<string>>(() => new Set(OBJECT_FILTERS))
  const [draftTags, setDraftTags] = useState<Set<string>>(() => new Set(tagOptions))
  const [draftDataOn, setDraftDataOn] = useState<Set<string>>(() => new Set(dataOptions))
  const [draftInDescription, setDraftInDescription] = useState(true)
  const searchBox = useRef<HTMLDivElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  useEffect(() => {
    setTags(new Set(['Blanks', ...roles]))
    setDataOn(new Set(view.sources.length ? view.sources : [view.name]))
  }, [view.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (searchOpen) searchInput.current?.focus()
  }, [searchOpen])
  useEffect(() => {
    if (!searchOpen && !filterOpen) return
    const close = (event: MouseEvent) => {
      const t = event.target as Node
      if (searchOpen && searchBox.current && !searchBox.current.contains(t)) setSearchOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setSearchOpen(false)
        setFilterOpen(false)
      }
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [searchOpen, filterOpen])
  const needle = query.trim().toLowerCase()
  const searching = needle.length > 0
  const termsOnly = objects.size === 1 && objects.has('Terms')
  const showAllTerms = termsOnly || chip === 'Terms'
  const allowsData = (thing: OntoThing) => {
    if (!dataOn.size) return false
    if (dataOn.size >= dataOptions.length) return true
    return [...dataOn].some((source) => thing.tables.some((table) => table.includes(source)) || source === view.name)
  }
  const allowsTags = (thing: OntoThing) => {
    if (!tags.size) return false
    if (tags.size >= tagOptions.length) return true
    const thingTags = [...new Set(thing.fields.map((field) => field.role_label).filter(Boolean))]
    return (tags.has('Blanks') && thingTags.length === 0) || thingTags.some((tag) => tags.has(tag))
  }
  const textHit = (title: string, body: string) => {
    if (!needle) return true
    if (title.toLowerCase().includes(needle)) return true
    return inDescription && body.toLowerCase().includes(needle)
  }
  const termPool = view.things.filter((thing) => allowsData(thing) && allowsTags(thing))
  // Terms = every business card (9). Selecting Terms must not shrink that list.
  const showCards = !searching || showAllTerms
  const things = termPool.filter((thing) => {
    if (showAllTerms) return true
    if (!objects.has('Terms') && !searching) {
      return (objects.has('Column Attributes') && thing.fields.length)
        || (objects.has('Tables') && thing.tables.length)
        || (objects.has('Links') && view.links.some((link) => link.from_thing === thing.name || link.to_thing === thing.name))
        || (objects.has('SQL Attributes') && view.calculations.some((calc) => calc.thing === thing.name))
        || (objects.has('Columns') && thing.fields.length)
    }
    if (!searching) return objects.has('Terms') || objects.size === OBJECT_FILTERS.length
    return textHit(thing.name, thing.description)
  })
  const allHits = (() => {
    if (!searching || !dataOn.size || !tags.size || !objects.size) return [] as Hit[]
    const out: Hit[] = []
    const seen = new Set<string>()
    for (const thing of view.things) {
      if (!allowsData(thing) || !allowsTags(thing)) continue
      const add = (hit: Hit) => {
        if (seen.has(hit.id) || !textHit(hit.title, hit.body) || !objects.has(hit.kind)) return
        seen.add(hit.id)
        out.push(hit)
      }
      if (objects.has('Terms')) add({ id: `term:${thing.key}`, kind: 'Terms', title: thing.name, body: thing.description, path: '', thing: thing.key })
      if (objects.has('Tables')) for (const table of thing.tables) add({ id: `table:${table}`, kind: 'Tables', title: table.split('.').pop() || table, body: '', path: table, thing: thing.key })
      if (objects.has('Column Attributes')) for (const field of thing.fields) add({ id: `attr:${field.key}`, kind: 'Column Attributes', title: field.label || field.column, body: field.meaning, path: `Term: ${thing.name}`, thing: thing.key })
      if (objects.has('Columns')) for (const field of thing.fields) add({ id: `col:${field.key}`, kind: 'Columns', title: field.column, body: field.meaning, path: field.table || thing.tables[0] || '', thing: thing.key })
      if (objects.has('Links')) for (const link of view.links) if (link.from_thing === thing.name) add({ id: `link:${link.key}`, kind: 'Links', title: link.label, body: `${link.from} = ${link.to}`, path: link.to_thing, thing: thing.key })
      if (objects.has('SQL Attributes')) for (const calc of view.calculations) if (calc.thing === thing.name) add({ id: `sql:${thing.key}:${calc.name || 'measure'}`, kind: 'SQL Attributes', title: calc.name || 'measure', body: calc.description || '', path: thing.name, thing: thing.key })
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
    .filter((row) => objects.has(row[0]) && row[1] > 0)
  const linkCount = (name: string) => view.links.filter((l) => l.from_thing === name || l.to_thing === name).length
  const relatedCount = (name: string) => {
    const r = relatedThings(view.links, name)
    return r.direct.length + r.indirect.length
  }
  const filtersActive = objects.size < OBJECT_FILTERS.length
    || tags.size < tagOptions.length
    || dataOn.size < dataOptions.length
    || !inDescription
  const openFilters = () => {
    setDraftObjects(new Set(objects))
    setDraftTags(new Set(tags))
    setDraftDataOn(new Set(dataOn))
    setDraftInDescription(inDescription)
    setSearchOpen(false)
    setFilterOpen(true)
  }
  const applyFilters = () => {
    setObjects(new Set(draftObjects))
    setTags(new Set(draftTags))
    setDataOn(new Set(draftDataOn))
    setInDescription(draftInDescription)
    setChip('All')
    if (draftObjects.size === 1 && draftObjects.has('Terms')) {
      setDraft('')
      setQuery('')
    }
    setFilterOpen(false)
  }
  const resetAll = () => {
    setDraft('')
    setQuery('')
    setChip('All')
    setObjects(new Set(OBJECT_FILTERS))
    setTags(new Set(tagOptions))
    setDataOn(new Set(dataOptions))
    setInDescription(true)
    setDraftObjects(new Set(OBJECT_FILTERS))
    setDraftTags(new Set(tagOptions))
    setDraftDataOn(new Set(dataOptions))
    setDraftInDescription(true)
    setFilterOpen(false)
    setSearchOpen(false)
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
          onClick={() => { setFilterOpen(false); setSearchOpen(true) }}>
          <Search size={16} />
        </button>
      )}
      <button type="button" className={cx('term-icon-btn', (filterOpen || filtersActive) && 'is-on')}
        aria-label="Filters" aria-expanded={filterOpen}
        onClick={() => { if (filterOpen) setFilterOpen(false); else { setSearchOpen(false); openFilters() } }}>
        <Filter size={16} />
        {filtersActive ? <span className="term-icon-btn__dot" aria-hidden="true" /> : null}
      </button>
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
      {filterOpen ? createPortal(
        <div className="term-filter-modal" role="presentation"
          onMouseDown={(e) => { if (e.target === e.currentTarget) setFilterOpen(false) }}>
          <div className="term-filter-modal__card" role="dialog" aria-label="Filters" aria-modal="true"
            onMouseDown={(e) => e.stopPropagation()}>
            <header className="term-filter__head">
              <strong>Filters</strong>
              <button type="button" aria-label="Close filters" onClick={() => setFilterOpen(false)}>
                <X size={16} />
              </button>
            </header>
            <div className="term-filter__body">
              <FilterSection label="Objects" options={[...OBJECT_FILTERS]}
                selected={draftObjects} onChange={setDraftObjects} />
              <FilterSection label="Tags" options={tagOptions}
                selected={draftTags} onChange={setDraftTags} searchable />
              <FilterSection label="Data" options={dataOptions}
                selected={draftDataOn} onChange={setDraftDataOn} />
              <label className="term-filters__desc">
                <input type="checkbox" checked={draftInDescription}
                  onChange={(e) => setDraftInDescription(e.target.checked)} />
                Search in description
              </label>
            </div>
            <footer className="term-filter__foot">
              <Button type="button" size="sm" variant="ghost" onClick={resetAll}>Reset</Button>
              <Button type="button" size="sm" variant="primary" onClick={applyFilters}>Apply</Button>
            </footer>
          </div>
        </div>,
        document.body,
      ) : null}
      <div className="onto-page__scroll">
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
          {onChange ? (
            <Button size="sm" variant={field.certified ? 'ghost' : 'primary'} loading={certBusy}
              onClick={toggleCertify}>
              {field.certified ? 'Uncertify' : 'Certify attribute'}
            </Button>
          ) : null}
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
                <FieldRow key={f.key} oid={view.id} field={f}
                  onEdit={() => setEditing(f.key)} onOpen={onOpen} onChange={onChange} />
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
            <header><h2>Create New SQL Attribute</h2><button type="button" aria-label="Close" onClick={() => setSqlOpen(false)}>×</button></header>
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
    </section>
  )
}

function FilterSection({ label, options, selected, onChange, searchable = false }: {
  label: string
  options: string[]
  selected: Set<string>
  onChange: (next: Set<string>) => void
  searchable?: boolean
}) {
  const [q, setQ] = useState('')
  const all = options.length > 0 && options.every((option) => selected.has(option))
  const shown = options.filter((option) => option.toLowerCase().includes(q.trim().toLowerCase()))
  const toggle = (option: string) => {
    const next = new Set(selected)
    if (next.has(option)) next.delete(option)
    else next.add(option)
    onChange(next)
  }
  return (
    <section className={cx('filter-section', !all && 'is-narrow')}>
      <header className="filter-section__head">
        <strong>{label}</strong>
        <button type="button" onClick={() => onChange(all ? new Set() : new Set(options))}>
          {all ? 'Deselect all' : 'Select all'}
        </button>
      </header>
      {searchable ? (
        <input className="input input--sm filter-section__search"
          placeholder={`Search ${label.toLowerCase()}…`}
          value={q} onChange={(e) => setQ(e.target.value)} />
      ) : null}
      <div className="filter-section__list">
        {shown.map((option) => (
          <label key={option}>
            <input type="checkbox" checked={selected.has(option)} onChange={() => toggle(option)} />
            {option}
          </label>
        ))}
        {!shown.length ? <p className="filter-section__empty">No options</p> : null}
      </div>
    </section>
  )
}

function FieldRow({ oid, field, onEdit, onOpen, onChange }: {
  oid: string
  field: OntoField
  onEdit: () => void
  onOpen: (thing: string) => void
  onChange: (next?: View) => void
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

