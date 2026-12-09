import { useMemo } from 'react'
import {
  Background, Controls, MarkerType, MiniMap, ReactFlow,
  Handle, Position, type Edge, type Node, type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { CtxGraphLink, CtxGraphNode } from '../../api/types'
import { cx } from '../../utils/cx'

type Kind = 'entity' | 'event' | 'action' | 'result' | string
type CgData = { label: string; kind: Kind; detail?: string; selected: boolean }
type CgNode = Node<CgData, 'cg'>

const ROW_Y: Record<string, number> = {
  entity: 40,
  action: 200,
  event: 360,
  result: 520,
}
const ROW_ORDER = ['entity', 'action', 'event', 'result'] as const
const COL_GAP = 200
const START_X = 40

function CgCard({ data }: NodeProps<CgNode>) {
  return (
    <div className={cx('cg-node', `is-${data.kind}`, data.selected && 'is-on')}>
      <Handle type="target" position={Position.Top} className="cg-node__handle" />
      <em>{data.kind}</em>
      <strong>{data.label}</strong>
      {data.detail ? <span>{data.detail}</span> : null}
      <Handle type="source" position={Position.Bottom} className="cg-node__handle" />
    </div>
  )
}

const NODE_TYPES = { cg: CgCard }

function layout(nodes: CtxGraphNode[], links: CtxGraphLink[]): { nodes: CgNode[]; edges: Edge[] } {
  const byKind: Record<string, CtxGraphNode[]> = { entity: [], action: [], event: [], result: [] }
  for (const n of nodes) {
    const k = ROW_ORDER.includes(n.kind as typeof ROW_ORDER[number]) ? n.kind : 'entity'
    byKind[k] = byKind[k] || []
    byKind[k].push(n)
  }
  const flowNodes: CgNode[] = []
  for (const kind of ROW_ORDER) {
    const row = byKind[kind] || []
    row.forEach((n, i) => {
      flowNodes.push({
        id: n.id,
        type: 'cg',
        position: { x: START_X + i * COL_GAP, y: ROW_Y[kind] ?? 40 },
        data: {
          label: n.label,
          kind: n.kind,
          detail: n.detail,
          selected: false,
        },
        draggable: true,
      })
    })
  }
  const known = new Set(flowNodes.map((n) => n.id))
  const flowEdges: Edge[] = links
    .filter((l) => known.has(l.source) && known.has(l.target))
    .map((l, i) => ({
      id: `e-${i}-${l.source}-${l.target}`,
      source: l.source,
      target: l.target,
      label: l.label,
      type: 'smoothstep',
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
      className: cx('cg-edge', l.kind === 'map' ? 'is-map' : 'is-context'),
      labelBgPadding: [5, 2] as [number, number],
      labelBgBorderRadius: 4,
    }))
  return { nodes: flowNodes, edges: flowEdges }
}

/** Layered production diagram: entities → actions → events → results. */
export function ContextGraph({
  nodes,
  links,
  selectedId,
  onSelect,
}: {
  nodes: CtxGraphNode[]
  links: CtxGraphLink[]
  selectedId: string | null
  onSelect: (node: CtxGraphNode | null) => void
}) {
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes])
  const { nodes: flowNodes, edges } = useMemo(() => {
    const laid = layout(nodes, links)
    return {
      nodes: laid.nodes.map((n) => ({
        ...n,
        data: { ...n.data, selected: n.id === selectedId },
      })),
      edges: laid.edges,
    }
  }, [nodes, links, selectedId])

  return (
    <div className="cg-flow" aria-label="Context graph">
      <ReactFlow
        nodes={flowNodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        minZoom={0.2}
        maxZoom={1.6}
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
        colorMode="dark"
        onNodeClick={(_, node) => onSelect(byId.get(node.id) ?? null)}
        onPaneClick={() => onSelect(null)}
      >
        <Background gap={20} size={1} color="#3f3f46" />
        <MiniMap
          pannable zoomable
          className="cg-flow__minimap"
          style={{ width: 140, height: 96 }}
          bgColor="#09090b"
          nodeColor={(n) => {
            const k = (n.data as CgData | undefined)?.kind
            if (k === 'action') return '#ffe600'
            if (k === 'event') return '#6fbf8a'
            if (k === 'result') return '#a78bfa'
            return '#2a78d6'
          }}
          maskColor="rgba(9,9,11,0.55)"
        />
        <Controls showInteractive={false} className="cg-flow__controls" />
      </ReactFlow>
      <ul className="cg-legend" aria-label="Layers">
        <li><i className="is-entity" />Entity</li>
        <li><i className="is-action" />Action</li>
        <li><i className="is-event" />Event</li>
        <li><i className="is-result" />Result</li>
      </ul>
    </div>
  )
}
