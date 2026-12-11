import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, ChevronDown, Copy, Database, Download, Library, TriangleAlert } from 'lucide-react'
import { api } from '../../api/client'
import type { RepositoryDetail, RepositoryItem } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { DownloadLink } from '../../components/DownloadLink'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LoadingState } from '../../components/LoadingState'
import { useAsync } from '../../hooks/useAsync'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { formatCount, timeAgo } from '../../utils/onto'
import { KeepFresh } from './KeepFresh'
import { OpenNeo4j } from './OpenNeo4j'

/**
 * The repository: every ontology that is live. Each has a unique id
 * (`pharma@v3`) that agents refer to, a named certifier, and a health line that
 * says whether the data has moved on since it was published.
 */
export function Repository() {
  useDocumentTitle('Repository')
  const repo = useAsync((signal) => api.repository(signal), [])

  if (repo.initialLoading && !repo.data) return <div className="page"><LoadingState label="Loading the repository" /></div>
  if (repo.error) return <div className="page"><ErrorState error={repo.error} onRetry={repo.reload} /></div>
  const data = repo.data
  if (!data) return null
  const inbox = data.inbox

  return (
    <div className="page repo">
      {inbox.to_review.length || inbox.returned.length ? (
        <section className="repo__inbox" aria-label="Waiting for you">
          {inbox.to_review.length ? (
            <div>
              <h3>Waiting for your review</h3>
              <ul>
                {inbox.to_review.map((i) => (
                  <li key={i.id}>
                    <div><strong>{i.name}</strong>
                      <span>from {i.submitted_by} · {timeAgo(i.submitted_at)}</span>
                      {i.note ? <em>“{i.note}”</em> : null}</div>
                    <Link className="btn btn--primary btn--sm" to={`/tools/ontology/${encodeURIComponent(i.id)}`}>Review</Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {inbox.returned.length ? (
            <div>
              <h3>Sent back to you</h3>
              <ul>
                {inbox.returned.map((i) => (
                  <li key={i.id}>
                    <div><strong>{i.name}</strong><span>{i.reviewer} asked for changes</span>
                      {i.note ? <em>“{i.note}”</em> : null}</div>
                    <Link className="btn btn--secondary btn--sm" to={`/tools/ontology/${encodeURIComponent(i.id)}`}>Open</Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}

      {data.ontologies.length === 0 ? (
        <EmptyState icon={Library} title="Nothing is live yet"
          description="An ontology appears here once it is certified and published. Build one, submit it for review, then publish it."
          action={<Link className="btn btn--primary" to="/tools/ontology">Go to Ontology</Link>} />
      ) : (
        <div className="repo__list">
          {data.ontologies.map((o) => <Row key={o.id} item={o} />)}
        </div>
      )}
    </div>
  )
}

function Row({ item }: { item: RepositoryItem }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const [neoOpen, setNeoOpen] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard.writeText(item.ref); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* no clipboard */ }
  }
  const h = item.health
  const delta = h.sources.reduce((n, s) => n + (s.rows_delta ?? 0), 0)
  return (
    <article className="repo__item">
      <div className="repo__top">
        <button type="button" className="repo__id" onClick={copy} title="Copy the id agents use">
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
          {item.ref}
        </button>
        <div className="repo__name">
          <strong>{item.name}</strong>
          <span>{item.domain || 'No domain set'} · built from {item.sources.join(', ') || 'no source'}</span>
        </div>
        <div className="repo__actions">
          <Link className="btn btn--secondary btn--sm" to={`/tools/ontology/${encodeURIComponent(item.id)}`}>Open</Link>
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => setNeoOpen(true)}
          >
            <Database size={13} aria-hidden="true" /> Open in Neo4j
          </button>
          <DownloadLink className="btn btn--secondary btn--sm" fallback={`${item.id}-v${item.version}.zip`}
            href={api.repositoryBundleUrl(item.id, item.version, false)}>
            <Download size={13} aria-hidden="true" /> Bundle
          </DownloadLink>
          <button type="button" className="repo__more" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            Versions <ChevronDown size={14} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="repo__meta">
        <div className="repo__cell">
          <span className="repo__label">Certified</span>
          <span>{item.certified_by ? item.certified_by : 'Before certification existed'}</span>
          {item.cert_mode === 'self' ? <Badge tone="amber">Self-certified</Badge> : null}
          {item.certified_at ? <small>{timeAgo(item.certified_at)}</small> : null}
        </div>
        <div className="repo__cell">
          <span className="repo__label">Published</span>
          <span>{timeAgo(item.published_at)}</span>
          <small>by {item.published_by}</small>
        </div>
        <div className="repo__cell">
          <span className="repo__label">Contains</span>
          <span>{formatCount(item.counts.things)} things · {formatCount(item.counts.fields)} fields</span>
          <small>{formatCount(item.counts.links)} links{item.counts.metrics ? ` · ${formatCount(item.counts.metrics)} metrics` : ''}</small>
        </div>
        <div className="repo__cell">
          <span className="repo__label">Data</span>
          {h.state === 'current' ? <Badge tone="teal" dot>Current</Badge> : null}
          {h.state === 'stale' ? <Badge tone="amber" icon={<TriangleAlert size={12} />}>
            Data changed{delta ? ` (${delta > 0 ? '+' : ''}${formatCount(delta)} rows)` : ''}</Badge> : null}
          {h.state === 'unknown' ? <Badge tone="slate" title={h.label}>Not tracked</Badge> : null}
          {item.pending_changes ? <Badge tone="indigo">{item.pending_changes} change(s) in draft</Badge> : null}
        </div>
      </div>
      {open ? <><Versions oid={item.id} />{item.mine ? <KeepFresh oid={item.id} /> : null}</> : null}
      {neoOpen ? (
        <OpenNeo4j
          ontologyId={item.id}
          ontologyName={item.name}
          version={item.version}
          onClose={() => setNeoOpen(false)}
        />
      ) : null}
    </article>
  )
}

function Versions({ oid }: { oid: string }) {
  const detail = useAsync((signal) => api.repositoryOne(oid, signal), [oid])
  if (detail.initialLoading) return <div className="repo__detail"><LoadingState label="Loading versions" /></div>
  if (detail.error || !detail.data) return <div className="repo__detail"><ErrorState error={detail.error} onRetry={detail.reload} /></div>
  const d: RepositoryDetail = detail.data
  return (
    <div className="repo__detail">
      <table>
        <thead>
          <tr><th>Version</th><th>Published</th><th>Certified by</th><th>What changed</th><th>Download</th></tr>
        </thead>
        <tbody>
          {d.history.map((v) => (
            <tr key={v.version}>
              <td><strong>{v.ref}</strong></td>
              <td>{timeAgo(v.published_at)} · {v.published_by}{v.notes ? <em> — {v.notes}</em> : null}</td>
              <td>{v.certified_by ?? '—'}{v.cert_mode === 'self' ? ' (self)' : ''}</td>
              <td>{v.diff
                ? `+${v.diff.added.length} added · ${v.diff.changed.length} changed · −${v.diff.removed.length} removed`
                : 'First version'}</td>
              <td className="repo__dl">
                <DownloadLink fallback={`${oid}-v${v.version}.zip`} href={api.repositoryBundleUrl(oid, v.version, false)}>Definitions</DownloadLink>
                <DownloadLink fallback={`${oid}-v${v.version}-graph.zip`} href={api.repositoryBundleUrl(oid, v.version, true)}>With graph</DownloadLink>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Button size="sm" variant="ghost" onClick={detail.reload}>Refresh</Button>
    </div>
  )
}
