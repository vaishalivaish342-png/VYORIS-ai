import React, { useEffect, useState } from 'react'
import { CheckCircle2, KeyRound, Save, ShieldCheck, UserPlus } from 'lucide-react'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Tabs,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { useAuth } from '../lib/auth'

interface SettingsPayload {
  user: { id: string; email: string; full_name: string; role: string; mfa_enabled: boolean }
  tenant: { id: string; name: string; slug: string; is_active: boolean }
  llm: { provider: string; base_url: string; model: string; timeout_seconds: number; api_key_configured: boolean; api_key_masked: string }
  detection: { anomaly_zscore_threshold: number; error_burst_threshold: number; use_isolation_forest_when_trained: boolean }
  security: { pii_masking_enabled: boolean; prompt_injection_guard_enabled: boolean; require_mfa_for_approvers: boolean; execution_allowed: boolean }
}

interface WorkspaceUser {
  id: string
  email: string
  full_name: string
  role: string
  is_active: boolean
  mfa_enabled: boolean
}

export default function SettingsPage() {
  const { hasRole, refreshUser } = useAuth()
  const isAdmin = hasRole('admin')

  const [tab, setTab] = useState('llm')
  const [settings, setSettings] = useState<SettingsPayload | null>(null)
  const [llmStatus, setLlmStatus] = useState<{ status: string; detail: string } | null>(null)
  const [users, setUsers] = useState<WorkspaceUser[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Editable LLM & detection fields
  const [provider, setProvider] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [zThresh, setZThresh] = useState(3.0)
  const [errBurst, setErrBurst] = useState(5)
  const [useIforest, setUseIforest] = useState(true)
  const [piiMask, setPiiMask] = useState(true)
  const [injGuard, setInjGuard] = useState(true)

  // MFA setup
  const [mfaSetup, setMfaSetup] = useState<{ secret: string; provisioning_uri: string } | null>(null)
  const [mfaCode, setMfaCode] = useState('')

  // Provision user
  const [newEmail, setNewEmail] = useState('')
  const [newName, setNewName] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRole, setNewRole] = useState('analyst')

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const [cfg, llm] = await Promise.all([
        apiRequest<SettingsPayload>('/settings'),
        apiRequest<{ status: string; detail: string }>('/settings/llm-status'),
      ])
      setSettings(cfg)
      setLlmStatus(llm)
      setProvider(cfg.llm.provider)
      setBaseUrl(cfg.llm.base_url)
      setModel(cfg.llm.model)
      setZThresh(cfg.detection.anomaly_zscore_threshold)
      setErrBurst(cfg.detection.error_burst_threshold)
      setUseIforest(cfg.detection.use_isolation_forest_when_trained)
      setPiiMask(cfg.security.pii_masking_enabled)
      setInjGuard(cfg.security.prompt_injection_guard_enabled)
      if (isAdmin) {
        const list = await apiRequest<WorkspaceUser[]>('/auth/users')
        setUsers(list)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      await apiRequest('/settings', {
        method: 'PUT',
        body: JSON.stringify({
          llm_provider: provider,
          llm_base_url: baseUrl,
          llm_model: model,
          llm_api_key: apiKey ? apiKey : undefined,
          anomaly_zscore_threshold: zThresh,
          error_burst_threshold: errBurst,
          use_isolation_forest_when_trained: useIforest,
          pii_masking_enabled: piiMask,
          prompt_injection_guard_enabled: injGuard,
        }),
      })
      setApiKey('')
      setNotice('Settings saved securely. API keys are encrypted at rest and never exposed.')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save settings.')
    } finally {
      setSaving(false)
    }
  }

  const handleStartMfa = async () => {
    setError(null)
    try {
      const res = await apiRequest<{ secret: string; provisioning_uri: string }>('/auth/mfa/setup', { method: 'POST' })
      setMfaSetup(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'MFA setup failed.')
    }
  }

  const handleVerifyMfa = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    try {
      await apiRequest('/auth/mfa/verify', { method: 'POST', body: JSON.stringify({ code: mfaCode }) })
      setMfaSetup(null)
      setMfaCode('')
      setNotice('Multi-factor authentication enabled.')
      await refreshUser()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid authenticator code.')
    }
  }

  const handleProvisionUser = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setNotice(null)
    try {
      await apiRequest('/auth/users', {
        method: 'POST',
        body: JSON.stringify({
          email: newEmail.trim(),
          full_name: newName.trim(),
          password: newPassword,
          role: newRole,
        }),
      })
      setNotice(`Provisioned account for ${newEmail} (${newRole}).`)
      setNewEmail('')
      setNewName('')
      setNewPassword('')
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to provision user.')
    }
  }

  if (loading) return <PageSkeleton />

  return (
    <div>
      <PageHeader
        title="Settings & Security"
        description="Configure LLM provider connectivity, Layer 1 detection thresholds, privacy guards, MFA, and workspace access."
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
          { id: 'llm', label: 'LLM & Detection' },
          { id: 'security', label: 'Profile & MFA' },
          ...(isAdmin ? [{ id: 'users', label: 'Workspace Users', count: users.length }] : []),
        ]}
      />

      {tab === 'llm' && (
        <form onSubmit={handleSave} className="space-y-5">
          <Card>
            <CardHeader
              title="LLM Provider Configuration (Qwen / vLLM / Ollama / OpenAI-compatible)"
              subtitle={llmStatus?.detail || 'Configure endpoint for generative agent synthesis'}
              action={<StatusBadge status={llmStatus?.status || 'not_configured'} />}
            />
            <div className="p-5 grid grid-cols-1 gap-4 sm:grid-cols-2 text-xs">
              <div>
                <label className="mb-1 block font-medium text-navy-700">Provider Name</label>
                <input type="text" value={provider} onChange={(e) => setProvider(e.target.value)} placeholder="e.g. qwen, ollama, openai" disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm disabled:bg-lavender-50" />
              </div>
              <div>
                <label className="mb-1 block font-medium text-navy-700">Model Identifier</label>
                <input type="text" value={model} onChange={(e) => setModel(e.target.value)} placeholder="e.g. qwen2.5-7b-instruct" disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm disabled:bg-lavender-50" />
              </div>
              <div>
                <label className="mb-1 block font-medium text-navy-700">Base URL</label>
                <input type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://localhost:11434/v1" disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm disabled:bg-lavender-50" />
              </div>
              <div>
                <label className="mb-1 block font-medium text-navy-700">
                  API Key {settings?.llm.api_key_configured ? `(Saved: ${settings.llm.api_key_masked})` : '(Not set)'}
                </label>
                <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="Leave blank to keep existing" disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm disabled:bg-lavender-50" />
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader title="Layer 1 Detection & Security Controls" subtitle="Safety invariant execution_allowed=false cannot be overridden" />
            <div className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-medium text-navy-700">Anomaly Z-Score Threshold</label>
                  <input type="number" step="0.1" min="1" max="10" value={zThresh} onChange={(e) => setZThresh(Number(e.target.value))} disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm" />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-navy-700">Log Error Burst Threshold</label>
                  <input type="number" min="1" max="500" value={errBurst} onChange={(e) => setErrBurst(Number(e.target.value))} disabled={!isAdmin} className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm" />
                </div>
              </div>
              <div className="space-y-2">
                <label className="flex items-center gap-2 text-navy-800">
                  <input type="checkbox" checked={useIforest} onChange={(e) => setUseIforest(e.target.checked)} disabled={!isAdmin} className="accent-brand-500" />
                  Integrate active Isolation Forest model into Layer 1 detection when trained
                </label>
                <label className="flex items-center gap-2 text-navy-800">
                  <input type="checkbox" checked={piiMask} onChange={(e) => setPiiMask(e.target.checked)} disabled={!isAdmin} className="accent-brand-500" />
                  Enable automatic PII &amp; secret masking on ingested data
                </label>
                <label className="flex items-center gap-2 text-navy-800">
                  <input type="checkbox" checked={injGuard} onChange={(e) => setInjGuard(e.target.checked)} disabled={!isAdmin} className="accent-brand-500" />
                  Enable prompt-injection guard before passing untrusted logs to LLM
                </label>
              </div>
              <div className="flex items-center justify-between pt-2 border-t border-[#F0EDF8]">
                <Badge tone="success">
                  <ShieldCheck className="h-3.5 w-3.5" /> Read-only enforced: execution_allowed = false
                </Badge>
                {isAdmin && (
                  <Button type="submit" loading={saving}>
                    <Save className="h-4 w-4" /> Save Configuration
                  </Button>
                )}
              </div>
            </div>
          </Card>
        </form>
      )}

      {tab === 'security' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <Card>
            <CardHeader title="Account Profile" subtitle="Authenticated workspace identity" />
            <div className="p-5 space-y-2 text-xs">
              <p><span className="text-navy-400">Name:</span> <strong>{settings?.user.full_name}</strong></p>
              <p><span className="text-navy-400">Email:</span> <strong>{settings?.user.email}</strong></p>
              <p><span className="text-navy-400">Role:</span> <Badge tone="brand">{settings?.user.role}</Badge></p>
              <p><span className="text-navy-400">Workspace:</span> <strong>{settings?.tenant.name}</strong> ({settings?.tenant.slug})</p>
            </div>
          </Card>

          <Card>
            <CardHeader title="Multi-Factor Authentication (TOTP)" subtitle="Optional authenticator app protection" action={<StatusBadge status={settings?.user.mfa_enabled ? 'active' : 'unknown'} />} />
            <div className="p-5 space-y-3 text-xs">
              {settings?.user.mfa_enabled ? (
                <p className="text-emerald-700 font-medium">MFA is active on your account.</p>
              ) : mfaSetup ? (
                <form onSubmit={handleVerifyMfa} className="space-y-3">
                  <div className="rounded-xl bg-lavender-50 p-3 font-mono text-[11px] break-all">
                    Secret: <strong>{mfaSetup.secret}</strong>
                  </div>
                  <input
                    type="text"
                    required
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    placeholder="Enter 6-digit code from app"
                    className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
                  />
                  <Button type="submit" size="sm">Verify &amp; Enable MFA</Button>
                </form>
              ) : (
                <Button variant="secondary" size="sm" onClick={handleStartMfa}>
                  <KeyRound className="h-3.5 w-3.5" /> Configure TOTP MFA
                </Button>
              )}
            </div>
          </Card>
        </div>
      )}

      {tab === 'users' && isAdmin && (
        <div className="space-y-5">
          <Card>
            <CardHeader title="Provision Workspace User" subtitle="Assign RBAC roles: viewer, analyst, engineer, approver, admin" />
            <form onSubmit={handleProvisionUser} className="p-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <input type="text" required value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Full name" className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-xs" />
              <input type="email" required value={newEmail} onChange={(e) => setNewEmail(e.target.value)} placeholder="Email" className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-xs" />
              <input type="password" required minLength={10} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="Strong password (10+)" className="rounded-xl border border-[#DFDAEE] px-3 py-2 text-xs" />
              <select value={newRole} onChange={(e) => setNewRole(e.target.value)} className="rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs">
                <option value="viewer">viewer</option>
                <option value="analyst">analyst</option>
                <option value="engineer">engineer</option>
                <option value="approver">approver</option>
                <option value="admin">admin</option>
              </select>
              <div className="sm:col-span-2 lg:col-span-4">
                <Button type="submit" size="sm"><UserPlus className="h-3.5 w-3.5" /> Provision Account</Button>
              </div>
            </form>
          </Card>

          <Card>
            <CardHeader title="Workspace Members" subtitle={`${users.length} account(s) in this tenant`} />
            <div className="p-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#EAE6F6] text-navy-400">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Name</th>
                    <th className="py-2 pr-4 font-medium">Email</th>
                    <th className="py-2 pr-4 font-medium">Role</th>
                    <th className="py-2 font-medium">MFA</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F4F2FA]">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2.5 pr-4 font-medium text-navy-900">{u.full_name}</td>
                      <td className="py-2.5 pr-4 text-navy-600">{u.email}</td>
                      <td className="py-2.5 pr-4"><Badge tone="brand">{u.role}</Badge></td>
                      <td className="py-2.5">{u.mfa_enabled ? 'Enabled' : 'Off'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
