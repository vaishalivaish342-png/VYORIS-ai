import React, { useEffect, useState } from 'react'
import { Download, FileBarChart2, ShieldCheck } from 'lucide-react'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
} from '../components/ui/Primitives'
import { apiRequest, getApiBase, getStoredToken } from '../lib/api'
import { formatDateTime } from '../lib/utils'

interface AuditResponse {
  total: number
  integrity: { verified: boolean; checked_events: number; broken_at_id: string | null }
  items: Array<{
    id: string
    action: string
    resource_type: string
    resource_id: string | null
    summary: string
    actor_email: string | null
    actor_role: string | null
    event_hash: string
    created_at: string
  }>
}

export default function AuditReportsPage() {
  const [data, setData] = useState<AuditResponse | null>(null)
  const [actionFilter, setActionFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const qs = actionFilter.trim() ? `?action=${encodeURIComponent(actionFilter.trim())}` : ''
      const res = await apiRequest<AuditResponse>(`/audit/events${qs}`)
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audit events.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const t = setTimeout(() => {
      void load()
    }, 200)
    return () => clearTimeout(t)
  }, [actionFilter])

  const [exporting, setExporting] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const handleExport = async (format: 'json' | 'csv' | 'markdown' | 'html') => {
    setExporting(format)
    setError(null)
    setNotice(null)
    try {
      const token = getStoredToken()
      const resp = await fetch(`${getApiBase()}/audit/report?format=${format}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        credentials: 'include',
      })
      if (!resp.ok) throw new Error(`Export failed (${resp.status})`)
      const blob = await resp.blob()
      const disp = resp.headers.get('content-disposition') || ''
      const match = disp.match(/filename="?([^";]+)"?/i)
      const ext = format === 'markdown' ? 'md' : format
      const filename = match?.[1] || `vyoris-report.${ext}`
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.setTimeout(() => URL.revokeObjectURL(url), 2500)
      setNotice(`Downloaded '${filename}' (${(blob.size / 1024).toFixed(1)} KB).`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to export report.')
    } finally {
      setExporting(null)
    }
  }

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Audit & Reports"
        description="Tamper-evident hash-chained audit trail and downloadable reports generated strictly from persisted records."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" loading={exporting === 'json'} onClick={() => handleExport('json')}>
              <Download className="h-3.5 w-3.5" /> JSON
            </Button>
            <Button variant="secondary" size="sm" loading={exporting === 'csv'} onClick={() => handleExport('csv')}>
              <Download className="h-3.5 w-3.5" /> CSV
            </Button>
            <Button variant="secondary" size="sm" loading={exporting === 'markdown'} onClick={() => handleExport('markdown')}>
              <Download className="h-3.5 w-3.5" /> Markdown
            </Button>
            <Button variant="primary" size="sm" loading={exporting === 'html'} onClick={() => handleExport('html')}>
              <Download className="h-3.5 w-3.5" /> Full Report (HTML / PDF)
            </Button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={load} />}
      {notice && (
        <div className="mb-4 rounded-md border border-[#99F6E4] bg-[#F0FDFA] px-3.5 py-2.5 text-[12px] text-[#115E59]">
          {notice}
        </div>
      )}

      {data?.integrity && (
        <Card className="mb-5 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-xs">
            <ShieldCheck className={`h-5 w-5 ${data.integrity.verified ? 'text-emerald-600' : 'text-rose-600'}`} />
            <div>
              <p className="font-semibold text-navy-900">
                Audit Hash Chain: {data.integrity.verified ? 'Verified Intact' : 'Integrity Warning'}
              </p>
              <p className="text-navy-400">Checked {data.integrity.checked_events} sequential event(s).</p>
            </div>
          </div>
          <input
            type="text"
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            placeholder="Filter by action..."
            className="rounded-xl border border-[#DFDAEE] px-3 py-1.5 text-xs"
          />
        </Card>
      )}

      <Card>
        <CardHeader title="Audit Event Log" subtitle={`${data?.total ?? 0} total event(s)`} />
        <div className="p-4 overflow-x-auto">
          {!data?.items.length ? (
            <EmptyState
              icon={<FileBarChart2 className="h-6 w-6" />}
              title="No audit events match"
              description="System actions, uploads, investigations, and human approvals are automatically recorded here."
            />
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#EAE6F6] text-navy-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Timestamp</th>
                  <th className="py-2 pr-4 font-medium">Action</th>
                  <th className="py-2 pr-4 font-medium">Summary</th>
                  <th className="py-2 pr-4 font-medium">Actor</th>
                  <th className="py-2 font-medium">Hash</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F4F2FA]">
                {data.items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="py-2.5 pr-4 whitespace-nowrap text-navy-400">{formatDateTime(ev.created_at)}</td>
                    <td className="py-2.5 pr-4"><Badge tone="brand">{ev.action}</Badge></td>
                    <td className="py-2.5 pr-4 text-navy-800">{ev.summary}</td>
                    <td className="py-2.5 pr-4 text-navy-500">{ev.actor_email || 'system'} ({ev.actor_role})</td>
                    <td className="py-2.5 font-mono text-[10px] text-navy-400">{ev.event_hash}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>
    </div>
  )
}
