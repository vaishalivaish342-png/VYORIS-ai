import React, { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { CheckSquare, ShieldCheck, Wrench } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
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
import type { InvestigationItem, RemediationStrategyItem } from '../types'

export default function RemediationPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const incFilter = params.get('incidentId') || ''

  const [strategies, setStrategies] = useState<RemediationStrategyItem[]>([])
  const [investigations, setInvestigations] = useState<InvestigationItem[]>([])
  const [selectedInvId, setSelectedInvId] = useState('')
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [submittingId, setSubmittingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const qs = incFilter ? `?incident_id=${encodeURIComponent(incFilter)}` : ''
      const [stratList, invList] = await Promise.all([
        apiRequest<RemediationStrategyItem[]>(`/remediation/strategies${qs}`),
        apiRequest<InvestigationItem[]>('/investigations'),
      ])
      setStrategies(stratList)
      setInvestigations(invList)
      if (invList.length > 0 && !selectedInvId) {
        setSelectedInvId(invList[0].id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load remediation strategies.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const handleGenerate = async () => {
    if (!selectedInvId) return
    setGenerating(true)
    setError(null)
    try {
      await apiRequest('/remediation/generate', {
        method: 'POST',
        body: JSON.stringify({ investigation_id: selectedInvId }),
      })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate remediation strategies.')
    } finally {
      setGenerating(false)
    }
  }

  const handleSendToApproval = async (strategyId: string) => {
    setSubmittingId(strategyId)
    setError(null)
    try {
      await apiRequest('/remediation/submit-for-approval', {
        method: 'POST',
        body: JSON.stringify({ strategy_id: strategyId }),
      })
      navigate('/approvals')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit for approval.')
    } finally {
      setSubmittingId(null)
    }
  }

  if (loading) return <PageSkeleton />

  const comparisonData = strategies.map((s) => ({
    name: s.title.slice(0, 22),
    InherentRisk: s.inherent_risk_score,
    ResidualRisk: s.residual_risk_score,
    Feasibility: s.feasibility_score,
    Reversibility: s.reversibility_score,
  }))

  return (
    <div>
      <PageHeader
        title="Layer 3 — Remediation Decision Support"
        description="Evidence-linked strategy comparison, risk assessment, validation & rollback planning. Strictly read-only (execution_allowed = false)."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedInvId}
              onChange={(e) => setSelectedInvId(e.target.value)}
              className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
            >
              <option value="">Select investigation...</option>
              {investigations.map((inv) => (
                <option key={inv.id} value={inv.id}>
                  {inv.incident_code} — {inv.status}
                </option>
              ))}
            </select>
            <Button onClick={handleGenerate} loading={generating} disabled={!selectedInvId}>
              <Wrench className="h-4 w-4" /> Generate Plan
            </Button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {strategies.length === 0 ? (
        <Card className="p-8">
          <EmptyState
            icon={<Wrench className="h-6 w-6" />}
            title="No remediation strategies generated yet"
            description="Complete a Layer 2 investigation first, then generate evidence-based remediation strategies for comparison and human approval."
            action={
              <Link to="/investigation" className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600">
                Go to Investigation
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-5">
          <Card>
            <CardHeader
              title="Strategy Risk & Feasibility Comparison"
              subtitle="Lower residual risk and higher feasibility/reversibility indicate safer human-led options"
              action={
                <Badge tone="success">
                  <ShieldCheck className="h-3.5 w-3.5" /> Read-Only · No Auto-Execution
                </Badge>
              }
            />
            <div className="h-64 p-4">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={comparisonData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EFECF8" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#7D82A1' }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#7D82A1' }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="InherentRisk" fill="#F43F5E" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="ResidualRisk" fill="#F59E0B" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Feasibility" fill="#6D4AFF" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Reversibility" fill="#10B981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <div className="space-y-4">
            {strategies.map((s) => (
              <Card key={s.id} className={s.is_recommended ? 'ring-2 ring-brand-400/50' : ''}>
                <CardHeader
                  title={s.title}
                  subtitle={`${s.incident_code || ''} · ${s.strategy_type.replace(/_/g, ' ')} · ${s.estimated_effort}`}
                  action={
                    <div className="flex flex-wrap items-center gap-2">
                      {s.is_recommended && <Badge tone="brand">Recommended</Badge>}
                      <Badge tone="neutral">execution_allowed: false</Badge>
                      <Button
                        size="sm"
                        loading={submittingId === s.id}
                        onClick={() => handleSendToApproval(s.id)}
                      >
                        <CheckSquare className="h-3.5 w-3.5" /> Submit for Human Approval
                      </Button>
                    </div>
                  }
                />
                <div className="p-5 space-y-4 text-xs">
                  <p className="text-sm text-navy-700">{s.description}</p>
                  <div className="rounded-xl bg-brand-50/60 p-3 text-navy-700">
                    <span className="font-semibold text-brand-800">Reasoning: </span>
                    {s.recommendation_reasoning}
                    {s.uncertainty_note && <p className="mt-1 text-[11px] text-navy-500">Uncertainty: {s.uncertainty_note}</p>}
                  </div>

                  {/* Risk & Scores Strip */}
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                    <div className="rounded-xl bg-rose-50/70 p-3">
                      <p className="text-rose-700">Inherent Risk</p>
                      <p className="mt-1 text-base font-semibold text-rose-900">{s.inherent_risk_score}/100</p>
                    </div>
                    <div className="rounded-xl bg-amber-50/70 p-3">
                      <p className="text-amber-700">Residual Risk</p>
                      <p className="mt-1 text-base font-semibold text-amber-900">{s.residual_risk_score}/100</p>
                    </div>
                    <div className="rounded-xl bg-brand-50/70 p-3">
                      <p className="text-brand-700">Feasibility</p>
                      <p className="mt-1 text-base font-semibold text-brand-900">{s.feasibility_score}/100</p>
                    </div>
                    <div className="rounded-xl bg-emerald-50/70 p-3">
                      <p className="text-emerald-700">Reversibility</p>
                      <p className="mt-1 text-base font-semibold text-emerald-900">{s.reversibility_score}/100</p>
                    </div>
                    <div className="rounded-xl bg-lavender-50 p-3">
                      <p className="text-navy-500">Business Impact</p>
                      <div className="mt-1.5"><StatusBadge status={s.business_impact_level} /></div>
                    </div>
                  </div>

                  {/* What-if, Validation & Rollback */}
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                    <div className="rounded-xl border border-[#EAE6F6] p-3.5">
                      <p className="font-semibold text-navy-900">What-If Recovery Outlook</p>
                      <p className="mt-1 text-navy-600">{String(s.what_if_analysis?.qualitative_recovery_outlook || '—')}</p>
                      <p className="mt-1 text-navy-500">
                        Projected risk reduction: <strong>{String(s.what_if_analysis?.projected_risk_reduction_pct ?? '—')}%</strong>
                      </p>
                      <p className="mt-1 text-[11px] text-navy-400">
                        Downtime note: {String(s.what_if_analysis?.expected_downtime_note || '—')}
                      </p>
                    </div>

                    <div className="rounded-xl border border-[#EAE6F6] p-3.5">
                      <p className="font-semibold text-navy-900">Validation Plan</p>
                      <p className="mt-1 text-[11px] text-navy-400">Window: {s.validation_plan?.observation_window}</p>
                      <ul className="mt-1.5 list-disc pl-4 space-y-1 text-navy-600">
                        {(s.validation_plan?.post_checks || []).map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-xl border border-[#EAE6F6] p-3.5">
                      <p className="font-semibold text-navy-900">Rollback Plan (Manual Only)</p>
                      <p className="mt-1 text-[11px] text-navy-400">Est. rollback: {s.rollback_plan?.estimated_rollback_time}</p>
                      <ul className="mt-1.5 list-disc pl-4 space-y-1 text-navy-600">
                        {(s.rollback_plan?.rollback_steps || []).slice(0, 3).map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
