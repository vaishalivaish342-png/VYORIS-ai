import React, { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, CheckCircle2, Play, ShieldAlert } from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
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
  Tabs,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { formatDateTime } from '../lib/utils'

interface MonitoringResponse {
  has_data: boolean
  data_sources: Array<{ id: string; name: string; source_type: string; status: string; total_records: number; last_ingested_at: string | null }>
  services: Array<{ id: string; name: string; health_status: string; health_score: number | null; last_signal_at: string | null }>
  telemetry: Array<{ id: string; service_name: string; metric_name: string; metric_value: number; unit: string | null; threshold_upper: number | null; threshold_lower: number | null; is_anomaly: boolean; anomaly_score: number | null; timestamp: string }>
  logs: Array<{ id: string; service_name: string; level: string; message: string; error_code: string | null; is_anomalous: boolean; pii_masked: boolean; timestamp: string }>
  alerts: Array<{ id: string; incident_id: string | null; service_name: string; alert_type: string; severity: string; title: string; description: string; is_false_positive: boolean; detected_at: string }>
}

interface TelemetryPointView {
  time: string
  value: number
  unit: string
  metric: string
  service: string
  thresholdUpper: number | null
  anomaly: boolean
  score: number | null
}

function TelemetryTooltip({
  active,
  payload,
}: {
  active?: boolean
  payload?: Array<{ payload: TelemetryPointView }>
}) {
  if (!active || !payload || payload.length === 0) return null
  const p = payload[0].payload
  return (
    <div className="rounded-md border border-[#23354F] bg-[#111C2D] px-3 py-2 text-[11px] text-white shadow-lg">
      <p className="font-mono text-[#94A3B8]">{p.time} · {p.service}</p>
      <p className="mt-0.5 font-semibold tabular-nums">
        {p.metric}: {p.value}{p.unit ? ` ${p.unit}` : ''}
      </p>
      {p.thresholdUpper !== null && (
        <p className="text-[#FCD34D] tabular-nums">Upper threshold: {p.thresholdUpper}</p>
      )}
      {p.anomaly && (
        <p className="text-[#FDA4AF] font-medium">
          Anomaly{p.score !== null ? ` (score ${p.score})` : ''}
        </p>
      )}
    </div>
  )
}

export default function MonitoringPage() {
  const [data, setData] = useState<MonitoringResponse | null>(null)
  const [tab, setTab] = useState('telemetry')
  const [serviceFilter, setServiceFilter] = useState('')
  const [selectedMetricKey, setSelectedMetricKey] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = async (svc = serviceFilter) => {
    setLoading(true)
    setError(null)
    try {
      const qs = svc ? `?service=${encodeURIComponent(svc)}` : ''
      const res = await apiRequest<MonitoringResponse>(`/monitoring/summary${qs}`)
      setData(res)
      // Automatically land on the tab that actually has data on initial load
      if (res.telemetry.length === 0 && res.logs.length > 0 && tab === 'telemetry') {
        setTab('logs')
      } else if (res.telemetry.length === 0 && res.logs.length === 0 && res.alerts.length > 0) {
        setTab('alerts')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load monitoring data.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const metricKeys = useMemo(() => {
    const keys = new Set<string>()
    for (const t of data?.telemetry || []) {
      keys.add(`${t.service_name}::${t.metric_name}`)
    }
    return Array.from(keys).sort()
  }, [data?.telemetry])

  useEffect(() => {
    if (metricKeys.length === 0) {
      setSelectedMetricKey('')
      return
    }
    if (!selectedMetricKey || !metricKeys.includes(selectedMetricKey)) {
      const withAnomaly = data?.telemetry.find((t) => t.is_anomaly)
      if (withAnomaly) {
        setSelectedMetricKey(`${withAnomaly.service_name}::${withAnomaly.metric_name}`)
      } else {
        setSelectedMetricKey(metricKeys[0])
      }
    }
  }, [metricKeys, selectedMetricKey, data?.telemetry])

  const filteredTelemetry = useMemo(() => {
    const rows = data?.telemetry || []
    if (!selectedMetricKey) return rows
    const [svc, met] = selectedMetricKey.split('::')
    return rows.filter((t) => t.service_name === svc && t.metric_name === met)
  }, [data?.telemetry, selectedMetricKey])

  const chartSeries: TelemetryPointView[] = filteredTelemetry.slice(-80).map((t) => ({
    time: new Date(t.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    value: t.metric_value,
    unit: t.unit || '',
    metric: t.metric_name,
    service: t.service_name,
    thresholdUpper: t.threshold_upper,
    anomaly: t.is_anomaly,
    score: t.anomaly_score,
  }))

  const activeThreshold = filteredTelemetry.find((t) => t.threshold_upper !== null)?.threshold_upper ?? null

  const handleRunDetection = async () => {
    setRunning(true)
    setError(null)
    setNotice(null)
    try {
      const res = await apiRequest<{
        status: string
        alerts_created: number
        alerts_total_active?: number
        anomalous_telemetry_count?: number
        error_log_count?: number
        incidents_created: number
        services_evaluated: number
        isolation_forest_used: boolean
        isolation_forest_note?: string
        message?: string
      }>('/monitoring/run-detection', {
        method: 'POST',
        body: JSON.stringify({ service_filter: serviceFilter || null }),
      })
      if (res.status === 'no_data') {
        setNotice(res.message || 'No data available for detection.')
      } else {
        const extra = res.isolation_forest_note ? ` · ${res.isolation_forest_note}` : ''
        setNotice(
          `Layer 1 evaluated ${res.services_evaluated} service(s): ${res.alerts_created} new alert(s) (${res.alerts_total_active ?? 0} total active), ${res.incidents_created} new incident(s), ${res.anomalous_telemetry_count ?? 0} anomalous telemetry point(s), ${res.error_log_count ?? 0} error log(s)${extra}`,
        )
        if (res.alerts_created > 0) {
          setTab('alerts')
        }
      }
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Detection cycle failed.')
    } finally {
      setRunning(false)
    }
  }

  const toggleFalsePositive = async (alertId: string) => {
    try {
      await apiRequest(`/monitoring/alerts/${alertId}/false-positive`, { method: 'POST' })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update alert.')
    }
  }

  if (loading) return <PageSkeleton />

  const anomalyCount = (data?.telemetry || []).filter((t) => t.is_anomaly).length
  const errorLogCount = (data?.logs || []).filter((l) => ['ERROR', 'CRITICAL', 'FATAL'].includes(l.level)).length
  const activeAlertCount = (data?.alerts || []).filter((a) => !a.is_false_positive).length

  return (
    <div>
      <PageHeader
        title="Monitoring & Layer 1 Detection"
        description="Inspect real ingested telemetry, logs, service health, and trigger threshold / z-score / Isolation Forest anomaly detection."
        actions={
          <>
            <select
              value={serviceFilter}
              onChange={(e) => {
                setServiceFilter(e.target.value)
                void load(e.target.value)
              }}
              className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[12px] text-[#1E293B]"
            >
              <option value="">All services</option>
              {(data?.services || []).map((s) => (
                <option key={s.id} value={s.name}>{s.name}</option>
              ))}
            </select>
            <Button onClick={handleRunDetection} loading={running}>
              <Play className="h-3.5 w-3.5" /> Run Layer 1 Detection
            </Button>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={() => load()} />}
      {notice && (
        <div className="mb-4 flex items-start gap-2 rounded-md border border-[#99F6E4] bg-[#F0FDFA] px-4 py-3 text-[12px] text-[#115E59]">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#0F766E]" />
          <span>{notice}</span>
        </div>
      )}

      {!data?.has_data ? (
        <Card className="p-8">
          <EmptyState
            icon={<Activity className="h-5 w-5" />}
            title={
              serviceFilter
                ? `No telemetry or logs found for "${serviceFilter}"`
                : 'Connect a data source to view monitoring information'
            }
            description={
              serviceFilter
                ? 'This service has no ingested telemetry or log records in the current workspace. Switch back to "All services" or upload logs/telemetry for this service.'
                : 'No telemetry points, logs, or alerts exist in this workspace yet. Workspaces are isolated — upload 01_logs_checkout_outage.csv and 02_telemetry_metrics.csv in Data Sources to enable monitoring and Layer 1 detection.'
            }
            action={
              <div className="flex flex-wrap justify-center gap-2.5">
                {serviceFilter && (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setServiceFilter('')
                      void load('')
                    }}
                  >
                    Show all services
                  </Button>
                )}
                <Link
                  to="/data-sources"
                  className="rounded-md bg-[#0F5CA8] px-4 py-2 text-[13px] font-medium text-white hover:bg-[#0C4A8A]"
                >
                  Go to Data Sources
                </Link>
              </div>
            }
          />
        </Card>
      ) : (
        <>
          {/* Monitoring KPI Strip */}
          <div className="mb-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: 'Telemetry points', value: data.telemetry.length, accent: 'border-t-[#0F5CA8]', sub: `${metricKeys.length} metric series`, onClick: () => setTab('telemetry') },
              { label: 'Anomalies flagged', value: anomalyCount, accent: 'border-t-[#BE123C]', sub: 'Threshold / z-score / ML', onClick: () => setTab('telemetry') },
              { label: 'Error logs', value: errorLogCount, accent: 'border-t-[#B45309]', sub: `${data.logs.length} total logs ingested`, onClick: () => setTab('logs') },
              { label: 'Active alerts', value: activeAlertCount, accent: 'border-t-[#0F766E]', sub: `${data.alerts.length} total recorded`, onClick: () => setTab('alerts') },
            ].map((k) => (
              <button key={k.label} onClick={k.onClick} className="text-left">
                <Card className={`border-t-[3px] ${k.accent} px-4 py-3.5 transition-shadow hover:shadow-cardHover`}>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#64748B]">{k.label}</p>
                  <p className="mt-1.5 text-[24px] font-semibold leading-none text-[#0F1B2D] tabular-nums">{k.value}</p>
                  <p className="mt-1.5 text-[11px] text-[#64748B]">{k.sub}</p>
                </Card>
              </button>
            ))}
          </div>

          {/* Service Health Strip */}
          <div className="mb-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {data.services.map((s) => (
              <Card key={s.id} className="p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="truncate font-mono text-[12px] font-medium text-[#0F1B2D]">{s.name}</p>
                  <StatusBadge status={s.health_status} />
                </div>
                {s.health_score !== null ? (
                  <div className="mt-2 flex items-center gap-2">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#EDF1F7]">
                      <div
                        className="h-full rounded-full"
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
                    <span className="font-mono text-[10px] text-[#64748B] tabular-nums">{s.health_score.toFixed(0)}</span>
                  </div>
                ) : (
                  <p className="mt-1.5 text-[11px] text-[#64748B]">Click Run Layer 1 Detection</p>
                )}
              </Card>
            ))}
          </div>

          <Tabs
            active={tab}
            onChange={setTab}
            tabs={[
              { id: 'telemetry', label: 'Telemetry Metrics', count: data.telemetry.length },
              { id: 'logs', label: 'Logs', count: data.logs.length },
              { id: 'alerts', label: 'Alerts & Anomalies', count: data.alerts.length },
            ]}
          />

          {tab === 'telemetry' && (
            <div className="space-y-5">
              <Card>
                <CardHeader
                  title="Telemetry signal chart"
                  subtitle={selectedMetricKey ? `Series: ${selectedMetricKey.replace('::', ' / ')}` : 'Select a metric series to plot'}
                  action={
                    metricKeys.length > 0 ? (
                      <select
                        value={selectedMetricKey}
                        onChange={(e) => setSelectedMetricKey(e.target.value)}
                        className="rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-[12px] font-mono text-[#0F1B2D]"
                      >
                        {metricKeys.map((k) => (
                          <option key={k} value={k}>
                            {k.replace('::', ' · ')}
                          </option>
                        ))}
                      </select>
                    ) : undefined
                  }
                />
                <div className="h-[272px] p-4">
                  {chartSeries.length === 0 ? (
                    <EmptyState title="No telemetry points" description="Upload a telemetry CSV/XLSX/JSON file (e.g. 02_telemetry_metrics.csv) in Data Sources." />
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={chartSeries} margin={{ top: 12, right: 20, left: -8, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                        <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={{ stroke: '#CBD5E1' }} tickLine={false} />
                        <YAxis tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                        <Tooltip content={<TelemetryTooltip />} />
                        {activeThreshold !== null && (
                          <ReferenceLine
                            y={activeThreshold}
                            stroke="#B45309"
                            strokeDasharray="5 4"
                            label={{ value: `Threshold (${activeThreshold})`, position: 'insideTopRight', fill: '#B45309', fontSize: 10 }}
                          />
                        )}
                        <Line
                          type="monotone"
                          dataKey="value"
                          stroke="#0F5CA8"
                          strokeWidth={2.2}
                          dot={(props: { cx?: number; cy?: number; payload?: TelemetryPointView; index?: number }) => {
                            const { cx, cy, payload, index } = props
                            if (cx === undefined || cy === undefined) return <g key={index} />
                            return (
                              <circle
                                key={index}
                                cx={cx}
                                cy={cy}
                                r={payload?.anomaly ? 5 : 3}
                                fill={payload?.anomaly ? '#BE123C' : '#FFFFFF'}
                                stroke={payload?.anomaly ? '#FECDD3' : '#0F5CA8'}
                                strokeWidth={payload?.anomaly ? 2.5 : 1.75}
                              />
                            )
                          }}
                          activeDot={{ r: 6, fill: '#0F5CA8', stroke: '#DBEAFE', strokeWidth: 3 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </Card>

              <Card>
                <CardHeader title="Telemetry records" subtitle="Anomalies flagged by threshold, leave-one-out z-score, or active Isolation Forest" />
                <div className="overflow-x-auto p-4">
                  <table className="w-full text-left text-[12px]">
                    <thead className="border-b border-[#DCE3EE] text-[#64748B]">
                      <tr>
                        <th className="py-2 pr-4 font-medium">Service</th>
                        <th className="py-2 pr-4 font-medium">Metric</th>
                        <th className="py-2 pr-4 font-medium">Value</th>
                        <th className="py-2 pr-4 font-medium">Upper threshold</th>
                        <th className="py-2 pr-4 font-medium">Status</th>
                        <th className="py-2 font-medium">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F1F5F9]">
                      {filteredTelemetry.slice(0, 80).map((t) => (
                        <tr key={t.id} className={t.is_anomaly ? 'bg-[#FEF2F2]/40' : ''}>
                          <td className="py-2.5 pr-4 font-mono text-[12px] font-medium text-[#0F1B2D]">{t.service_name}</td>
                          <td className="py-2.5 pr-4 text-[#475569]">{t.metric_name}</td>
                          <td className="py-2.5 pr-4 font-mono text-[#0F1B2D] tabular-nums">{t.metric_value}{t.unit ? ` ${t.unit}` : ''}</td>
                          <td className="py-2.5 pr-4 font-mono text-[#64748B] tabular-nums">{t.threshold_upper ?? '—'}</td>
                          <td className="py-2.5 pr-4">
                            {t.is_anomaly ? (
                              <Badge tone="danger">Anomaly {t.anomaly_score !== null ? `(${t.anomaly_score})` : ''}</Badge>
                            ) : (
                              <Badge tone="success">Normal</Badge>
                            )}
                          </td>
                          <td className="py-2.5 font-mono text-[11px] text-[#64748B]">{formatDateTime(t.timestamp)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </div>
          )}

          {tab === 'logs' && (
            <Card>
              <CardHeader title="Ingested log entries" subtitle="Sensitive data masked automatically when PII masking is enabled" />
              <div className="p-4">
                {data.logs.length === 0 ? (
                  <EmptyState title="No log records" description="Upload a .log, .csv, or .json log file (e.g. 01_logs_checkout_outage.csv) in Data Sources." />
                ) : (
                  <div className="space-y-2">
                    {data.logs.map((l) => (
                      <div key={l.id} className="rounded-md border border-[#E2E8F0] px-3.5 py-2.5 text-[12px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={l.level === 'ERROR' || l.level === 'CRITICAL' || l.level === 'FATAL' ? 'critical' : l.level === 'WARN' ? 'warning' : 'info'} />
                          <span className="font-mono font-medium text-[#0F1B2D]">{l.service_name}</span>
                          <span className="font-mono text-[11px] text-[#64748B]">{formatDateTime(l.timestamp)}</span>
                          {l.pii_masked && <Badge tone="brand">PII masked</Badge>}
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-[#334155] break-words">{l.message}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Card>
          )}

          {tab === 'alerts' && (
            <Card>
              <CardHeader title="Detected alerts" subtitle="Correlated into persisted incidents by Layer 1 detection" />
              <div className="p-4 space-y-2.5">
                {data.alerts.length === 0 ? (
                  <EmptyState
                    icon={<ShieldAlert className="h-5 w-5" />}
                    title="No alerts detected"
                    description="Click 'Run Layer 1 Detection' to analyze ingested telemetry and logs for threshold breaches, statistical outliers, Isolation Forest anomalies, and error bursts."
                  />
                ) : (
                  data.alerts.map((a) => (
                    <div key={a.id} className="flex flex-wrap items-start justify-between gap-3 rounded-md border border-[#DCE3EE] bg-white p-3.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={a.severity} />
                          <Badge tone="neutral">{a.alert_type.replace(/_/g, ' ')}</Badge>
                          {a.is_false_positive && <Badge tone="warning">False positive</Badge>}
                          <span className="font-mono text-[11px] text-[#64748B]">{formatDateTime(a.detected_at)}</span>
                        </div>
                        <p className="mt-1.5 text-[13px] font-semibold text-[#0F1B2D]">{a.title}</p>
                        <p className="mt-0.5 text-[12px] text-[#475569]">{a.description}</p>
                      </div>
                      <Button variant="secondary" size="sm" onClick={() => toggleFalsePositive(a.id)}>
                        {a.is_false_positive ? 'Restore alert' : 'Mark false positive'}
                      </Button>
                    </div>
                  ))
                )}
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
