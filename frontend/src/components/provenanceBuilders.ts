import type { OntoField, OntoLink, OntoThing, SemDetail } from '../api/types'
import { CHECK, SET_BY, formatCount, matchLabel, thingProof } from '../utils/onto'
import type { Evidence } from './EvidenceDrawer'
import type { Proof } from './proof'
import { grainLockSummary } from './metricLineage'

function when(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** Map ontology check + certify state onto the shared proof mark. */
export function proofForField(field: OntoField): Proof {
  if (field.certified) return 'person'
  if (field.check === 'verified') return 'proved'
  if (field.check === 'conflict') return 'disagrees'
  if (field.by === 'ai') return 'guess'
  if (field.by === 'standard' || field.by === 'customer') return 'company'
  if (field.by === 'you' || field.review === 'approved') return 'person'
  return 'guess'
}

export function proofForThing(thing: OntoThing): Proof {
  if (thing.certified) return 'person'
  const { proved, disagrees, todo } = thingProof(thing)
  if (disagrees > 0) return 'disagrees'
  if (proved > 0 && todo === 0) return 'proved'
  if (thing.by === 'ai') return 'guess'
  if (thing.by === 'standard' || thing.by === 'customer') return 'company'
  if (thing.by === 'you') return 'person'
  if (proved > 0) return 'proved'
  return 'guess'
}

export function proofForLink(link: OntoLink): Proof {
  if (link.data_proved || link.check === 'verified') return 'proved'
  if (link.check === 'conflict') return 'disagrees'
  if (link.declared) return 'rule'
  return 'guess'
}

/** Rows answering: who / when / source / proof for one ontology term. */
export function evidenceForThing(thing: OntoThing, ontologyName?: string): Evidence {
  const { proved, disagrees, todo } = thingProof(thing)
  const rows: Array<{ k: string; v: string }> = [
    { k: 'Term', v: thing.name },
    { k: 'Set by', v: SET_BY[thing.by] ?? thing.by },
    { k: 'Tables', v: thing.tables.length ? thing.tables.join(', ') : '—' },
    { k: 'Records', v: formatCount(thing.records) },
    { k: 'Fields checked', v: `${proved} proved · ${disagrees} disagree · ${todo} unchecked` },
    {
      k: 'Certified',
      v: thing.certified
        ? `Yes${thing.certified_by ? ` · ${thing.certified_by}` : ''}${thing.certified_at ? ` · ${when(thing.certified_at)}` : ''}`
        : 'Not yet',
    },
  ]
  if (ontologyName) rows.push({ k: 'Ontology', v: ontologyName })
  if (thing.process_stage) rows.push({ k: 'Process stage', v: thing.process_stage })

  const agreedBy = [proved > 0, thing.certified, Boolean(thing.tables.length)].filter(Boolean).length

  return {
    title: thing.name,
    proof: proofForThing(thing),
    statement: thing.description?.trim()
      || (thing.certified ? 'Certified term — agents may use this meaning.' : 'Meaning not certified yet.'),
    rows,
    agreedBy: agreedBy > 1 ? agreedBy : undefined,
  }
}

/** Rows for one column / attribute. */
export function evidenceForField(field: OntoField, thingName?: string): Evidence {
  const check = CHECK[field.check]
  const rows: Array<{ k: string; v: string }> = [
    { k: 'Attribute', v: field.label },
    { k: 'Column', v: `${field.table}.${field.column}` },
    { k: 'Role', v: field.role_label || field.role || '—' },
    { k: 'Data check', v: check.label },
    { k: 'Proof', v: field.proof?.trim() || check.hint },
    { k: 'Set by', v: SET_BY[field.by] ?? field.by },
    {
      k: 'Certified',
      v: field.certified
        ? `Yes${field.certified_by ? ` · ${field.certified_by}` : ''}${field.certified_at ? ` · ${when(field.certified_at)}` : ''}`
        : 'Not yet',
    },
  ]
  if (thingName) rows.push({ k: 'Term', v: thingName })
  if (field.unit) rows.push({ k: 'Unit', v: field.unit })
  if (field.links_to) rows.push({ k: 'Links to', v: field.links_to })
  if (field.personal) rows.push({ k: 'Personal data', v: field.personal })
  if (typeof field.confidence === 'number') {
    rows.push({ k: 'Confidence', v: `${Math.round(field.confidence * 100)}%` })
  }

  const agreedBy = [
    field.check === 'verified',
    field.certified,
    field.by === 'you' || field.by === 'metadata' || field.by === 'standard',
  ].filter(Boolean).length

  return {
    title: field.label,
    proof: proofForField(field),
    statement: field.meaning?.trim() || check.hint,
    rows,
    agreedBy: agreedBy > 1 ? agreedBy : undefined,
  }
}

/** Rows for one semantic metric receipt. */
export function evidenceForMetric(m: SemDetail): Evidence {
  const proof: Proof = m.drift.length
    ? 'disagrees'
    : m.status === 'certified'
      ? 'person'
      : 'guess'
  const rows: Array<{ k: string; v: string }> = [
    { k: 'Metric', v: m.title },
    { k: 'Status', v: m.status },
    { k: 'Formula', v: m.receipt.formula || '—' },
    { k: 'Grain lock', v: grainLockSummary(m) },
    { k: 'Owner', v: m.receipt.owner || m.owner || '—' },
    {
      k: 'Certified',
      v: m.receipt.certified_at
        ? `${m.receipt.certified_at.slice(0, 10)}${m.receipt.certified_by ? ` · ${m.receipt.certified_by}` : ''}`
        : 'Not yet',
    },
  ]
  if (m.thing) rows.push({ k: 'Thing', v: m.thing })
  if (m.receipt.joins.length) rows.push({ k: 'Joins', v: m.receipt.joins.join('; ') })
  if (m.drift.length) rows.push({ k: 'Drift', v: m.drift.join('; ') })

  return {
    title: m.title,
    proof,
    statement: m.receipt.words || m.words || 'Governed metric',
    rows,
    agreedBy: m.status === 'certified' && !m.drift.length ? 2 : undefined,
  }
}

/** Rows for one measured / declared link. */
export function evidenceForLink(link: OntoLink): Evidence {
  const rows: Array<{ k: string; v: string }> = [
    { k: 'Link', v: link.label },
    { k: 'From', v: link.from_thing },
    { k: 'To', v: link.to_thing },
    { k: 'Cardinality', v: link.cardinality || '—' },
  ]
  if (link.relation) rows.push({ k: 'Relation', v: link.relation })
  if (link.triples != null) rows.push({ k: 'Times in data', v: formatCount(link.triples) })
  if (link.match != null) rows.push({ k: 'Match', v: matchLabel(link.match) })
  if (link.declared) rows.push({ k: 'Declared in', v: link.declared })
  if (link.proof?.length) rows.push({ k: 'Proof', v: link.proof.join(' · ') })
  rows.push({
    k: 'Data proved',
    v: link.data_proved || link.check === 'verified' ? 'Yes' : 'Not yet',
  })

  return {
    title: link.label,
    proof: proofForLink(link),
    statement: `${link.from_thing} → ${link.to_thing}`,
    rows,
    agreedBy: (link.data_proved || link.check === 'verified') && link.declared ? 2 : undefined,
  }
}
