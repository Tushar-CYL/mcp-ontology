import { describe, expect, it } from 'vitest'
import type { OntoField, OntoLink, OntoThing } from '../api/types'
import {
  evidenceForField,
  evidenceForLink,
  evidenceForThing,
  proofForField,
  proofForLink,
  proofForThing,
} from './provenanceBuilders'

const baseField = (over: Partial<OntoField> = {}): OntoField => ({
  key: 't.col',
  table: 'orders',
  column: 'amount',
  label: 'Amount',
  meaning: 'Order amount',
  role: 'measure',
  role_label: 'Measure',
  unit: 'EUR',
  type: 'number',
  by: 'ai',
  check: 'unchecked',
  proof: '',
  confidence: 0.4,
  links_to: null,
  ...over,
})

const baseThing = (over: Partial<OntoThing> = {}): OntoThing => ({
  key: 'order',
  name: 'Order',
  description: 'A customer order',
  by: 'ai',
  tables: ['orders'],
  records: 1200,
  fields: [baseField({ check: 'verified', by: 'metadata' })],
  ...over,
})

describe('provenanceBuilders', () => {
  it('marks certified things as person-approved', () => {
    expect(proofForThing(baseThing({ certified: true, certified_by: 'Asha' }))).toBe('person')
  })

  it('marks conflict fields as disagrees and verified as proved', () => {
    expect(proofForField(baseField({ check: 'conflict' }))).toBe('disagrees')
    expect(proofForField(baseField({ check: 'verified' }))).toBe('proved')
    expect(proofForField(baseField({ by: 'ai', check: 'unchecked' }))).toBe('guess')
  })

  it('builds thing evidence with certify and check rows', () => {
    const e = evidenceForThing(
      baseThing({
        certified: true,
        certified_by: 'Asha',
        certified_at: '2026-01-15T10:00:00Z',
        fields: [
          baseField({ check: 'verified' }),
          baseField({ key: 't.b', check: 'conflict', column: 'b' }),
          baseField({ key: 't.c', check: 'unchecked', column: 'c' }),
        ],
      }),
      'CPG Demo',
    )
    expect(e.title).toBe('Order')
    expect(e.proof).toBe('person')
    expect(e.rows?.some((r) => r.k === 'Certified' && /Asha/.test(r.v))).toBe(true)
    expect(e.rows?.some((r) => r.k === 'Fields checked' && /1 proved/.test(r.v) && /1 disagree/.test(r.v))).toBe(true)
    expect(e.rows?.some((r) => r.k === 'Ontology' && r.v === 'CPG Demo')).toBe(true)
  })

  it('builds field evidence without throwing on sparse data', () => {
    const e = evidenceForField(baseField({ proof: '95% non-null', certified: true, certified_by: 'Ben' }), 'Order')
    expect(e.proof).toBe('person')
    expect(e.rows?.find((r) => r.k === 'Proof')?.v).toMatch(/95%/)
    expect(e.rows?.find((r) => r.k === 'Term')?.v).toBe('Order')
  })

  it('builds link evidence for measured links', () => {
    const link: OntoLink = {
      key: 'l1',
      from_thing: 'Order',
      to_thing: 'Customer',
      from: 'orders.customer_id',
      to: 'customers.id',
      cardinality: 'n:1',
      label: 'placed by',
      match: 0.98,
      proof: ['FK match'],
      data_proved: true,
      check: 'verified',
      triples: 1200,
    }
    expect(proofForLink(link)).toBe('proved')
    const e = evidenceForLink(link)
    expect(e.rows?.some((r) => r.k === 'Match' && r.v.includes('98%'))).toBe(true)
    expect(e.rows?.find((r) => r.k === 'Data proved')?.v).toBe('Yes')
  })
})
