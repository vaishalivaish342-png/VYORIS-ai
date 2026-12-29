import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle2 } from 'lucide-react'
import { AuthLayout } from '../../components/layout/AuthLayout'
import { Button, ErrorBanner } from '../../components/ui/Primitives'
import { apiRequest } from '../../lib/api'

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<{ message: string; dev_reset_token?: string; note?: string } | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const res = await apiRequest<{ message: string; dev_reset_token?: string; note?: string }>(
        '/auth/forgot-password',
        { method: 'POST', body: JSON.stringify({ email: email.trim() }) },
      )
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to process password reset request.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <AuthLayout
      title="Reset access"
      subtitle="Request a single-use password reset token."
    >
      {error && <ErrorBanner message={error} />}

      {result ? (
        <div className="space-y-4">
          <div className="rounded-md border border-[#CBEFD8] bg-[#F0FDF4] p-3.5 text-[12px] text-[#166534]">
            <div className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
              <p>{result.message}</p>
            </div>
            {result.dev_reset_token && (
              <div className="mt-3 rounded border border-[#CBEFD8] bg-white p-2.5">
                <p className="font-medium text-[#1E293B]">{result.note}</p>
                <p className="mt-1 break-all font-mono text-[11px] text-[#3730A3]">
                  {result.dev_reset_token}
                </p>
              </div>
            )}
          </div>
          <Link
            to={result.dev_reset_token ? `/reset-password?token=${encodeURIComponent(result.dev_reset_token)}` : '/reset-password'}
            className="block w-full rounded-md bg-[#0F172A] px-4 py-2.5 text-center text-[13px] font-medium text-white hover:bg-[#1E293B]"
          >
            Continue to reset password
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="fp-email" className="mb-1.5 block text-[12px] font-medium text-[#334155]">Account email</label>
            <input
              id="fp-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@organization.com"
              className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
            />
          </div>
          <Button type="submit" loading={loading} className="w-full py-2.5">
            Send reset token
          </Button>
        </form>
      )}

      <div className="mt-5 border-t border-[#ECEEF2] pt-4 text-center text-[12px]">
        <Link to="/login" className="font-medium text-[#3730A3] hover:underline">
          Back to sign in
        </Link>
      </div>
    </AuthLayout>
  )
}
