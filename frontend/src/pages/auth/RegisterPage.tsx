import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AuthLayout } from '../../components/layout/AuthLayout'
import { Button, ErrorBanner } from '../../components/ui/Primitives'
import { useAuth } from '../../lib/auth'

export default function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()

  const [fullName, setFullName] = useState('')
  const [workspaceName, setWorkspaceName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await register({
        full_name: fullName.trim(),
        workspace_name: workspaceName.trim(),
        email: email.trim(),
        password,
      })
      navigate('/', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Create workspace"
      subtitle="Provision an isolated workspace. Passwords are stored with bcrypt."
    >
      {error && <ErrorBanner message={error} />}

      <form onSubmit={handleSubmit} className="space-y-3.5">
        <div>
          <label htmlFor="reg-name" className="mb-1 block text-[12px] font-medium text-[#334155]">Full name</label>
          <input
            id="reg-name"
            type="text"
            required
            minLength={2}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Your full name"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="reg-ws" className="mb-1 block text-[12px] font-medium text-[#334155]">Organization / Workspace</label>
          <input
            id="reg-ws"
            type="text"
            required
            minLength={2}
            value={workspaceName}
            onChange={(e) => setWorkspaceName(e.target.value)}
            placeholder="Operations Team"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="reg-email" className="mb-1 block text-[12px] font-medium text-[#334155]">Work email</label>
          <input
            id="reg-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@organization.com"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="reg-pw" className="mb-1 block text-[12px] font-medium text-[#334155]">Password</label>
          <input
            id="reg-pw"
            type="password"
            required
            minLength={10}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Min 10 characters"
            className="w-full rounded-md border border-[#D4D9E2] bg-white px-3 py-2 text-[13px] text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none"
          />
          <p className="mt-1 text-[11px] text-[#64748B]">
            Include uppercase, lowercase, a digit, and a symbol.
          </p>
        </div>

        <Button type="submit" loading={submitting} className="w-full py-2.5">
          Create workspace
        </Button>
      </form>

      <div className="mt-5 border-t border-[#ECEEF2] pt-4 text-center text-[12px] text-[#64748B]">
        Already registered?{' '}
        <Link to="/login" className="font-medium text-[#0F5CA8] hover:underline">
          Sign in
        </Link>
      </div>
    </AuthLayout>
  )
}
