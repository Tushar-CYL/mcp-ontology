import { useEffect, useRef, useState } from 'react'
import { cx } from '../../utils/cx'
import { Database, FileText, Plus, Sparkles, Upload, X } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { EoJob, IndustryProcessActivity, KnowledgeRepository } from '../../api/types'
import { Button } from '../../components/Button'
import { Callout } from '../../components/Callout'
import { TextInput } from '../../components/Field'
import { useSource } from '../../context/SourceContext'
import { DbConnect } from './DbConnect'
import { JobLog } from './shared'

const TEMPLATES = [
  { id: '', title: 'None', blurb: 'Build from this data alone. Domain and Process stay empty.' },
  { id: 'cpg', title: 'CPG / FMCG', blurb: 'From consumer insight to loyalty. Eight stages.' },
  { id: 'pharma', title: 'Pharma / Life Sciences', blurb: 'From discovery to post-market. Nine stages.' },
  { id: 'retail', title: 'Retail', blurb: 'From customer understanding to loyalty. Eight stages.' },
]

const UPLOAD_ACCEPT = [
  '.db', '.sqlite', '.sqlite3', '.duckdb',
  '.csv', '.tsv', '.txt', '.parquet', '.pq',
  '.json', '.ndjson', '.xlsx', '.xls',
  '.accdb', '.mdb',
  '.nt', '.nq', '.ttl', '.rdf', '.jsonld', '.trig',
].join(',')

/**
 * Screen 1: connect. Pick data that is already connected or point at a new
 * file / folder / database, optionally add the metadata the client already
 * has (Power BI model, dbt file, data dictionary), pick domain + process, and build.
 */
export function Connect({ onBuilt }: { onBuilt: (oid: string) => void }) {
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
  const [metadata, setMetadata] = useState<string[]>([])
  const [metaDraft, setMetaDraft] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [uploading, setUploading] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  const toggle = (id: string) =>
    setPicked((now) => (now.includes(id) ? now.filter((x) => x !== id) : [...now, id]))
  const pushPath = (path: string, name?: string) => {
    if (!path || paths.some((item) => item.path === path)) return
    const shown = name ? `${name} · ${redact(path)}` : redact(path)
    setPaths((prev) => [...prev, { path, name: name || undefined, shown }])
  }
  const addPath = () => {
    const raw = pathDraft.trim().replace(/^"|"$/g, '')
    if (!raw) return
    pushPath(raw)
    setPathDraft('')
  }
  const uploadFiles = async (list: FileList | null) => {
    if (!list?.length) return
    setUploading(true)
    setError(null)
    const MAX_UPLOAD_BYTES = 512 * 1024 * 1024
    try {
      const next = [...paths]
      for (const file of Array.from(list)) {
        if (file.size > MAX_UPLOAD_BYTES) {
          const gb = (file.size / (1024 ** 3)).toFixed(1)
          setError(
            `“${file.name}” is ${gb} GB. Browse would copy the whole file — paste its full path in the box instead (e.g. D:\\data\\${file.name}) so Strata opens it in place.`,
          )
          continue
        }
        const saved = await api.uploadSource(file)
        if (next.some((item) => item.path === saved.path)) continue
        const shownName = saved.name || file.name
        next.push({
          path: saved.path,
          name: saved.name || undefined,
          shown: `${shownName} · uploaded`,
        })
      }
      setPaths(next)
    } catch (e) {
      setError(describeError(e).message)
    } finally {
      setUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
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
      <div className="onto-connect">
        <section className="onto-panel">
          <header className="onto-panel__head">
            <em>Step</em>
            <h2>Building your ontology</h2>
            <p>Profiling columns, finding business things, proving links, then writing meanings.</p>
          </header>
          <JobLog jobId={jobId} onFinished={finished} />
        </section>
      </div>
    )
  }

  return (
    <div className="onto-connect">
      <section className="onto-panel">
        <header className="onto-panel__head">
          <em>1 · Data</em>
          <h2>Your data</h2>
          <p>
            Pick connected sources, browse smaller files (CSV, Excel, JSON, Parquet, SQLite…),
            or paste a path / DB URL for large databases so Strata opens them in place.
          </p>
        </header>

        {sources.length ? (
          <div className="onto-sources" role="group" aria-label="Connected sources">
            {sources.map((s) => (
              <label key={s.id} className={cx('onto-source', picked.includes(s.id) && 'is-picked')}>
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                <span className="onto-source__icon" aria-hidden="true"><Database size={16} /></span>
                <span className="onto-source__body">
                  <span className="onto-source__name">{s.name || s.id}</span>
                  <span className="onto-source__meta">{s.tables} tables</span>
                </span>
              </label>
            ))}
          </div>
        ) : (
          <p className="onto-panel__empty">Nothing connected yet. Browse a file or add a path below.</p>
        )}

        <DbConnect onAdd={(path, name) => pushPath(path, name)} />

        <div className="onto-panel__block">
          <h3>Or add a file / path</h3>
          <div className="onto-add">
            <input
              ref={fileInput}
              type="file"
              hidden
              multiple
              accept={UPLOAD_ACCEPT}
              onChange={(e) => { void uploadFiles(e.target.files) }}
            />
            <Button
              icon={<Upload size={15} />}
              onClick={() => fileInput.current?.click()}
              loading={uploading}
              disabled={uploading || Boolean(jobId)}
            >
              Browse files
            </Button>
            <TextInput label="Or paste a file, folder or database URL" value={pathDraft}
              placeholder="D:\data\shop.db   or   postgres://host/db"
              onChange={(e) => setPathDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') addPath() }} />
            <Button icon={<Plus size={15} />} onClick={addPath} disabled={!pathDraft.trim() || uploading}>Add</Button>
          </div>
          <Chips items={paths.map((item) => item.shown)} onRemove={(shown) => setPaths(paths.filter((item) => item.shown !== shown))} />
        </div>
      </section>

      <section className="onto-panel">
        <header className="onto-panel__head">
          <em>2 · Metadata</em>
          <h2>Metadata you already have</h2>
          <p>
            Optional. Power BI / Fabric (.bim), dbt schema.yml, Ossie, Strata Model (.json),
            or a data dictionary. Descriptions here win over the AI.
          </p>
        </header>
        <div className="onto-add">
          <TextInput label="Metadata file" value={metaDraft}
            placeholder="D:\models\model.bim   or   D:\dbt\models\schema.yml"
            onChange={(e) => setMetaDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') addMeta() }} />
          <Button icon={<FileText size={15} />} onClick={addMeta} disabled={!metaDraft.trim()}>Add</Button>
        </div>
        <Chips items={metadata} onRemove={(p) => setMetadata(metadata.filter((x) => x !== p))} />
      </section>

      <section className="onto-panel">
        <header className="onto-panel__head">
          <em>3 · Name & foundation</em>
          <h2>Name it</h2>
          <p>Give the ontology a name, optionally set the domain, and pick an industry foundation.</p>
        </header>

        <div className="onto-fields onto-fields--2">
          <TextInput label="Ontology name" value={name} placeholder="e.g. Plant sensors"
            onChange={(e) => setName(e.target.value)} />
          <TextInput label="What is this data about? (optional)" value={domain}
            placeholder="e.g. hospital visits, factory IoT, retail orders"
            hint="A few words help the AI choose the right business names."
            onChange={(e) => setDomain(e.target.value)} />
        </div>

        <div className="onto-panel__block">
          <h3>Industry foundation</h3>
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
          <p className="onto-panel__hint">Domain and Process follow this value chain. None leaves both empty.</p>
        </div>

        {repository ? (
          <div className="onto-panel__block onto-process">
            <h3>Process for this industry</h3>
            <p className="onto-panel__hint">
              Data builds first. Then this process remaps meanings to how you work.
              Edit stage names or reorder before build.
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
              <p className="onto-panel__empty">Loading process stages…</p>
            )}
            <label className="field">
              <span className="field__label">Your process notes (optional)</span>
              <textarea className="input input--area" rows={4} value={processNotes}
                placeholder={"One activity per line, e.g.\n1. Formula lock: R&D signs off before pilot."}
                onChange={(e) => setProcessNotes(e.target.value)} />
            </label>
            <div className="onto-add">
              <TextInput label="Process file path (optional)" value={processDraft}
                placeholder="D:\sops\rd_process.md"
                onChange={(e) => setProcessDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') addProcessPath() }} />
              <Button icon={<FileText size={15} />} onClick={addProcessPath}
                disabled={!processDraft.trim()}>Add file</Button>
            </div>
            <Chips items={processPaths} onRemove={(p) =>
              setProcessPaths(processPaths.filter((x) => x !== p))} />
          </div>
        ) : null}

        <div className="onto-panel__block">
          <h3>Glossary & query history</h3>
          <label className="field">
            <span className="field__label">Your business glossary (optional)</span>
            <textarea className="input input--area" rows={4} value={glossary}
              placeholder={"One term per line, e.g.\nFormula (recipe): Our master recipe, locked after sign-off."}
              onChange={(e) => setGlossary(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">Query history (optional)</span>
            <textarea className="input input--area" rows={3} value={queryHistory}
              placeholder={"SELECT ... FROM orders o JOIN customers c ON o.customer_id = c.id;"}
              onChange={(e) => setQueryHistory(e.target.value)} />
          </label>
          <div className="onto-add">
            <TextInput label="Query history file path" value={queryHistoryDraft}
              placeholder="D:\logs\snowflake_history.sql"
              onChange={(e) => setQueryHistoryDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') addQueryHistoryPath() }} />
            <Button icon={<FileText size={15} />} onClick={addQueryHistoryPath}
              disabled={!queryHistoryDraft.trim()}>Add file</Button>
          </div>
          <Chips items={queryHistoryPaths} onRemove={(p) =>
            setQueryHistoryPaths(queryHistoryPaths.filter((x) => x !== p))} />
        </div>

        {error ? <Callout tone="danger" title="Could not build">{error}</Callout> : null}
        <div className="onto-actions">
          <Button variant="primary" icon={<Sparkles size={16} />} onClick={build}
            loading={starting} disabled={nothing}>Build ontology</Button>
        </div>
      </section>
    </div>
  )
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

