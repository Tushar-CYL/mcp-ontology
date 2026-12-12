import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Check, ChevronDown, Copy, Database, Download, Library, Package,
  RefreshCw, TriangleAlert,
} from 'lucide-react'
import { api } from '../../api/client'
import type { RepositoryDetail, RepositoryItem } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { DownloadLink } from '../../components/DownloadLink'
import { EmptyState } from '../../components/EmptyState'
import { ErrorState } from '../../components/ErrorState'
import { LayerSearchTools, textHit } from '../../components/LayerSearchTools'
import { LoadingState } from '../../components/LoadingState'
import { useAsync } from '../../hooks/useAsync'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { cx } from '../../utils/cx'
import { formatCount, timeAgo } from '../../utils/onto'
import { KeepFresh } from './KeepFresh'
import { OpenNeo4j } from './OpenNeo4j'

/**
 * Live ontology registry — published artifacts agents pin by id (`name@vN`).
 * Layout follows package-registry patterns: identity → status → facts → actions,
 * with version history and freshness in a secondary panel.
 */
export function Repository() {
  useDocumentTitle('Repository')
  const [params] = useSearchParams()
  const focusOid = params.get('oid')
  const repo = useAsync((signal) => api.repository(signal), [])
  const [query, setQuery] = useState('')

  const published = useMemo(() => {
    const rows = repo.data?.ontologies ?? []
    const scoped = focusOid ? rows.filter((o) => o.id === focusOid) : rows
    return scoped.filter((o) => (
      textHit(query, o.name, `${o.ref} ${o.domain} ${o.sources.join(' ')}`)
    ))
  }, [repo.data?.ontologies, focusOid, query])

  if (repo.initialLoading && !repo.data) {
    return <div className="page"><LoadingState label="Loading the repository" /></div>
  }
  if (repo.error) {
    return <div className="page"><ErrorState error={repo.error} onRetry={repo.reload} /></div>
  }
  const data = repo.data
  if (!data) return null
  const inbox = data.inbox
  const waiting = inbox.to_review.length + inbox.returned.length
  const total = focusOid
    ? data.ontologies.filter((o) => o.id === focusOid).length
    : data.ontologies.length

  return (
    <div className="page repo">
      {data.ontologies.length ? (
        <LayerSearchTools
          placeholder="Search repository…"
          countLabel={`${formatCount(published.length)} of ${formatCount(total)} published`}
          query={query}
          onQueryChange={setQuery}
        />
      ) : null}
      {waiting ? (
        <section className="repo__inbox" aria-label="Waiting for you">
          {inbox.to_review.length ? (
            <div className="repo__inbox-block">
              <h2>Waiting for your review</h2>
              <ul>
                {inbox.to_review.map((i) => (
                  <li key={i.id}>
                    <div>
                      <strong>{i.name}</strong>
                      <span>from {i.submitted_by} · {timeAgo(i.submitted_at)}</span>
                      {i.note ? <em>“{i.note}”</em> : null}
                    </div>
                    <Link className="btn btn--primary btn--sm" to={`/tools/ontology/${encodeURIComponent(i.id)}`}>
                      Review
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {inbox.returned.length ? (
            <div className="repo__inbox-block">
              <h2>Sent back to you</h2>
              <ul>
                {inbox.returned.map((i) => (
                  <li key={i.id}>
                    <div>
                      <strong>{i.name}</strong>
                      <span>{i.reviewer} asked for changes</span>
                      {i.note ? <em>“{i.note}”</em> : null}
                    </div>
                    <Link className="btn btn--secondary btn--sm" to={`/tools/ontology/${encodeURIComponent(i.id)}`}>
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}

      {data.ontologies.length === 0 ? (
        <EmptyState
          icon={Library}
          title="Nothing is live yet"
          description="An ontology appears here once it is certified and published. Build one, submit it for review, then publish it."
          action={<Link className="btn btn--primary" to="/tools/ontology">Go to Ontology</Link>}
        />
      ) : published.length === 0 ? (
        <EmptyState
          icon={Library}
          title="Nothing matches this dataset"
          description="That ontology is not published in the repository yet. Pick All in the top bar, or open it from Ontology."
          action={<Link className="btn btn--primary" to="/repository">Show all</Link>}
        />
      ) : (
        <div className="repo__list">
          {published.map((o) => <ArtifactCard key={o.id} item={o} />)}
        </div>
      )}
    </div>
  )
}

function HealthBadge({ item }: { item: RepositoryItem }) {
  const h = item.health
  const delta = h.sources.reduce((n, s) => n + (s.rows_delta ?? 0), 0)
  if (h.state === 'current') return <Badge tone="teal" dot>Data current</Badge>
  if (h.state === 'stale') {
    return (
      <Badge tone="amber" icon={<TriangleAlert size={12} />}>
        Data changed{delta ? ` (${delta > 0 ? '+' : ''}${formatCount(delta)} rows)` : ''}
      </Badge>
    )
  }
  return <Badge tone="slate" title={h.label}>Not tracked</Badge>
}

function ArtifactCard({ item }: { item: RepositoryItem }) {
  const [panel, setPanel] = useState<'closed' | 'versions' | 'fresh'>('closed')
  const [copied, setCopied] = useState(false)
  const [neoOpen, setNeoOpen] = useState(false)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(item.ref)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch { /* no clipboard */ }
  }

  const toggle = (next: 'versions' | 'fresh') => {
    setPanel((p) => (p === next ? 'closed' : next))
  }

  return (
    <article className={cx('repo-card', panel !== 'closed' && 'is-open')}>
      <div className="repo-card__main">
        <div className="repo-card__identity">
          <div className="repo-card__icon" aria-hidden="true">
            <Package size={18} strokeWidth={1.75} />
          </div>
          <div className="repo-card__titles">
            <div className="repo-card__title-row">
              <h2>{item.name}</h2>
              <button
                type="button"
                className="repo-card__ref"
                onClick={copy}
                title="Copy the id agents pin"
                aria-label={`Copy version id ${item.ref}`}
              >
                {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                <code>{item.ref}</code>
              </button>
            </div>
            <p className="repo-card__sub">
              {item.domain || 'No domain'}
              <span aria-hidden="true"> · </span>
              built from {item.sources.join(', ') || 'no source'}
            </p>
          </div>
        </div>

        <div className="repo-card__status">
          <HealthBadge item={item} />
          {item.pending_changes ? (
            <Badge tone="indigo">{item.pending_changes} in draft</Badge>
          ) : null}
          {item.cert_mode === 'self' ? <Badge tone="slate">Self-certified</Badge> : null}
        </div>

        <dl className="repo-card__facts">
          <div>
            <dt>Certified</dt>
            <dd>
              <strong>{item.certified_by || '—'}</strong>
              {item.certified_at ? <span>{timeAgo(item.certified_at)}</span> : null}
            </dd>
          </div>
          <div>
            <dt>Published</dt>
            <dd>
              <strong>{timeAgo(item.published_at)}</strong>
              <span>by {item.published_by}</span>
            </dd>
          </div>
          <div>
            <dt>Contains</dt>
            <dd>
              <strong>
                {formatCount(item.counts.things)} things · {formatCount(item.counts.fields)} fields
              </strong>
              <span>
                {formatCount(item.counts.links)} links
                {item.counts.metrics ? ` · ${formatCount(item.counts.metrics)} metrics` : ''}
              </span>
            </dd>
          </div>
        </dl>

        <div className="repo-card__actions">
          <Link className="btn btn--primary btn--sm" to={`/tools/ontology/${encodeURIComponent(item.id)}`}>
            Open
          </Link>
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setNeoOpen(true)}>
            <Database size={13} aria-hidden="true" /> Neo4j
          </button>
          <DownloadLink
            className="btn btn--secondary btn--sm"
            fallback={`${item.id}-v${item.version}.zip`}
            href={api.repositoryBundleUrl(item.id, item.version, false)}
          >
            <Download size={13} aria-hidden="true" /> Bundle
          </DownloadLink>
          <button
            type="button"
            className={cx('repo-card__tab', panel === 'versions' && 'is-on')}
            aria-expanded={panel === 'versions'}
            onClick={() => toggle('versions')}
          >
            Versions
            <ChevronDown size={14} aria-hidden="true" />
          </button>
          {item.mine ? (
            <button
              type="button"
              className={cx('repo-card__tab', panel === 'fresh' && 'is-on')}
              aria-expanded={panel === 'fresh'}
              onClick={() => toggle('fresh')}
            >
              <RefreshCw size={13} aria-hidden="true" /> Freshness
              <ChevronDown size={14} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>

      {panel === 'versions' ? <VersionsPanel oid={item.id} currentRef={item.ref} /> : null}
      {panel === 'fresh' && item.mine ? (
        <div className="repo-card__panel">
          <KeepFresh oid={item.id} />
        </div>
      ) : null}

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

function VersionsPanel({ oid, currentRef }: { oid: string; currentRef: string }) {
  const detail = useAsync((signal) => api.repositoryOne(oid, signal), [oid])
  if (detail.initialLoading) {
    return <div className="repo-card__panel"><LoadingState label="Loading versions" /></div>
  }
  if (detail.error || !detail.data) {
    return (
      <div className="repo-card__panel">
        <ErrorState error={detail.error} onRetry={detail.reload} />
      </div>
    )
  }
  const d: RepositoryDetail = detail.data
  return (
    <div className="repo-card__panel">
      <div className="repo-versions__head">
        <h3>Version history</h3>
        <Button size="sm" variant="ghost" onClick={detail.reload}>Refresh</Button>
      </div>
      <div className="repo-versions__table-wrap">
        <table className="repo-versions">
          <thead>
            <tr>
              <th>Version</th>
              <th>Published</th>
              <th>Certified by</th>
              <th>What changed</th>
              <th>Download</th>
            </tr>
          </thead>
          <tbody>
            {d.history.map((v) => {
              const current = v.ref === currentRef
              return (
                <tr key={v.version} className={cx(current && 'is-current')}>
                  <td>
                    <strong>{v.ref}</strong>
                    {current ? <span className="repo-versions__live">Live</span> : null}
                  </td>
                  <td>
                    <span>{timeAgo(v.published_at)}</span>
                    <small>{v.published_by}{v.notes ? ` — ${v.notes}` : ''}</small>
                  </td>
                  <td>
                    {v.certified_by ?? '—'}
                    {v.cert_mode === 'self' ? <small>self</small> : null}
                  </td>
                  <td>
                    {v.diff
                      ? `+${v.diff.added.length} added · ${v.diff.changed.length} changed · −${v.diff.removed.length} removed`
                      : 'First version'}
                  </td>
                  <td>
                    <div className="repo-versions__dl">
                      <DownloadLink
                        fallback={`${oid}-v${v.version}.zip`}
                        href={api.repositoryBundleUrl(oid, v.version, false)}
                      >
                        Definitions
                      </DownloadLink>
                      <DownloadLink
                        fallback={`${oid}-v${v.version}-graph.zip`}
                        href={api.repositoryBundleUrl(oid, v.version, true)}
                      >
                        With graph
                      </DownloadLink>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
