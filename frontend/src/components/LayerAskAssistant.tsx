import { useEffect, useRef, useState, type ReactNode } from 'react'
import { BarChart3, Copy, Download, MessageSquarePlus, Plus, Send, Sparkles, Table2, Terminal } from 'lucide-react'
import { api, describeError } from '../api/client'
import type { OntoAsk } from '../api/types'
import { EChart } from './EChart'
import { useToast } from '../context/ToastContext'
import { readSession } from '../session'
import { cx } from '../utils/cx'
import { formatCount } from '../utils/onto'

type Cell = string | number | boolean | null
type AskMsg = {
  id: string
  role: 'user' | 'assistant'
  content: string
  detail?: string
  headline?: string
  sql?: string
  columns?: string[]
  rows?: Cell[][]
  truncated?: boolean
  stamp: number
  kind?: 'answer' | 'error'
  layers?: Array<{ layer: string; what: string }>
  thinking?: Array<{ title: string; detail: string; status?: 'ok' | 'warn' | 'todo' }>
  sections?: Array<{ title: string; summary?: string; bullets?: string[] }>
  offers?: { table?: boolean; sql?: boolean; chart?: boolean }
}

type AskConv = {
  id: string
  title: string
  createdAt: number
  updatedAt: number
  messages: AskMsg[]
}

type AskStore = {
  activeId: string | null
  conversations: AskConv[]
}

export type AskLayer = 'ontology' | 'semantic' | 'context' | 'graph'

function userKey() {
  return (readSession()?.email || 'anonymous').trim().toLowerCase()
}

function storeKey(layer: AskLayer, oid: string) {
  return `layer-ask-store:${layer}:${userKey()}:${oid}`
}

function emptyStore(): AskStore {
  return { activeId: null, conversations: [] }
}

function loadStore(layer: AskLayer, oid: string): AskStore {
  try {
    const raw = localStorage.getItem(storeKey(layer, oid))
    if (raw) {
      const parsed = JSON.parse(raw) as AskStore
      if (parsed && Array.isArray(parsed.conversations)) {
        return {
          activeId: parsed.activeId ?? parsed.conversations[0]?.id ?? null,
          conversations: parsed.conversations.slice(0, 40),
        }
      }
    }
    // Migrate older ontology-only chats into the shared store once.
    if (layer === 'ontology') {
      const legacy = localStorage.getItem(`onto-ask-store:${userKey()}:${oid}`)
      if (legacy) {
        const parsed = JSON.parse(legacy) as AskStore
        if (parsed?.conversations) {
          localStorage.setItem(storeKey(layer, oid), legacy)
          return {
            activeId: parsed.activeId ?? parsed.conversations[0]?.id ?? null,
            conversations: parsed.conversations.slice(0, 40),
          }
        }
      }
    }
  } catch { /* ignore */ }
  return emptyStore()
}

function saveStore(layer: AskLayer, oid: string, store: AskStore) {
  try {
    localStorage.setItem(storeKey(layer, oid), JSON.stringify({
      activeId: store.activeId,
      conversations: store.conversations.slice(0, 40).map((c) => ({
        ...c, messages: c.messages.slice(-200),
      })),
    }))
  } catch { /* quota */ }
}

function titleFrom(msgs: AskMsg[]) {
  const q = msgs.find((m) => m.role === 'user')?.content.trim() || 'New chat'
  return q.length > 42 ? `${q.slice(0, 42)}…` : q
}

/** Survives React StrictMode remounts so one Ask-about click cannot fire twice. */
const seedClaims = new Map<string, number>()
const sendClaims = new Map<string, number>()

function claimOnce(bag: Map<string, number>, key: string, ttlMs = 8_000): boolean {
  const now = Date.now()
  for (const [k, at] of bag) {
    if (now - at > ttlMs) bag.delete(k)
  }
  if (bag.has(key)) return false
  bag.set(key, now)
  return true
}

function askProse(r: OntoAsk): string {
  const base = (r.explanation || '').trim()
  // When section cards carry the structure, keep only a short lead — not the
  // old "Answer / Based on / Note" wall that collapsed into a dash soup.
  if (r.sections?.length && base) {
    const cut = base.search(/\n\s*(Based on this ontology|Note)\b/i)
    const lead = (cut >= 0 ? base.slice(0, cut) : base)
      .replace(/^\s*Answer\s*/i, '')
      .trim()
    const first = lead.split(/\n+/).map((l) => l.trim()).filter(Boolean)[0] || lead
    return first.length > 320 ? `${first.slice(0, 317)}…` : first
  }
  if (base) return base
  return (r.note || '').trim() || 'Not enough proven facts to answer that yet.'
}

export type AskSeed = string | {
  question: string
  seedFacts?: Array<{ text: string; kind?: string; source?: string; citation?: string }>
  nodeId?: string
}

function seedPayload(seed: AskSeed | null | undefined): {
  question: string
  seedFacts?: Array<{ text: string; kind?: string; source?: string; citation?: string }>
  nodeId?: string
} | null {
  if (seed == null) return null
  if (typeof seed === 'string') {
    const question = seed.trim()
    return question ? { question } : null
  }
  const question = (seed.question || '').trim()
  if (!question) return null
  return {
    question,
    seedFacts: seed.seedFacts?.length ? seed.seedFacts : undefined,
    nodeId: seed.nodeId || undefined,
  }
}

/** Route ask by layer — Context uses the context pack engine (no langgraph). */
async function askByLayer(
  layer: AskLayer,
  oid: string,
  question: string,
  opts?: {
    seedFacts?: Array<{ text: string; kind?: string; source?: string; citation?: string }>
    nodeId?: string
  },
): Promise<OntoAsk> {
  if (layer === 'context') {
    const r = await api.ctxBuild(oid, question, 2000, undefined, opts)
    const table = r.steps.facts.table
    const text = (r.explanation || r.steps.answer.text || '').trim()
    return {
      ontology: r.ontology.id,
      version: r.ontology.version ?? null,
      question: r.question,
      coverage: r.steps.understand.coverage,
      things: r.steps.understand.things.map((t) => t.name),
      unknown_words: r.steps.understand.unknown,
      answerable: r.steps.answer.status === 'answered',
      mode: table ? 'query' : 'explain',
      sql: r.steps.facts.sql ?? null,
      explanation: text || r.steps.answer.warning || 'Not enough proven context yet.',
      columns: table?.columns ?? [],
      rows: table?.rows ?? [],
      row_count: table?.rows?.length ?? 0,
      truncated: false,
      repaired: false,
      fields_used: [],
      checks: [],
      note: r.steps.answer.warning || '',
      facts: r.steps.facts.kept.map((f) => ({
        text: f.text, source: f.source, citation: String(f.citation ?? ''),
      })),
      layers_used: r.layers_used?.length
        ? r.layers_used
        : [{ layer: 'context', what: 'Context pack from linked terms and proved facts' }],
      thinking: [
        { title: 'Link', detail: `${r.steps.understand.things.length} terms · ${r.steps.understand.records.length} records`, status: 'ok' },
        { title: 'Follow', detail: `${r.steps.follow.walks.length} walks · ${r.steps.follow.in_scope.length} in scope`, status: 'ok' },
        { title: 'Facts', detail: `${r.steps.facts.kept.length} kept of ${r.steps.facts.considered}`, status: 'ok' },
      ],
      sections: r.sections ?? [],
      headline: r.headline
        || (r.steps.answer.status === 'answered' ? 'Answer' : 'Not enough context'),
      detail: r.detail || (r.gap ? `${r.gap.label}: ${r.gap.detail}` : undefined),
      offers: { table: Boolean(table?.rows?.length), sql: Boolean(r.steps.facts.sql), chart: Boolean(table?.rows?.length) },
    }
  }
  if (layer === 'ontology') return api.ontoAsk(oid, question)
  return api.globalChat(oid, question)
}

function cleanSections(sections: OntoAsk['sections']): AskMsg['sections'] {
  return (sections || [])
    .filter((s) => s?.title && !/\bbusiness\s+terms?\b/i.test(s.title))
    .map((s) => ({
      title: s.title,
      summary: s.summary,
      bullets: (s.bullets || []).filter(Boolean),
    }))
}

function fmtCell(v: Cell): string {
  if (v === null) return ''
  if (typeof v === 'number') {
    return Number.isInteger(v) ? formatCount(v) : v.toLocaleString('en-US', { maximumFractionDigits: 2 })
  }
  return String(v)
}

function clock(ms: number) {
  return new Date(ms).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', hour12: false })
}

function downloadCsv(columns: string[], rows: Cell[][], name: string) {
  const esc = (v: Cell) => {
    const s = v == null ? '' : String(v)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const body = [columns.join(','), ...rows.map((row) => row.map(esc).join(','))].join('\n')
  const blob = new Blob([body], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

function chartOption(columns: string[], rows: Cell[][]) {
  if (!columns.length || !rows.length) return null
  const labelIdx = 0
  let valueIdx = columns.findIndex((_, i) => i > 0 && rows.some((r) => typeof r[i] === 'number'))
  if (valueIdx < 0) valueIdx = columns.length > 1 ? 1 : 0
  const cats = rows.slice(0, 12).map((r) => String(r[labelIdx] ?? ''))
  const vals = rows.slice(0, 12).map((r) => {
    const v = r[valueIdx]
    return typeof v === 'number' ? v : Number(v) || 0
  })
  if (!vals.some((v) => v !== 0) && valueIdx === labelIdx) return null
  return {
    grid: { left: 8, right: 8, top: 24, bottom: 28, containLabel: true },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: cats, axisLabel: { hideOverlap: true, fontSize: 10 } },
    yAxis: { type: 'value', splitLine: { lineStyle: { opacity: 0.2 } } },
    series: [{ type: 'bar', data: vals, name: columns[valueIdx] || 'Value', barMaxWidth: 28 }],
  } as const
}

const LAYER_LABEL: Record<AskLayer, string> = {
  ontology: 'Ontology',
  semantic: 'Semantic',
  context: 'Context',
  graph: 'Knowledge graph',
}

/**
 * Shared right-side Ask for Ontology / Semantic / Context.
 * Text first + inline research; table / SQL / chart only on request.
 */
export function LayerAskAssistant({
  oid,
  layer,
  stats,
  suggestions,
  seedQuestion,
  onSeedConsumed,
  placeholder,
}: {
  oid: string
  layer: AskLayer
  stats: ReactNode
  suggestions: string[]
  seedQuestion?: AskSeed | null
  onSeedConsumed?: () => void
  placeholder?: string
}) {
  const toast = useToast()
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [store, setStore] = useState<AskStore>(() => loadStore(layer, oid))
  const end = useRef<HTMLDivElement>(null)
  const skipScroll = useRef(true)
  const seedDone = useRef<string | null>(null)
  const pendingSeed = useRef<{
    seedFacts?: Array<{ text: string; kind?: string; source?: string; citation?: string }>
    nodeId?: string
  } | null>(null)
  const active = store.conversations.find((c) => c.id === store.activeId) ?? null
  const msgs = active?.messages ?? []
  const label = LAYER_LABEL[layer]
  const askPlaceholder = placeholder || `Ask anything about ${label.toLowerCase()}…`

  useEffect(() => {
    setStore(loadStore(layer, oid))
    skipScroll.current = true
    seedDone.current = null
  }, [oid, layer])

  useEffect(() => { saveStore(layer, oid, store) }, [oid, layer, store])

  useEffect(() => {
    if (skipScroll.current) { skipScroll.current = false; return }
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [msgs, busy])

  const patchActive = (updater: (messages: AskMsg[]) => AskMsg[]) => {
    setStore((prev) => {
      let conversations = [...prev.conversations]
      let activeId = prev.activeId
      if (!activeId || !conversations.some((c) => c.id === activeId)) {
        const id = `c-${Date.now()}`
        conversations = [{ id, title: 'New chat', createdAt: Date.now(), updatedAt: Date.now(), messages: [] }, ...conversations]
        activeId = id
      }
      conversations = conversations.map((c) => {
        if (c.id !== activeId) return c
        const messages = updater(c.messages)
        return { ...c, messages, title: titleFrom(messages), updatedAt: Date.now() }
      })
      return { activeId, conversations }
    })
  }

  const newChat = () => {
    const id = `c-${Date.now()}`
    setStore((prev) => ({
      activeId: id,
      conversations: [{ id, title: 'New chat', createdAt: Date.now(), updatedAt: Date.now(), messages: [] }, ...prev.conversations],
    }))
    skipScroll.current = true
    seedDone.current = null
  }

  const send = async (raw: string) => {
    const q = raw.trim()
    if (!q || busy) return
    // Same question can be kicked off twice when StrictMode remounts the drawer
    // before `busy` flips true — claim synchronously across instances.
    const sendKey = `${layer}:${oid}:${q}`
    if (!claimOnce(sendClaims, sendKey)) return
    const now = Date.now()
    const opts = pendingSeed.current
    pendingSeed.current = null
    setDraft('')
    setBusy(true)
    patchActive((prev) => [...prev, { id: `u-${now}`, role: 'user', content: q, stamp: now }])
    try {
      const r = await askByLayer(layer, oid, q, opts || undefined)
      const stamp = Date.now()
      const hasTable = Boolean(r.columns?.length && r.rows?.length)
      const offers = {
        table: r.offers?.table ?? hasTable,
        sql: r.offers?.sql ?? Boolean(r.sql),
        chart: r.offers?.chart ?? hasTable,
      }
      patchActive((prev) => [...prev, {
        id: `a-${stamp}`, role: 'assistant', kind: 'answer', stamp,
        content: askProse(r),
        detail: r.detail || undefined,
        headline: r.headline || 'Answer',
        sql: r.sql || undefined,
        columns: hasTable ? r.columns : undefined,
        rows: hasTable ? r.rows : undefined,
        truncated: r.truncated,
        layers: r.layers_used,
        thinking: r.thinking,
        sections: cleanSections(r.sections),
        offers,
      }])
    } catch (e) {
      toast.push({ title: 'Ask failed', message: describeError(e).message, tone: 'error' })
      patchActive((prev) => [...prev, {
        id: `e-${Date.now()}`, role: 'assistant', kind: 'error', stamp: Date.now(),
        content: describeError(e).message,
      }])
    } finally {
      sendClaims.delete(sendKey)
      setBusy(false)
    }
  }

  useEffect(() => {
    const payload = seedPayload(seedQuestion)
    if (!payload) return
    const key = `${payload.nodeId || ''}|${payload.question}|${(payload.seedFacts || []).map((f) => f.text).join(';')}`
    const lockKey = `${layer}:${oid}:${key}`
    if (seedDone.current === key || !claimOnce(seedClaims, lockKey)) {
      // Clear leftover seed on the remount that lost the race.
      if (seedQuestion != null) onSeedConsumed?.()
      return
    }
    seedDone.current = key
    pendingSeed.current = {
      seedFacts: payload.seedFacts,
      nodeId: payload.nodeId,
    }
    // Clear parent seed before send so a StrictMode remount does not re-fire.
    onSeedConsumed?.()
    void send(payload.question)
  }, [seedQuestion]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <aside className="oask oask--chat" aria-label={`${label} assistant`}>
      <header className="oask__head">
        <Sparkles size={15} aria-hidden="true" />
        <div>
          <strong>Assistant · {label}</strong>
        </div>
        <button type="button" className="oask__new" onClick={newChat} title="New chat">
          <Plus size={14} aria-hidden="true" />
        </button>
      </header>

      <div className="oask__stats">{stats}</div>

      <div className="oask__thread" aria-live="polite">
        {!msgs.length && !busy ? (
          <div className="oask__try">
            <p>Try asking</p>
            {suggestions.map((text) => (
              <button key={text} type="button" className="oask__chip" disabled={busy}
                onClick={() => void send(text)}>
                + {text.length > 72 ? `${text.slice(0, 72)}…` : text}
              </button>
            ))}
          </div>
        ) : null}

        {msgs.map((m) => (
          <AskBubble key={m.id} msg={m} />
        ))}

        {busy ? (
          <div className="oask__bubble is-assistant is-thinking">
            <span className="onto-chat__dots" aria-hidden="true"><i /><i /><i /></span>
            <span>Researching ontology, graph, metrics, and context…</span>
          </div>
        ) : null}
        <div ref={end} />
      </div>

      <form className="oask__composer" onSubmit={(e) => { e.preventDefault(); void send(draft) }}>
        <MessageSquarePlus size={15} aria-hidden="true" />
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={askPlaceholder}
          aria-label={askPlaceholder}
          disabled={busy}
        />
        <button type="submit" aria-label="Send" disabled={busy || !draft.trim()}
          className={cx(busy && 'is-busy')}>
          <Send size={14} aria-hidden="true" />
        </button>
      </form>
    </aside>
  )
}

function AskBubble({ msg }: { msg: AskMsg }) {
  const [show, setShow] = useState<{ table: boolean; sql: boolean; chart: boolean }>({
    table: false, sql: false, chart: false,
  })
  const [collapsed, setCollapsed] = useState<Record<number, boolean>>({})
  const [page, setPage] = useState(0)
  const pageSize = 6
  const isUser = msg.role === 'user'
  const rows = msg.rows ?? []
  const columns = msg.columns ?? []
  const pages = Math.max(1, Math.ceil(rows.length / pageSize))
  const slice = rows.slice(page * pageSize, page * pageSize + pageSize)
  const chart = show.chart ? chartOption(columns, rows) : null
  const offers = msg.offers || {}
  const canOffer = Boolean(offers.table || offers.sql || offers.chart)

  if (isUser) {
    return (
      <div className="oask__bubble is-user">
        <pre className="oask__prose">{msg.content}</pre>
        <time>{clock(msg.stamp)}</time>
      </div>
    )
  }

  const hasSections = Boolean(msg.sections?.length)
  const showLead = Boolean(msg.content) && !(
    hasSections && msg.headline && msg.content.trim().toLowerCase() === msg.headline.trim().toLowerCase()
  )

  return (
    <div className={cx('oask__bubble is-assistant', msg.kind === 'error' && 'is-error')}>
      {msg.headline ? <h4 className="oask__headline">{msg.headline}</h4> : null}

      {showLead ? (
        <pre className={cx('oask__prose', hasSections ? 'oask__lead' : undefined)}>{msg.content}</pre>
      ) : null}

      {hasSections ? (
        <div className="oask-clusters" aria-label="Answer sections">
          {msg.sections!.map((sec, i) => {
            const open = collapsed[i] === undefined ? i < 3 : !collapsed[i]
            return (
              <div key={`${sec.title}-${i}`} className={cx('oask-cluster', open && 'is-open')}>
                <button type="button" className="oask-cluster__head"
                  onClick={() => setCollapsed((c) => ({
                    ...c,
                    [i]: open,
                  }))}>
                  <span>
                    <em>{i + 1})</em> {sec.title}
                    {sec.summary ? <small>{sec.summary}</small> : null}
                  </span>
                  <span aria-hidden="true">{open ? '▴' : '▾'}</span>
                </button>
                {open ? (
                  <div className="oask-cluster__body">
                    {sec.bullets?.length ? (
                      <ul>{sec.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
                    ) : null}
                  </div>
                ) : null}
              </div>
            )
          })}
        </div>
      ) : null}

      {msg.detail ? <p className="oask__detail">{msg.detail}</p> : null}
      {msg.layers?.length ? (
        <p className="oask__layers">{msg.layers.map((l) => l.layer).join(' · ')}</p>
      ) : null}

      {canOffer ? (
        <div className="oask__offers">
          <span>Also show</span>
          {offers.table ? (
            <button type="button" className={cx(show.table && 'is-on')}
              onClick={() => setShow((s) => ({ ...s, table: !s.table }))}>
              <Table2 size={12} aria-hidden="true" /> Table
            </button>
          ) : null}
          {offers.sql ? (
            <button type="button" className={cx(show.sql && 'is-on')}
              onClick={() => setShow((s) => ({ ...s, sql: !s.sql }))}>
              <Terminal size={12} aria-hidden="true" /> SQL
            </button>
          ) : null}
          {offers.chart ? (
            <button type="button" className={cx(show.chart && 'is-on')}
              onClick={() => setShow((s) => ({ ...s, chart: !s.chart }))}>
              <BarChart3 size={12} aria-hidden="true" /> Chart
            </button>
          ) : null}
          {(offers.table || offers.sql || offers.chart) ? (
            <button type="button" className={cx(show.table && show.sql && show.chart && 'is-on')}
              onClick={() => setShow({
                table: Boolean(offers.table),
                sql: Boolean(offers.sql),
                chart: Boolean(offers.chart),
              })}>
              All
            </button>
          ) : null}
        </div>
      ) : null}

      {show.table && columns.length && rows.length ? (
        <div className="oask__results">
          <header>
            <span>Table</span>
            <button type="button" onClick={() => downloadCsv(columns, rows, `ask-${msg.stamp}.csv`)}>
              <Download size={12} aria-hidden="true" /> CSV
            </button>
          </header>
          <div className="oask__table-wrap">
            <table>
              <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>
                {slice.map((row, i) => (
                  <tr key={i}>{row.map((v, j) => <td key={j}>{fmtCell(v)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 ? (
            <footer>
              <button type="button" disabled={page <= 0} onClick={() => setPage((p) => p - 1)}>‹</button>
              <span>{page + 1}/{pages}</span>
              <button type="button" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>›</button>
            </footer>
          ) : null}
        </div>
      ) : null}

      {show.sql && msg.sql ? (
        <div className="oask__sql">
          <header>
            <span>SQL</span>
            <button type="button" aria-label="Copy SQL" onClick={() => void navigator.clipboard.writeText(msg.sql!)}>
              <Copy size={12} aria-hidden="true" />
            </button>
          </header>
          <pre><code>{msg.sql}</code></pre>
        </div>
      ) : null}

      {show.chart && chart ? (
        <div className="oask__chart">
          <EChart option={chart} ariaLabel="Answer chart" height={200} />
        </div>
      ) : null}

      <time>{clock(msg.stamp)}</time>
    </div>
  )
}

export function AskAboutButton({ label = 'Ask about', onClick }: {
  label?: string
  onClick: () => void
}) {
  return (
    <button type="button" className="ask-about"
      onClick={(e) => { e.stopPropagation(); onClick() }}>
      <MessageSquarePlus size={13} aria-hidden="true" /> {label}
    </button>
  )
}
