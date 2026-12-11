import { useEffect, useMemo, useRef, useState } from 'react'
import { Plus, Trash2, X } from 'lucide-react'
import { Button } from '../../components/Button'
import { TextInput } from '../../components/Field'
import { SourceIcon } from './SourceIcons'

export type DbKind =
  | 'postgres' | 'mysql' | 'mssql' | 'oracle' | 'bigquery'
  | 'databricks' | 'snowflake' | 's3' | 'azure' | 'gcs'

type DbMeta = {
  id: DbKind
  label: string
  blurb: string
}

const SOURCES: DbMeta[] = [
  { id: 'postgres', label: 'PostgreSQL', blurb: 'Host · port · database' },
  { id: 'mysql', label: 'MySQL', blurb: 'Host · port · database' },
  { id: 'mssql', label: 'SQL Server', blurb: 'Host · port · database' },
  { id: 'oracle', label: 'Oracle', blurb: 'Host · service · schema' },
  { id: 'bigquery', label: 'BigQuery', blurb: 'Project · dataset · key' },
  { id: 'databricks', label: 'Databricks', blurb: 'Hostname · HTTP path · catalog' },
  { id: 'snowflake', label: 'Snowflake', blurb: 'Host · database · warehouse' },
  { id: 's3', label: 'AWS S3', blurb: 'Bucket paths · access key' },
  { id: 'azure', label: 'Azure Blobs', blurb: 'az:// paths · connection string' },
  { id: 'gcs', label: 'Google Cloud Storage', blurb: 'gs:// paths · HMAC key' },
]

const DEFAULT_PORT: Partial<Record<DbKind, string>> = {
  postgres: '5432',
  mysql: '3306',
  mssql: '1433',
  oracle: '1521',
  snowflake: '443',
}

type BucketRow = { table: string; path: string }

type FormState = {
  name: string
  host: string
  port: string
  database: string
  schema: string
  service: string
  username: string
  password: string
  projectId: string
  billingProjectId: string
  dataset: string
  serviceAccountJson: string
  httpPath: string
  catalog: string
  warehouse: string
  role: string
  snowAuth: 'keypair' | 'pat'
  privateKey: string
  passphrase: string
  pat: string
  buckets: BucketRow[]
  s3Auth: 'key' | 'public'
  awsKey: string
  awsSecret: string
  awsToken: string
  s3Endpoint: string
  awsRegion: string
  azureAuth: 'connection' | 'principal' | 'public'
  azureConnection: string
  gcsAuth: 'hmac' | 'public'
  hmacKey: string
  hmacSecret: string
}

const emptyForm = (kind: DbKind): FormState => ({
  name: '',
  host: '',
  port: DEFAULT_PORT[kind] ?? '',
  database: '',
  schema: '',
  service: '',
  username: '',
  password: '',
  projectId: '',
  billingProjectId: '',
  dataset: '',
  serviceAccountJson: '',
  httpPath: '',
  catalog: '',
  warehouse: '',
  role: '',
  snowAuth: 'keypair',
  privateKey: '',
  passphrase: '',
  pat: '',
  buckets: [{ table: '', path: '' }],
  s3Auth: 'key',
  awsKey: '',
  awsSecret: '',
  awsToken: '',
  s3Endpoint: '',
  awsRegion: '',
  azureAuth: 'connection',
  azureConnection: '',
  gcsAuth: 'hmac',
  hmacKey: '',
  hmacSecret: '',
})

function encodeAuth(user: string, password: string) {
  if (!user && !password) return ''
  const u = encodeURIComponent(user)
  const p = password ? `:${encodeURIComponent(password)}` : ''
  return `${u}${p}@`
}

function isStorage(kind: DbKind) {
  return kind === 's3' || kind === 'azure' || kind === 'gcs'
}

function buildEntries(kind: DbKind, f: FormState): Array<{ path: string; name: string }> {
  const label = f.name.trim()
  if (isStorage(kind)) {
    return f.buckets
      .filter((b) => b.path.trim())
      .map((b) => ({
        path: b.path.trim(),
        name: b.table.trim() || label || b.path.trim(),
      }))
  }

  if (kind === 'bigquery') {
    const q = new URLSearchParams()
    if (f.billingProjectId.trim()) q.set('billing_project', f.billingProjectId.trim())
    if (f.serviceAccountJson.trim()) q.set('credentials', 'inline')
    const qs = q.toString()
    return [{ path: `bigquery://${f.projectId.trim()}/${f.dataset.trim()}${qs ? `?${qs}` : ''}`, name: label }]
  }

  if (kind === 'databricks') {
    const q = new URLSearchParams()
    if (f.httpPath.trim()) q.set('http_path', f.httpPath.trim())
    if (f.catalog.trim()) q.set('catalog', f.catalog.trim())
    if (f.schema.trim()) q.set('schema', f.schema.trim())
    if (f.pat.trim()) q.set('token', 'inline')
    const qs = q.toString()
    return [{ path: `databricks://${f.host.trim()}${qs ? `?${qs}` : ''}`, name: label }]
  }

  if (kind === 'snowflake') {
    const auth = encodeAuth(f.username.trim(), f.snowAuth === 'pat' ? f.pat : '')
    const host = f.host.trim()
    const port = f.port.trim() ? `:${f.port.trim()}` : ''
    const db = f.database.trim()
    const schema = f.schema.trim()
    const pathPart = schema ? `${db}/${schema}` : db
    const q = new URLSearchParams()
    if (f.warehouse.trim()) q.set('warehouse', f.warehouse.trim())
    if (f.role.trim()) q.set('role', f.role.trim())
    if (f.snowAuth === 'keypair') q.set('auth', 'keypair')
    const qs = q.toString()
    return [{ path: `snowflake://${auth}${host}${port}/${pathPart}${qs ? `?${qs}` : ''}`, name: label }]
  }

  const auth = encodeAuth(f.username.trim(), f.password)
  const host = f.host.trim() || 'localhost'
  const port = f.port.trim() ? `:${f.port.trim()}` : ''
  if (kind === 'postgres') {
    const db = f.database.trim() || 'postgres'
    const schema = f.schema.trim()
    const qs = schema ? `?schema=${encodeURIComponent(schema)}` : ''
    return [{ path: `postgres://${auth}${host}${port}/${db}${qs}`, name: label }]
  }
  if (kind === 'mysql') {
    return [{ path: `mysql://${auth}${host}${port}/${f.database.trim() || 'mysql'}`, name: label }]
  }
  if (kind === 'mssql') {
    return [{ path: `mssql://${auth}${host}${port}/${f.database.trim() || 'master'}`, name: label }]
  }
  const service = f.service.trim() || f.database.trim() || 'ORCL'
  const schema = f.schema.trim()
  const qs = schema ? `?schema=${encodeURIComponent(schema)}` : ''
  return [{ path: `oracle://${auth}${host}${port}/${service}${qs}`, name: label }]
}

function canSubmit(kind: DbKind, f: FormState) {
  if (!f.name.trim()) return false
  if (isStorage(kind)) return f.buckets.some((b) => b.path.trim())
  if (kind === 'bigquery') return Boolean(f.projectId.trim() && f.dataset.trim())
  if (kind === 'databricks') return Boolean(f.host.trim() && f.httpPath.trim())
  if (kind === 'snowflake') return Boolean(f.host.trim() && f.database.trim() && f.username.trim())
  if (kind === 'oracle') return Boolean(f.host.trim() && (f.service.trim() || f.database.trim()))
  return Boolean(f.host.trim() && f.database.trim())
}

/**
 * Warehouse + object-store connectors. Forms open in a popup.
 */
export function DbConnect({
  onAdd,
}: {
  onAdd: (path: string, name: string) => void
}) {
  const [kind, setKind] = useState<DbKind | null>(null)
  const [form, setForm] = useState<FormState>(() => emptyForm('postgres'))
  const dialog = useRef<HTMLDialogElement>(null)
  const meta = useMemo(() => SOURCES.find((s) => s.id === kind) ?? null, [kind])

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (kind && !el.open) el.showModal()
    if (!kind && el.open) el.close()
  }, [kind])

  const pick = (id: DbKind) => {
    setForm(emptyForm(id))
    setKind(id)
  }
  const close = () => setKind(null)
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((prev) => ({ ...prev, [key]: value }))

  const setBucket = (index: number, key: keyof BucketRow, value: string) => {
    setForm((prev) => {
      const buckets = prev.buckets.map((row, i) => (i === index ? { ...row, [key]: value } : row))
      return { ...prev, buckets }
    })
  }
  const addBucket = () => setForm((prev) => ({ ...prev, buckets: [...prev.buckets, { table: '', path: '' }] }))
  const removeBucket = (index: number) => setForm((prev) => ({
    ...prev,
    buckets: prev.buckets.length <= 1 ? [{ table: '', path: '' }] : prev.buckets.filter((_, i) => i !== index),
  }))

  const submit = () => {
    if (!kind || !canSubmit(kind, form)) return
    for (const entry of buildEntries(kind, form)) onAdd(entry.path, entry.name)
    close()
  }

  const pathPlaceholder =
    kind === 's3' ? 's3://bucket/folder/file.parquet'
      : kind === 'azure' ? 'az://container/folder/file.csv'
        : 'gs://bucket/folder/file.parquet'

  return (
    <div className="onto-panel__block ds-pick">
      <h3>Choose your data source</h3>
      <p className="onto-panel__hint">Connect a warehouse or object store. You can still browse files below.</p>
      <div className="ds-grid" role="listbox" aria-label="Data sources">
        {SOURCES.map((s) => (
          <button key={s.id} type="button" role="option" className="ds-tile" onClick={() => pick(s.id)}>
            <span className="ds-tile__mark" aria-hidden="true">
              <SourceIcon kind={s.id} className="ds-tile__icon" />
            </span>
            <span className="ds-tile__text">
              <strong>{s.label}</strong>
              <em>{s.blurb}</em>
            </span>
          </button>
        ))}
      </div>

      <dialog
        ref={dialog}
        className="onto-dialog ds-dialog"
        onClose={close}
        onCancel={(e) => { e.preventDefault(); close() }}
      >
        {kind && meta ? (
          <>
            <header className="ds-dialog__head">
              <div className="ds-form__title">
                <span className="ds-tile__mark" aria-hidden="true">
                  <SourceIcon kind={meta.id} className="ds-tile__icon" />
                </span>
                <div>
                  <em>Connect</em>
                  <strong>{meta.label}</strong>
                </div>
              </div>
              <button type="button" className="ds-dialog__x" aria-label="Close" onClick={close}>
                <X size={16} />
              </button>
            </header>

            <div className="ds-dialog__body">
              <div className="ds-form__section">
                <h4>1. Set data source name</h4>
                <TextInput
                  label="Name"
                  value={form.name}
                  placeholder={`e.g. ${meta.label} prod`}
                  hint="The name to identify your data source in the list."
                  onChange={(e) => set('name', e.target.value)}
                />
              </div>

              {/* ---- Databricks ---- */}
              {kind === 'databricks' ? (
                <>
                  <div className="ds-form__section">
                    <h4>2. Data source configuration</h4>
                    <TextInput label="Server hostname" value={form.host}
                      placeholder="dbc-xxx-yyy.cloud.databricks.com"
                      hint="The Databricks server hostname."
                      onChange={(e) => set('host', e.target.value)} />
                    <TextInput label="HTTP Path" value={form.httpPath}
                      hint="The HTTP Path from the Connection details of your warehouse."
                      onChange={(e) => set('httpPath', e.target.value)} />
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Catalog" value={form.catalog}
                        hint="Catalog to use within your Databricks metastore."
                        onChange={(e) => set('catalog', e.target.value)} />
                      <TextInput label="Schema" value={form.schema}
                        hint="Schema (database) containing your tables."
                        onChange={(e) => set('schema', e.target.value)} />
                    </div>
                  </div>
                  <div className="ds-form__section">
                    <h4>3. User credentials</h4>
                    <TextInput label="Personal Access Token" type="password" value={form.pat}
                      autoComplete="new-password"
                      hint="Your Databricks Personal Access Token (PAT)."
                      onChange={(e) => set('pat', e.target.value)} />
                  </div>
                </>
              ) : null}

              {/* ---- Snowflake ---- */}
              {kind === 'snowflake' ? (
                <>
                  <div className="ds-form__section">
                    <h4>2. Data source configuration</h4>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Host" value={form.host}
                        placeholder="xy12345.us-east-1.snowflakecomputing.com"
                        hint="Your Snowflake account hostname."
                        onChange={(e) => set('host', e.target.value)} />
                      <TextInput label="Port" value={form.port}
                        hint="Network port used to connect to the server."
                        onChange={(e) => set('port', e.target.value)} />
                    </div>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Database" value={form.database}
                        hint="Database on the server. Quote if case-sensitive."
                        onChange={(e) => set('database', e.target.value)} />
                      <TextInput label="Schema" value={form.schema}
                        hint="Schema that contains your tables."
                        onChange={(e) => set('schema', e.target.value)} />
                    </div>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Warehouse (optional)" value={form.warehouse}
                        hint="Virtual warehouse that will execute queries."
                        onChange={(e) => set('warehouse', e.target.value)} />
                      <TextInput label="Role (optional)" value={form.role}
                        hint="Snowflake role that defines access privileges."
                        onChange={(e) => set('role', e.target.value)} />
                    </div>
                  </div>
                  <div className="ds-form__section">
                    <h4>3. User credentials</h4>
                    <div className="ds-radio" role="radiogroup" aria-label="Authentication type">
                      <label className={form.snowAuth === 'keypair' ? 'is-on' : ''}>
                        <input type="radio" name="snow-auth" checked={form.snowAuth === 'keypair'}
                          onChange={() => set('snowAuth', 'keypair')} />
                        Key-pair authentication
                      </label>
                      <label className={form.snowAuth === 'pat' ? 'is-on' : ''}>
                        <input type="radio" name="snow-auth" checked={form.snowAuth === 'pat'}
                          onChange={() => set('snowAuth', 'pat')} />
                        Programmatic Access Token
                      </label>
                    </div>
                    <TextInput label="Username" value={form.username} autoComplete="off"
                      hint="Database account used to establish the connection."
                      onChange={(e) => set('username', e.target.value)} />
                    {form.snowAuth === 'keypair' ? (
                      <>
                        <label className="field">
                          <span className="field__label">Private Key</span>
                          <textarea className="input input--area" rows={4} value={form.privateKey}
                            placeholder="-----BEGIN PRIVATE KEY-----"
                            onChange={(e) => set('privateKey', e.target.value)} />
                          <span className="field__hint">Full content of the private key file for this user.</span>
                        </label>
                        <TextInput label="Private Key Passphrase (optional)" type="password"
                          value={form.passphrase} autoComplete="new-password"
                          hint="Passphrase to decrypt the private key."
                          onChange={(e) => set('passphrase', e.target.value)} />
                      </>
                    ) : (
                      <TextInput label="Programmatic Access Token" type="password" value={form.pat}
                        autoComplete="new-password"
                        hint="Snowflake programmatic access token."
                        onChange={(e) => set('pat', e.target.value)} />
                    )}
                  </div>
                </>
              ) : null}

              {/* ---- Object stores: S3 / Azure / GCS ---- */}
              {isStorage(kind) ? (
                <>
                  <div className="ds-form__section">
                    <h4>2. Bucket paths</h4>
                    <p className="onto-panel__hint">
                      Enter one or more paths (e.g. {pathPlaceholder}). Give each a temporary table name.
                    </p>
                    <div className="ds-buckets">
                      {form.buckets.map((row, i) => (
                        <div key={i} className="ds-bucket-row">
                          <TextInput label="Temporary table name" value={row.table}
                            placeholder="e.g. Products"
                            onChange={(e) => setBucket(i, 'table', e.target.value)} />
                          <TextInput label="Bucket path" value={row.path}
                            placeholder={pathPlaceholder}
                            onChange={(e) => setBucket(i, 'path', e.target.value)} />
                          <button type="button" className="ds-bucket-del" aria-label="Remove path"
                            onClick={() => removeBucket(i)}>
                            <Trash2 size={14} />
                          </button>
                        </div>
                      ))}
                      <Button variant="secondary" icon={<Plus size={14} />} onClick={addBucket}>Add</Button>
                    </div>
                  </div>

                  {kind === 's3' ? (
                    <div className="ds-form__section">
                      <h4>3. Credentials</h4>
                      <div className="ds-radio" role="radiogroup" aria-label="S3 authentication">
                        <label className={form.s3Auth === 'key' ? 'is-on' : ''}>
                          <input type="radio" name="s3-auth" checked={form.s3Auth === 'key'}
                            onChange={() => set('s3Auth', 'key')} />
                          AWS access key
                        </label>
                        <label className={form.s3Auth === 'public' ? 'is-on' : ''}>
                          <input type="radio" name="s3-auth" checked={form.s3Auth === 'public'}
                            onChange={() => set('s3Auth', 'public')} />
                          Public
                        </label>
                      </div>
                      {form.s3Auth === 'key' ? (
                        <>
                          <TextInput label="AWS Key" value={form.awsKey}
                            hint="AWS S3 Access key ID."
                            onChange={(e) => set('awsKey', e.target.value)} />
                          <TextInput label="AWS Secret" type="password" value={form.awsSecret}
                            autoComplete="new-password"
                            hint="Secret access key for that access key ID."
                            onChange={(e) => set('awsSecret', e.target.value)} />
                          <TextInput label="AWS Session Token (optional)" type="password" value={form.awsToken}
                            autoComplete="new-password"
                            hint="Session token if using temporary credentials."
                            onChange={(e) => set('awsToken', e.target.value)} />
                          <div className="onto-fields onto-fields--2">
                            <TextInput label="S3 Endpoint (optional)" value={form.s3Endpoint}
                              hint="Custom S3 endpoint URL if required."
                              onChange={(e) => set('s3Endpoint', e.target.value)} />
                            <TextInput label="AWS Region" value={form.awsRegion}
                              placeholder="us-east-1"
                              hint="Region where the bucket lives."
                              onChange={(e) => set('awsRegion', e.target.value)} />
                          </div>
                        </>
                      ) : null}
                    </div>
                  ) : null}

                  {kind === 'azure' ? (
                    <div className="ds-form__section">
                      <h4>3. Credentials</h4>
                      <div className="ds-radio" role="radiogroup" aria-label="Azure authentication">
                        <label className={form.azureAuth === 'connection' ? 'is-on' : ''}>
                          <input type="radio" name="az-auth" checked={form.azureAuth === 'connection'}
                            onChange={() => set('azureAuth', 'connection')} />
                          Azure connection string
                        </label>
                        <label className={form.azureAuth === 'principal' ? 'is-on' : ''}>
                          <input type="radio" name="az-auth" checked={form.azureAuth === 'principal'}
                            onChange={() => set('azureAuth', 'principal')} />
                          Azure service principal
                        </label>
                        <label className={form.azureAuth === 'public' ? 'is-on' : ''}>
                          <input type="radio" name="az-auth" checked={form.azureAuth === 'public'}
                            onChange={() => set('azureAuth', 'public')} />
                          Public
                        </label>
                      </div>
                      {form.azureAuth === 'connection' ? (
                        <TextInput label="Connection string" type="password" value={form.azureConnection}
                          autoComplete="new-password"
                          hint="Storage account connection string (account name + access key)."
                          onChange={(e) => set('azureConnection', e.target.value)} />
                      ) : null}
                      {form.azureAuth === 'principal' ? (
                        <div className="onto-fields onto-fields--2">
                          <TextInput label="Tenant ID" value={form.username}
                            onChange={(e) => set('username', e.target.value)} />
                          <TextInput label="Client ID" value={form.projectId}
                            onChange={(e) => set('projectId', e.target.value)} />
                          <TextInput label="Client secret" type="password" value={form.password}
                            autoComplete="new-password"
                            onChange={(e) => set('password', e.target.value)} />
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {kind === 'gcs' ? (
                    <div className="ds-form__section">
                      <h4>3. Credentials</h4>
                      <div className="ds-radio" role="radiogroup" aria-label="GCS authentication">
                        <label className={form.gcsAuth === 'hmac' ? 'is-on' : ''}>
                          <input type="radio" name="gcs-auth" checked={form.gcsAuth === 'hmac'}
                            onChange={() => set('gcsAuth', 'hmac')} />
                          GCS HMAC key
                        </label>
                        <label className={form.gcsAuth === 'public' ? 'is-on' : ''}>
                          <input type="radio" name="gcs-auth" checked={form.gcsAuth === 'public'}
                            onChange={() => set('gcsAuth', 'public')} />
                          Public
                        </label>
                      </div>
                      {form.gcsAuth === 'hmac' ? (
                        <>
                          <TextInput label="HMAC Access Key" value={form.hmacKey}
                            hint="GCP HMAC service account access key."
                            onChange={(e) => set('hmacKey', e.target.value)} />
                          <TextInput label="HMAC Secret" type="password" value={form.hmacSecret}
                            autoComplete="new-password"
                            hint="GCP HMAC service account secret."
                            onChange={(e) => set('hmacSecret', e.target.value)} />
                        </>
                      ) : null}
                    </div>
                  ) : null}
                </>
              ) : null}

              {/* ---- Original SQL / BigQuery kinds ---- */}
              {kind === 'bigquery' ? (
                <>
                  <div className="ds-form__section">
                    <h4>2. Data source configuration</h4>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Project ID" value={form.projectId}
                        hint="Google Cloud project that owns the dataset."
                        onChange={(e) => set('projectId', e.target.value)} />
                      <TextInput label="Billing project ID (optional)" value={form.billingProjectId}
                        hint="Project billed for query compute, if different."
                        onChange={(e) => set('billingProjectId', e.target.value)} />
                    </div>
                    <TextInput label="Dataset name" value={form.dataset}
                      hint="BigQuery dataset that contains your tables."
                      onChange={(e) => set('dataset', e.target.value)} />
                  </div>
                  <div className="ds-form__section">
                    <h4>3. User credentials</h4>
                    <label className="field">
                      <span className="field__label">Service Account Key JSON</span>
                      <textarea className="input input--area" rows={5} value={form.serviceAccountJson}
                        placeholder='{ "type": "service_account", ... }'
                        onChange={(e) => set('serviceAccountJson', e.target.value)} />
                      <span className="field__hint">Paste the service account key used to authenticate.</span>
                    </label>
                  </div>
                </>
              ) : null}

              {(kind === 'postgres' || kind === 'mysql' || kind === 'mssql' || kind === 'oracle') ? (
                <>
                  <div className="ds-form__section">
                    <h4>2. Data source configuration</h4>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Host" value={form.host}
                        placeholder="db.example.com or 1.2.3.4"
                        hint="Your database server's hostname or IP address."
                        onChange={(e) => set('host', e.target.value)} />
                      <TextInput label="Port" value={form.port}
                        hint="Network port used to connect to the server."
                        onChange={(e) => set('port', e.target.value)} />
                    </div>
                    {kind === 'oracle' ? (
                      <div className="onto-fields onto-fields--2">
                        <TextInput label="Service" value={form.service}
                          hint="Oracle service name for this database instance."
                          onChange={(e) => set('service', e.target.value)} />
                        <TextInput label="Schema" value={form.schema}
                          hint="Schema that contains your tables."
                          onChange={(e) => set('schema', e.target.value)} />
                      </div>
                    ) : (
                      <div className="onto-fields onto-fields--2">
                        <TextInput label="Database" value={form.database}
                          hint="The specific database you want to connect to."
                          onChange={(e) => set('database', e.target.value)} />
                        {kind === 'postgres' ? (
                          <TextInput label="Schema" value={form.schema}
                            hint="Schema that contains your tables (optional)."
                            onChange={(e) => set('schema', e.target.value)} />
                        ) : <span />}
                      </div>
                    )}
                  </div>
                  <div className="ds-form__section">
                    <h4>3. User credentials</h4>
                    <div className="onto-fields onto-fields--2">
                      <TextInput label="Username" value={form.username} autoComplete="off"
                        hint="Database account used to establish the connection."
                        onChange={(e) => set('username', e.target.value)} />
                      <TextInput label="Password" type="password" value={form.password}
                        autoComplete="new-password"
                        hint="Password for that database username."
                        onChange={(e) => set('password', e.target.value)} />
                    </div>
                  </div>
                </>
              ) : null}
            </div>

            <footer className="ds-dialog__actions">
              <Button variant="secondary" onClick={close}>Cancel</Button>
              <Button variant="primary" onClick={submit} disabled={!canSubmit(kind, form)}>
                Add connection
              </Button>
            </footer>
          </>
        ) : null}
      </dialog>
    </div>
  )
}
