import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { CheckCircle2, Loader2, ShieldCheck, TriangleAlert, Wand2, X } from 'lucide-react'
import { API_BASE, api } from '../../api/client'
import type { KgValidateReport } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'

type Step = { text: string; status?: string; kind?: string; type?: string }

/**
 * After build, validation runs quietly. Issues surface as a bottom-left notice
 * the user can open for details / Solve, or dismiss.
 */
export function KgValidatePanel({ oid, refreshKey }: { oid: string; refreshKey?: string | number }) {
  const [data, setData] = useState<KgValidateReport | null>(null)
  const [loading, setLoading] = useState(false)
  const [notice, setNotice] = useState(false)
  const [open, setOpen] = useState(false)
  const [solving, setSolving] = useState(false)
  const [steps, setSteps] = useState<Step[]>([])
  const [doneLine, setDoneLine] = useState<string | null>(null)

  const load = async (signal?: AbortSignal) => {
    setLoading(true)
    try {
      const report = await api.kgValidate(oid, signal)
      if (signal?.aborted) return
      setData(report)
      const hasIssues = !report.summary.ok || (report.issues?.length ?? 0) > 0
      setNotice(hasIssues)
      if (!hasIssues) setOpen(false)
    } catch {
      if (signal?.aborted) return
      // Keep prior report; don't spam the notice on a flaky check.
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }

  useEffect(() => {
    const ctrl = new AbortController()
    setData(null)
    setNotice(false)
    setOpen(false)
    setSteps([])
    setDoneLine(null)
    void load(ctrl.signal)
    return () => ctrl.abort()
    // refreshKey re-runs after Build again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [oid, refreshKey])

  async function solve() {
    setSolving(true)
    setSteps([])
    setDoneLine(null)
    setOpen(true)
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
      await load()
    } catch (e) {
      setSteps((s) => [...s, { text: e instanceof Error ? e.message : 'Could not resolve.', status: 'error' }])
    } finally {
      setSolving(false)
    }
  }

  if (!notice && !open) return null

  const s = data?.summary
  const issueCount = data?.issues?.length ?? 0
  const unresolved = s?.unresolved_references ?? 0

  // Portal to body so the nav rail’s stacking context can’t clip the text.
  return createPortal(
    <div className="kg-notice" role="status" aria-live="polite">
      {!open ? (
        <div className="kg-notice__card">
          <div className="kg-notice__icon" aria-hidden="true">
            {loading ? <Loader2 size={16} className="spin" /> : <TriangleAlert size={16} />}
          </div>
          <div className="kg-notice__body">
            <strong>Graph issues found</strong>
            <p>
              {issueCount ? `${issueCount} issue${issueCount === 1 ? '' : 's'}` : 'Issues'}
              {unresolved ? ` · ${unresolved.toLocaleString()} unresolved refs` : ''}
            </p>
          </div>
          <Button size="sm" variant="primary" onClick={() => setOpen(true)}>Open</Button>
          <button
            type="button"
            className="kg-notice__x"
            aria-label="Dismiss"
            onClick={() => { setNotice(false); setOpen(false) }}
          >
            <X size={15} />
          </button>
        </div>
      ) : (
        <div className="kg-notice__panel" role="dialog" aria-label="Graph validation" aria-modal="true">
          <header className="kg-notice__panel-head">
            <h3><ShieldCheck size={16} aria-hidden="true" /> Graph validation</h3>
            <div className="kg-validate__actions">
              {s ? (
                <Badge tone={s.ok ? 'teal' : 'amber'}>{s.ok ? 'Sound' : 'Issues found'}</Badge>
              ) : null}
              {s && !s.ok ? (
                <Button size="sm" variant="primary" onClick={() => void solve()} disabled={solving}>
                  {solving
                    ? <><Loader2 size={13} className="spin" aria-hidden="true" /> Resolving…</>
                    : <><Wand2 size={13} aria-hidden="true" /> Solve</>}
                </Button>
              ) : null}
              <Button size="sm" variant="secondary" onClick={() => void load()} disabled={solving || loading}>
                Re-check
              </Button>
              <button
                type="button"
                className="kg-notice__x"
                aria-label="Close"
                onClick={() => setOpen(false)}
              >
                <X size={15} />
              </button>
            </div>
          </header>

          {s ? (
            <ul className="kg-validate__stats">
              <li><strong>{Number(s.edges).toLocaleString()}</strong> edges</li>
              <li><strong>{Number(s.edges_sound).toLocaleString()}</strong> sound</li>
              <li><strong>{Number(s.edges_with_orphans ?? 0).toLocaleString()}</strong> with orphans</li>
              <li><strong>{Number(s.unresolved_references ?? 0).toLocaleString()}</strong> unresolved refs</li>
              {s.resolved_references ? (
                <li><strong>{Number(s.resolved_references).toLocaleString()}</strong> resolved</li>
              ) : null}
            </ul>
          ) : null}

          {(solving || steps.length || doneLine) ? (
            <div className="kg-resolve" aria-live="polite">
              <p className="kg-resolve__title">
                {solving
                  ? <Loader2 size={13} className="spin" aria-hidden="true" />
                  : <CheckCircle2 size={13} aria-hidden="true" />}
                {solving ? ' Resolving issues…' : ' Resolution complete'}
              </p>
              <ol className="kg-resolve__steps">
                {steps.map((st, i) => (
                  <li key={i} className={st.status === 'error' ? 'is-error' : 'is-done'}>
                    {st.status !== 'error'
                      ? <CheckCircle2 size={12} aria-hidden="true" />
                      : <TriangleAlert size={12} aria-hidden="true" />}
                    <span>{st.text}</span>
                  </li>
                ))}
              </ol>
              {doneLine ? <p className="kg-resolve__done">{doneLine}</p> : null}
            </div>
          ) : null}

          {data?.issues?.length ? (
            <ul className="kg-notice__issues">
              {data.issues.slice(0, 25).map((i, idx) => {
                const detail = issueText(i)
                return (
                  <li key={`${i.kind}-${idx}`}>
                    <TriangleAlert size={14} aria-hidden="true" />
                    <p>
                      <strong>{i.kind}</strong>
                      {detail ? <span> — {detail}</span> : null}
                    </p>
                  </li>
                )
              })}
            </ul>
          ) : (
            <p className="kg-notice__ok">Every declared edge joins real records.</p>
          )}

          <div className="kg-notice__panel-foot">
            <Button size="sm" variant="secondary" onClick={() => { setOpen(false); setNotice(false) }}>
              Dismiss
            </Button>
          </div>
        </div>
      )}
    </div>,
    document.body,
  )
}

function issueText(i: { detail?: string; message?: string; text?: string }) {
  return i.text || i.detail || i.message || ''
}
