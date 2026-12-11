/**
 * Professional report charts for Strata.
 * Restrained EY palette, readable labels, dense layout without empty holes.
 */
import { useMemo, useState, type CSSProperties, type ReactNode } from 'react'
import { CheckCircle2, Search, TrendingUp } from 'lucide-react'
import {
  Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart,
  Pie, PieChart, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis,
} from 'recharts'

export type Kpi = { label: string; value: number }
export type Matrix = {
  x: string[]
  y: string[]
  cells: Array<{ x: string; y: string; value: number }>
}
export type ReportSection = {
  section_id: string
  heading: string
  kind: 'kpi' | 'chart' | 'table'
  chart?: string
  rows?: Array<{ dim: string; value: number }>
  matrix?: Matrix
  columns?: string[]
}

const INK = '#f4f4f5'
const MUTED = '#a1a1aa'
const GRID = 'rgba(255,255,255,0.08)'
const AXIS = 'rgba(255,255,255,0.14)'
const ACCENT = '#ffe600'
const SERIES = ['#ffe600', '#5eead4', '#94a3b8', '#fbbf24', '#38bdf8', '#a3e635']
const SINGLE = '#5eead4'

const tipStyle: CSSProperties = {
  background: '#1a1a22',
  border: '1px solid rgba(255,255,255,0.12)',
  borderRadius: 2,
  color: INK,
  fontSize: 12,
  padding: '8px 10px',
  boxShadow: '0 12px 32px rgba(0,0,0,0.45)',
}

function fmt(n: number) {
  const v = Number(n)
  if (!Number.isFinite(v)) return '—'
  if (Math.abs(v) >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`
  if (Math.abs(v) >= 10_000) return `${(v / 1_000).toFixed(1)}k`
  if (Math.abs(v) > 0 && Math.abs(v) < 1) return `${(v * 100).toFixed(0)}%`
  return v.toLocaleString()
}

function DarkTip({ active, payload, label }: {
  active?: boolean
  payload?: Array<{ name?: string; value?: number; payload?: { dim?: string; name?: string } }>
  label?: string
}) {
  if (!active || !payload?.length) return null
  const row = payload[0]
  return (
    <div style={tipStyle}>
      <div style={{ color: MUTED, marginBottom: 4 }}>{label || row.payload?.dim || row.payload?.name || row.name}</div>
      {payload.map((item) => (
        <div key={String(item.name)} style={{ display: 'flex', gap: 8, justifyContent: 'space-between' }}>
          <span style={{ color: MUTED }}>{item.name || 'Value'}</span>
          <strong>{fmt(Number(item.value || 0))}</strong>
        </div>
      ))}
    </div>
  )
}

function ChartCard({ title, children, wide }: { title: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className={`rp-chart${wide ? ' rp-chart--wide' : ''}`}>
      <header className="rp-chart__head"><h3>{title}</h3></header>
      <div className="rp-chart__body">{children}</div>
    </section>
  )
}

function StatusBar({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const data = rows.slice(0, 16)
  const angled = data.length > 5
  return (
    <ChartCard title={heading} wide={data.length <= 6}>
      <div className="rp-chart__plot" style={{ height: data.length > 8 ? 260 : 220 }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            margin={{ top: 22, right: 8, left: 0, bottom: angled ? 52 : 28 }}
            barSize={Math.min(28, Math.max(14, Math.floor(280 / Math.max(data.length, 1))))}
            barCategoryGap="28%"
          >
            <CartesianGrid strokeDasharray="2 6" stroke={GRID} vertical={false} />
            <XAxis
              dataKey="dim"
              interval={0}
              angle={angled ? -28 : 0}
              textAnchor={angled ? 'end' : 'middle'}
              height={angled ? 58 : 28}
              tick={{ fill: MUTED, fontSize: 11 }}
              axisLine={{ stroke: AXIS }}
              tickLine={false}
            />
            <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={44} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip content={<DarkTip />} cursor={{ fill: 'rgba(255,230,0,0.06)' }} />
            <Bar dataKey="value" radius={[2, 2, 0, 0]}>
              {data.map((_, i) => (
                <Cell key={i} fill={i === 0 ? ACCENT : SERIES[i % SERIES.length]} fillOpacity={i === 0 ? 1 : 0.88} />
              ))}
              <LabelList dataKey="value" position="top" formatter={(v) => fmt(Number(v))} style={{ fill: INK, fontSize: 10, fontWeight: 600 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

function TrendLine({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const angled = rows.length > 6
  return (
    <ChartCard title={heading}>
      <div className="rp-chart__plot" style={{ height: 220 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 12, right: 12, left: 0, bottom: angled ? 48 : 28 }}>
            <CartesianGrid strokeDasharray="2 6" stroke={GRID} vertical={false} />
            <XAxis
              dataKey="dim"
              interval={0}
              angle={angled ? -28 : 0}
              textAnchor={angled ? 'end' : 'middle'}
              height={angled ? 56 : 28}
              tick={{ fill: MUTED, fontSize: 11 }}
              axisLine={{ stroke: AXIS }}
              tickLine={false}
            />
            <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={44} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip content={<DarkTip />} />
            <Line type="monotone" dataKey="value" stroke={ACCENT} strokeWidth={2} dot={{ r: 2.5, fill: ACCENT, strokeWidth: 0 }} activeDot={{ r: 4 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

function Donut({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const total = rows.reduce((s, r) => s + Number(r.value || 0), 0)
  const top = [...rows].sort((a, b) => b.value - a.value).slice(0, 6)
  return (
    <ChartCard title={heading}>
      <div className="rp-donut">
        <div className="rp-donut__plot">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie data={top} dataKey="value" nameKey="dim" innerRadius={58} outerRadius={82} paddingAngle={2} stroke="#1a1a22" strokeWidth={2}>
                {top.map((_, i) => <Cell key={i} fill={SERIES[i % SERIES.length]} />)}
              </Pie>
              <Tooltip content={<DarkTip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="rp-donut__center">
            <strong>{fmt(total)}</strong>
            <span>total</span>
          </div>
        </div>
        <ul className="rp-legend">
          {top.map((r, i) => (
            <li key={r.dim}>
              <span className="rp-legend__swatch" style={{ background: SERIES[i % SERIES.length] }} />
              <span className="rp-legend__label">{r.dim}</span>
              <span className="rp-legend__value">{fmt(r.value)}</span>
            </li>
          ))}
        </ul>
      </div>
    </ChartCard>
  )
}

function matrixFromRows(rows: Array<{ dim: string; value: number }>): Matrix | null {
  const parsed = rows.map((r) => {
    const parts = String(r.dim).split(' / ')
    if (parts.length < 2) return null
    return { x: parts[0], y: parts.slice(1).join(' / '), value: Number(r.value) || 0 }
  }).filter((c): c is { x: string; y: string; value: number } => Boolean(c))
  if (parsed.length < 2) return null
  const x: string[] = []
  const y: string[] = []
  for (const c of parsed) {
    if (!x.includes(c.x)) x.push(c.x)
    if (!y.includes(c.y)) y.push(c.y)
  }
  const look = new Map(parsed.map((c) => [`${c.x}|${c.y}`, c.value]))
  const cells = y.flatMap((yy) => x.map((xx) => ({ x: xx, y: yy, value: look.get(`${xx}|${yy}`) ?? 0 })))
  return { x, y, cells }
}

function heatColor(t: number) {
  const stops = ['#26262f', '#1e3a3a', '#0f766e', '#14b8a6', '#fbbf24', '#ffe600']
  const i = Math.min(stops.length - 1, Math.max(0, Math.floor(t * (stops.length - 1))))
  return stops[i]
}

function GroupedBars({ heading, matrix }: { heading: string; matrix: Matrix }) {
  const data = matrix.y.map((y) => {
    const row: Record<string, string | number> = { name: y }
    for (const x of matrix.x) {
      row[x] = matrix.cells.find((c) => c.x === x && c.y === y)?.value || 0
    }
    return row
  })
  return (
    <ChartCard title={heading} wide>
      <div className="rp-chart__plot" style={{ height: Math.max(220, data.length * 34 + 28) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart layout="vertical" data={data} margin={{ top: 4, right: 48, left: 4, bottom: 4 }} barSize={10} barGap={2} barCategoryGap="22%">
            <CartesianGrid strokeDasharray="2 6" stroke={GRID} horizontal={false} />
            <XAxis type="number" tick={{ fill: MUTED, fontSize: 11 }} axisLine={{ stroke: AXIS }} tickLine={false} tickFormatter={(v) => fmt(Number(v))} />
            <YAxis type="category" dataKey="name" width={120} tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} />
            <Tooltip content={<DarkTip />} cursor={{ fill: 'rgba(255,230,0,0.05)' }} />
            {matrix.x.map((key, i) => (
              <Bar key={key} dataKey={key} fill={SERIES[i % SERIES.length]} radius={[0, 2, 2, 0]}>
                <LabelList dataKey={key} position="right" formatter={(v) => fmt(Number(v ?? 0))} style={{ fill: INK, fontSize: 10, fontWeight: 600 }} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="rp-legend rp-legend--row">
        {matrix.x.map((key, i) => (
          <li key={key}>
            <span className="rp-legend__swatch" style={{ background: SERIES[i % SERIES.length] }} />
            <span className="rp-legend__label">{key}</span>
          </li>
        ))}
      </ul>
    </ChartCard>
  )
}

function HeatGrid({ heading, matrix }: { heading: string; matrix: Matrix }) {
  const max = Math.max(...matrix.cells.map((c) => Number(c.value) || 0), 1)
  const [tip, setTip] = useState<{ x: string; y: string; value: number } | null>(null)
  return (
    <ChartCard title={heading} wide>
      <div className="rp-heat">
        {matrix.y.map((y) => (
          <div key={y} className="rp-heat__row" style={{ gridTemplateColumns: `96px repeat(${matrix.x.length}, minmax(48px, 1fr))` }}>
            <div className="rp-heat__y" title={y}>{y}</div>
            {matrix.x.map((x) => {
              const value = Number(matrix.cells.find((c) => c.x === x && c.y === y)?.value || 0)
              const t = value / max
              const hot = t > 0.65
              return (
                <button
                  key={x}
                  type="button"
                  className="rp-heat__cell"
                  style={{ background: heatColor(t), color: hot ? '#1a1a22' : INK }}
                  onMouseEnter={() => setTip({ x, y, value })}
                  onMouseLeave={() => setTip(null)}
                  aria-label={`${y} ${x} ${fmt(value)}`}
                >
                  {fmt(value)}
                </button>
              )
            })}
          </div>
        ))}
        <div className="rp-heat__row rp-heat__labels" style={{ gridTemplateColumns: `96px repeat(${matrix.x.length}, minmax(48px, 1fr))` }}>
          <div />
          {matrix.x.map((x) => <div key={x} className="rp-heat__x" title={x}>{x}</div>)}
        </div>
      </div>
      <div className="rp-heat__scale">
        <span>Low</span>
        <span className="rp-heat__ramp" aria-hidden="true" />
        <span>High · {fmt(max)}</span>
        {tip ? <span className="rp-heat__tip">{tip.y} · {tip.x} · {fmt(tip.value)}</span> : null}
      </div>
    </ChartCard>
  )
}

function ScatterPairs({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const data = rows.map((r, i) => ({ x: i + 1, y: r.value, dim: r.dim }))
  return (
    <ChartCard title={heading}>
      <div className="rp-chart__plot" style={{ height: 220 }}>
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 12, left: 0, bottom: 8 }}>
            <CartesianGrid strokeDasharray="2 6" stroke={GRID} />
            <XAxis dataKey="x" name="rank" tick={{ fill: MUTED, fontSize: 11 }} axisLine={{ stroke: AXIS }} tickLine={false} />
            <YAxis dataKey="y" name="value" tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={44} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip cursor={{ strokeDasharray: '3 3' }} content={<DarkTip />} />
            <Scatter data={data} fill={SINGLE} />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

function pickChart(c: ReportSection) {
  const rows = c.rows || []
  if (c.chart === 'heatmap') {
    const matrix = c.matrix || matrixFromRows(rows)
    if (matrix && matrix.x.length <= 4) return <GroupedBars key={c.section_id} heading={c.heading} matrix={matrix} />
    if (matrix) return <HeatGrid key={c.section_id} heading={c.heading} matrix={matrix} />
  }
  if (c.chart === 'line') return <TrendLine key={c.section_id} heading={c.heading} rows={rows} />
  if (c.chart === 'bubble') return <ScatterPairs key={c.section_id} heading={c.heading} rows={rows} />
  if (c.chart === 'donut' || c.chart === 'pie') {
    if (rows.length <= 3) return <StatusBar key={c.section_id} heading={c.heading} rows={rows} />
    return <Donut key={c.section_id} heading={c.heading} rows={rows} />
  }
  return <StatusBar key={c.section_id} heading={c.heading} rows={rows} />
}

export function ReportDashboard({
  summary, overview, kpis, sections, insights,
}: {
  summary: string
  overview?: { objective?: string; dataset?: string; detail?: string }
  kpis: Kpi[]
  sections: ReportSection[]
  insights: string[]
}) {
  const charts = sections.filter((s) => s.kind === 'chart')
  const tables = sections.filter((s) => s.kind === 'table')
  const [query, setQuery] = useState('')
  const highlights = useMemo(() => {
    const fromSummary = summary.split(/(?<=\.)\s+/).map((s) => s.trim()).filter(Boolean).slice(0, 3)
    if (fromSummary.length) return fromSummary
    return insights.slice(0, 3)
  }, [insights, summary])

  return (
    <div className="rp">
      <header className="rp-meta">
        <p className="rp-meta__eyebrow">
          {[overview?.dataset, overview?.detail].filter(Boolean).join(' · ') || 'Report'}
        </p>
        {overview?.objective ? <p className="rp-meta__objective">{overview.objective}</p> : null}
      </header>

      {highlights.length ? (
        <section className="rp-summary">
          <h2 className="rp-section-title">Executive summary</h2>
          <ol className="rp-summary__list">
            {highlights.map((line, i) => (
              <li key={line}>
                <span className="rp-summary__n">0{i + 1}</span>
                <p>{line}</p>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {kpis.length ? (
        <section
          className="rp-kpis"
          style={{ gridTemplateColumns: `repeat(${Math.min(Math.max(kpis.length, 1), 4)}, minmax(0, 1fr))` }}
        >
          {kpis.map((k, i) => (
            <article key={k.label} className="rp-kpi">
              <span className="rp-kpi__label">{k.label}</span>
              <strong className="rp-kpi__value">{fmt(k.value)}</strong>
              {i === 0 ? <span className="rp-kpi__mark" aria-hidden="true" /> : null}
            </article>
          ))}
        </section>
      ) : null}

      {charts.length ? (
        <section className="rp-charts">
          <h2 className="rp-section-title">Analysis</h2>
          <div className="rp-charts__grid">{charts.map((c) => pickChart(c))}</div>
        </section>
      ) : null}

      {tables.map((t) => {
        const body = (t.rows as unknown as Array<Array<string | number>>) || []
        const filtered = body.filter((row) => row.join(' ').toLowerCase().includes(query.toLowerCase()))
        return (
          <section key={t.section_id} className="rp-table-sec">
            <div className="rp-table-sec__head">
              <h2 className="rp-section-title">{t.heading}</h2>
              <label className="rp-filter">
                <Search size={13} aria-hidden="true" />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter rows" />
              </label>
            </div>
            <div className="rp-table-wrap">
              <table>
                <thead>
                  <tr>{(t.columns || []).map((col) => <th key={col}>{col}</th>)}</tr>
                </thead>
                <tbody>
                  {filtered.map((row, i) => (
                    <tr key={i}>
                      {row.map((v, j) => (
                        <td key={j} className={typeof v === 'number' ? 'num' : undefined}>
                          {typeof v === 'number' ? fmt(v) : v}
                        </td>
                      ))}
                    </tr>
                  ))}
                  {!filtered.length ? (
                    <tr><td colSpan={(t.columns || []).length || 1} className="rp-empty">No rows match this filter.</td></tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </section>
        )
      })}

      {insights.length ? (
        <section className="rp-insights">
          <h2 className="rp-section-title">Business insights</h2>
          <ul>
            {insights.map((line, i) => (
              <li key={line}>
                {i % 2 ? <TrendingUp size={15} aria-hidden="true" /> : <CheckCircle2 size={15} aria-hidden="true" />}
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}
