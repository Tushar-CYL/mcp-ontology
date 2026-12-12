import { Lock, ShieldCheck } from 'lucide-react'
import type { SemDetail } from '../api/types'
import { cx } from '../utils/cx'
import { grainLockFromDetail, lineageFromDetail } from './metricLineage'

/**
 * One-click lineage for a semantic metric: formula → locked joins/grain →
 * certify. Additive panel; does not change evaluate APIs.
 */
export function MetricLineagePanel({
  metric,
  onWhyTrust,
}: {
  metric: SemDetail
  onWhyTrust?: () => void
}) {
  const steps = lineageFromDetail(metric)
  const lock = grainLockFromDetail(metric)

  return (
    <div className="metric-lineage" aria-label="Metric lineage">
      <div className="metric-lineage__head">
        <h3>Lineage</h3>
        {onWhyTrust ? (
          <button type="button" className="metric-lineage__trust" onClick={onWhyTrust}>
            <ShieldCheck size={14} aria-hidden="true" /> Why trust
          </button>
        ) : null}
      </div>

      <ol className="metric-lineage__steps">
        {steps.map((s) => (
          <li key={s.id} className={cx('metric-lineage__step', `is-${s.tone}`)}>
            <span className="metric-lineage__label">
              {s.tone === 'locked' ? <Lock size={12} aria-hidden="true" /> : null}
              {s.label}
            </span>
            <span className="metric-lineage__detail">{s.detail}</span>
          </li>
        ))}
      </ol>

      <div className="metric-lineage__lock" role="note">
        <p className="metric-lineage__lock-title">
          <Lock size={14} aria-hidden="true" /> Grain lock
        </p>
        {lock.allowed.length ? (
          <div className="metric-lineage__chips" aria-label="Allowed dimensions">
            {lock.allowed.map((d) => (
              <span key={d.name} className="metric-lineage__chip" title={d.thing ? `From ${d.thing}` : undefined}>
                {d.label}
              </span>
            ))}
          </div>
        ) : (
          <p className="metric-lineage__lock-body">Fact grain only — no free-form dimension joins.</p>
        )}
        {lock.time ? <p className="metric-lineage__lock-body">Time axis: {lock.time}</p> : null}
        <p className="metric-lineage__lock-body">{lock.blockedMessage}</p>
      </div>
    </div>
  )
}
