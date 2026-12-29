import React, { useEffect, useRef, useState } from 'react'
import { CheckCircle2, FileJson, FileSpreadsheet, Globe, Trash2, Upload } from 'lucide-react'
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
import { formatBytes, formatDateTime } from '../lib/utils'
import type { DataSourceItem, UploadedFileItem } from '../types'

export default function DataSourcesPage() {
  const [tab, setTab] = useState('upload')
  const [sources, setSources] = useState<DataSourceItem[]>([])
  const [uploads, setUploads] = useState<UploadedFileItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // File upload state
  const fileRef = useRef<HTMLInputElement>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [category, setCategory] = useState('auto')
  const [sourceName, setSourceName] = useState('')
  const [uploading, setUploading] = useState(false)
  const [latestUpload, setLatestUpload] = useState<UploadedFileItem | null>(null)

  // JSON ingestion state
  const [jsonCategory, setJsonCategory] = useState('logs')
  const [jsonName, setJsonName] = useState('JSON Direct Input')
  const [jsonText, setJsonText] = useState('')
  const [jsonSubmitting, setJsonSubmitting] = useState(false)

  // External source registration state
  const [extName, setExtName] = useState('')
  const [extUrl, setExtUrl] = useState('')
  const [extToken, setExtToken] = useState('')
  const [extSubmitting, setExtSubmitting] = useState(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const [dsList, upRes] = await Promise.all([
        apiRequest<DataSourceItem[]>('/data-sources'),
        apiRequest<{ items: UploadedFileItem[] }>('/data-sources/uploads?page=1&page_size=50'),
      ])
      setSources(dsList)
      setUploads(upRes.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load data sources.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedFile) {
      setError('Select a CSV, XLSX, JSON, LOG, or TXT file first.')
      return
    }
    setError(null)
    setNotice(null)
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', selectedFile)
      form.append('data_category', category)
      if (sourceName.trim()) form.append('data_source_name', sourceName.trim())
      const res = await apiRequest<UploadedFileItem>('/data-sources/upload', { method: 'POST', body: form })
      setLatestUpload(res)
      setNotice(`Processed '${res.filename}': ${res.ingested_count}/${res.row_count} records ingested (${res.validation_status}).`)
      setSelectedFile(null)
      setSourceName('')
      if (fileRef.current) fileRef.current.value = ''
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'File upload failed.')
    } finally {
      setUploading(false)
    }
  }

  const handleJsonIngest = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setNotice(null)
    let parsed: unknown
    try {
      parsed = JSON.parse(jsonText)
    } catch (err) {
      setError(`Invalid JSON syntax: ${err instanceof Error ? err.message : String(err)}`)
      return
    }
    const records = Array.isArray(parsed) ? parsed : [parsed]
    setJsonSubmitting(true)
    try {
      const res = await apiRequest<UploadedFileItem>('/data-sources/ingest-json', {
        method: 'POST',
        body: JSON.stringify({ category: jsonCategory, source_name: jsonName.trim() || 'JSON Input', records }),
      })
      setLatestUpload(res)
      setNotice(`Ingested ${res.ingested_count}/${res.row_count} ${jsonCategory} JSON records.`)
      setJsonText('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'JSON ingestion failed.')
    } finally {
      setJsonSubmitting(false)
    }
  }

  const handleExternalSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setNotice(null)
    setExtSubmitting(true)
    try {
      await apiRequest('/data-sources/external', {
        method: 'POST',
        body: JSON.stringify({
          name: extName.trim(),
          source_type: 'external_http',
          endpoint_url: extUrl.trim(),
          auth_token: extToken.trim() || undefined,
        }),
      })
      setNotice('External monitoring source registered with encrypted credentials.')
      setExtName('')
      setExtUrl('')
      setExtToken('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to register external source.')
    } finally {
      setExtSubmitting(false)
    }
  }

  const handleDeleteSource = async (id: string) => {
    setError(null)
    try {
      await apiRequest(`/data-sources/${id}`, { method: 'DELETE' })
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete data source.')
    }
  }

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Data Sources & Ingestion"
        description="Upload real logs, telemetry, incident signals, or service dependency files. All inputs are schema-validated and PII-masked."
      />

      {error && <ErrorBanner message={error} onRetry={load} />}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{notice}</span>
        </div>
      )}

      <Tabs
        active={tab}
        onChange={setTab}
        tabs={[
          { id: 'upload', label: 'File Upload (CSV / XLSX / JSON / LOG)' },
          { id: 'json', label: 'JSON Input' },
          { id: 'external', label: 'External Connectors', count: sources.filter((s) => s.source_type === 'external_http').length },
          { id: 'history', label: 'Ingestion History', count: uploads.length },
        ]}
      />

      {tab === 'upload' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
          <Card className="lg:col-span-3">
            <CardHeader
              title="Upload Operational Data"
              subtitle="Supported formats: .csv, .xlsx, .xls, .json, .log, .txt (up to 50 MB)"
            />
            <form onSubmit={handleUpload} className="p-5 space-y-4">
              <div className="rounded-xl border-2 border-dashed border-[#D7D0F0] bg-lavender-50/50 p-6 text-center">
                <FileSpreadsheet className="mx-auto mb-2 h-8 w-8 text-brand-500" />
                <p className="text-xs font-medium text-navy-900">
                  {selectedFile ? `${selectedFile.name} (${formatBytes(selectedFile.size)})` : 'Choose a file to validate and ingest'}
                </p>
                <p className="mt-1 text-[11px] text-navy-400">
                  Schema columns auto-detected for logs, telemetry, incidents, and service dependencies.
                </p>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv,.xlsx,.xls,.json,.log,.txt"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                  className="mt-3 text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-brand-500 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-white hover:file:bg-brand-600"
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-navy-700">Data Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
                  >
                    <option value="auto">Auto-detect from columns</option>
                    <option value="logs">Application / System Logs</option>
                    <option value="telemetry">Telemetry Metrics</option>
                    <option value="incidents">Incident Signals</option>
                    <option value="dependencies">Service Dependencies</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-navy-700">Source Label (optional)</label>
                  <input
                    type="text"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                    placeholder="e.g. Prod API Logs"
                    className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm focus:border-brand-500 focus:outline-none"
                  />
                </div>
              </div>

              <Button type="submit" loading={uploading}>
                <Upload className="h-4 w-4" /> Validate &amp; Ingest File
              </Button>
            </form>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader title="Expected Schemas" subtitle="Flexible column name aliases accepted" />
            <div className="p-5 space-y-3 text-xs">
              {[
                { label: 'Logs', cols: 'timestamp, level, service, message, trace_id?, error_code?' },
                { label: 'Telemetry', cols: 'timestamp, service, metric_name, metric_value, unit?, threshold_upper?, threshold_lower?' },
                { label: 'Incidents', cols: 'title, description, severity, classification?, affected_services?, timestamp?' },
                { label: 'Dependencies', cols: 'source_service, target_service, relationship_type?, confidence?' },
              ].map((s) => (
                <div key={s.label} className="rounded-xl border border-[#F0EDF8] bg-lavender-50/40 p-3">
                  <p className="font-semibold text-navy-900">{s.label}</p>
                  <p className="mt-0.5 font-mono text-[11px] text-navy-500">{s.cols}</p>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}

      {tab === 'json' && (
        <Card>
          <CardHeader
            title="Direct JSON Payload Ingestion"
            subtitle="Paste a real JSON object or array of objects. Invalid payloads are rejected with details."
          />
          <form onSubmit={handleJsonIngest} className="p-5 space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-navy-700">Category</label>
                <select
                  value={jsonCategory}
                  onChange={(e) => setJsonCategory(e.target.value)}
                  className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
                >
                  <option value="logs">Logs</option>
                  <option value="telemetry">Telemetry</option>
                  <option value="incidents">Incidents</option>
                  <option value="dependencies">Service Dependencies</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-navy-700">Source Name</label>
                <input
                  type="text"
                  value={jsonName}
                  onChange={(e) => setJsonName(e.target.value)}
                  className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-navy-700">JSON Payload</label>
              <textarea
                rows={9}
                required
                value={jsonText}
                onChange={(e) => setJsonText(e.target.value)}
                placeholder='Paste JSON array, e.g. [{"timestamp": "...", "service": "...", "level": "ERROR", "message": "..."}]'
                className="w-full rounded-xl border border-[#DFDAEE] bg-lavender-50/30 p-3 font-mono text-xs focus:border-brand-500 focus:bg-white focus:outline-none"
              />
            </div>
            <Button type="submit" loading={jsonSubmitting}>
              <FileJson className="h-4 w-4" /> Validate &amp; Ingest JSON
            </Button>
          </form>
        </Card>
      )}

      {tab === 'external' && (
        <div className="space-y-5">
          <Card>
            <CardHeader
              title="Register Authorized External Monitoring Source"
              subtitle="Auth tokens are encrypted at rest with Fernet and never returned to the browser."
            />
            <form onSubmit={handleExternalSubmit} className="p-5 grid grid-cols-1 gap-4 sm:grid-cols-3">
              <input
                type="text"
                required
                value={extName}
                onChange={(e) => setExtName(e.target.value)}
                placeholder="Connector name"
                className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
              />
              <input
                type="url"
                required
                value={extUrl}
                onChange={(e) => setExtUrl(e.target.value)}
                placeholder="https://monitoring.example.com/api"
                className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
              />
              <input
                type="password"
                value={extToken}
                onChange={(e) => setExtToken(e.target.value)}
                placeholder="Bearer token (optional)"
                className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
              />
              <div className="sm:col-span-3">
                <Button type="submit" loading={extSubmitting}>
                  <Globe className="h-4 w-4" /> Register Source
                </Button>
              </div>
            </form>
          </Card>

          <Card>
            <CardHeader title="Registered Sources" subtitle={`${sources.length} total source(s)`} />
            <div className="p-5">
              {sources.length === 0 ? (
                <EmptyState title="No data sources registered" description="Upload a file or register an authorized monitoring endpoint above." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#EAE6F6] text-navy-400">
                      <tr>
                        <th className="py-2.5 pr-4 font-medium">Name</th>
                        <th className="py-2.5 pr-4 font-medium">Type</th>
                        <th className="py-2.5 pr-4 font-medium">Status</th>
                        <th className="py-2.5 pr-4 font-medium">Records</th>
                        <th className="py-2.5 pr-4 font-medium">Last Ingested</th>
                        <th className="py-2.5 font-medium text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F4F2FA]">
                      {sources.map((ds) => (
                        <tr key={ds.id}>
                          <td className="py-3 pr-4 font-medium text-navy-900">{ds.name}</td>
                          <td className="py-3 pr-4 text-navy-500">{ds.source_type}</td>
                          <td className="py-3 pr-4"><StatusBadge status={ds.status} /></td>
                          <td className="py-3 pr-4 text-navy-700">{ds.total_records}</td>
                          <td className="py-3 pr-4 text-navy-400">{formatDateTime(ds.last_ingested_at)}</td>
                          <td className="py-3 text-right">
                            <button
                              onClick={() => handleDeleteSource(ds.id)}
                              className="rounded-lg p-1.5 text-navy-400 hover:bg-rose-50 hover:text-rose-600"
                              title="Delete source"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </Card>
        </div>
      )}

      {tab === 'history' && (
        <Card>
          <CardHeader title="Upload & Validation History" subtitle="Complete record of schema checks, PII redactions, and errors" />
          <div className="p-5">
            {uploads.length === 0 ? (
              <EmptyState title="No uploads yet" description="Upload a CSV, XLSX, JSON, or LOG file to see validation details and preview rows here." />
            ) : (
              <div className="space-y-3">
                {uploads.map((u) => (
                  <div key={u.id} className="rounded-xl border border-[#EAE6F6] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-navy-900">{u.filename}</p>
                        <p className="text-[11px] text-navy-400">
                          {u.data_category} · {u.file_type.toUpperCase()} · {formatBytes(u.size_bytes)} · {formatDateTime(u.created_at)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge tone="neutral">{u.ingested_count}/{u.row_count} ingested</Badge>
                        {u.pii_redactions > 0 && <Badge tone="info">{u.pii_redactions} PII redacted</Badge>}
                        <StatusBadge status={u.validation_status} />
                      </div>
                    </div>
                    {u.error_details && (
                      <p className="mt-2 rounded-lg bg-rose-50 px-3 py-1.5 text-xs text-rose-700">{u.error_details}</p>
                    )}
                    {u.missing_fields.length > 0 && (
                      <p className="mt-2 text-xs text-amber-700">Missing expected fields: {u.missing_fields.join(', ')}</p>
                    )}
                    {u.preview_rows.length > 0 && (
                      <div className="mt-3 overflow-x-auto rounded-lg border border-[#F0EDF8]">
                        <table className="w-full text-left text-[11px]">
                          <thead className="bg-lavender-50 text-navy-500">
                            <tr>
                              {Object.keys(u.preview_rows[0]).slice(0, 6).map((k) => (
                                <th key={k} className="px-2.5 py-1.5 font-medium">{k}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[#F4F2FA]">
                            {u.preview_rows.slice(0, 3).map((row, idx) => (
                              <tr key={idx}>
                                {Object.keys(u.preview_rows[0]).slice(0, 6).map((k) => (
                                  <td key={k} className="max-w-[200px] truncate px-2.5 py-1.5 text-navy-700">
                                    {row[k] === null || row[k] === undefined ? '—' : String(row[k])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      )}

      {latestUpload && tab !== 'history' && (
        <Card className="mt-5">
          <CardHeader
            title={`Latest Ingestion Preview: ${latestUpload.filename}`}
            subtitle={`Checksum: ${latestUpload.sha256_checksum.slice(0, 16)}…`}
            action={<StatusBadge status={latestUpload.validation_status} />}
          />
          <div className="p-5 grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-xl bg-lavender-50 p-3">
              <p className="text-navy-400">Rows Parsed</p>
              <p className="mt-1 text-lg font-semibold text-navy-900">{latestUpload.row_count}</p>
            </div>
            <div className="rounded-xl bg-emerald-50 p-3">
              <p className="text-emerald-700">Ingested</p>
              <p className="mt-1 text-lg font-semibold text-emerald-800">{latestUpload.ingested_count}</p>
            </div>
            <div className="rounded-xl bg-amber-50 p-3">
              <p className="text-amber-700">Rejected</p>
              <p className="mt-1 text-lg font-semibold text-amber-800">{latestUpload.rejected_count}</p>
            </div>
            <div className="rounded-xl bg-sky-50 p-3">
              <p className="text-sky-700">PII Masked</p>
              <p className="mt-1 text-lg font-semibold text-sky-800">{latestUpload.pii_redactions}</p>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
