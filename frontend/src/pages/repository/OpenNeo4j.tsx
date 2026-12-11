import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { API_BASE, api, describeError } from '../../api/client'
import type { Neo4jOpenResult } from '../../api/types'
import { Button } from '../../components/Button'
import { formatCount } from '../../utils/onto'

type Phase = 'loading' | 'done' | 'error'

/**
 * One click: push ontology + knowledge graph into Neo4j, open Browser with a
 * connected subgraph, and offer Bloom for the detailed scene view.
 * No credential form — server uses env or auto local Neo4j.
 */
export function OpenNeo4j({
  ontologyId,
  ontologyName,
  version,
  onClose,
}: {
  ontologyId: string
  ontologyName: string
  version: number
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [phase, setPhase] = useState<Phase>('loading')
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Neo4jOpenResult | null>(null)

  useEffect(() => {
    const el = dialog.current
    if (el && !el.open) el.showModal()
  }, [])

  useEffect(() => {
    let alive = true
    const ac = new AbortController()

    ;(async () => {
      try {
        const out = await api.neo4jOpen({ ontology_id: ontologyId, version }, ac.signal)
        if (!alive) return
        if (!out.pushed) {
          setError(out.hint || 'Could not load the graph into Neo4j.')
          setPhase('error')
          return
        }
        setResult(out)
        if (out.browser_url) window.open(out.browser_url, 'strata-neo4j')
        // Only open Bloom when the server confirmed a real Bloom UI (not Community 404).
        if (out.bloom_url) {
          try { window.open(out.bloom_url, 'strata-neo4j-bloom') } catch { /* popup blocked */ }
        }
        setPhase('done')
      } catch (e) {
        if (!alive) return
        const err = e as { name?: string; type?: string }
        if (err?.name === 'AbortError' || err?.type === 'AbortError') return
        setError(describeError(e).message)
        setPhase('error')
      }
    })()

    return () => {
      alive = false
      ac.abort()
    }
  }, [ontologyId, version])

  return (
    <dialog
      ref={dialog}
      className="onto-dialog neo-dialog"
      onClose={onClose}
      onCancel={(e) => { e.preventDefault(); onClose() }}
    >
      <header className="neo-dialog__head">
        <div>
          <em>Neo4j</em>
          <strong>{ontologyName}</strong>
        </div>
        <button type="button" className="neo-dialog__x" aria-label="Close" onClick={onClose}>
          <X size={16} />
        </button>
      </header>

      {phase === 'loading' ? (
        <p className="neo-dialog__lead">
          Loading ontology + knowledge graph into Neo4j…
        </p>
      ) : null}

      {error ? <p className="neo-dialog__error" role="alert">{error}</p> : null}

      {phase === 'done' && result ? (
        <div className="neo-dialog__done">
          <p>{result.hint}</p>
          <p className="neo-dialog__muted">
            <strong>{formatCount(result.nodes)}</strong> nodes ·{' '}
            <strong>{formatCount(result.relationships)}</strong> relationships
            {result.truncated ? ' (capped)' : ''}.
          </p>
          {result.explore ? (
            <p className="neo-dialog__muted">
              Graph query (nodes + links):<br /><code>{result.explore}</code>
            </p>
          ) : null}
          <div className="neo-dialog__bloom">
            <strong>Bloom (same ontology knowledge graph)</strong>
            <ol>
              <li>Download the Strata Bloom perspective for this ontology.</li>
              <li>
                Open <em>Bloom | Neo4j Aura</em> (or Neo4j Desktop Bloom) on a database that
                has this data
                {result.bolt_uri ? <> (Bolt: <code>{result.bolt_uri}</code>)</> : null}.
              </li>
              <li>Perspectives → Import Perspective → choose the downloaded file.</li>
              <li>
                Search{' '}
                <code>{result.bloom_search || `strata_ref:${result.ref}`}</code>
                {' '}or run the template “show strata ontology graph”.
              </li>
            </ol>
            <p className="neo-dialog__muted">
              Aura Bloom only shows data that lives in Aura. For local Docker data, connect
              Neo4j Desktop Bloom to that Bolt URI, or set <code>STRATA_NEO4J_URI</code> to
              your Aura instance and Open again so Strata pushes there first.
            </p>
          </div>
          <div className="onto-dialog__actions">
            <Button
              type="button"
              variant="ghost"
              onClick={() => result.browser_url && window.open(result.browser_url, 'strata-neo4j')}
            >
              Open Browser
            </Button>
            {result.bloom_perspective_url ? (
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  const path = result.bloom_perspective_url!
                  const href = path.startsWith('http')
                    ? path
                    : `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
                  // Avoid /api/api/… if a stale server still returned an /api-prefixed path.
                  const cleaned = href.replace(/\/api\/api\//, '/api/')
                  window.open(cleaned, '_blank')
                }}
              >
                Download Bloom perspective
              </Button>
            ) : null}
            {result.bloom_url ? (
              <Button
                type="button"
                variant="ghost"
                onClick={() => result.bloom_url && window.open(result.bloom_url, 'strata-neo4j-bloom')}
              >
                Open Aura Bloom
              </Button>
            ) : null}
            <Button type="button" variant="primary" onClick={onClose}>Done</Button>
          </div>
        </div>
      ) : null}

      {phase === 'error' ? (
        <div className="onto-dialog__actions">
          <Button type="button" variant="primary" onClick={onClose}>Close</Button>
        </div>
      ) : null}
    </dialog>
  )
}
