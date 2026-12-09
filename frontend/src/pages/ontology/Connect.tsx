import { useEffect, useState } from 'react'
import { cx } from '../../utils/cx'
import { Database, FileText, Plus, Sparkles, X } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { EoJob, IndustryProcessActivity, KnowledgeRepository, OntoAi } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Callout } from '../../components/Callout'
import { Card } from '../../components/Card'
import { TextInput } from '../../components/Field'
import { useSource } from '../../context/SourceContext'
import { JobLog } from './shared'

const TEMPLATES = [
  { id: '', title: 'None', blurb: 'Build from this data alone. Domain and Process stay empty.' },
  { id: 'cpg', title: 'CPG / FMCG', blurb: 'From consumer insight to loyalty. Eight stages.' },
  { id: 'pharma', title: 'Pharma / Life Sciences', blurb: 'From discovery to post-market. Nine stages.' },
  { id: 'retail', title: 'Retail', blurb: 'From customer understanding to loyalty. Eight stages.' },
]

/**
 * Screen 1: connect. Pick data that is already connected or point at a new
 * file / folder / database, optionally add the metadata the client already
 * has (Power BI model, dbt file, data dictionary), pick domain + process, and build.
 */
export function Connect({ ai, onBuilt }: { ai: OntoAi | undefined; onBuilt: (oid: string) => void }) {
  const { sources, refresh } = useSource()
  const [name, setName] = useState('')
  const [domain, setDomain] = useState('')
  const [repository, setRepository] = useState('')
  const [glossary, setGlossary] = useState('')
  const [processNotes, setProcessNotes] = useState('')
  const [processPaths, setProcessPaths] = useState<string[]>([])
  const [processDraft, setProcessDraft] = useState('')
  const [queryHistory, setQueryHistory] = useState('')
  const [queryHistoryPaths, setQueryHistoryPaths] = useState<string[]>([])
  const [queryHistoryDraft, setQueryHistoryDraft] = useState('')
  const [activities, setActivities] = useState<IndustryProcessActivity[]>([])
  const [seedSnapshot, setSeedSnapshot] = useState('')
  const [repos, setRepos] = useState<KnowledgeRepository[]>([])
  useEffect(() => {
    let on = true
    api.knowledgeRepositories().then((r) => { if (on) setRepos(r.repositories) }).catch(() => {})
    return () => { on = false }
  }, [])
  useEffect(() => {
    let on = true
    if (!repository) {
      setActivities([])
      setSeedSnapshot('')
      return () => { on = false }
    }
    api.industryProcessPreview(repository)
      .then((r) => {
        if (!on) return
        const acts = r.activities || []
        setActivities(acts)
        setSeedSnapshot(JSON.stringify(acts.map((a) => ({ id: a.id, name: a.name, order: a.order }))))
      })
      .catch(() => { if (on) { setActivities([]); setSeedSnapshot('') } })
    return () => { on = false }
  }, [repository])
  const [picked, setPicked] = useState<string[]>([])
  const [paths, setPaths] = useState<Array<{ path: string; name?: string; shown: string }>>([])
  const [pathDraft, setPathDraft] = useState('')
  const [sourceName, setSourceName] = useState('')
  const [userId, setUserId] = useState('')
  const [password, setPassword] = useState('')
  const [metadata, setMetadata] = useState<string[]>([])
  const [metaDraft, setMetaDraft] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)

  const toggle = (id: string) =>
    setPicked((now) => (now.includes(id) ? now.filter((x) => x !== id) : [...now, id]))
  const addPath = () => {
    const raw = pathDraft.trim().replace(/^"|"$/g, '')
    if (!raw) return
    const path = withLogin(raw, userId.trim(), password)
    const label = sourceName.trim()
    if (paths.some((item) => item.path === path)) return
    setPaths([...paths, { path, name: label || undefined, shown: label ? `${label} · ${redact(path)}` : redact(path) }])
    setPathDraft('')
    setSourceName('')
    setUserId('')
    setPassword('')
  }
  const addMeta = () => {
    const p = metaDraft.trim().replace(/^"|"$/g, '')
    if (p && !metadata.includes(p)) setMetadata([...metadata, p])
    setMetaDraft('')
  }
  const addProcessPath = () => {
    const p = processDraft.trim().replace(/^"|"$/g, '')
    if (p && !processPaths.includes(p)) setProcessPaths([...processPaths, p])
    setProcessDraft('')
  }
  const addQueryHistoryPath = () => {
    const p = queryHistoryDraft.trim().replace(/^"|"$/g, '')
    if (p && !queryHistoryPaths.includes(p)) setQueryHistoryPaths([...queryHistoryPaths, p])
    setQueryHistoryDraft('')
  }
  const renameActivity = (id: string, next: string) => {
    setActivities((now) => now.map((a) => (a.id === id ? { ...a, name: next } : a)))
  }
  const moveActivity = (index: number, dir: -1 | 1) => {
    setActivities((now) => {
      const next = [...now]
      const j = index + dir
      if (j < 0 || j >= next.length) return now
      ;[next[index], next[j]] = [next[j], next[index]]
      return next.map((a, i) => ({ ...a, order: i + 1 }))
    })
  }
  const processEdited = seedSnapshot !== '' &&
    JSON.stringify(activities.map((a) => ({ id: a.id, name: a.name, order: a.order }))) !== seedSnapshot
  const nothing = !picked.length && !paths.length && !metadata.length
  const build = async () => {
    setError(null)
    setStarting(true)
    try {
      const editedLines = processEdited
        ? activities.map((a, i) => `${i + 1}. ${a.name}${a.definition ? `: ${a.definition}` : ''}`).join('\n')
        : ''
      const customerProcess = [editedLines, processNotes.trim()].filter(Boolean).join('\n\n') || undefined
      const out = await api.ontoBuild({
        name: name.trim() || 'My ontology', sources: picked,
        paths: paths.map(({ path, name: source }) => ({ path, name: source })),
        metadata, domain: domain.trim(), mode: 'data', repository: repository || undefined,
        customer_glossary: glossary.trim() || undefined,
        customer_process: customerProcess,
        process_paths: processPaths.length ? processPaths : undefined,
        query_history: queryHistory.trim() || undefined,
        query_history_paths: queryHistoryPaths.length ? queryHistoryPaths : undefined,
      })
      setJobId(out.job_id)
    } catch (e) {
      setError(describeError(e).message)
    } finally {
      setStarting(false)
    }
  }
  const finished = (job: EoJob) => {
    setJobId(null)
    if (job.status === 'done' && job.result && typeof job.result.ontology === 'string') {
      void refresh()
      onBuilt(job.result.ontology)
    } else {
      setError(job.error ?? 'The build failed.')
    }
  }

  if (jobId) {
    return (
      <Card title="Building your ontology"
        subtitle="Profiling every column, finding the business things, proving the links, then writing plain meanings and checking each one against the data — then applying Domain and Process.">
        <JobLog jobId={jobId} onFinished={finished} />
      </Card>
    )
  }

  return (
    <div className="onto-connect">
      <Card title="Your data" subtitle="Any data: files (CSV, Excel, JSON, Parquet, Delta), database files (SQLite, DuckDB, Access), or a database URL: postgres://, mysql://, mssql://, oracle://, odbc://, mongodb://, neo4j://, snowflake://, databricks://, s3://.">
        {sources.length ? (
          <div className="onto-sources" role="group" aria-label="Connected sources">
            {sources.map((s) => (
              <label key={s.id} className={`onto-source${picked.includes(s.id) ? ' is-picked' : ''}`}>
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                <Database size={16} aria-hidden="true" />
                <span className="onto-source__name">{s.name || s.id}</span>
                <span className="muted">{s.tables} tables</span>
              </label>
            ))}
          </div>
        ) : <p className="muted">Nothing connected yet. Add a path below.</p>}
        <div className="onto-name">
          <TextInput label="Dataset name" value={sourceName} placeholder="e.g. shop, olist"
            onChange={(e) => setSourceName(e.target.value)} />
          <TextInput label="User id" value={userId} placeholder="Database user" autoComplete="off"
            onChange={(e) => setUserId(e.target.value)} />
          <TextInput label="Password" type="password" value={password} placeholder="Database password" autoComplete="new-password"
            onChange={(e) => setPassword(e.target.value)} />
        </div>
        <div className="onto-add">
          <TextInput label="Add a file, folder or database" value={pathDraft}
            placeholder="D:\data\sales.csv   or   postgres://host/db   or   mysql://host/db"
            onChange={(e) => setPathDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') addPath() }} />
          <Button icon={<Plus size={15} />} onClick={addPath} disabled={!pathDraft.trim()}>Add</Button>
        </div>
        <Chips items={paths.map((item) => item.shown)} onRemove={(shown) => setPaths(paths.filter((item) => item.shown !== shown))} />
      </Card>

      <Card title="Metadata you already have (optional)"
        subtitle="A Power BI / Fabric semantic model (.bim), a dbt file (schema.yml), an Ossie model, a Strata Model (.json) or a data dictionary (.csv / .xlsx with table, column, description). Its descriptions win over the AI. A semantic model alone is enough to start.">
        <div className="onto-add">
          <TextInput label="Metadata file" value={metaDraft}
            placeholder="D:\models\model.bim   or   D:\dbt\models\schema.yml   or   D:\dictionary.csv"
            onChange={(e) => setMetaDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') addMeta() }} />
          <Button icon={<FileText size={15} />} onClick={addMeta} disabled={!metaDraft.trim()}>Add</Button>
        </div>
        <Chips items={metadata} onRemove={(p) => setMetadata(metadata.filter((x) => x !== p))} />
      </Card>

      <Card title="Name it">
        <div className="onto-name">
          <TextInput label="Ontology name" value={name} placeholder="e.g. Plant sensors"
            onChange={(e) => setName(e.target.value)} />
          <TextInput label="What is this data about? (optional)" value={domain}
            placeholder="e.g. hospital visits, factory IoT, retail orders"
            hint="A few words help the AI choose the right business names."
            onChange={(e) => setDomain(e.target.value)} />
          <div className="field">
            <span className="field__label">Industry foundation</span>
            <div className="onto-templates" role="listbox" aria-label="Industry foundation">
              {TEMPLATES.map((t) => {
                const live = repos.find((r) => r.name === t.id)
                return (
                  <button key={t.id || 'none'} type="button" role="option"
                    aria-selected={repository === t.id}
                    className={cx('onto-template', repository === t.id && 'is-on')}
                    onClick={() => setRepository(t.id)}>
                    <strong>{live ? `${live.domain} · ${live.subdomain}` : t.title}</strong>
                    <span>{t.blurb}</span>
                  </button>
                )
              })}
            </div>
            <span className="field__hint">Domain and Process follow this value chain. None leaves both empty.
              A term the chain already knows is marked as industry knowledge on the Data tab.</span>
          </div>

          {repository ? (
            <div className="field onto-process">
              <span className="field__label">Process for this industry</span>
              <p className="field__hint" style={{ marginTop: 0 }}>
                Data builds first. Then this process (industry seed + your notes/files) remaps meanings
                so the ontology mimics how you actually work. Edit stage names or reorder before build.
              </p>
              {activities.length ? (
                <ol className="onto-process__spine" aria-label="Industry process stages">
                  {activities.map((a, i) => (
                    <li key={a.id}>
                      <div className="onto-process__row">
                        <input className="input" value={a.name}
                          aria-label={`Stage ${i + 1} name`}
                          onChange={(e) => renameActivity(a.id, e.target.value)} />
                        <div className="onto-process__move">
                          <button type="button" aria-label="Move up" disabled={i === 0}
                            onClick={() => moveActivity(i, -1)}>↑</button>
                          <button type="button" aria-label="Move down"
                            disabled={i === activities.length - 1}
                            onClick={() => moveActivity(i, 1)}>↓</button>
                        </div>
                      </div>
                      {a.definition ? <span className="onto-process__def">{a.definition}</span> : null}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="muted">Loading process stages…</p>
              )}
              <label className="field" style={{ marginTop: 12 }}>
                <span className="field__label">Your process notes (optional)</span>
                <textarea className="input input--area" rows={4} value={processNotes}
                  placeholder={"One activity per line, e.g.\n1. Formula lock: R&D signs off before pilot.\nQC release | batch release | Batches need QA sign-off.\nLaunch readiness — Marketing confirms claims."}
                  onChange={(e) => setProcessNotes(e.target.value)} />
                <span className="field__hint">Your activities override industry stage wording and attach
                  to matching Data things after build.</span>
              </label>
              <div className="onto-add" style={{ marginTop: 8 }}>
                <TextInput label="Process file path (optional)" value={processDraft}
                  placeholder="D:\sops\rd_process.md   or   D:\policies\quality.txt"
                  onChange={(e) => setProcessDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') addProcessPath() }} />
                <Button icon={<FileText size={15} />} onClick={addProcessPath}
                  disabled={!processDraft.trim()}>Add file</Button>
              </div>
              <Chips items={processPaths} onRemove={(p) =>
                setProcessPaths(processPaths.filter((x) => x !== p))} />
            </div>
          ) : null}

          <label className="field">
            <span className="field__label">Your business glossary (optional)</span>
            <textarea className="input input--area" rows={4} value={glossary}
              placeholder={"One term per line, e.g.\nFormula (recipe): Our master recipe, locked after sign-off.\nSupplier | vendor | An approved partner on our qualified list."}
              onChange={(e) => setGlossary(e.target.value)} />
            <span className="field__hint">Your own definitions win over the industry standard, marked
              as &ldquo;Your documents&rdquo;. A person&rsquo;s later edit still wins over everything.</span>
          </label>

          <div className="field" style={{ gridColumn: '1 / -1' }}>
            <span className="field__label">Query history (optional)</span>
            <p className="field__hint" style={{ marginTop: 0 }}>
              Pasted SQL logs or file paths. Strata mines them to propose joins (marked
              data-proved when confirmed) and draft SQL measures under matching terms.
            </p>
            <textarea className="input input--area" rows={3} value={queryHistory}
              placeholder={"SELECT ... FROM orders o JOIN customers c ON o.customer_id = c.id;\nSELECT SUM(amount) FROM sales;"}
              onChange={(e) => setQueryHistory(e.target.value)} />
            <div className="onto-add" style={{ marginTop: 8 }}>
              <TextInput label="Query history file path" value={queryHistoryDraft}
                placeholder="D:\logs\snowflake_history.sql   or   D:\exports\queries.json"
                onChange={(e) => setQueryHistoryDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') addQueryHistoryPath() }} />
              <Button icon={<FileText size={15} />} onClick={addQueryHistoryPath}
                disabled={!queryHistoryDraft.trim()}>Add file</Button>
            </div>
            <Chips items={queryHistoryPaths} onRemove={(p) =>
              setQueryHistoryPaths(queryHistoryPaths.filter((x) => x !== p))} />
          </div>
        </div>
        <AiLine ai={ai} />
        {error ? <Callout tone="danger" title="Could not build">{error}</Callout> : null}
        <div className="onto-actions">
          <Button variant="primary" icon={<Sparkles size={16} />} onClick={build}
            loading={starting} disabled={nothing}>Build ontology</Button>
          {nothing ? <span className="muted">Pick or add data, or add a semantic model.</span> : null}
        </div>
      </Card>
    </div>
  )
}

/** Put the user id and password into a database URL. A file path is left as it is. */
function withLogin(raw: string, user: string, password: string): string {
  if (!user && !password) return raw
  try {
    const url = new URL(raw)
    if (!url.protocol || url.protocol === 'file:') return raw
    if (user) url.username = user
    if (password) url.password = password
    return url.toString()
  } catch {
    return raw
  }
}

function redact(path: string): string {
  return path.replace(/:([^:@/]+)@/, ':***@')
}

function Chips({ items, onRemove }: { items: string[]; onRemove: (item: string) => void }) {
  if (!items.length) return null
  return (
    <ul className="onto-chips">
      {items.map((item) => (
        <li key={item} className="onto-chip">
          <span className="code">{item}</span>
          <button type="button" aria-label={`Remove ${item}`} onClick={() => onRemove(item)}>
            <X size={14} />
          </button>
        </li>
      ))}
    </ul>
  )
}

export function AiLine({ ai }: { ai: OntoAi | undefined }) {
  if (!ai) return null
  return ai.configured ? (
    <p className="onto-ai">
      <Badge tone="teal" dot>AI on</Badge>
      <span>AI writes the names and meanings, and the data checks every one. It sees column names and
        {ai.samples_per_column ? ` ${ai.samples_per_column} sample values per column` : ' no sample values'}, never whole tables.</span>
    </p>
  ) : (
    <p className="onto-ai">
      <Badge tone="slate" dot>AI off</Badge>
      <span>Names come from the column names and the data. Everything still works; meanings are simpler.</span>
    </p>
  )
}
