import { useState } from 'react'
import { CheckCircle2, Loader2, ShieldCheck, TriangleAlert, Wand2 } from 'lucide-react'
import { API_BASE, api } from '../../api/client'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { useAsync } from '../../hooks/useAsync'

type Step = { text: string; status?: string; kind?: string; type?: string }

/** Schema-vs-record knowledge graph validation report, with a one-click,
 *  governed Solve pass that streams each fix live. */
export function KgValidatePanel({ oid }: { oid: string }) {
  const report = useAsync((signal) => api.kgValidate(oid, signal), [oid])
  const [solving, setSolving] = useState(false)
  const [steps, setSteps] = useState<Step[]>([])
  const [doneLine, setDoneLine] = useState<string | null>(null)

  async function solve() {
    setSolving(true); setSteps([]); setDoneLine(null)
    try {
      const res = await fetch(`${API_BASE}/kg/${encodeURIComponent(oid)}/resolve`, { method: 'POST' })
      if (!res.body) throw new Error('No response stream')
      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop() ?? ''
        for (const p of parts) {
          const line = p.split('\n').find((l) => l.startsWith('data:'))
          if (!line) continue
          const ev = JSON.parse(line.slice(5).trim()) as Step
          if (ev.type === 'done') setDoneLine(ev.text || null)
          else if (ev.text) setSteps((s) => [...s, ev])
        }
      }
      await report.reload()
    } catch (e) {
      setSteps((s) => [...s, { text: e instanceof Error ? e.message : 'Could not resolve.', status: 'error' }])
    } finally {
      setSolving(false)
    }
  }

  if (report.initialLoading) return <LoadingState label="Validating knowledge graph" />
  if (report.error) return <ErrorState error={report.error} onRetry={report.reload} />
  const data = report.data
  if (!data) return null
  const s = data.summary

  return (
    <section className="kg-validate" aria-label="Knowledge graph validation">
      <header className="kg-validate__head">
        <div>
          <h3><ShieldCheck size={16} aria-hidden="true" /> Graph validation</h3>
          <p className="muted">Schema-level links vs records that actually join. Orphans and duplicate identity are surfaced here.</p>
        </div>
        <div className="found__card-actions">
          <Badge tone={s.ok ? 'teal' : 'amber'}>{s.ok ? 'Sound' : 'Issues found'}</Badge>
          {!s.ok ? (
            <Button size="sm" variant="primary" onClick={solve} disabled={solving}>
              {solving ? <><Loader2 size={13} className="spin" aria-hidden="true" /> Resolving…</>
                : <><Wand2 size={13} aria-hidden="true" /> Solve</>}
            </Button>
          ) : null}
          <Button size="sm" variant="secondary" onClick={report.reload} disabled={solving}>Re-check</Button>
        </div>
      </header>
      <ul className="kg-validate__stats">
        <li><strong>{s.edges}</strong> edges</li>
        <li><strong>{s.edges_sound}</strong> sound</li>
        <li><strong>{s.edges_with_orphans ?? 0}</strong> with orphans</li>
        <li><strong>{s.unresolved_references ?? 0}</strong> unresolved refs</li>
        {s.resolved_references ? <li><strong>{s.resolved_references}</strong> resolved</li> : null}
      </ul>

      {(solving || steps.length || doneLine) ? (
        <div className="kg-resolve" aria-live="polite">
          <p className="kg-resolve__title">
            {solving ? <Loader2 size={13} className="spin" aria-hidden="true" /> : <CheckCircle2 size={13} aria-hidden="true" />}
            {solving ? ' Resolving issues…' : ' Resolution complete'}
          </p>
          <ol className="kg-resolve__steps">
            {steps.map((st, i) => (
              <li key={i} className={st.status === 'error' ? 'is-error' : 'is-done'}>
                {st.status !== 'error' ? <CheckCircle2 size={12} aria-hidden="true" /> : <TriangleAlert size={12} aria-hidden="true" />}
                <span>{st.text}</span>
              </li>
            ))}
          </ol>
          {doneLine ? <p className="kg-resolve__done">{doneLine}</p> : null}
        </div>
      ) : null}

      {data.issues?.length ? (
        <ul className="accel-errors">
          {data.issues.slice(0, 25).map((i, idx) => (
            <li key={`${i.kind}-${idx}`}>
              <TriangleAlert size={13} aria-hidden="true" /> <strong>{i.kind}</strong>
              {i.detail || i.message ? ` — ${i.detail || i.message}` : ''}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">Every declared edge joins real records.</p>
      )}
    </section>
  )
}
