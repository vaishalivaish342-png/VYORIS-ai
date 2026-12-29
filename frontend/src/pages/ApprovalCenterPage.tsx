import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle2, CheckSquare, Search, ShieldCheck, XCircle } from 'lucide-react'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Modal,
  PageHeader,
  PageSkeleton,
  StatusBadge,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { useAuth } from '../lib/auth'
import { formatDateTime } from '../lib/utils'
import type { ApprovalPackageItem } from '../types'

export default function ApprovalCenterPage() {
  const { hasRole } = useAuth()
  const canDecide = hasRole('approver', 'admin')

  const [packages, setPackages] = useState<ApprovalPackageItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [modalPkg, setModalPkg] = useState<ApprovalPackageItem | null>(null)
  const [decision, setDecision] = useState<'approved' | 'rejected' | 'further_investigation_requested'>('approved')
  const [reasoning, setReasoning] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await apiRequest<ApprovalPackageItem[]>('/approvals/packages')
      setPackages(list)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load approval packages.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const openDecisionModal = (pkg: ApprovalPackageItem, choice: typeof decision) => {
    setModalPkg(pkg)
    setDecision(choice)
    setReasoning('')
    setError(null)
  }

  const submitDecision = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!modalPkg) return
    setSubmitting(true)
    setError(null)
    try {
      await apiRequest(`/approvals/packages/${modalPkg.id}/decide`, {
        method: 'POST',
        body: JSON.stringify({ decision, reasoning: reasoning.trim() }),
      })
      setNotice(`Decision '${decision.replace(/_/g, ' ')}' recorded in audit log. No infrastructure action was executed.`)
      setModalPkg(null)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record decision.')
    } finally {
      setSubmitting(false)
    }
  }

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Approval Center"
        description="Human oversight gate for remediation recommendations. Recording approval NEVER executes infrastructure operations."
        actions={
          <Badge tone="success">
            <ShieldCheck className="h-3.5 w-3.5" /> execution_allowed = false
          </Badge>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{notice}</span>
        </div>
      )}

      {packages.length === 0 ? (
        <Card className="p-8">
          <EmptyState
            icon={<CheckSquare className="h-6 w-6" />}
            title="No approval packages awaiting review"
            description="Submit a remediation strategy from Layer 3 Remediation to create a human review package here."
            action={
              <Link to="/remediation" className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600">
                Go to Remediation
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {packages.map((pkg) => (
            <Card key={pkg.id}>
              <CardHeader
                title={`${pkg.incident_code || 'Incident'} — ${pkg.strategy_title || 'Strategy'}`}
                subtitle={`Submitted ${formatDateTime(pkg.created_at)} · Package ID: ${pkg.id.slice(0, 8)}`}
                action={
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={pkg.incident_severity} />
                    <StatusBadge status={pkg.status} />
                    <Badge tone="neutral">execution_allowed: false</Badge>
                  </div>
                }
              />
              <div className="p-5 space-y-4 text-xs">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-xl bg-lavender-50/70 p-3.5">
                    <p className="font-semibold text-navy-900">Root Cause Summary (Layer 2)</p>
                    <p className="mt-1 text-navy-600">{pkg.root_cause_summary}</p>
                  </div>
                  <div className="rounded-xl bg-lavender-50/70 p-3.5">
                    <p className="font-semibold text-navy-900">Risk Summary</p>
                    <p className="mt-1 text-navy-600">{pkg.risk_summary}</p>
                  </div>
                  <div className="rounded-xl border border-[#EAE6F6] p-3.5">
                    <p className="font-semibold text-navy-900">Validation Plan</p>
                    <p className="mt-1 text-navy-600">{pkg.validation_summary}</p>
                  </div>
                  <div className="rounded-xl border border-[#EAE6F6] p-3.5">
                    <p className="font-semibold text-navy-900">Rollback Plan</p>
                    <p className="mt-1 text-navy-600">{pkg.rollback_summary}</p>
                  </div>
                </div>

                {pkg.evidence_refs.length > 0 && (
                  <div>
                    <p className="mb-1.5 font-semibold text-navy-800">Supporting Evidence ({pkg.evidence_refs.length})</p>
                    <div className="flex flex-wrap gap-1.5">
                      {pkg.evidence_refs.map((e) => (
                        <Badge key={e.id} tone="brand">
                          {e.evidence_code} ({e.source_type})
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}

                {pkg.status === 'pending' && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[#F0EDF8]">
                    {canDecide ? (
                      <>
                        <Button variant="success" size="sm" onClick={() => openDecisionModal(pkg, 'approved')}>
                          <CheckCircle2 className="h-3.5 w-3.5" /> Record Approval
                        </Button>
                        <Button variant="danger" size="sm" onClick={() => openDecisionModal(pkg, 'rejected')}>
                          <XCircle className="h-3.5 w-3.5" /> Reject
                        </Button>
                        <Button variant="secondary" size="sm" onClick={() => openDecisionModal(pkg, 'further_investigation_requested')}>
                          <Search className="h-3.5 w-3.5" /> Request Further Investigation
                        </Button>
                      </>
                    ) : (
                      <p className="text-amber-700">Only users with role &lsquo;approver&rsquo; or &lsquo;admin&rsquo; may record approval decisions.</p>
                    )}
                  </div>
                )}

                {pkg.decisions.length > 0 && (
                  <div className="space-y-2 pt-2 border-t border-[#F0EDF8]">
                    <p className="font-semibold text-navy-800">Recorded Human Decisions</p>
                    {pkg.decisions.map((d) => (
                      <div key={d.id} className="rounded-xl border border-[#EAE6F6] bg-white p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={d.decision} />
                          <span className="font-medium text-navy-900">{d.decided_by_name}</span>
                          <span className="text-navy-400">({d.decided_by_role}) · {formatDateTime(d.decided_at)}</span>
                        </div>
                        <p className="mt-1 text-navy-600">{d.reasoning}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(modalPkg)}
        title={`Record Decision: ${decision.replace(/_/g, ' ')}`}
        onClose={() => setModalPkg(null)}
      >
        <form onSubmit={submitDecision} className="space-y-4">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
            Safety Guarantee: Recording this decision updates the audit record only. Zero automated infrastructure commands will execute.
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-navy-700">Decision Reasoning (required)</label>
            <textarea
              required
              minLength={5}
              rows={4}
              value={reasoning}
              onChange={(e) => setReasoning(e.target.value)}
              placeholder="Explain why you are approving, rejecting, or requesting further investigation..."
              className="w-full rounded-xl border border-[#DFDAEE] p-3 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setModalPkg(null)}>Cancel</Button>
            <Button type="submit" loading={submitting}>Confirm &amp; Audit Decision</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
