import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Play, Search, ShieldAlert, Wrench } from 'lucide-react'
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
  Tabs,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { formatDateTime, formatPercent } from '../lib/utils'
import type { IncidentItem, InvestigationItem } from '../types'

export default function InvestigationPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const initialIncId = params.get('incidentId') || ''

  const [incidents, setIncidents] = useState<IncidentItem[]>([])
  const [investigations, setInvestigations] = useState<InvestigationItem[]>([])
  const [selectedIncId, setSelectedIncId] = useState(initialIncId)
  const [activeInv, setActiveInv] = useState<InvestigationItem | null>(null)
  const [tab, setTab] = useState('hypotheses')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [genRem, setGenRem] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = async (incId?: string) => {
    setLoading(true)
    setError(null)
    try {
      const [incRes, invList] = await Promise.all([
        apiRequest<{ items: IncidentItem[] }>('/incidents?page=1&page_size=50'),
        apiRequest<InvestigationItem[]>('/investigations'),
      ])
      setIncidents(incRes.items)
      setInvestigations(invList)
      const target = incId ?? selectedIncId
      if (target) {
        const match = invList.find((i) => i.incident_id === target)
        setActiveInv(match || invList[0] || null)
      } else {
        setActiveInv(invList[0] || null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load investigations.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load(initialIncId)
  }, [])

  const handleStart = async () => {
    const targetId = selectedIncId || incidents[0]?.id
    if (!targetId) {
      setError('Select a persisted incident before starting investigation.')
      return
    }
    setRunning(true)
    setError(null)
    try {
      const res = await apiRequest<InvestigationItem>('/investigations/start', {
        method: 'POST',
        body: JSON.stringify({ incident_id: targetId }),
      })
      setActiveInv(res)
      await load(targetId)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Investigation failed.')
    } finally {
      setRunning(false)
    }
  }

  const handleGenerateRemediation = async () => {
    if (!activeInv) return
    setGenRem(true)
    setError(null)
    try {
      await apiRequest('/remediation/generate', {
        method: 'POST',
        body: JSON.stringify({ investigation_id: activeInv.id }),
      })
      navigate(`/remediation?incidentId=${encodeURIComponent(activeInv.incident_id)}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate remediation strategies.')
    } finally {
      setGenRem(false)
    }
  }

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Layer 2 — Agentic Investigation"
        description="LangGraph multi-agent workflow grounding root cause hypotheses strictly in retrieved logs, metrics, and dependencies."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedIncId}
              onChange={(e) => setSelectedIncId(e.target.value)}
              className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
            >
              <option value="">Select incident...</option>
              {incidents.map((i) => (
                <option key={i.id} value={i.id}>{i.incident_code} — {i.title.slice(0, 42)}</option>
              ))}
            </select>
            <Button onClick={handleStart} loading={running} disabled={incidents.length === 0}>
              <Play className="h-4 w-4" /> Start Investigation
            </Button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={() => load()} />}

      {!activeInv ? (
        <Card className="p-8">
          <EmptyState
            icon={<Search className="h-6 w-6" />}
            title="No investigation has been started."
            description={
              incidents.length === 0
                ? 'Submit an incident signal or run Layer 1 detection first, then initiate a LangGraph investigation.'
                : 'Select an incident above and click Start Investigation to execute the coordinated multi-agent workflow.'
            }
            action={
              incidents.length === 0 ? (
                <Link to="/incidents" className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600">
                  Go to Incidents
                </Link>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <div className="space-y-5">
          {/* Summary Banner */}
          <Card className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5 max-w-3xl">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-brand-700">{activeInv.incident_code}</span>
                  <StatusBadge status={activeInv.status} />
                  <Badge tone={activeInv.llm_mode === 'llm_assisted' ? 'brand' : 'neutral'}>
                    Mode: {activeInv.llm_mode.replace(/_/g, ' ')}
                  </Badge>
                  {activeInv.overall_confidence !== null && activeInv.overall_confidence !== undefined && (
                    <Badge tone="info">Confidence: {formatPercent(activeInv.overall_confidence)}</Badge>
                  )}
                </div>
                <h3 className="text-base font-semibold text-navy-900">{activeInv.incident_title}</h3>
                <p className="text-sm text-navy-600 leading-relaxed">{activeInv.summary}</p>
                {activeInv.abstained && (
                  <div className="mt-2 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{activeInv.abstain_reason || 'Insufficient information to identify the root cause.'}</span>
                  </div>
                )}
                <p className="text-[11px] text-navy-400">
                  {activeInv.llm_status} · {activeInv.uncertainty_note}
                </p>
              </div>
              <div className="flex flex-col gap-2">
                <Button onClick={handleGenerateRemediation} loading={genRem}>
                  <Wrench className="h-4 w-4" /> Send to Layer 3 Remediation
                </Button>
                <Link
                  to={`/evidence-graph?incidentId=${encodeURIComponent(activeInv.incident_id)}`}
                  className="inline-flex items-center justify-center rounded-xl border border-[#DFDAEE] bg-white px-4 py-2 text-xs font-medium text-navy-700 hover:bg-lavender-50"
                >
                  Open Evidence Graph
                </Link>
              </div>
            </div>
          </Card>

          <Tabs
            active={tab}
            onChange={setTab}
            tabs={[
              { id: 'hypotheses', label: 'Hypotheses Tournament', count: activeInv.hypotheses.length },
              { id: 'evidence', label: 'Evidence & Facts', count: activeInv.evidence.length },
              { id: 'timeline', label: 'Timeline', count: activeInv.timeline.length },
              { id: 'gaps', label: 'Missing Info & Blast Radius', count: activeInv.missing_information.length },
              { id: 'agents', label: 'Agent Steps', count: activeInv.agent_executions.length },
            ]}
          />

          {tab === 'hypotheses' && (
            <div className="space-y-4">
              {activeInv.hypotheses.length === 0 ? (
                <Card className="p-6">
                  <EmptyState
                    title="Insufficient information to identify the root cause."
                    description="Zero root cause hypotheses could be grounded in available evidence."
                  />
                </Card>
              ) : (
                activeInv.hypotheses.map((h) => (
                  <Card key={h.id} className="p-5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={h.rank === 1 ? 'brand' : 'neutral'}>Rank #{h.rank}</Badge>
                          <StatusBadge status={h.status} />
                          <Badge tone="warning">Hypothesis — NOT verified fact</Badge>
                          {h.suspected_service && <Badge tone="info">Service: {h.suspected_service}</Badge>}
                        </div>
                        <h4 className="mt-2 text-sm font-semibold text-navy-900">{h.title}</h4>
                      </div>
                      <div className="text-right">
                        <p className="text-lg font-semibold text-brand-600">{formatPercent(h.confidence_score)}</p>
                        <p className="text-[10px] uppercase text-navy-400">Uncertainty: {h.uncertainty_level}</p>
                      </div>
                    </div>
                    <p className="mt-2 text-xs text-navy-600">{h.description}</p>
                    <p className="mt-1 text-xs text-navy-500">{h.reasoning}</p>
                    {h.counterfactual_assessment && (
                      <div className="mt-3 rounded-xl bg-lavender-50 p-3 text-xs text-navy-700">
                        <span className="font-semibold text-navy-900">Counterfactual check: </span>
                        {h.counterfactual_assessment}
                      </div>
                    )}
                    <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
                      <div className="rounded-xl border border-emerald-200/70 bg-emerald-50/40 p-3">
                        <p className="font-semibold text-emerald-800">Supporting Evidence ({h.supporting_evidence.length})</p>
                        <ul className="mt-1.5 space-y-1">
                          {h.supporting_evidence.map((e) => (
                            <li key={e.id} className="text-navy-700">
                              <span className="font-mono text-[10px] font-semibold text-emerald-700">{e.evidence_code}</span>: {e.observation_summary}
                            </li>
                          ))}
                        </ul>
                      </div>
                      <div className="rounded-xl border border-rose-200/70 bg-rose-50/40 p-3">
                        <p className="font-semibold text-rose-800">Contradicting Evidence ({h.contradicting_evidence.length})</p>
                        {h.contradicting_evidence.length === 0 ? (
                          <p className="mt-1 text-navy-400">No direct contradicting signals retrieved.</p>
                        ) : (
                          <ul className="mt-1.5 space-y-1">
                            {h.contradicting_evidence.map((e) => (
                              <li key={e.id} className="text-navy-700">
                                <span className="font-mono text-[10px] font-semibold text-rose-700">{e.evidence_code}</span>: {e.observation_summary}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  </Card>
                ))
              )}
            </div>
          )}

          {tab === 'evidence' && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <Card>
                <CardHeader title="Observed Facts" subtitle="Directly grounded in stored logs, metrics, and user inputs" />
                <div className="p-5 space-y-2 text-xs">
                  {activeInv.facts.length === 0 ? (
                    <p className="text-navy-400">No evidence is available.</p>
                  ) : (
                    activeInv.facts.map((f, idx) => (
                      <div key={idx} className="flex items-start gap-2 rounded-lg bg-emerald-50/60 p-2.5">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                        <span className="text-navy-800">{f}</span>
                      </div>
                    ))
                  )}
                </div>
              </Card>
              <Card>
                <CardHeader title="Assumptions & Epistemic Boundaries" subtitle="Explicit separation from verified facts" />
                <div className="p-5 space-y-2 text-xs">
                  {activeInv.assumptions.map((a, idx) => (
                    <div key={idx} className="flex items-start gap-2 rounded-lg bg-amber-50/60 p-2.5">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                      <span className="text-navy-800">{a}</span>
                    </div>
                  ))}
                </div>
              </Card>
            </div>
          )}

          {tab === 'timeline' && (
            <Card>
              <CardHeader title="Reconstructed Timeline" subtitle="Ordered strictly by observed source timestamps" />
              <div className="p-5">
                {activeInv.timeline.length === 0 ? (
                  <EmptyState title="No timestamped events" description="Observed signals lacked timestamps. Upload timestamped logs/metrics for chronological reconstruction." />
                ) : (
                  <div className="space-y-3 border-l-2 border-brand-200 pl-4">
                    {activeInv.timeline.map((ev, i) => (
                      <div key={i} className="relative">
                        <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full bg-brand-500 ring-4 ring-white" />
                        <p className="text-[11px] font-medium text-navy-400">
                          {formatDateTime(ev.timestamp)} · <span className="font-mono text-brand-700">{ev.evidence_code}</span> · {ev.source_type}
                        </p>
                        <p className="text-xs text-navy-800">{ev.summary}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          )}

          {tab === 'gaps' && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <Card>
                <CardHeader title="Missing Information" subtitle="Gaps limiting investigation certainty" />
                <div className="p-5 space-y-2 text-xs">
                  {activeInv.missing_information.length === 0 ? (
                    <p className="text-emerald-700">No major data-modality gaps detected.</p>
                  ) : (
                    activeInv.missing_information.map((m, idx) => (
                      <div key={idx} className="rounded-lg bg-amber-50 px-3 py-2 text-amber-900">{m}</div>
                    ))
                  )}
                </div>
              </Card>
              <Card>
                <CardHeader title="Blast Radius Summary" subtitle="Computed from persisted service dependencies" />
                <div className="p-5 text-xs space-y-3">
                  <div className="flex items-center gap-2">
                    <Badge tone="brand">Impacted count: {activeInv.blast_radius?.total_impacted_count ?? 0}</Badge>
                    <StatusBadge status={activeInv.blast_radius?.impact_band || 'localized'} />
                  </div>
                  <p className="text-navy-500">{activeInv.blast_radius?.note}</p>
                  {(activeInv.blast_radius?.impacted_downstream || []).length > 0 && (
                    <div className="space-y-1">
                      {activeInv.blast_radius!.impacted_downstream!.map((d) => (
                        <div key={d.service} className="flex justify-between rounded-lg border border-[#F0EDF8] px-3 py-1.5">
                          <span className="font-medium text-navy-900">{d.service}</span>
                          <span className="text-navy-400">Hop {d.hop_distance} ({d.relationship})</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Card>
            </div>
          )}

          {tab === 'agents' && (
            <Card>
              <CardHeader title="LangGraph Execution Trace" subtitle="Every agent recorded with actual duration and status" />
              <div className="overflow-x-auto p-4">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#EAE6F6] text-navy-400">
                    <tr>
                      <th className="py-2 pr-3 font-medium">#</th>
                      <th className="py-2 pr-3 font-medium">Agent</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 pr-3 font-medium">Duration</th>
                      <th className="py-2 font-medium">Started</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#F4F2FA]">
                    {activeInv.agent_executions.map((ex) => (
                      <tr key={ex.id}>
                        <td className="py-2.5 pr-3 text-navy-400">{ex.execution_order}</td>
                        <td className="py-2.5 pr-3 font-medium text-navy-900">{ex.agent_name}</td>
                        <td className="py-2.5 pr-3"><StatusBadge status={ex.status} /></td>
                        <td className="py-2.5 pr-3 font-mono text-navy-600">{ex.duration_ms ?? '—'} ms</td>
                        <td className="py-2.5 text-navy-400">{formatDateTime(ex.started_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {/* Investigation History Selector */}
          {investigations.length > 1 && (
            <Card>
              <CardHeader title="Investigation History" subtitle="Switch between completed LangGraph runs" />
              <div className="p-4 flex flex-wrap gap-2">
                {investigations.map((inv) => (
                  <button
                    key={inv.id}
                    onClick={() => setActiveInv(inv)}
                    className={`rounded-xl border px-3 py-2 text-xs text-left transition-colors ${activeInv.id === inv.id ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-[#EAE6F6] bg-white hover:bg-lavender-50'}`}
                  >
                    <span className="font-mono font-semibold">{inv.incident_code}</span> · {inv.status}
                  </button>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
