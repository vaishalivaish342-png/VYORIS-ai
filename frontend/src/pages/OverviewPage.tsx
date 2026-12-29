import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Upload } from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  StatusBadge,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { formatDateTime, humanize } from '../lib/utils'
import type { OverviewResponse } from '../types'

const SEVERITY_COLORS: Record<string, string> = {
  critical: '#BE123C',
  high: '#C2410C',
  medium: '#B45309',
  low: '#0F5CA8',
  info: '#64748B',
}

const LIFECYCLE_COLORS = ['#0F5CA8', '#0E7490', '#0F766E', '#334155', '#475569', '#64748B']

function DarkTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean
  payload?: Array<{ value: number; name?: string }>
  label?: string
}) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div className="rounded-md bg-[#111C2D] px-3 py-2 text-[11px] text-white shadow-lg border border-[#23354F]">
      {label && <p className="font-mono text-[#94A3B8] mb-0.5">{label}</p>}
      <p className="font-semibold tabular-nums">
        {payload[0].value} incident{payload[0].value === 1 ? '' : 's'}
      </p>
    </div>
  )
}

export default function OverviewPage() {
  const [data, setData] = useState<OverviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiRequest<OverviewResponse>('/overview')
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load overview.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  if (loading) return <PageSkeleton />

  const kpis = data?.kpis
  const trend = data?.incident_trend || []
  const trendTotal = trend.reduce((sum, d) => sum + d.count, 0)
  const trendPeak = trend.length > 0 ? Math.max(...trend.map((d) => d.count)) : 0
  const trendAvg = trend.length > 0 ? (trendTotal / trend.length).toFixed(1) : '0.0'

  const severityChartData = Object.entries(data?.distributions.incident_by_severity || {}).map(([key, value]) => ({
    key: key.toLowerCase(),
    name: humanize(key),
    value,
  }))
  const statusChartData = Object.entries(data?.distributions.incident_by_status || {}).map(([key, value]) => ({
    name: humanize(key),
    value,
  }))

  return (
    <div>
      <PageHeader
        title="Overview"
        description="Operational status compiled strictly from persisted workspace data."
        actions={
          <>
            <span className="inline-flex items-center gap-1.5 rounded-md border border-[#CBEFD8] bg-[#F0FDFA] px-2.5 py-1.5 font-mono text-[11px] font-medium text-[#115E59]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#0F766E]" />
              execution_allowed=false
            </span>
            <Link
              to="/data-sources"
              className="inline-flex items-center gap-1.5 rounded-md bg-[#0F5CA8] px-3.5 py-1.5 text-[13px] font-medium text-white hover:bg-[#0C4A8A]"
            >
              <Upload className="h-3.5 w-3.5" /> Upload data
            </Link>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}

      {/* KPI Cards with restrained professional color accent top-bars */}
      <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            label: 'Incidents',
            value: kpis?.total_incidents ?? 0,
            sub: `${kpis?.critical_incidents ?? 0} critical`,
            accent: 'border-t-[#BE123C]',
            subColor: (kpis?.critical_incidents ?? 0) > 0 ? 'text-[#BE123C] font-medium' : 'text-[#64748B]',
            to: '/incidents',
          },
          {
            label: 'Investigations',
            value: kpis?.investigations_total ?? 0,
            sub: `${kpis?.investigations_completed ?? 0} completed`,
            accent: 'border-t-[#0F5CA8]',
            subColor: 'text-[#0F5CA8]',
            to: '/investigation',
          },
          {
            label: 'Pending approvals',
            value: kpis?.pending_approvals ?? 0,
            sub: 'Awaiting human review',
            accent: 'border-t-[#B45309]',
            subColor: (kpis?.pending_approvals ?? 0) > 0 ? 'text-[#B45309] font-medium' : 'text-[#64748B]',
            to: '/approvals',
          },
          {
            label: 'Data sources',
            value: kpis?.data_sources_total ?? 0,
            sub: `${kpis?.logs_ingested ?? 0} logs · ${kpis?.telemetry_points ?? 0} metrics`,
            accent: 'border-t-[#0F766E]',
            subColor: 'text-[#0F766E]',
            to: '/data-sources',
          },
        ].map((item) => (
          <Link key={item.label} to={item.to}>
            <Card className={`border-t-[3px] ${item.accent} px-5 py-4 transition-shadow hover:shadow-cardHover`}>
              <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">{item.label}</p>
              <p className="mt-2 text-[28px] font-semibold leading-none tracking-[-0.02em] text-[#0F1B2D] tabular-nums">
                {item.value}
              </p>
              <p className={`mt-2 text-[12px] tabular-nums ${item.subColor}`}>{item.sub}</p>
            </Card>
          </Link>
        ))}
      </div>

      {!data?.has_data ? (
        <Card className="p-8">
          <EmptyState
            icon={<Upload className="h-5 w-5" />}
            title="No incident data available"
            description="VYORIS does not seed sample or fabricated operational records. Upload logs, telemetry, dependencies, or submit an incident signal to begin."
            action={
              <div className="flex flex-wrap justify-center gap-2.5">
                <Link
                  to="/data-sources"
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#0F5CA8] px-3.5 py-2 text-[13px] font-medium text-white hover:bg-[#0C4A8A]"
                >
                  Open Data Sources <ArrowRight className="h-3.5 w-3.5" />
                </Link>
                <Link
                  to="/incidents"
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-3.5 py-2 text-[13px] font-medium text-[#1E293B] hover:bg-[#F7F9FC]"
                >
                  Submit incident
                </Link>
              </div>
            }
          />
          <div className="mt-6 grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-[#DCE3EE] bg-[#DCE3EE] md:grid-cols-3">
            {[
              { idx: '01', step: 'Ingest real inputs', desc: 'Upload CSV, XLSX, JSON, or plain-text logs and telemetry.' },
              { idx: '02', step: 'Detect & investigate', desc: 'Correlate alerts and run LangGraph evidence-grounded agents.' },
              { idx: '03', step: 'Approve & audit', desc: 'Compare risk-rated remediation plans before recording sign-off.' },
            ].map((s) => (
              <div key={s.step} className="bg-white p-4">
                <span className="font-mono text-[11px] font-semibold text-[#0F5CA8]">{s.idx}</span>
                <p className="mt-1 text-[13px] font-semibold text-[#0F1B2D]">{s.step}</p>
                <p className="mt-1 text-[12px] text-[#64748B]">{s.desc}</p>
              </div>
            ))}
          </div>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          {/* Improved Incident Trend Area Chart */}
          <Card className="lg:col-span-2">
            <CardHeader
              title="Incident trend"
              subtitle="Persisted incident volume grouped by calendar date"
              action={
                trend.length > 0 ? (
                  <div className="flex items-center gap-4 text-[11px] tabular-nums">
                    <span className="text-[#64748B]">
                      Total: <strong className="text-[#0F1B2D]">{trendTotal}</strong>
                    </span>
                    <span className="text-[#64748B]">
                      Peak/day: <strong className="text-[#0F5CA8]">{trendPeak}</strong>
                    </span>
                    <span className="text-[#64748B]">
                      Avg/day: <strong className="text-[#0F1B2D]">{trendAvg}</strong>
                    </span>
                  </div>
                ) : undefined
              }
            />
            <div className="h-[272px] p-5">
              {trend.length === 0 ? (
                <EmptyState title="No incidents recorded" description="Run Layer 1 detection in Monitoring or submit an incident to populate this chart." />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trend} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
                    <defs>
                      <linearGradient id="sapphireGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#0F5CA8" stopOpacity={0.22} />
                        <stop offset="100%" stopColor="#0F5CA8" stopOpacity={0.01} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tick={{ fontSize: 11, fill: '#64748B' }}
                      axisLine={{ stroke: '#CBD5E1' }}
                      tickLine={false}
                      dy={6}
                    />
                    <YAxis
                      allowDecimals={false}
                      tick={{ fontSize: 11, fill: '#64748B' }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip content={<DarkTooltip />} cursor={{ stroke: '#0F5CA8', strokeWidth: 1, strokeDasharray: '3 3' }} />
                    <Area
                      type="monotone"
                      dataKey="count"
                      stroke="#0F5CA8"
                      strokeWidth={2.25}
                      fill="url(#sapphireGrad)"
                      dot={{ r: 3.5, fill: '#FFFFFF', stroke: '#0F5CA8', strokeWidth: 2 }}
                      activeDot={{ r: 5.5, fill: '#0F5CA8', stroke: '#DBEAFE', strokeWidth: 3 }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>

          {/* Service Health */}
          <Card>
            <CardHeader title="Service health" subtitle={`${kpis?.services_total ?? 0} discovered services`} />
            <div className="divide-y divide-[#F1F5F9] max-h-[272px] overflow-y-auto">
              {data.services.length === 0 ? (
                <p className="py-10 text-center text-[12px] text-[#64748B]">No services discovered.</p>
              ) : (
                data.services.map((s) => (
                  <div key={s.id} className="px-5 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate font-mono text-[12px] font-medium text-[#0F1B2D]">{s.name}</p>
                      <StatusBadge status={s.health_status} />
                    </div>
                    {s.health_score !== null && (
                      <div className="mt-2 flex items-center gap-2">
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#EDF1F7]">
                          <div
                            className="h-full rounded-full transition-all"
                            style={{
                              width: `${Math.max(4, Math.min(100, s.health_score))}%`,
                              backgroundColor:
                                s.health_status === 'critical'
                                  ? '#BE123C'
                                  : s.health_status === 'degraded'
                                    ? '#B45309'
                                    : '#0F766E',
                            }}
                          />
                        </div>
                        <span className="font-mono text-[10px] text-[#64748B] tabular-nums w-8 text-right">
                          {s.health_score.toFixed(0)}%
                        </span>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </Card>

          {/* Color-coded Severity Distribution */}
          <Card>
            <CardHeader title="Incidents by severity" subtitle="Color-coded operational priority" />
            <div className="h-[240px] p-4">
              {severityChartData.length === 0 ? (
                <p className="py-16 text-center text-[12px] text-[#64748B]">No severity data.</p>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={severityChartData} margin={{ top: 18, right: 12, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#475569' }} axisLine={{ stroke: '#CBD5E1' }} tickLine={false} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                    <Tooltip content={<DarkTooltip />} cursor={{ fill: 'rgba(15,92,168,0.04)' }} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={44}>
                      {severityChartData.map((entry) => (
                        <Cell key={entry.key} fill={SEVERITY_COLORS[entry.key] || '#0F5CA8'} />
                      ))}
                      <LabelList dataKey="value" position="top" style={{ fontSize: 11, fill: '#334155', fontWeight: 600 }} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>

          {/* Lifecycle Distribution */}
          <Card>
            <CardHeader title="Lifecycle stages" subtitle="Current workflow distribution" />
            <div className="h-[240px] p-4">
              {statusChartData.length === 0 ? (
                <p className="py-16 text-center text-[12px] text-[#64748B]">No lifecycle data.</p>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={statusChartData} layout="vertical" margin={{ top: 4, right: 24, left: 4, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" horizontal={false} />
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: '#64748B' }} axisLine={{ stroke: '#CBD5E1' }} tickLine={false} />
                    <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 11, fill: '#334155' }} axisLine={false} tickLine={false} />
                    <Tooltip content={<DarkTooltip />} cursor={{ fill: 'rgba(15,92,168,0.04)' }} />
                    <Bar dataKey="value" radius={[0, 4, 4, 0]} maxBarSize={22}>
                      {statusChartData.map((entry, idx) => (
                        <Cell key={entry.name} fill={LIFECYCLE_COLORS[idx % LIFECYCLE_COLORS.length]} />
                      ))}
                      <LabelList dataKey="value" position="right" style={{ fontSize: 11, fill: '#334155', fontWeight: 600 }} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>

          {/* Recent Activity */}
          <Card>
            <CardHeader title="Recent activity" subtitle="Immutable audit trail" />
            <div className="divide-y divide-[#F1F5F9] max-h-[240px] overflow-y-auto">
              {data.recent_activity.length === 0 ? (
                <p className="py-12 text-center text-[12px] text-[#64748B]">No activity recorded.</p>
              ) : (
                data.recent_activity.map((ev) => (
                  <div key={ev.id} className="px-5 py-2.5 hover:bg-[#F7F9FC]">
                    <p className="text-[12px] text-[#1E293B]">{ev.summary}</p>
                    <p className="mt-0.5 font-mono text-[10px] text-[#94A3B8]">
                      {ev.actor_email || 'system'} · {formatDateTime(ev.created_at)}
                    </p>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
