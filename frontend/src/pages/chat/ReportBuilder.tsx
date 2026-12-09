import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { ChevronDown, Download, FileBarChart, FileSpreadsheet, Loader2, Plus, X } from 'lucide-react'
import { API_BASE } from '../../api/client'
import { ReportDashboard, type Matrix } from './ReportCharts'

/**
 * Dynamic report builder: the user says what they want, the engine plans it from
 * the real dataset (KPIs + varied charts + table + insights + SQL) and shows a
 * preview. No predefined reports, no fixed layout.
 */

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

async function getJSON(path: string) {
  const r = await fetch(`${API_BASE}${path}`)
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}
async function postJSON(path: string, body: unknown) {
  const r = await fetch(`${API_BASE}${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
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
  const [error, setError] = useState<string | null>(null)
  const [report, setReport] = useState<Report | null>(null)

  useEffect(() => {
    getJSON(`/reports/suggestions?ontology=${encodeURIComponent(oid)}`)
      .then((r) => {
        setSuggestions(r.suggestions || [])
        if (r.build_error) setError(`Could not build metrics for this dataset: ${r.build_error}`)
      }).catch(() => {})
  }, [oid])

  const generate = async (prompt?: string) => {
    const req = prompt ?? requirement
    if (prompt) setRequirement(prompt)
    setBusy(true); setError(null)
    try {
      const rep = await postJSON('/reports/generate', {
        requirement: req, detail, user_id: 'you', ontology: oid,
      })
      setReport(rep as Report)
    } catch (e) {
      setError(e instanceof Error ? e.message.slice(0, 200) : 'Could not generate the report.')
    } finally { setBusy(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Report builder" onClick={onClose}>
      <motion.div
        className="flex h-[90vh] w-[85vw] max-w-[1400px] flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 text-zinc-50 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        initial={{ opacity: 0, scale: 0.97, y: 10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.22, ease: 'easeOut' }}
      >
        <header className="report-modal__head">
          <div>
            <p className="report-modal__eyebrow">Report</p>
            <h3>{report ? report.title : 'Build a report'}</h3>
          </div>
          <button type="button" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </header>

        {!report ? (
          <div className="report-modal__body report-form">
            <p className="report-modal__intro">Pick a ready-made report below, or describe your own.
              Every report is built live from your dataset — KPIs, modern charts, a table, insights and SQL.</p>

            {busy ? (
              <div className="report-generating">
                <Loader2 size={22} className="spin" aria-hidden="true" />
                <strong>Building your report…</strong>
                <span>Reading the data, running SQL and drawing the charts.</span>
              </div>
            ) : null}

            <div className="field" hidden={busy}>
              <span className="field__label">Suggested reports for this dataset</span>
              <div className="report-suggests">
                {busy ? null : suggestions.map((s) => (
                  <button type="button" key={s.title} className="report-suggest"
                    disabled={busy} onClick={() => void generate(s.prompt)}>
                    <strong>{s.title}</strong>
                    <span>{s.prompt}</span>
                  </button>
                ))}
                {!suggestions.length && !busy && !error ? <p className="report-muted">Reading your dataset…</p> : null}
              </div>
            </div>

            <label className="field" hidden={busy}>
              <span className="field__label">Or describe your own report</span>
              <textarea className="input input--area" rows={3} value={requirement}
                placeholder="e.g. prescriptions by drug and region, adverse events by severity, trial outcomes"
                onChange={(e) => setRequirement(e.target.value)} />
            </label>

            <label className="field" hidden={busy}>
              <span className="field__label">Level of detail</span>
              <select className="input" value={detail} onChange={(e) => setDetail(e.target.value)}>
                {DETAILS.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
              <span className="report-muted">Executive is a short brief. Detailed adds the breakdowns. Comprehensive adds the cross-analysis and the SQL.</span>
            </label>

            {error ? <p className="report-modal__error">{error}</p> : null}
            <div className="report-modal__actions" hidden={busy}>
              <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
              <button type="button" className="btn-primary" disabled={busy || !requirement.trim()}
                onClick={() => void generate()}>
                {busy ? <><Loader2 size={15} className="spin" /> Generating…</> : <>Generate report</>}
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
    <div className="report-modal__body report-preview">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <button type="button" className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-zinc-50" onClick={onNew}><Plus size={14} /> New report</button>
        <span className="flex-1" />
        <button type="button" className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-zinc-50" onClick={() => downloadCsv(report)}>
          <Download size={14} /> CSV
        </button>
        <button type="button" className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-400/40 bg-indigo-500/15 px-3 py-2 text-sm text-indigo-100 disabled:opacity-50" disabled={busyXlsx} onClick={downloadXlsx}>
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
        <section className="report-sec">
          <button type="button" className="report-sql-toggle" onClick={() => setShowSql((v) => !v)}>
            SQL appendix ({report.sql_appendix.length}) <ChevronDown size={14} />
          </button>
          {showSql ? (
            <div className="report-sql">
              {report.sql_appendix.map((s, i) => (
                <div key={i}>
                  <span className="report-muted">{s.for}</span>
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
