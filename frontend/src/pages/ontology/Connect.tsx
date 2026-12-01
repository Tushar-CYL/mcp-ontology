import { useEffect, useState } from 'react'
import { Database, FileText, Plus, Sparkles, X } from 'lucide-react'
import { api, describeError } from '../../api/client'
import type { EoJob, KnowledgeRepository, OntoAi } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Callout } from '../../components/Callout'
import { Card } from '../../components/Card'
import { TextInput } from '../../components/Field'
import { useSource } from '../../context/SourceContext'
import { JobLog } from './shared'

/**
 * Screen 1: connect. Pick data that is already connected or point at a new
 * file / folder / database, optionally add the metadata the client already
 * has (Power BI model, dbt file, data dictionary), and build.
 */
export function Connect({ ai, onBuilt }: { ai: OntoAi | undefined; onBuilt: (oid: string) => void }) {
  const { sources, refresh } = useSource()
  const [name, setName] = useState('')
  const [domain, setDomain] = useState('')
  const [repository, setRepository] = useState('')
  const [glossary, setGlossary] = useState('')
  const [repos, setRepos] = useState<KnowledgeRepository[]>([])
  useEffect(() => {
    let on = true
    api.knowledgeRepositories().then((r) => { if (on) setRepos(r.repositories) }).catch(() => {})
    return () => { on = false }
  }, [])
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
  const nothing = !picked.length && !paths.length && !metadata.length
  const build = async () => {
    setError(null)
    setStarting(true)
    try {
      const out = await api.ontoBuild({
        name: name.trim() || 'My ontology', sources: picked,
        paths: paths.map(({ path, name: source }) => ({ path, name: source })),
        metadata, domain: domain.trim(), mode: 'data', repository: repository || undefined, customer_glossary: glossary.trim() || undefined,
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
        subtitle="Profiling every column, finding the business things, proving the links, then writing plain meanings and checking each one against the data.">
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
          <label className="field">
            <span className="field__label">Start from an industry foundation (optional)</span>
            <select className="input" value={repository} onChange={(e) => setRepository(e.target.value)}>
              <option value="">None — build from the data alone</option>
              {repos.map((r) => (
                <option key={r.name} value={r.name}>
                  {r.domain} · {r.subdomain} ({r.concepts} concepts)
                </option>
              ))}
            </select>
            <span className="field__hint">A thing the foundation recognises gets the approved industry
              definition, marked as standard knowledge rather than an AI guess.</span>
          </label>
          <label className="field">
            <span className="field__label">Your business glossary (optional)</span>
            <textarea className="input input--area" rows={4} value={glossary}
              placeholder={"One term per line, e.g.\nFormula (recipe): Our master recipe, locked after sign-off.\nSupplier | vendor | An approved partner on our qualified list."}
              onChange={(e) => setGlossary(e.target.value)} />
            <span className="field__hint">Your own definitions win over the industry standard, marked
              as &ldquo;Your documents&rdquo;. A person&rsquo;s later edit still wins over everything.</span>
          </label>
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
