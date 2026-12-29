import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bot, ChevronDown, ChevronUp } from 'lucide-react'
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  StatusBadge,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { formatDateTime } from '../lib/utils'
import type { AgentRunItem } from '../types'

export default function AgentRunsPage() {
  const [runs, setRuns] = useState<AgentRunItem[]>([])
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await apiRequest<AgentRunItem[]>('/agents/runs')
      setRuns(list)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load agent runs.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Agent Runs & Orchestration Trace"
        description="Every row reflects an actual LangGraph agent node execution persisted in the database. No simulated or decorative runs."
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {runs.length === 0 ? (
        <Card className="p-8">
          <EmptyState
            icon={<Bot className="h-6 w-6" />}
            title="No agent executions recorded yet"
            description="Initiate a Layer 2 investigation on an incident to view real LangGraph agent inputs, structured outputs, durations, and statuses."
            action={
              <Link to="/investigation" className="rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600">
                Go to Investigation
              </Link>
            }
          />
        </Card>
      ) : (
        <Card>
          <CardHeader title="Executed Agent Steps" subtitle={`${runs.length} recorded node execution(s)`} />
          <div className="divide-y divide-[#F4F2FA]">
            {runs.map((r) => {
              const isOpen = expandedId === r.id
              return (
                <div key={r.id} className="px-5 py-3.5">
                  <button
                    onClick={() => setExpandedId(isOpen ? null : r.id)}
                    className="flex w-full flex-wrap items-center justify-between gap-2 text-left"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">#{r.execution_order}</Badge>
                      <span className="text-sm font-semibold text-navy-900">{r.agent_name}</span>
                      <StatusBadge status={r.status} />
                      {r.incident_code && <Badge tone="brand">{r.incident_code}</Badge>}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-navy-400">
                      <span className="font-mono">{r.duration_ms ?? '—'} ms</span>
                      <span>{formatDateTime(r.started_at)}</span>
                      {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                    </div>
                  </button>
                  <p className="mt-1 text-xs text-navy-500">{r.responsibility}</p>
                  {r.error_message && (
                    <p className="mt-2 rounded-lg bg-rose-50 px-3 py-1.5 text-xs text-rose-700">{r.error_message}</p>
                  )}
                  {isOpen && (
                    <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-[11px]">
                      <div className="rounded-xl bg-lavender-50 p-3">
                        <p className="mb-1 font-semibold text-navy-800">Input Payload</p>
                        <pre className="max-h-56 overflow-auto text-navy-600">{JSON.stringify(r.input_payload, null, 2)}</pre>
                      </div>
                      <div className="rounded-xl bg-lavender-50 p-3">
                        <p className="mb-1 font-semibold text-navy-800">Structured Output</p>
                        <pre className="max-h-56 overflow-auto text-navy-600">{JSON.stringify(r.output_payload, null, 2)}</pre>
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </Card>
      )}
    </div>
  )
}
