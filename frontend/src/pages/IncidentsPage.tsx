import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Plus, Search, Sparkles } from 'lucide-react'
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
import { formatDateTime } from '../lib/utils'
import type { IncidentItem } from '../types'

export default function IncidentsPage() {
  const navigate = useNavigate()
  const [incidents, setIncidents] = useState<IncidentItem[]>([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [severity, setSeverity] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<IncidentItem | null>(null)
  const [modalOpen, setModalOpen] = useState(false)
  const [startingInv, setStartingInv] = useState(false)

  // Manual incident submission form
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [formSeverity, setFormSeverity] = useState('high')
  const [classification, setClassification] = useState('unclassified')
  const [affectedServices, setAffectedServices] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const params = new URLSearchParams()
      if (search.trim()) params.set('search', search.trim())
      if (severity) params.set('severity', severity)
      if (statusFilter) params.set('status', statusFilter)
      const res = await apiRequest<{ total: number; items: IncidentItem[] }>(`/incidents?${params.toString()}`)
      setIncidents(res.items)
      setTotal(res.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load incidents.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const t = setTimeout(() => {
      void load()
    }, 200)
    return () => clearTimeout(t)
  }, [search, severity, statusFilter])

  const openDetail = async (id: string) => {
    try {
      const detail = await apiRequest<IncidentItem>(`/incidents/${id}`)
      setSelected(detail)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load incident details.')
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const created = await apiRequest<IncidentItem>('/incidents', {
        method: 'POST',
        body: JSON.stringify({
          title: title.trim(),
          description: description.trim(),
          severity: formSeverity,
          classification: classification.trim() || 'unclassified',
          affected_services: affectedServices.split(',').map((s) => s.trim()).filter(Boolean),
        }),
      })
      setModalOpen(false)
      setTitle('')
      setDescription('')
      setAffectedServices('')
      setSelected(created)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit incident.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleStartInvestigation = async (incId: string) => {
    setStartingInv(true)
    setError(null)
    try {
      await apiRequest('/investigations/start', {
        method: 'POST',
        body: JSON.stringify({ incident_id: incId }),
      })
      navigate(`/investigation?incidentId=${encodeURIComponent(incId)}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start investigation.')
    } finally {
      setStartingInv(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Incidents"
        description="Manage detected and submitted incidents through their complete auditable lifecycle."
        actions={
          <Button onClick={() => setModalOpen(true)}>
            <Plus className="h-4 w-4" /> Submit Incident
          </Button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {/* Filter Toolbar */}
      <Card className="mb-5 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-navy-300" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by code, title, or description..."
              className="w-full rounded-xl border border-[#DFDAEE] py-2 pl-9 pr-3 text-sm focus:border-brand-500 focus:outline-none"
            />
          </div>
          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
          >
            <option value="">All statuses</option>
            <option value="validated">Validated</option>
            <option value="detected">Detected</option>
            <option value="investigating">Investigating</option>
            <option value="diagnosed">Diagnosed</option>
            <option value="awaiting_approval">Awaiting Approval</option>
            <option value="decision_recorded">Decision Recorded</option>
            <option value="resolved">Resolved</option>
          </select>
          <Badge tone="neutral">{total} incident(s)</Badge>
        </div>
      </Card>

      {loading ? (
        <PageSkeleton />
      ) : incidents.length === 0 ? (
        <Card className="p-8">
          <EmptyState
            title="No incident data available. Upload a valid incident signal to begin."
            description="Submit an incident manually above, upload an incidents file in Data Sources, or run Layer 1 detection on ingested telemetry and logs."
            action={<Button onClick={() => setModalOpen(true)}>Submit Incident Signal</Button>}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
          <Card className="lg:col-span-3">
            <CardHeader title="Incident List" subtitle="Click an incident to inspect signals, evidence, and lifecycle history" />
            <div className="divide-y divide-[#F4F2FA]">
              {incidents.map((inc) => (
                <button
                  key={inc.id}
                  onClick={() => openDetail(inc.id)}
                  className={`w-full px-5 py-4 text-left transition-colors hover:bg-lavender-50 ${selected?.id === inc.id ? 'bg-brand-50/60' : ''}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-brand-700">{inc.incident_code}</span>
                      <StatusBadge status={inc.severity} />
                      <StatusBadge status={inc.status} />
                    </div>
                    <span className="text-[11px] text-navy-400">{formatDateTime(inc.created_at)}</span>
                  </div>
                  <p className="mt-1.5 text-sm font-medium text-navy-900">{inc.title}</p>
                  <p className="mt-1 text-xs text-navy-400 line-clamp-1">
                    Source: {inc.source} · Services: {inc.affected_services.join(', ') || 'unspecified'}
                  </p>
                </button>
              ))}
            </div>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader
              title={selected ? selected.incident_code : 'Incident Details'}
              subtitle={selected ? selected.classification.replace(/_/g, ' ') : 'Select an incident'}
              action={
                selected && (
                  <Button size="sm" loading={startingInv} onClick={() => handleStartInvestigation(selected.id)}>
                    <Sparkles className="h-3.5 w-3.5" /> Investigate
                  </Button>
                )
              }
            />
            <div className="p-5">
              {!selected ? (
                <p className="py-12 text-center text-xs text-navy-400">Select an incident row to view full details.</p>
              ) : (
                <div className="space-y-4 text-xs">
                  <div>
                    <p className="font-semibold text-sm text-navy-900">{selected.title}</p>
                    <p className="mt-1 text-navy-600 leading-relaxed">{selected.description}</p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <StatusBadge status={selected.severity} />
                    <StatusBadge status={selected.status} />
                    <Badge tone="neutral">execution_allowed: false</Badge>
                  </div>
                  {selected.detection_explanation && (
                    <div className="rounded-xl bg-lavender-50 p-3">
                      <p className="font-semibold text-navy-800">Detection Explanation</p>
                      <p className="mt-0.5 text-navy-600">{selected.detection_explanation}</p>
                    </div>
                  )}
                  <div>
                    <p className="mb-1.5 font-semibold text-navy-800">Linked Evidence ({selected.evidence?.length || 0})</p>
                    {(!selected.evidence || selected.evidence.length === 0) ? (
                      <p className="text-navy-400">No evidence linked yet.</p>
                    ) : (
                      <div className="space-y-1.5 max-h-40 overflow-y-auto">
                        {selected.evidence.map((ev) => (
                          <div key={ev.id} className="rounded-lg border border-[#F0EDF8] p-2">
                            <span className="font-mono text-[10px] font-semibold text-brand-700">{ev.evidence_code}</span>
                            <span className="ml-1.5 text-[10px] text-navy-400">{ev.source_type}</span>
                            <p className="mt-0.5 text-navy-700">{ev.observation_summary}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                  <div>
                    <p className="mb-1.5 font-semibold text-navy-800">Lifecycle History</p>
                    <div className="space-y-1.5">
                      {(selected.events || []).map((ev) => (
                        <div key={ev.id} className="border-l-2 border-brand-200 pl-3 py-0.5">
                          <p className="font-medium text-navy-800">
                            {ev.from_status ? `${ev.from_status} → ` : ''}{ev.to_status}
                          </p>
                          <p className="text-[11px] text-navy-400">{ev.actor_name} · {formatDateTime(ev.created_at)}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </Card>
        </div>
      )}

      <Modal open={modalOpen} title="Submit Incident Signal" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-navy-700">Incident Title</label>
            <input
              type="text"
              required
              minLength={3}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Concise description of the observed incident"
              className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-navy-700">Detailed Description / Observations</label>
            <textarea
              required
              minLength={5}
              rows={4}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Observed symptoms, timestamps, error messages..."
              className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-navy-700">Severity</label>
              <select
                value={formSeverity}
                onChange={(e) => setFormSeverity(e.target.value)}
                className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-sm"
              >
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
                <option value="info">Info</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-navy-700">Classification</label>
              <input
                type="text"
                value={classification}
                onChange={(e) => setClassification(e.target.value)}
                className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-navy-700">Affected Services (comma-separated)</label>
            <input
              type="text"
              value={affectedServices}
              onChange={(e) => setAffectedServices(e.target.value)}
              placeholder="e.g. checkout-api, postgres-primary"
              className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button type="submit" loading={submitting}>Validate &amp; Submit</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
