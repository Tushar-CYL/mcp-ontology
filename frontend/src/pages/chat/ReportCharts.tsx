/**
 * Backend notes for this report view
 * ------------------------------------
 * Bar charts must group with the metric's own expression
 * (`SELECT dim, <expr> AS value ... GROUP BY 1`), not a second count(*)
 * on top of an already-aggregated total. Even splits (every status near
 * 8,000) are real when the source rows are balanced — print the value on
 * the bar so the difference is visible.
 * Heatmaps must emit every status × country cell. A missing pair is 0,
 * not a hole. The payload is `matrix: { x, y, cells: [{x, y, value}] }`.
 * A time series or a price-vs-strength scatter is drawn only when the
 * section is a line, or when two numeric series are present. They are
 * not invented from a status count.
 */
import { useMemo, useState, type ReactNode } from 'react'
import {
  Activity, CheckCircle2, Database, DollarSign, Search, TrendingUp,
} from 'lucide-react'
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

const INK = '#fafafa'
const MUTED = '#a1a1aa'
const GRID = '#334155'
const PALETTE = ['#818cf8', '#38bdf8', '#34d399', '#fbbf24', '#fb7185', '#a78bfa']

const tipStyle = {
  background: '#0f172a',
  border: '1px solid #334155',
  borderRadius: 10,
  color: INK,
  fontSize: 12,
  padding: '8px 10px',
}

function fmt(n: number) {
  return Number(n).toLocaleString()
}

function DarkTip({ active, payload, label }: {
  active?: boolean
  payload?: Array<{ name?: string; value?: number; payload?: { dim?: string } }>
  label?: string
}) {
  if (!active || !payload?.length) return null
  const row = payload[0]
  return (
    <div style={tipStyle}>
      <div style={{ color: MUTED, marginBottom: 4 }}>{label || row.payload?.dim || row.name}</div>
      {payload.map((item) => (
        <div key={String(item.name)}>{item.name || 'Value'}: <strong>{fmt(Number(item.value || 0))}</strong></div>
      ))}
    </div>
  )
}

function ChartCard({ title, children, wide }: { title: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className={`rounded-2xl border border-slate-800 bg-slate-900/80 p-4 ${wide ? 'lg:col-span-2' : ''}`}>
      <h3 className="mb-3 text-sm font-semibold text-zinc-50">{title}</h3>
      {children}
    </section>
  )
}

function StatusBar({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  return (
    <ChartCard title={heading} wide>
      <div className="h-[320px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 28, right: 8, left: 0, bottom: 48 }} barSize={40} barCategoryGap="32%">
            <CartesianGrid strokeDasharray="3 3" stroke={GRID} vertical={false} />
            <XAxis dataKey="dim" interval={0} angle={-45} textAnchor="end" height={72}
              tick={{ fill: MUTED, fontSize: 11 }} axisLine={{ stroke: '#334155' }} tickLine={false} />
            <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false}
              tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip content={<DarkTip />} cursor={{ fill: 'rgba(148,163,184,0.08)' }} />
            <Bar dataKey="value" radius={[4, 4, 0, 0]}>
              {rows.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
              <LabelList dataKey="value" position="top" formatter={(v) => fmt(Number(v))}
                style={{ fill: INK, fontSize: 11, fontWeight: 600 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

function TrendLine({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  return (
    <ChartCard title={heading}>
      <div className="h-[280px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 16, right: 12, left: 0, bottom: 40 }}>
            <CartesianGrid strokeDasharray="3 3" stroke={GRID} vertical={false} />
            <XAxis dataKey="dim" interval={0} angle={-45} textAnchor="end" height={64}
              tick={{ fill: MUTED, fontSize: 11 }} />
            <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip content={<DarkTip />} />
            <Line type="monotone" dataKey="value" stroke="#38bdf8" strokeWidth={2.5} dot={{ r: 3, fill: '#38bdf8' }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

function Donut({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const total = rows.reduce((s, r) => s + Number(r.value || 0), 0)
  return (
    <ChartCard title={heading}>
      <div className="relative h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={rows} dataKey="value" nameKey="dim" innerRadius={68} outerRadius={96} paddingAngle={2} stroke="#0f172a">
              {rows.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
            </Pie>
            <Tooltip content={<DarkTip />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center pb-6">
          <div className="text-center">
            <div className="text-2xl font-bold text-zinc-50">{fmt(total)}</div>
            <div className="text-[11px] text-zinc-400">total</div>
          </div>
        </div>
      </div>
      <ul className="mt-1 flex flex-wrap justify-center gap-x-4 gap-y-1">
        {rows.map((r, i) => (
          <li key={r.dim} className="flex items-center gap-1.5 text-xs text-zinc-400">
            <span className="inline-block h-2 w-2 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
            {r.dim} · {fmt(r.value)}
          </li>
        ))}
      </ul>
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
  const stops = ['#0f172a', '#1e3a5f', '#0369a1', '#059669', '#d97706']
  const i = Math.min(stops.length - 1, Math.floor(t * (stops.length - 1)))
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
      <div className="w-full" style={{ height: Math.max(300, data.length * 42) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart layout="vertical" data={data} margin={{ top: 8, right: 56, left: 8, bottom: 8 }} barSize={12} barGap={3}>
            <CartesianGrid strokeDasharray="3 3" stroke={GRID} horizontal={false} />
            <XAxis type="number" tick={{ fill: MUTED, fontSize: 11 }} tickFormatter={(v) => fmt(Number(v))} />
            <YAxis type="category" dataKey="name" width={128} tick={{ fill: MUTED, fontSize: 11 }} />
            <Tooltip content={<DarkTip />} />
            {matrix.x.map((key, i) => (
              <Bar key={key} dataKey={key} fill={PALETTE[i % PALETTE.length]} radius={[0, 4, 4, 0]}>
                <LabelList dataKey={key} position="right" formatter={(v) => fmt(Number(v ?? 0))}
                  style={{ fill: INK, fontSize: 11, fontWeight: 600 }} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 flex flex-wrap gap-4 text-xs text-zinc-400">
        {matrix.x.map((key, i) => (
          <li key={key} className="flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
            {key}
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
      <div className="overflow-x-auto">
        <div className="min-w-[640px]">
          {matrix.y.map((y) => (
            <div key={y} className="mb-1 grid items-center gap-1" style={{ gridTemplateColumns: `88px repeat(${matrix.x.length}, minmax(0, 1fr))` }}>
              <div className="truncate pr-2 text-right text-xs text-zinc-400">{y}</div>
              {matrix.x.map((x) => {
                const cell = matrix.cells.find((c) => c.x === x && c.y === y)
                const value = Number(cell?.value || 0)
                const hot = value / max > 0.55
                return (
                  <button key={x} type="button" className="flex h-9 items-center justify-center rounded-sm text-[11px] font-semibold"
                    style={{ background: heatColor(value / max), color: hot ? '#0f172a' : '#fafafa' }}
                    onMouseEnter={() => setTip({ x, y, value })}
                    onMouseLeave={() => setTip(null)}
                    aria-label={`${y} ${x} ${fmt(value)}`}>
                    {value ? fmt(value) : '0'}
                  </button>
                )
              })}
            </div>
          ))}
          <div className="mt-2 grid gap-1" style={{ gridTemplateColumns: `88px repeat(${matrix.x.length}, minmax(0, 1fr))` }}>
            <div />
            {matrix.x.map((x) => (
              <div key={x} className="origin-top-left truncate text-[11px] text-zinc-400" style={{ transform: 'rotate(-45deg)', height: 56 }}>
                {x}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-3 text-[11px] text-zinc-400">
        <span>Low</span>
        <span className="h-2 flex-1 rounded-full" style={{ background: 'linear-gradient(90deg,#0f172a,#0369a1,#059669,#d97706)' }} />
        <span>High · {fmt(max)}</span>
        {tip ? <span className="ml-auto rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-zinc-50">{tip.y} · {tip.x} · {fmt(tip.value)}</span> : null}
      </div>
    </ChartCard>
  )
}

function ScatterPairs({ heading, rows }: { heading: string; rows: Array<{ dim: string; value: number }> }) {
  const data = rows.map((r, i) => ({ x: i + 1, y: r.value, dim: r.dim }))
  return (
    <ChartCard title={heading}>
      <div className="h-[280px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 12, right: 12, left: 0, bottom: 12 }}>
            <CartesianGrid strokeDasharray="3 3" stroke={GRID} />
            <XAxis dataKey="x" name="rank" tick={{ fill: MUTED, fontSize: 11 }} />
            <YAxis dataKey="y" name="value" tick={{ fill: MUTED, fontSize: 11 }} tickFormatter={(v) => fmt(Number(v))} />
            <Tooltip cursor={{ strokeDasharray: '3 3' }} content={<DarkTip />} />
            <Scatter data={data} fill="#34d399" />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

const KPI_ICONS = [DollarSign, Activity, Database, TrendingUp]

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
    const fromInsights = insights.slice(0, 4)
    if (fromInsights.length) return fromInsights
    return summary.split(/(?<=\.)\s+/).filter(Boolean).slice(0, 4)
  }, [insights, summary])

  return (
    <div className="space-y-6 text-zinc-50">
      <section>
        <p className="text-xs uppercase tracking-wide text-zinc-400">
          {overview?.dataset} · {overview?.detail}
        </p>
        <p className="mt-1 text-sm text-zinc-400">{overview?.objective}</p>
      </section>

      <section>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-zinc-400">Executive summary</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {highlights.map((line) => (
            <div key={line} className="flex gap-2 rounded-xl border border-slate-800 bg-slate-900 px-3 py-3 text-sm text-zinc-50">
              <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-400" />
              <span>{line}</span>
            </div>
          ))}
        </div>
      </section>

      {kpis.length ? (
        <section className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
          {kpis.map((k, i) => {
            const Icon = KPI_ICONS[i % KPI_ICONS.length]
            return (
              <article key={k.label} className="rounded-2xl border border-slate-800 bg-gradient-to-b from-slate-900 to-slate-950 p-4">
                <Icon size={16} className="text-indigo-300" />
                <div className="mt-3 text-3xl font-bold tracking-tight">{fmt(k.value)}</div>
                <div className="mt-1 text-xs text-zinc-400">{k.label}</div>
              </article>
            )
          })}
        </section>
      ) : null}

      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {charts.map((c) => {
          const rows = c.rows || []
          if (c.chart === 'heatmap') {
            const matrix = c.matrix || matrixFromRows(rows)
            if (matrix && matrix.x.length <= 4) return <GroupedBars key={c.section_id} heading={c.heading} matrix={matrix} />
            if (matrix) return <HeatGrid key={c.section_id} heading={c.heading} matrix={matrix} />
          }
          if (c.chart === 'line') return <TrendLine key={c.section_id} heading={c.heading} rows={rows} />
          if (c.chart === 'bubble') return <ScatterPairs key={c.section_id} heading={c.heading} rows={rows} />
          if (c.chart === 'donut' || c.chart === 'pie') return <Donut key={c.section_id} heading={c.heading} rows={rows} />
          return <StatusBar key={c.section_id} heading={c.heading} rows={rows} />
        })}
      </section>

      {tables.map((t) => {
        const body = (t.rows as unknown as Array<Array<string | number>>) || []
        const filtered = body.filter((row) => row.join(' ').toLowerCase().includes(query.toLowerCase()))
        return (
          <section key={t.section_id}>
            <div className="mb-2 flex items-center justify-between gap-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-zinc-400">{t.heading}</h2>
              <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-2 py-1 text-xs text-zinc-400">
                <Search size={13} />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter rows"
                  className="w-40 bg-transparent text-zinc-50 outline-none placeholder:text-zinc-500" />
              </label>
            </div>
            <div className="max-h-80 overflow-auto rounded-xl border border-slate-800">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-slate-900 text-left text-xs text-zinc-400">
                  <tr>{(t.columns || []).map((col) => <th key={col} className="px-3 py-2 font-medium">{col}</th>)}</tr>
                </thead>
                <tbody>
                  {filtered.map((row, i) => (
                    <tr key={i} className="border-t border-slate-800 hover:bg-slate-900">
                      {row.map((v, j) => (
                        <td key={j} className={`px-3 py-2 ${typeof v === 'number' ? 'text-right tabular-nums' : ''}`}>
                          {typeof v === 'number' ? fmt(v) : v}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )
      })}

      {insights.length ? (
        <section>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-400">Business insights</h2>
          <ul className="space-y-2">
            {insights.map((line, i) => (
              <li key={line} className="flex gap-2 text-sm text-zinc-50">
                {i % 2 ? <TrendingUp size={15} className="mt-0.5 text-sky-400" /> : <CheckCircle2 size={15} className="mt-0.5 text-emerald-400" />}
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}
