import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { ChevronDown, Download, FileBarChart, FileSpreadsheet, Loader2, Plus, X } from 'lucide-react'
import { API_BASE } from '../../api/client'
import { ReportDashboard, type Matrix } from './ReportCharts'
import './report.css'

type Suggestion = { title: string; prompt: string }
type Kpi = { label: string; value: number }
type Section = {
  section_id: string
  heading: string
  kind: 'kpi' | 'chart' | 'table'
  chart?: string
  rows?: Array<{ dim: string; value: number }>
  matrix?: Matrix
  cards?: Kpi[]
  columns?: string[]
}
type Report = {
  id: string
  title: string
  summary: string
  overview?: { objective?: string; dataset?: string; detail?: string; metrics_used?: string[] }
  kpis: Kpi[]
  sections: Section[]
  insights: string[]
  sql_appendix: Array<{ for: string; sql: string }>
}

async function readError(r: Response) {
  const text = await r.text()
  try {
    const j = JSON.parse(text) as { error?: string; detail?: string | { msg?: string } }
    if (typeof j.error === 'string' && j.error.trim()) return j.error
    if (typeof j.detail === 'string' && j.detail.trim()) return j.detail
  } catch { /* plain text */ }
  return text.slice(0, 240) || `Request failed (${r.status})`
}

async function getJSON(path: string) {
  const r = await fetch(`${API_BASE}${path}`)
  if (!r.ok) throw new Error(await readError(r))
  return r.json()
}
async function postJSON(path: string, body: unknown, timeoutMs = 180_000) {
  const ctrl = new AbortController()
  const timer = window.setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const r = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: ctrl.signal,
    })
    if (!r.ok) throw new Error(await readError(r))
    return r.json()
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new Error('Report generation timed out. Metrics may still be preparing — try again in a minute.')
    }
    throw e
  } finally {
    window.clearTimeout(timer)
  }
}

const DETAILS = ['executive summary', 'detailed analytical report', 'comprehensive business report']

export function ReportBuilder({ oid }: { oid: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className="report-fab" onClick={() => setOpen(true)}>
        <FileBarChart size={15} aria-hidden="true" /> Report
      </button>
      {open ? <ReportModal onClose={() => setOpen(false)} oid={oid} /> : null}
    </>
  )
}

function ReportModal({ onClose, oid }: { onClose: () => void; oid: string }) {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([])
  const [requirement, setRequirement] = useState('')
  const [detail, setDetail] = useState(DETAILS[1])
  const [busy, setBusy] = useState(false)
  const [preparing, setPreparing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [report, setReport] = useState<Report | null>(null)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    setError(null)
    setPreparing(true)

    const load = () => {
      getJSON(`/reports/suggestions?ontology=${encodeURIComponent(oid)}`)
        .then((r) => {
          if (cancelled) return
          setSuggestions(r.suggestions || [])
          if (r.preparing) {
            setPreparing(true)
            setError(null)
            timer = window.setTimeout(load, 2500)
            return
          }
          setPreparing(false)
          if (r.build_error) setError(`Could not build metrics for this dataset: ${r.build_error}`)
          else setError(null)
        })
        .catch((e) => {
          if (cancelled) return
          setPreparing(false)
          setError(e instanceof Error ? e.message.slice(0, 200) : 'Could not load report suggestions.')
        })
    }
    load()
    return () => {
      cancelled = true
      if (timer) window.clearTimeout(timer)
    }
  }, [oid])

  const generate = async (prompt?: string) => {
    const req = prompt ?? requirement
    if (prompt) setRequirement(prompt)
    setBusy(true); setError(null)
    try {
      const rep = await postJSON('/reports/generate', {
        requirement: req, detail, user_id: 'you', ontology: oid,
      })
      if (!rep?.sections?.length && !rep?.kpis?.length) {
        setError('Report ran but returned no charts or KPIs. Check that this dataset has metrics, then try a more specific brief.')
      }
      setReport(rep as Report)
    } catch (e) {
      setError(e instanceof Error ? e.message.slice(0, 240) : 'Could not generate the report.')
    } finally { setBusy(false) }
  }

  return (
    <div className="rp-scrim" role="dialog" aria-modal="true" aria-label="Report builder" onClick={onClose}>
      <motion.div
        className="rp-modal"
        onClick={(e) => e.stopPropagation()}
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: 'easeOut' }}
      >
        <div className="rp-modal__accent" aria-hidden="true" />
        <header className="rp-modal__head">
          <div>
            <p className="rp-modal__eyebrow">Strata · Report</p>
            <h3>{report ? report.title : 'Build a report'}</h3>
          </div>
          <button type="button" className="rp-modal__close" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </header>

        {!report ? (
          <div className="rp-modal__body rp-form">
            {busy ? (
              <div className="rp-generating">
                <Loader2 size={20} className="spin" aria-hidden="true" />
                <strong>Building report…</strong>
                <span>Running queries and assembling the layout.</span>
              </div>
            ) : null}

            {preparing && !busy ? (
              <div className="rp-generating">
                <Loader2 size={20} className="spin" aria-hidden="true" />
                <strong>Preparing metrics…</strong>
                <span>Sampling this dataset for charts (large files take a minute). Suggestions appear when ready.</span>
              </div>
            ) : null}

            <div className="rp-field" hidden={busy || preparing}>
              <span className="rp-field__label">Suggested for this dataset</span>
              <div className="rp-suggests">
                {suggestions.map((s) => (
                  <button type="button" key={s.title} className="rp-suggest" disabled={busy} onClick={() => void generate(s.prompt)}>
                    <strong>{s.title}</strong>
                    <span>{s.prompt}</span>
                  </button>
                ))}
                {!suggestions.length && !error ? <p className="rp-muted">Reading your dataset…</p> : null}
              </div>
            </div>

            <label className="rp-field" hidden={busy}>
              <span className="rp-field__label">Or describe your own report</span>
              <textarea
                className="rp-input rp-input--area"
                rows={3}
                value={requirement}
                placeholder="e.g. prescriptions by drug and region, adverse events by severity"
                onChange={(e) => setRequirement(e.target.value)}
                disabled={preparing}
              />
            </label>

            <label className="rp-field" hidden={busy}>
              <span className="rp-field__label">Level of detail</span>
              <select className="rp-input" value={detail} onChange={(e) => setDetail(e.target.value)} disabled={preparing}>
                {DETAILS.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              <span className="rp-muted">Executive is a short brief. Detailed adds breakdowns. Comprehensive adds cross-analysis and SQL.</span>
            </label>

            {error ? <p className="rp-error">{error}</p> : null}
            <div className="rp-actions" hidden={busy}>
              <button type="button" className="rp-btn rp-btn--ghost" onClick={onClose}>Cancel</button>
              <button
                type="button"
                className="rp-btn rp-btn--primary"
                disabled={busy || preparing || !requirement.trim()}
                onClick={() => void generate()}
              >
                {busy ? <><Loader2 size={15} className="spin" /> Generating…</> : preparing ? 'Waiting for metrics…' : 'Generate report'}
              </button>
            </div>
          </div>
        ) : (
          <ReportPreview report={report} onNew={() => setReport(null)} />
        )}
      </motion.div>
    </div>
  )
}

function ReportPreview({ report, onNew }: { report: Report; onNew: () => void }) {
  const [showSql, setShowSql] = useState(false)
  const [busyXlsx, setBusyXlsx] = useState(false)

  const downloadXlsx = async () => {
    setBusyXlsx(true)
    try {
      const res = await fetch(`${API_BASE}/reports/export-xlsx`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ report, charts: [] }),
      })
      if (!res.ok) return
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url; a.download = `${report.title.replace(/\s+/g, '_')}.xlsx`; a.click()
      URL.revokeObjectURL(url)
    } finally { setBusyXlsx(false) }
  }

  return (
    <div className="rp-modal__body rp-preview">
      <div className="rp-toolbar">
        <button type="button" className="rp-btn rp-btn--ghost" onClick={onNew}>
          <Plus size={14} /> New report
        </button>
        <span className="rp-toolbar__spacer" />
        <button type="button" className="rp-btn rp-btn--ghost" onClick={() => downloadCsv(report)}>
          <Download size={14} /> CSV
        </button>
        <button type="button" className="rp-btn rp-btn--primary" disabled={busyXlsx} onClick={() => void downloadXlsx()}>
          {busyXlsx ? <Loader2 size={14} className="spin" /> : <FileSpreadsheet size={14} />} Excel
        </button>
      </div>

      <ReportDashboard
        summary={report.summary}
        overview={report.overview}
        kpis={report.kpis || []}
        sections={report.sections}
        insights={report.insights || []}
      />

      {report.sql_appendix?.length ? (
        <section className="rp-sql">
          <button type="button" className="rp-sql__toggle" onClick={() => setShowSql((v) => !v)}>
            SQL appendix ({report.sql_appendix.length}) <ChevronDown size={14} />
          </button>
          {showSql ? (
            <div className="rp-sql__list">
              {report.sql_appendix.map((s, i) => (
                <div key={i}>
                  <span className="rp-muted">{s.for}</span>
                  <pre><code>{s.sql}</code></pre>
                </div>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  )
}

function downloadCsv(report: Report) {
  const lines: string[] = [`Report,${report.title}`, '']
  lines.push('KPIs'); for (const k of report.kpis || []) lines.push(`${k.label},${k.value}`)
  for (const s of report.sections.filter((x) => x.kind === 'chart')) {
    lines.push('', s.heading, 'dim,value')
    for (const r of s.rows || []) lines.push(`${r.dim},${r.value}`)
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = `${report.title.replace(/\s+/g, '_')}.csv`; a.click()
  URL.revokeObjectURL(url)
}
