import type { SemDetail } from '../api/types'

export type LineageStep = {
  id: string
  label: string
  detail: string
  /** locked = grain/join guard; ok = certified path; warn = drift or missing */
  tone: 'ok' | 'warn' | 'locked' | 'muted'
}

export type GrainLock = {
  /** Dimensions the metric may be sliced by (server already restricts these). */
  allowed: Array<{ name: string; label: string; thing: string }>
  /** Time grain / column used for trends. */
  time: string | null
  /** Plain warning when a requested slice is outside the lock. */
  blockedMessage: string
}

/** Build one-click lineage steps from a metric detail receipt. */
export function lineageFromDetail(m: SemDetail): LineageStep[] {
  const steps: LineageStep[] = [
    {
      id: 'metric',
      label: 'Metric',
      detail: `${m.title}${m.thing ? ` · on ${m.thing}` : ''}`,
      tone: m.status === 'certified' && !m.drift.length ? 'ok' : m.drift.length ? 'warn' : 'muted',
    },
    {
      id: 'formula',
      label: 'Formula',
      detail: m.receipt.formula || m.receipt.words || '—',
      tone: m.receipt.formula ? 'ok' : 'muted',
    },
  ]

  if (m.receipt.filters.length) {
    steps.push({
      id: 'filters',
      label: 'Filters',
      detail: m.receipt.filters.join('; '),
      tone: 'ok',
    })
  }

  steps.push({
    id: 'joins',
    label: 'Joins',
    detail: m.receipt.joins.length
      ? `${m.receipt.joins.join('; ')}. ${m.receipt.safe_joins || 'Only many-to-one joins — no double count.'}`
      : (m.receipt.safe_joins || 'No joins — counted on the fact grain only.'),
    tone: 'locked',
  })

  steps.push({
    id: 'grain',
    label: 'Grain lock',
    detail: grainLockSummary(m),
    tone: 'locked',
  })

  if (m.receipt.time) {
    steps.push({
      id: 'time',
      label: 'Time',
      detail: m.receipt.time,
      tone: 'ok',
    })
  }

  steps.push({
    id: 'sql',
    label: 'SQL',
    detail: m.receipt.sql?.trim() ? 'Compiled SQL available' : 'No SQL on this receipt',
    tone: m.receipt.sql?.trim() ? 'ok' : 'muted',
  })

  steps.push({
    id: 'certify',
    label: 'Certified',
    detail: m.receipt.certified_at
      ? `${m.receipt.certified_at.slice(0, 10)}${m.receipt.certified_by ? ` · ${m.receipt.certified_by}` : ''}`
      : 'Not certified yet',
    tone: m.receipt.certified_at ? 'ok' : 'warn',
  })

  if (m.drift.length) {
    steps.push({
      id: 'drift',
      label: 'Drift',
      detail: m.drift.join('; '),
      tone: 'warn',
    })
  }

  return steps
}

export function grainLockFromDetail(m: SemDetail): GrainLock {
  return {
    allowed: m.dims.map((d) => ({ name: d.name, label: d.label, thing: d.thing })),
    time: m.receipt.time,
    blockedMessage:
      'This slice is outside the certified grain. Only the dimensions listed on this metric may be used — they sit on the one-side of proved links so totals cannot double-count.',
  }
}

export function grainLockSummary(m: SemDetail): string {
  const dims = m.dims.map((d) => d.label || d.name)
  if (!dims.length) {
    return m.receipt.time
      ? `Fact grain only · trend by ${m.receipt.time}`
      : 'Fact grain only — no free-form joins'
  }
  const head = `Allowed slices: ${dims.join(', ')}`
  return m.receipt.time ? `${head} · time by ${m.receipt.time}` : head
}

/** True when the requested breakdown dim is allowed (or empty = default). */
export function isDimAllowed(m: SemDetail, dim: string | null | undefined): boolean {
  if (!dim) return true
  if (!m.dims.length) return false
  return m.dims.some((d) => d.name === dim)
}
