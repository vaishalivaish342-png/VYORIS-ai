import React, { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CheckCircle2 } from 'lucide-react'
import { AuthLayout } from '../../components/layout/AuthLayout'
import { Button, ErrorBanner } from '../../components/ui/Primitives'
import { apiRequest } from '../../lib/api'

export default function ResetPasswordPage() {
  const [params] = useSearchParams()
  const [token, setToken] = useState(params.get('token') || '')
  const [newPassword, setNewPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      await apiRequest('/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
      })
      setDone(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reset password.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <AuthLayout
      title="Set new password"
      subtitle="Enter your reset token and choose a new password."
    >
      {error && <ErrorBanner message={error} />}

      {done ? (
        <div className="space-y-4">
          <div className="flex items-start gap-2 rounded-md border border-[#CBEFD8] bg-[#F0FDF4] p-3.5 text-[12px] text-[#166534]">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#16A34A]" />
            <p>Your password has been updated. You can now sign in.</p>
          </div>
          <Link
            to="/login"
            className="block w-full rounded-md bg-[#0F172A] px-4 py-2.5 text-center text-[13px] font-medium text-white hover:bg-[#1E293B]"
          >
            Go to sign in
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="rp-token" className="mb-1.5 block text-[12px] font-medium text-[#334155]">Reset token</label>
            <input
              id="rp-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste single-use token"
              className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 font-mono text-[12px] text-[#0F172A] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="rp-pw" className="mb-1.5 block text-[12px] font-medium text-[#334155]">New password</label>
            <input
              id="rp-pw"
              type="password"
              required
              minLength={10}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Min 10 chars, upper, lower, digit, symbol"
              className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] focus:outline-none"
            />
          </div>

          <Button type="submit" loading={loading} className="w-full py-2.5">
            Update password
          </Button>
        </form>
      )}
    </AuthLayout>
  )
}
