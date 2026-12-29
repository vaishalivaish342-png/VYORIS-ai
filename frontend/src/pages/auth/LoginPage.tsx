import React, { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AuthLayout } from '../../components/layout/AuthLayout'
import { Button, ErrorBanner } from '../../components/ui/Primitives'
import { useAuth } from '../../lib/auth'
import { ApiError } from '../../lib/api'

export default function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from || '/'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaRequired, setMfaRequired] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(email.trim(), password, mfaRequired ? mfaCode.trim() : undefined)
      navigate(from, { replace: true })
    } catch (err) {
      if (err instanceof ApiError && err.detail === 'MFA_REQUIRED') {
        setMfaRequired(true)
        setError('Multi-factor authentication is enabled for this account. Enter your 6-digit authenticator code.')
      } else {
        setError(err instanceof Error ? err.message : 'Unable to sign in.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Sign in"
      subtitle="Enter your workspace email and password to continue."
    >
      {error && <ErrorBanner message={error} />}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="login-email" className="mb-1.5 block text-[12px] font-medium text-[#334155]">
            Work email
          </label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@organization.com"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="login-password" className="block text-[12px] font-medium text-[#334155]">
              Password
            </label>
            <Link to="/forgot-password" className="text-[12px] font-medium text-[#0F5CA8] hover:underline">
              Forgot password?
            </Link>
          </div>
          <input
            id="login-password"
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Enter password"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
        </div>

        {mfaRequired && (
          <div>
            <label htmlFor="login-mfa" className="mb-1.5 block text-[12px] font-medium text-[#334155]">
              Authenticator code (MFA)
            </label>
            <input
              id="login-mfa"
              type="text"
              inputMode="numeric"
              required
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              placeholder="000000"
              className="w-full rounded-md border border-[#C7D2FE] bg-[#EEF2FF]/40 px-3 py-2 font-mono text-[13px] tracking-[0.2em] text-[#0F172A] focus:outline-none"
            />
          </div>
        )}

        <Button type="submit" loading={submitting} className="w-full py-2.5">
          Sign in
        </Button>
      </form>

      <div className="mt-5 border-t border-[#ECEEF2] pt-4 text-center text-[12px] text-[#64748B]">
        No workspace yet?{' '}
        <Link to="/register" className="font-medium text-[#0F5CA8] hover:underline">
          Create account
        </Link>
      </div>
    </AuthLayout>
  )
}
