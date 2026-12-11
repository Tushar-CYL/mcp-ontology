import { useMemo } from 'react'
import type { CtxGraphLink, CtxGraphNode } from '../../api/types'
import { EChart, type ChartOption } from '../../components/EChart'

const DEPTH: Record<string, number> = {
  entity: 0,
  action: 1,
  event: 2,
  result: 3,
}

/** Soft palette for dark canvas — muted, easy on the eyes. */
export const KIND_META: Record<string, { label: string; color: string }> = {
  entity: { label: 'Entities', color: '#8fa8c8' },
  action: { label: 'Actions', color: '#c9a66b' },
  event: { label: 'Events', color: '#7eb89a' },
  result: { label: 'Results', color: '#a895c0' },
}

const CAP: Record<string, number> = {
  entity: 10,
  action: 8,
  event: 8,
  result: 6,
}

const GENERIC_LABELS = new Set([
  'related', 'produces', 'does', 'leads to', 'related to', 'flows to', 'link',
])

export function kindOf(n: CtxGraphNode) {
  return DEPTH[n.kind] != null ? n.kind : 'entity'
}

function weightOf(n: CtxGraphNode) {
  const v = Number(n.value ?? n.weight ?? 1)
  return Number.isFinite(v) && v > 0 ? v : 1
}

function actionScore(n: CtxGraphNode) {
  const id = n.id || ''
  const label = (n.label || '').trim().toLowerCase()
  let score = weightOf(n)
  if (id.startsWith('act:')) score += 1_000
  if (id.startsWith('rel:')) score -= 500
  if (GENERIC_LABELS.has(label)) score -= 200
  if (n.detail) score += 50
  return score
}

export function pickNodes(nodes: CtxGraphNode[]) {
  const buckets: Record<string, CtxGraphNode[]> = {
    entity: [], action: [], event: [], result: [],
  }
  for (const n of nodes) buckets[kindOf(n)].push(n)
  const picked: CtxGraphNode[] = []
  for (const kind of Object.keys(CAP)) {
    const row = [...buckets[kind]]
    if (kind === 'action') row.sort((a, b) => actionScore(b) - actionScore(a))
    else row.sort((a, b) => weightOf(b) - weightOf(a))
    picked.push(...row.slice(0, CAP[kind]))
  }
  return picked
}

export function connectedIds(
  focusId: string | null,
  nodes: CtxGraphNode[],
  links: CtxGraphLink[],
) {
  if (!focusId) return new Set(nodes.map((n) => n.id))
  const keep = new Set<string>([focusId])
  let grew = true
  while (grew) {
    grew = false
    for (const l of links) {
      if (keep.has(l.source) && !keep.has(l.target)) {
        keep.add(l.target)
        grew = true
      }
      if (keep.has(l.target) && !keep.has(l.source)) {
        keep.add(l.source)
        grew = true
      }
    }
  }
  return keep
}

export function formatCtxValue(n: number) {
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (Math.abs(n) >= 10_000) return `${(n / 1_000).toFixed(1)}k`
  return n.toLocaleString()
}

function shortLabel(label: string, max = 18) {
  const t = (label || '').trim().replace(/\s+/g, ' ')
  if (t.length <= max) return t
  return `${t.slice(0, max - 1)}…`
}

export function displayLabel(n: CtxGraphNode, max = 20) {
  const raw = (n.label || '').trim()
  const detail = (n.detail || '').trim()
  if (GENERIC_LABELS.has(raw.toLowerCase()) && detail) {
    return shortLabel(detail.replace(/\s*→\s*/g, ' → '), max)
  }
  if (!raw && detail) return shortLabel(detail, max)
  return shortLabel(raw || n.id, max)
}

export function linkVerb(label: string | undefined) {
  const t = (label || '').trim().toLowerCase()
  if (!t || GENERIC_LABELS.has(t)) return 'linked'
  return shortLabel(label || 'linked', 14)
}

/** Neighbor groups for the right-side detail panel. */
export function flowNeighbors(
  focus: CtxGraphNode,
  nodes: CtxGraphNode[],
  links: CtxGraphLink[],
) {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const keep = connectedIds(focus.id, nodes, links)
  const related = nodes.filter((n) => keep.has(n.id))
  const groups: Array<{ kind: string; title: string; items: CtxGraphNode[] }> = [
    { kind: 'entity', title: 'Entities', items: [] },
    { kind: 'action', title: 'Actions', items: [] },
    { kind: 'event', title: 'Events', items: [] },
    { kind: 'result', title: 'Results', items: [] },
  ]
  for (const n of related) {
    const g = groups.find((x) => x.kind === kindOf(n))
    if (g) g.items.push(n)
  }
  for (const g of groups) {
    if (g.kind === 'action') g.items.sort((a, b) => actionScore(b) - actionScore(a))
    else g.items.sort((a, b) => weightOf(b) - weightOf(a))
  }
  const edges = links
    .filter((l) => keep.has(l.source) && keep.has(l.target))
    .map((l) => ({
      label: linkVerb(l.label),
      from: displayLabel(byId.get(l.source) || { id: l.source, label: l.source, kind: 'entity' } as CtxGraphNode, 24),
      to: displayLabel(byId.get(l.target) || { id: l.target, label: l.target, kind: 'entity' } as CtxGraphNode, 24),
    }))
  return { groups: groups.filter((g) => g.items.length), edges }
}

export function uniqueLinkLabels(links: CtxGraphLink[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const l of links) {
    const v = linkVerb(l.label)
    if (seen.has(v)) continue
    seen.add(v)
    out.push(v)
  }
  return out.sort((a, b) => a.localeCompare(b))
}

const KIND_ORDER = ['entity', 'action', 'event', 'result'] as const

/** Stable x/y so the chart never force-settles on open. */
function staticPositions(nodes: CtxGraphNode[]) {
  const buckets: Record<string, CtxGraphNode[]> = {
    entity: [], action: [], event: [], result: [],
  }
  for (const n of nodes) buckets[kindOf(n)].push(n)
  for (const kind of KIND_ORDER) {
    if (kind === 'action') buckets[kind].sort((a, b) => actionScore(b) - actionScore(a))
    else buckets[kind].sort((a, b) => weightOf(b) - weightOf(a))
  }
  const width = 920
  const height = 560
  const left = 90
  const right = width - 90
  const top = 56
  const bottom = height - 72
  const cols = KIND_ORDER.filter((k) => buckets[k].length)
  const pos = new Map<string, { x: number; y: number }>()
  cols.forEach((kind, ci) => {
    const row = buckets[kind]
    const x = cols.length === 1
      ? width / 2
      : left + (ci * (right - left)) / (cols.length - 1)
    row.forEach((n, ri) => {
      const y = row.length === 1
        ? (top + bottom) / 2
        : top + (ri * (bottom - top)) / (row.length - 1)
      // Slight stagger so dense columns don't look like a ruler.
      const wobble = (ri % 2 === 0 ? -1 : 1) * Math.min(18, 6 + ri)
      pos.set(n.id, { x: x + wobble, y })
    })
  })
  return pos
}

/**
 * Interactive context network: typed nodes, labelled links, fixed layout.
 */
export function ContextGraph({
  nodes,
  links,
  selectedId,
  onSelect,
  enabledKinds,
  enabledRels,
}: {
  nodes: CtxGraphNode[]
  links: CtxGraphLink[]
  selectedId: string | null
  onSelect: (node: CtxGraphNode | null) => void
  enabledKinds: Set<string>
  enabledRels: Set<string>
}) {
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes])
  const base = useMemo(() => {
    return pickNodes(nodes).filter((n) => enabledKinds.has(kindOf(n)))
  }, [nodes, enabledKinds])

  const edges = useMemo(() => {
    const ids = new Set(base.map((n) => n.id))
    return links.filter((l) => {
      if (!ids.has(l.source) || !ids.has(l.target)) return false
      return enabledRels.has(linkVerb(l.label))
    })
  }, [base, links, enabledRels])

  const keep = useMemo(
    () => connectedIds(selectedId, base, edges),
    [selectedId, base, edges],
  )

  // Remount only when the node/edge set changes — not on selection.
  const layoutKey = useMemo(() => {
    const ids = base.map((n) => n.id).sort().join('|')
    const rels = edges.map((e) => `${e.source}>${e.target}`).sort().join('|')
    return `${ids}::${rels}`
  }, [base, edges])

  const option = useMemo<ChartOption>(() => {
    const categories = Object.keys(KIND_META).map((k) => ({
      name: KIND_META[k].label,
      itemStyle: { color: KIND_META[k].color },
    }))
    const kindIndex: Record<string, number> = {
      entity: 0, action: 1, event: 2, result: 3,
    }
    const coords = staticPositions(base)

    const graphNodes = base.map((n) => {
      const kind = kindOf(n)
      const focused = selectedId === n.id
      const onPath = !selectedId || keep.has(n.id)
      const w = weightOf(n)
      // Keep sizes modest so labels sit cleanly below the bubble.
      const symbolSize = Math.max(26, Math.min(48, 20 + Math.log10(w + 9) * 10))
      const xy = coords.get(n.id) || { x: 0, y: 0 }
      return {
        id: n.id,
        name: n.id,
        value: w,
        category: kindIndex[kind] ?? 0,
        x: xy.x,
        y: xy.y,
        // Fixed layout — selection / filters must not reflow nodes.
        fixed: true,
        symbolSize: focused ? symbolSize + 4 : symbolSize,
        label: {
          show: true,
          position: 'bottom',
          distance: 12,
          formatter: () => displayLabel(n, kind === 'action' ? 16 : 14),
          color: '#d4d4d8',
          fontSize: focused ? 12 : 11,
          fontWeight: focused ? 650 : 500,
          align: 'center',
          verticalAlign: 'top',
          backgroundColor: 'transparent',
          padding: [2, 0, 0, 0],
        },
        itemStyle: {
          color: KIND_META[kind]?.color || '#8fa8c8',
          borderColor: focused ? 'rgba(255,255,255,0.85)' : 'rgba(11,18,32,0.55)',
          borderWidth: focused ? 2 : 1,
          opacity: onPath ? 1 : 0.2,
          shadowBlur: focused ? 12 : 0,
          shadowColor: 'rgba(201,166,107,0.28)',
        },
      }
    })

    const graphLinks = edges.map((l) => {
      const onPath = !selectedId || (keep.has(l.source) && keep.has(l.target))
      const verb = linkVerb(l.label)
      return {
        source: l.source,
        target: l.target,
        value: 1,
        label: {
          show: onPath && enabledRels.size <= 8,
          formatter: verb,
          color: '#a1a1aa',
          fontSize: 10,
        },
        lineStyle: {
          color: onPath ? 'rgba(255,255,255,0.22)' : 'rgba(255,255,255,0.06)',
          width: onPath ? 1.5 : 0.8,
          curveness: 0.18,
          opacity: onPath ? 0.9 : 0.25,
        },
      }
    })

    return {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        trigger: 'item',
        backgroundColor: '#1a1a22',
        borderColor: 'rgba(255,255,255,0.12)',
        textStyle: { color: '#f4f4f5', fontSize: 13 },
        formatter: (raw: unknown) => {
          const p = raw as {
            dataType?: string
            name?: string
            data?: { source?: string; target?: string; label?: { formatter?: string } }
          }
          if (p.dataType === 'edge' && p.data?.source && p.data?.target) {
            const a = byId.get(String(p.data.source))
            const b = byId.get(String(p.data.target))
            const verb = typeof p.data.label?.formatter === 'string'
              ? p.data.label.formatter
              : 'linked'
            return `${a ? displayLabel(a, 28) : p.data.source}<br/><span style="color:#c9a66b">${verb}</span><br/>${b ? displayLabel(b, 28) : p.data.target}`
          }
          const node = byId.get(String(p.name || ''))
          if (!node) return String(p.name || '')
          const bits = [
            `<b>${displayLabel(node, 40)}</b>`,
            `<span style="color:${KIND_META[kindOf(node)]?.color || '#aaa'}">${KIND_META[kindOf(node)]?.label || node.kind}</span>`,
          ]
          if (node.detail) bits.push(node.detail)
          if (node.value != null) bits.push(formatCtxValue(Number(node.value)))
          return bits.join('<br/>')
        },
      },
      series: [{
        type: 'graph',
        layout: 'none',
        roam: true,
        draggable: true,
        focusNodeAdjacency: true,
        categories,
        data: graphNodes,
        links: graphLinks,
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: [0, 8],
        animation: false,
        animationDuration: 0,
        animationDurationUpdate: 0,
        emphasis: {
          focus: 'adjacency',
          scale: false,
          lineStyle: { width: 2.5, color: '#c9a66b' },
          itemStyle: { borderColor: 'rgba(255,255,255,0.9)', borderWidth: 2 },
        },
        scaleLimit: { min: 0.4, max: 3 },
      }],
    }
  }, [base, edges, byId, selectedId, keep, enabledRels.size])

  const onEvents = useMemo(() => ({
    click: (raw: unknown) => {
      const p = raw as { dataType?: string; name?: string; data?: { id?: string } }
      if (p.dataType === 'edge') return
      const id = p.data?.id || p.name
      if (!id) return
      const node = byId.get(String(id))
      if (!node) return
      onSelect(selectedId === node.id ? null : node)
    },
  }), [byId, onSelect, selectedId])

  return (
    <div className="cg-net">
      <EChart
        key={layoutKey}
        className="cg-net__chart"
        option={option}
        ariaLabel="Context network of entities, actions, events and results"
        height="100%"
        onEvents={onEvents}
        notMerge={false}
      />
      <p className="cg-net__hint">
        Drag to explore · scroll to zoom · click a node for details
      </p>
    </div>
  )
}
