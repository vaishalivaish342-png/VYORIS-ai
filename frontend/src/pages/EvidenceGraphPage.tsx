import React, { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { GitBranch, RefreshCw } from 'lucide-react'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  StatusBadge,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import type { GraphNode, GraphResponse, IncidentItem } from '../types'

const COLUMN_ORDER: Record<string, number> = {
  service: 0,
  evidence: 1,
  incident: 2,
  hypothesis: 3,
  root_cause: 3,
  remediation: 4,
}

const NODE_COLORS: Record<string, { fill: string; stroke: string; text: string }> = {
  service: { fill: '#EFF6FF', stroke: '#3B82F6', text: '#1E40AF' },
  evidence: { fill: '#ECFDF5', stroke: '#10B981', text: '#065F46' },
  incident: { fill: '#FFF1F2', stroke: '#F43F5E', text: '#9F1239' },
  hypothesis: { fill: '#F5F3FF', stroke: '#8B5CF6', text: '#5B21B6' },
  root_cause: { fill: '#EDE9FE', stroke: '#5A38E6', text: '#372097' },
  remediation: { fill: '#FFFBEB', stroke: '#F59E0B', text: '#92400E' },
}

export default function EvidenceGraphPage() {
  const [params] = useSearchParams()
  const [incidents, setIncidents] = useState<IncidentItem[]>([])
  const [incidentId, setIncidentId] = useState(params.get('incidentId') || '')
  const [graph, setGraph] = useState<GraphResponse | null>(null)
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async (targetInc = incidentId) => {
    setLoading(true)
    setError(null)
    try {
      const qs = targetInc ? `?incident_id=${encodeURIComponent(targetInc)}` : ''
      const [incRes, gRes] = await Promise.all([
        apiRequest<{ items: IncidentItem[] }>('/incidents?page=1&page_size=50'),
        apiRequest<GraphResponse>(`/evidence-graph${qs}`),
      ])
      setIncidents(incRes.items)
      setGraph(gRes)
      setSelectedNode(gRes.nodes[0] || null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load evidence graph.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  // Deterministic layered layout computed purely from actual returned nodes/edges
  const layout = useMemo(() => {
    if (!graph || graph.nodes.length === 0) return { pos: new Map<string, { x: number; y: number }>(), width: 960, height: 420 }
    const buckets: Record<number, GraphNode[]> = {}
    graph.nodes.forEach((n) => {
      const col = COLUMN_ORDER[n.type] ?? 2
      if (!buckets[col]) buckets[col] = []
      buckets[col].push(n)
    })
    const maxRows = Math.max(...Object.values(buckets).map((b) => b.length), 1)
    const width = 1040
    const height = Math.max(420, maxRows * 88 + 90)
    const pos = new Map<string, { x: number; y: number }>()
    const colXs = [105, 315, 520, 725, 935]

    Object.entries(buckets).forEach(([colStr, items]) => {
      const col = Number(colStr)
      const x = colXs[col] ?? 520
      const spacing = (height - 80) / Math.max(items.length, 1)
      items.forEach((node, idx) => {
        pos.set(node.id, { x, y: 40 + spacing * idx + spacing / 2 })
      })
    })
    return { pos, width, height }
  }, [graph])

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Evidence Graph"
        description="Interactive causal graph built dynamically from persisted incidents, logs, metrics, dependencies, hypotheses, and remediation plans."
        actions={
          <>
            <select
              value={incidentId}
              onChange={(e) => {
                setIncidentId(e.target.value)
                void load(e.target.value)
              }}
              className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
            >
              <option value="">All persisted records</option>
              {incidents.map((i) => (
                <option key={i.id} value={i.id}>{i.incident_code} — {i.title.slice(0, 36)}</option>
              ))}
            </select>
            <Button variant="secondary" size="sm" onClick={() => load()}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={() => load()} />}

      {!graph || graph.node_count === 0 ? (
        <Card className="p-8">
          <EmptyState
            icon={<GitBranch className="h-6 w-6" />}
            title="No graph nodes or relationships exist yet"
            description="VYORIS never renders hardcoded demo graphs. Upload logs, telemetry, or dependencies and run an investigation to generate a real causal graph."
            action={
              <Link to="/data-sources" className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600">
                Upload Data
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-4">
          <Card className="lg:col-span-3">
            <CardHeader
              title="Dynamic Relationship Graph"
              subtitle={`${graph.node_count} node(s) · ${graph.edge_count} edge(s)`}
              action={
                <div className="flex flex-wrap gap-1.5 text-[10px]">
                  {Object.keys(NODE_COLORS).map((t) => (
                    <span key={t} className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 border" style={{ background: NODE_COLORS[t].fill, borderColor: NODE_COLORS[t].stroke, color: NODE_COLORS[t].text }}>
                      {t.replace('_', ' ')}
                    </span>
                  ))}
                </div>
              }
            />
            <div className="overflow-x-auto p-3">
              <svg
                viewBox={`0 0 ${layout.width} ${layout.height}`}
                className="w-full min-w-[780px] rounded-xl bg-lavender-50/40"
                style={{ height: `${Math.min(640, layout.height)}px` }}
              >
                <defs>
                  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                    <path d="M 0 0 L 10 5 L 0 10 z" fill="#A5A9C2" />
                  </marker>
                </defs>
                {/* Layer headers */}
                {[
                  { x: 105, t: 'SERVICES' },
                  { x: 315, t: 'EVIDENCE' },
                  { x: 520, t: 'INCIDENTS' },
                  { x: 725, t: 'HYPOTHESES' },
                  { x: 935, t: 'REMEDIATION' },
                ].map((h) => (
                  <text key={h.t} x={h.x} y={22} textAnchor="middle" fontSize="10" fontWeight="600" fill="#7D82A1" letterSpacing="0.06em">
                    {h.t}
                  </text>
                ))}

                {/* Edges */}
                {graph.edges.map((edge) => {
                  const s = layout.pos.get(edge.source)
                  const t = layout.pos.get(edge.target)
                  if (!s || !t) return null
                  const isContradict = edge.type === 'contradicts'
                  const isSupport = edge.type === 'supports'
                  const mx = (s.x + t.x) / 2
                  const my = (s.y + t.y) / 2
                  return (
                    <g key={edge.id}>
                      <line
                        x1={s.x}
                        y1={s.y}
                        x2={t.x}
                        y2={t.y}
                        stroke={isContradict ? '#E11D48' : isSupport ? '#10B981' : '#C4BCE6'}
                        strokeWidth={isSupport || isContradict ? 2 : 1.25}
                        strokeDasharray={isContradict ? '5 4' : undefined}
                        markerEnd="url(#arrow)"
                      />
                      <text x={mx} y={my - 4} textAnchor="middle" fontSize="8.5" fill="#7D82A1">
                        {edge.label}
                      </text>
                    </g>
                  )
                })}

                {/* Nodes */}
                {graph.nodes.map((node) => {
                  const p = layout.pos.get(node.id)
                  if (!p) return null
                  const palette = NODE_COLORS[node.type] || { fill: '#FFFFFF', stroke: '#94A3B8', text: '#1E293B' }
                  const isSel = selectedNode?.id === node.id
                  return (
                    <g
                      key={node.id}
                      transform={`translate(${p.x}, ${p.y})`}
                      onClick={() => setSelectedNode(node)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={-72}
                        y={-22}
                        width={144}
                        height={44}
                        rx={12}
                        fill={palette.fill}
                        stroke={palette.stroke}
                        strokeWidth={isSel ? 2.6 : 1.4}
                      />
                      <text x={0} y={-4} textAnchor="middle" fontSize="9" fontWeight="600" fill={palette.text}>
                        {node.type.replace('_', ' ').toUpperCase()}
                      </text>
                      <text x={0} y={11} textAnchor="middle" fontSize="10" fontWeight="500" fill="#141736">
                        {node.label.length > 21 ? `${node.label.slice(0, 19)}…` : node.label}
                      </text>
                    </g>
                  )
                })}
              </svg>
            </div>
          </Card>

          {/* Inspector & Blast Radius */}
          <div className="space-y-4">
            <Card>
              <CardHeader title="Node Details" subtitle="Click any node in the graph" />
              <div className="p-4 text-xs">
                {!selectedNode ? (
                  <p className="text-navy-400">No node selected.</p>
                ) : (
                  <div className="space-y-2">
                    <Badge tone="brand">{selectedNode.type.replace('_', ' ')}</Badge>
                    <p className="text-sm font-semibold text-navy-900 break-words">{selectedNode.label}</p>
                    <div className="space-y-1.5 pt-2 border-t border-[#F0EDF8]">
                      {Object.entries(selectedNode.metadata).map(([k, v]) => (
                        <div key={k}>
                          <span className="text-[10px] uppercase text-navy-400">{k.replace(/_/g, ' ')}</span>
                          <p className="text-navy-700 break-words">{v === null || v === undefined ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v)}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </Card>

            {graph.blast_radius && (
              <Card>
                <CardHeader title="Blast Radius" subtitle="Multi-hop dependency impact" />
                <div className="p-4 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-navy-500">Total impacted</span>
                    <Badge tone="warning">{graph.blast_radius.total_impacted_count} service(s)</Badge>
                  </div>
                  <p className="text-navy-500">{graph.blast_radius.note}</p>
                  {graph.blast_radius.impacted_downstream.map((d) => (
                    <div key={d.service} className="flex items-center justify-between rounded-lg bg-lavender-50 px-2.5 py-1.5">
                      <span className="font-medium text-navy-900">{d.service}</span>
                      <StatusBadge status={`hop ${d.hop_distance}`} />
                    </div>
                  ))}
                </div>
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
