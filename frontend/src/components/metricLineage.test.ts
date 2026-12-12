import { describe, expect, it } from 'vitest'
import type { SemDetail } from '../api/types'
import {
  grainLockFromDetail,
  isDimAllowed,
  lineageFromDetail,
} from './metricLineage'

function detail(over: Partial<SemDetail> = {}): SemDetail {
  return {
    name: 'revenue',
    title: 'Revenue',
    status: 'certified',
    value: 100,
    unit: 'EUR',
    format: null,
    trend: [],
    thing: 'Order',
    synonyms: ['sales'],
    drift: [],
    owner: 'Finance',
    dims: [
      { name: 'customer', label: 'Customer', thing: 'Customer' },
      { name: 'month', label: 'Month', thing: 'Order' },
    ],
    words: 'Total payment value',
    by: 'customer',
    breakdown: null,
    receipt: {
      words: 'Sum of payment value on delivered orders',
      formula: 'sum(orders.payment_value)',
      filters: ['status = delivered'],
      joins: ['orders.customer_id → customers.id'],
      safe_joins: 'Only many-to-one joins — no double count.',
      time: 'order_date',
      owner: 'Finance',
      certified_at: '2026-02-01T00:00:00Z',
      certified_by: 'Asha',
      note: null,
      sql: 'SELECT sum(payment_value) FROM orders WHERE status = \'delivered\'',
    },
    verified: [],
    ...over,
  }
}

describe('metricLineage', () => {
  it('builds ordered lineage with join and grain locks', () => {
    const steps = lineageFromDetail(detail())
    expect(steps.map((s) => s.id)).toEqual(
      expect.arrayContaining(['metric', 'formula', 'filters', 'joins', 'grain', 'time', 'sql', 'certify']),
    )
    expect(steps.find((s) => s.id === 'joins')?.tone).toBe('locked')
    expect(steps.find((s) => s.id === 'grain')?.tone).toBe('locked')
    expect(steps.find((s) => s.id === 'certify')?.detail).toMatch(/Asha/)
  })

  it('flags drift in lineage', () => {
    const steps = lineageFromDetail(detail({ drift: ['row count changed'] }))
    expect(steps.find((s) => s.id === 'drift')?.tone).toBe('warn')
    expect(steps.find((s) => s.id === 'metric')?.tone).toBe('warn')
  })

  it('exposes grain lock and blocks unknown dims', () => {
    const m = detail()
    const lock = grainLockFromDetail(m)
    expect(lock.allowed.map((d) => d.name)).toEqual(['customer', 'month'])
    expect(isDimAllowed(m, 'customer')).toBe(true)
    expect(isDimAllowed(m, 'order_line')).toBe(false)
    expect(lock.blockedMessage).toMatch(/double-count/i)
  })
})
