import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { KgPicture } from '../../api/types'

type GNode = KgPicture['nodes'][number]
type GEdge = KgPicture['edges'][number]

type SimNode = {
  id: string
  set: string
  key: string
  thing: string
  label?: string | null
  deg: number
  x?: number
  y?: number
  z?: number
}

type SimLink = {
  id: string
  source: string | SimNode
  target: string | SimNode
  label: string
}

const BG = '#1d1d21'

function asNode(n: string | SimNode, map: Map<string, SimNode>): SimNode | null {
  return typeof n === 'object' && n ? n : map.get(String(n)) ?? null
}

function shortLabel(s: string | null | undefined, max = 28): string {
  const t = (s || '').trim()
  if (t.length <= max) return t
  return `${t.slice(0, max - 1)}…`
}

/**
 * Record-by-record as one cohesive 3D knowledge graph.
 * Live kg data only. Click a node to inspect; source is shown by the parent.
 */
export function InfraGraph({ nodes, edges, colours, selected, topicFilter, onSelect, onBackground }: {
  nodes: GNode[]
  edges: GEdge[]
  colours: Map<string, string>
  selected: string | null
  topicFilter?: string | null
  onSelect: (id: string) => void
  onBackground?: () => void
}) {
  const mount = useRef<HTMLDivElement | null>(null)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const graph = useRef<any>(null)
  const store = useRef<Map<string, SimNode>>(new Map())
  const fitted = useRef(false)
  const hoverRef = useRef<string | null>(null)
  const neighboursRef = useRef<Set<string>>(new Set())
  const topicRef = useRef<string | null>(topicFilter ?? null)
  const [hover, setHover] = useState<string | null>(null)

  const nodesRef = useRef(nodes)
  const edgesRef = useRef(edges)
  const coloursRef = useRef(colours)
  const selectedRef = useRef(selected)
  const onSelectRef = useRef(onSelect)
  const onBackgroundRef = useRef(onBackground)
  nodesRef.current = nodes
  edgesRef.current = edges
  coloursRef.current = colours
  selectedRef.current = selected
  onSelectRef.current = onSelect
  onBackgroundRef.current = onBackground
  topicRef.current = topicFilter ?? null

  const colourOf = useCallback((thing: string) => coloursRef.current.get(thing) ?? '#9a9aa6', [])

  const adjacency = useMemo(() => {
    const map = new Map<string, Set<string>>()
    for (const e of edges) {
      if (!map.has(e.source)) map.set(e.source, new Set())
      if (!map.has(e.target)) map.set(e.target, new Set())
      map.get(e.source)!.add(e.target)
      map.get(e.target)!.add(e.source)
    }
    return map
  }, [edges])

  const rebuildNeighbours = useCallback((id: string | null) => {
    if (!id) { neighboursRef.current = new Set(); return }
    const next = new Set<string>([id])
    adjacency.get(id)?.forEach((n) => next.add(n))
    neighboursRef.current = next
  }, [adjacency])

  const focusId = hover ?? selected
  const focusLabel = useMemo(() => {
    if (!focusId) return null
    const n = nodes.find((x) => x.id === focusId)
    return n ? shortLabel(n.label || n.key, 36) : null
  }, [focusId, nodes])

  const sync = useCallback(() => {
    const g = graph.current
    if (!g) return
    const map = store.current
    const incoming = new Set(nodesRef.current.map((n) => n.id))
    for (const id of [...map.keys()]) if (!incoming.has(id)) map.delete(id)

    // Place new nodes on a sphere so the whole set reads as one cloud
    const nCount = Math.max(nodesRef.current.length, 1)
    nodesRef.current.forEach((n, i) => {
      const existing = map.get(n.id)
      if (existing) {
        Object.assign(existing, { thing: n.thing, label: n.label, set: n.set, key: n.key })
        return
      }
      const phi = Math.acos(1 - 2 * ((i + 0.5) / nCount))
      const theta = Math.PI * (1 + Math.sqrt(5)) * i
      const r = 90 + (i % 7) * 6
      map.set(n.id, {
        id: n.id, set: n.set, key: n.key, thing: n.thing, label: n.label, deg: 0,
        x: r * Math.sin(phi) * Math.cos(theta),
        y: r * Math.sin(phi) * Math.sin(theta),
        z: r * Math.cos(phi),
      })
    })

    const deg = new Map<string, number>()
    edgesRef.current.forEach((e) => {
      deg.set(e.source, (deg.get(e.source) ?? 0) + 1)
      deg.set(e.target, (deg.get(e.target) ?? 0) + 1)
    })
    map.forEach((n) => { n.deg = deg.get(n.id) ?? 0 })

    const links: SimLink[] = edgesRef.current
      .filter((e) => map.has(e.source) && map.has(e.target) && e.source !== e.target)
      .map((e) => ({ id: e.id, source: e.source, target: e.target, label: e.label }))

    g.graphData({ nodes: [...map.values()], links })
    try { g.d3ReheatSimulation() } catch { /* noop */ }
  }, [])

  useEffect(() => {
    rebuildNeighbours(hoverRef.current ?? selected)
  }, [selected, topicFilter, rebuildNeighbours, adjacency])

  useEffect(() => {
    const el = mount.current
    let disposed = false
    let cleanupResize: (() => void) | undefined
    void (async () => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const ForceGraph3D: any = (await import('3d-force-graph')).default
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const THREE: any = await import('three')
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const SpriteText: any = (await import('three-spritetext')).default
      if (disposed || !el) return

      const g = new ForceGraph3D(el)
        .backgroundColor(BG)
        .showNavInfo(false)
        .nodeRelSize(5)
        .nodeVal((n: SimNode) => 2 + n.deg)
        .nodeOpacity(0.95)
        .nodeColor((n: SimNode) => {
          const focus = selectedRef.current || hoverRef.current
          const topic = topicRef.current
          const topicOk = !topic || n.thing === topic
          const lit = topicOk && (!focus || neighboursRef.current.has(n.id))
          if (!lit) return 'rgba(80,80,90,0.25)'
          return colourOf(n.thing)
        })
        .nodeLabel((n: SimNode) => `${n.label || n.key}\n${n.thing}`)
        .nodeThreeObject((n: SimNode) => {
          const colour = colourOf(n.thing)
          const group = new THREE.Group()
          const size = 2.2 + Math.sqrt(Math.max(n.deg, 1)) * 1.1
          const geo = new THREE.SphereGeometry(size, 16, 16)
          const mat = new THREE.MeshPhongMaterial({
            color: colour,
            emissive: colour,
            emissiveIntensity: 0.35,
            transparent: true,
            opacity: 0.95,
          })
          group.add(new THREE.Mesh(geo, mat))

          // Soft glow shell
          const glow = new THREE.Mesh(
            new THREE.SphereGeometry(size * 1.55, 12, 12),
            new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.12 }),
          )
          group.add(glow)

          const text = new SpriteText(shortLabel(n.label || n.key, 22))
          text.color = colour
          text.textHeight = 3.2 + Math.min(n.deg, 8) * 0.25
          text.backgroundColor = 'rgba(0,0,0,0)'
          text.padding = 0
          text.position.y = size + 4
          group.add(text)

          return group
        })
        .nodeThreeObjectExtend(false)
        .linkWidth((l: SimLink) => {
          const focus = selectedRef.current || hoverRef.current
          const s = asNode(l.source, store.current)
          const t = asNode(l.target, store.current)
          if (!s || !t) return 0.4
          const active = !focus || s.id === focus || t.id === focus
          return active ? 1.4 : 0.35
        })
        .linkColor((l: SimLink) => {
          const focus = selectedRef.current || hoverRef.current
          const topic = topicRef.current
          const s = asNode(l.source, store.current)
          const t = asNode(l.target, store.current)
          if (!s || !t) return 'rgba(255,255,255,0.08)'
          const topicOk = !topic || s.thing === topic || t.thing === topic
          if (!topicOk) return 'rgba(255,255,255,0.04)'
          const active = !focus || s.id === focus || t.id === focus
          return active ? colourOf(s.thing) : 'rgba(255,255,255,0.12)'
        })
        .linkOpacity(0.75)
        .linkDirectionalParticles(2)
        .linkDirectionalParticleWidth(1.6)
        .linkDirectionalParticleSpeed(0.006)
        .linkDirectionalParticleColor((l: SimLink) => {
          const s = asNode(l.source, store.current)
          return s ? colourOf(s.thing) : '#ffe600'
        })
        .onNodeHover((n: SimNode | null) => {
          const id = n?.id ?? null
          hoverRef.current = id
          rebuildNeighbours(id ?? selectedRef.current)
          setHover(id)
          // Force colour refresh
          g.nodeColor(g.nodeColor())
          g.linkColor(g.linkColor())
          g.linkWidth(g.linkWidth())
        })
        .onNodeClick((n: SimNode) => onSelectRef.current(n.id))
        .onBackgroundClick(() => {
          hoverRef.current = null
          rebuildNeighbours(null)
          setHover(null)
          onBackgroundRef.current?.()
          g.nodeColor(g.nodeColor())
          g.linkColor(g.linkColor())
        })
        .cooldownTicks(100)
        .warmupTicks(40)
        .d3AlphaDecay(0.08)
        .d3VelocityDecay(0.4)
        .onEngineStop(() => {
          // Freeze in place until the user drags a node.
          try { g.d3AlphaTarget(0) } catch { /* noop */ }
          if (!fitted.current) {
            try { g.zoomToFit(900, 80) } catch { /* noop */ }
            fitted.current = true
          }
        })

      // Pull everything into one cohesive 3D cloud
      g.d3Force('charge')?.strength(-160)
      g.d3Force('link')?.distance(42).strength(0.9)
      g.d3Force('center')?.strength(0.45)
      try {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const d3f: any = await import('d3-force-3d')
        if (d3f.forceRadial) g.d3Force('radial', d3f.forceRadial(36).strength(0.18))
      } catch { /* optional */ }

      graph.current = g
      sync()
      const resize = () => g.width(el.clientWidth).height(el.clientHeight)
      resize()
      const ro = new ResizeObserver(resize)
      ro.observe(el)
      cleanupResize = () => ro.disconnect()
    })()
    return () => {
      disposed = true
      cleanupResize?.()
      try { graph.current?._destructor?.() } catch { /* gone */ }
      graph.current = null
      if (el) el.innerHTML = ''
    }
  }, [colourOf, sync, rebuildNeighbours])

  useEffect(() => {
    fitted.current = false
    sync()
  }, [nodes, edges, sync])

  useEffect(() => {
    const g = graph.current
    if (!g) return
    g.nodeColor(g.nodeColor())
    g.linkColor(g.linkColor())
    g.linkWidth(g.linkWidth())
  }, [selected, topicFilter, hover])

  return (
    <div className="kginfra-wrap">
      <div ref={mount} className="kginfra kginfra--3d" aria-label="3D knowledge graph" />
      <div className="kginfra-hud" aria-hidden="true">
        <span className="kginfra-hud__stats">
          {nodes.length} records · {edges.length} links · {new Set(nodes.map((n) => n.thing)).size} kinds
        </span>
        {focusLabel ? (
          <span className="kginfra-hud__focus">
            <i style={{ background: colourOf(nodes.find((n) => n.id === focusId)?.thing ?? '') }} />
            {focusLabel}
          </span>
        ) : (
          <span className="kginfra-hud__hint">Drag to orbit · scroll to zoom · click a record</span>
        )}
      </div>
    </div>
  )
}
